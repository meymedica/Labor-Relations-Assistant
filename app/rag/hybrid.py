"""Hybrid retrieval over the original read-only Chroma snapshot and local TK text."""

import json
import os
import sqlite3
import threading
from contextlib import closing
from functools import lru_cache

import numpy as np

from app.rag.search import CORPUS, ROOT, TITLE
from app.rag.search import search_legal_docs as lexical

DB = ROOT / "chroma_db/chroma.sqlite3"
MODELS = ROOT / "local_models"
LOCK = threading.Lock()


@lru_cache(maxsize=1)
def _load(db_stamp, corpus_stamp):
    from RAG2 import clean_text

    data = json.loads(CORPUS.read_text(encoding="utf-8"))
    vectors = {}
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as conn:
        for meta, raw in conn.execute("""SELECT q.metadata, q.vector FROM embeddings_queue q
          JOIN collections c ON q.topic='persistent://default/default/' || c.id
          WHERE c.name='ragchunker' AND q.encoding='FLOAT32' AND c.dimension=1024
          AND q.operation in (0,2) ORDER BY q.seq_id"""):
            text = clean_text(json.loads(meta)["chroma:document"])
            vectors[text] = np.frombuffer(raw, dtype="<f4")
    rows = [
        dict(
            r,
            article_id="tk_rf:" + r["article"],
            edition=data["edition"],
            document_title=TITLE,
            saved_at=data["saved_at"],
            url=None,
        )
        for r in data["articles"]
    ]
    # Do not silently use vectors from the previous edition for a new index.
    matrix = np.stack([vectors[r["text"]] for r in rows])
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    if not np.all(np.isfinite(norms)) or np.any(norms == 0):
        raise ValueError("Invalid archive")
    return rows, matrix / norms


def index():
    return _load(DB.stat().st_mtime_ns, CORPUS.stat().st_mtime_ns)


def installed():
    return all(
        (MODELS / name / f).is_file()
        for name in ("e5", "bge")
        for f in ("model_quantized.onnx", "tokenizer.json")
    )


@lru_cache(maxsize=2)
def _model(name):
    import onnxruntime as rt
    from tokenizers import Tokenizer

    folder = MODELS / name
    tok = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tok.enable_truncation(max_length=384 if name == "bge" else 512)
    tok.enable_padding(pad_id=1, pad_token="<pad>")
    opts = rt.SessionOptions()
    opts.intra_op_num_threads = min(os.cpu_count() or 1, 4)
    session = rt.InferenceSession(
        str(folder / "model_quantized.onnx"), sess_options=opts, providers=["CPUExecutionProvider"]
    )
    return tok, session


def _forward(name, texts):
    tok, session = _model(name)
    batch = tok.encode_batch(texts)
    inputs = dict(
        input_ids=np.asarray([e.ids for e in batch], dtype=np.int64),
        attention_mask=np.asarray([e.attention_mask for e in batch], dtype=np.int64),
    )
    return session.run(None, inputs)[0]


def _hybrid(query, n, candidates, neural):
    rows, matrix = index()
    positions = {r["article"]: i for i, r in enumerate(rows)}
    words = [positions[r["article"]] for r in candidates]
    short = query[-1400:]
    if neural:
        q = _forward("e5", ["query: " + short])[0].mean(axis=0)
        label = "BM25 + E5 + ChromaDB + BGE"
    else:
        if not words:
            return []
        q = np.average(matrix[words[:3]], axis=0, weights=[1, 0.5, 0.25][: len(words)])
        label = "BM25 + близкие статьи по векторам ChromaDB"
    sim = matrix @ (q / max(np.linalg.norm(q), 1e-10))
    near = list(np.argsort(-sim)[: max(n, 10)])
    scores = {}
    for ranking, weight in ((words, 1.0), (near, 0.65 if neural else 0.28)):
        for rank, i in enumerate(ranking):
            scores[i] = scores.get(i, 0) + weight / (4 + rank)
    pool = sorted(scores, key=scores.get, reverse=True)
    if neural:
        best = pool[: max(8, n)]
        pairs = [(short[:440], rows[i]["text"][:1200]) for i in best]
        logits = np.concatenate(
            [_forward("bge", pairs[j : j + 3]).ravel() for j in range(0, len(pairs), 3)]
        )
        for rank, pos in enumerate(np.argsort(-logits)):
            scores[best[pos]] += 1.1 / (3 + rank)
    # Preserve strong matches for legal phrases. Reranking alone can suppress
    # complementary articles that use significantly different wording.
    for i, candidate in zip(words, candidates):
        scores[i] += min(0.65, candidate["rerank_score"] / 52)
    # Preserve the leading lexical match, including explicit article numbers.
    if words:
        scores[words[0]] += 1
    order = sorted(pool, key=scores.get, reverse=True)[:n]
    return [
        dict(rows[i], distance=float(1 - sim[i]), rerank_score=float(scores[i]), retrieval=label)
        for i in order
    ]


def search_legal_docs(query_text, n_results=5):
    if not query_text or not query_text.strip() or n_results <= 0:
        return []
    candidates = lexical(query_text, max(12, n_results * 3))
    mode = os.getenv("LABOR_RAG", "auto").lower()
    error = ""
    if mode != "bm25":
        if installed() and mode != "archive":
            try:
                with LOCK:
                    return _hybrid(query_text, n_results, candidates, True)
            except Exception:
                error = "Модели E5/BGE не удалось запустить. Проверьте RAG.cmd."
        try:
            rows = _hybrid(query_text, n_results, candidates, False)
            return [dict(r, search_warning=error) for r in rows]
        except Exception:
            error = "Векторный индекс недоступен или отличается от архива статей. Использован BM25."
    return [dict(r, retrieval="BM25", search_warning=error) for r in candidates[:n_results]]
