"""Offline checks for provider isolation, routing and retrieval."""

import json
import ssl
import time
import uuid

import httpx
import pytest

from app import giga, llm
from app.graph import build_graph
from app.rag import hybrid
from app.rag.search import search_legal_docs as words


def configured(monkeypatch):
    monkeypatch.setenv("LABOR_PROVIDER", "gigachat")
    monkeypatch.setenv("GIGACHAT_CREDENTIALS", "test-authorization-key")
    monkeypatch.setenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")
    monkeypatch.setenv("GIGACHAT_MODEL", "GigaChat-2-Pro")
    monkeypatch.setenv("GIGACHAT_CA_FILE", "")
    giga.cached_client.cache_clear()
    return llm.configured_llm()


def test_explicit_choice_no_openai_fallback(monkeypatch):
    monkeypatch.setenv("LABOR_PROVIDER", "gigachat")
    monkeypatch.setenv("GIGACHAT_CREDENTIALS", "")
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    assert llm.configured_llm() is None


def completion(obj):
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(obj)}}]})


@pytest.mark.parametrize("scale", [1, 1000])
def test_oauth_refresh(monkeypatch, scale):
    calls = []

    def post(url, headers, **kw):
        assert isinstance(kw["verify"], ssl.SSLContext) and kw["verify"].check_hostname
        assert kw["verify"].verify_mode == ssl.CERT_REQUIRED and not kw["follow_redirects"]
        calls.append(url)
        if url == giga.OAUTH:
            assert uuid.UUID(headers["RqUID"]).version == 4
            assert headers["Authorization"] == "Basic test-authorization-key"
            assert kw["data"] == {"scope": "GIGACHAT_API_PERS"}
            return httpx.Response(
                200,
                json={
                    "access_token": "t" + str(calls.count(url)),
                    "expires_at": int(time.time() + 1800) * scale,
                },
            )
        assert url == giga.CHAT and kw["json"]["model"] == "GigaChat-2-Pro"
        assert headers["Authorization"] == "Bearer t" + str(calls.count(giga.OAUTH))
        if calls.count(url) == 2:
            return httpx.Response(401)
        return completion({"ok": True})

    monkeypatch.setattr(giga.httpx, "post", post)
    client = configured(monkeypatch)
    assert not calls
    assert client("system", "question") == {"ok": True}
    assert client("system", "question") == {"ok": True}
    client._expires = time.time() + 5
    client("system", "question")
    assert calls == [giga.OAUTH, giga.CHAT, giga.CHAT, giga.OAUTH, giga.CHAT, giga.OAUTH, giga.CHAT]


def test_no_credentials_in_failure(monkeypatch):
    monkeypatch.setattr(
        giga.httpx, "post", lambda *a, **kw: httpx.Response(401, text="secret-value")
    )
    with pytest.raises(giga.GigaError) as error:
        configured(monkeypatch)("system", "question")
    assert "401" in str(error.value)
    assert "secret-value" not in str(error.value) and "test-authorization" not in str(error.value)


def test_archive_unchanged(monkeypatch):
    rows, vectors = hybrid.index()
    assert len(rows) == 532 and vectors.shape == (532, 1024)
    monkeypatch.setenv("LABOR_RAG", "archive")
    found = hybrid.search_legal_docs("задержка зарплаты")
    assert all("ChromaDB" in r["retrieval"] for r in found)
    assert "136" in {r["article"] for r in found}
    monkeypatch.setattr(hybrid, "index", lambda: (_ for _ in ()).throw(ValueError()))
    assert hybrid.search_legal_docs("отпуск")[0]["search_warning"]


def test_second_search_and_approved_sources(monkeypatch):
    events = []

    def retrieve(q, n_results):
        events.append("search")
        return words("ст. 136" if events.count("search") == 1 else "ст. 236", 1)

    def model(system, prompt):
        if "определить категорию" in system:
            events.append("diagnosis")
            assert "справка" in prompt
            return {"candidates": ["salary_delay"]}
        if "Извлеки" in system:
            events.append("facts")
            return {"facts": {}}
        if "юридического аналитика" in system:
            events.append("analysis")
            more = events.count("analysis") == 1
            return dict(
                case_summary="Пример",
                source_assessments=[
                    dict(
                        source_id=f"doc_{i}",
                        relevance_status="relevant" if i == 2 else "irrelevant",
                        relevance_reason="Пример",
                    )
                    for i in range(1, 2 if more else 3)
                ],
                fact_assessments=[],
                violation_assessments=[],
                clarification_questions=[],
                additional_search_queries=["компенсация"] if more else [],
                legal_reasoning="Архив",
                recommended_next_steps=[],
            )
        events.append("consultation")
        assert [d["article"] for d in json.loads(prompt)["archive_TK_RF"]] == ["236"]
        return dict(
            answer="Проверьте расчёт.", articles=["236"], files=["F1"], facts="Задержка выплаты."
        )

    graph = build_graph(llm_json=model, retriever=retrieve)
    result = graph.invoke(
        dict(
            user_message="Составь иск",
            document_kind="claim",
            materials=[dict(id="F1", name="a.txt", text="справка")],
        )
    )
    assert result["response"]["cited_sources"] == ["tk_rf:236"]
    assert result["extra_searches"] == 1
    assert events == [
        "diagnosis",
        "facts",
        "search",
        "analysis",
        "search",
        "analysis",
        "consultation",
    ]


def test_empty_archive_blocks_generated_claim():
    def model(system, prompt):
        assert "определить категорию" in system
        return {"candidates": []}

    g = build_graph(llm_json=model, retriever=lambda *a, **k: [])
    result = g.invoke(dict(user_message="Составь иск", document_kind="claim"))
    assert result["mode"] == "search_only" and not result["response"]["sources"]


def test_chat_check_no_implicit_consent(monkeypatch):
    from streamlit.testing.v1 import AppTest

    configured(monkeypatch)
    calls = []

    def fake(url, **kw):
        calls.append(url)
        assert "Личное дело" not in str(kw)
        if url == giga.OAUTH:
            return httpx.Response(
                200, json={"access_token": "t", "expires_at": int(time.time() + 1800)}
            )
        return completion({"ok": True})

    monkeypatch.setattr(giga.httpx, "post", fake)
    app = AppTest.from_file(str(hybrid.ROOT / "app/agents/app.py"), default_timeout=45).run()
    app.chat_input[0].set_value("Личное дело. Задержка зарплаты.").run()
    assert not app.exception and not calls
    next(b for b in app.button if b.label == "Проверить GigaChat").click().run()
    assert not app.exception and calls == [giga.OAUTH, giga.CHAT]
    assert not app.session_state["allow_ai"] and app.success
