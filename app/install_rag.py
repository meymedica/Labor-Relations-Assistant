"""Install only the four public ONNX and tokenizer files. No user data is read."""

import hashlib
import json
import tempfile
from pathlib import Path
from urllib.request import urlopen

from app.rag.hybrid import MODELS, search_legal_docs


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def install():
    manifest = json.loads(Path(__file__).with_name("rag_models.json").read_text(encoding="utf-8"))
    for entry in manifest:
        target = MODELS / entry["folder"] / Path(entry["path"]).name
        if target.is_file() and digest(target) == entry["sha256"]:
            continue
        target.parent.mkdir(exist_ok=True, parents=True)
        print(f"Downloading {entry['repo']} / {target.name}...", flush=True)
        url = (
            "https://huggingface.co/"
            + entry["repo"]
            + "/resolve/"
            + entry["revision"]
            + "/"
            + entry["path"]
        )
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            part = Path(tmp) / target.name
            with urlopen(url, timeout=120) as response, part.open("wb") as file:
                total = 0
                while data := response.read(1024 * 1024):
                    total += len(data)
                    if total > entry["size"]:
                        raise ValueError("Unexpected size")
                    file.write(data)
                    if total % (50 * 1024 * 1024) == 0:
                        print(total // 1048576, "MiB", flush=True)
            if total != entry["size"] or digest(part) != entry["sha256"]:
                raise ValueError("Checksum mismatch. Please retry.")
            part.replace(target)
    import os

    os.environ["LABOR_RAG"] = "auto"
    result = search_legal_docs("задержка зарплаты")
    if not result or "BGE" not in result[0]["retrieval"]:
        raise RuntimeError("The E5/BGE test failed. Check dependencies, RAM and chroma_db.")
    print("RAG ready. E5 and BGE verified. Restart LaborAI.")


if __name__ == "__main__":
    try:
        install()
    except Exception as exc:
        print(
            "RAG setup failed.",
            type(exc).__name__,
            "Check Hugging Face access, RAM and disk space.",
        )
        print("The bundled local search remains available.")
        raise SystemExit(1)
