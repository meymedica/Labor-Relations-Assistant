import json
from pathlib import Path

import pytest
from RAG2 import make_corpus, from_chroma
from app.rag.search import CORPUS, ROOT, search_legal_docs


def test_original_corpus_recovery(tmp_path):
    out=tmp_path/'articles.json'
    count=make_corpus(from_chroma(ROOT/'chroma_db/chroma.sqlite3'),out,'28.12.2025','12.01.2026')
    assert count==532
    assert json.loads(out.read_text(encoding='utf-8'))==json.loads(CORPUS.read_text(encoding='utf-8'))
    assert any(r['article']=='341.1-1' for r in json.loads(out.read_text(encoding='utf-8'))['articles'])

@pytest.mark.parametrize('query,expected',[
    ('Работодатель задерживает зарплату',{'136','142','236'}),
    ('Как оплачивается сверхурочная работа?',{'99','152'}),
    ('Меня заставляют уволиться по собственному желанию',{'80','392'}),
    ('Работодатель не отпускает по графику отпусков',{'123','124'}),
    ('ст. 341.1-1',{'341.1-1'}),
])
def test_retrieval(query,expected):
    rows=search_legal_docs(query,5)
    assert expected <= {r['article'] for r in rows}
    assert len({r['article_id'] for r in rows})==len(rows)
    assert all(r['edition']=='28.12.2025' and r['text'] for r in rows)


def test_empty_and_unknown():
    assert search_legal_docs('')==[]
    assert search_legal_docs('xyzzyqwerty')==[]
    assert search_legal_docs('зарплата',0)==[]


def test_failed_rebuild_keeps_index(tmp_path):
    out=tmp_path/'articles.json'
    out.write_text('old',encoding='utf-8')
    with pytest.raises(ValueError): make_corpus(['invalid document'],out,'x','y')
    assert out.read_text()=='old'
