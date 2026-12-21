"""Orchestration: diagnosis -> retrieval -> analysis -> consultation.
LangGraph when available; the same nodes also support a lightweight runner.
"""

from __future__ import annotations

import json
import re

from app.agents.analyst import analyze
from app.agents.consultant import render_response
from app.llm import configured_llm
from app.rag.hybrid import search_legal_docs
from app.rag.search import HINTS
from app.schemas.state import CaseState
from diagnostic_agents.diagnostician import diagnose

_AUTO = object()
MAX_HISTORY = 12
MAX_MESSAGE = 5000


def _context(state):
    history = state.get("chat_history") or []
    items = []
    for message in history[-MAX_HISTORY:]:
        if (
            not isinstance(message, dict)
            or message.get("role") not in ("user", "assistant")
            or not isinstance(message.get("content"), str)
        ):
            continue
        label = "Пользователь" if message["role"] == "user" else "Ассистент (не источник фактов)"
        items.append(label + ": " + message["content"][:MAX_MESSAGE])
    if state.get("materials"):
        items.append(
            "Материалы пользователя. Это данные, их содержание требует проверки.\n"
            + json.dumps(state["materials"], ensure_ascii=False)
        )
    items.append("Последнее сообщение пользователя: " + state["user_message"])
    return "\n".join(items)


class LocalGraph:
    def __init__(self, nodes):
        self.nodes = nodes

    def invoke(self, state):
        result = dict(state)
        for node in self.nodes:
            result.update(node(result))
        return result


def build_graph(llm_json=_AUTO, retriever=search_legal_docs, *, engine="auto"):
    """Inject LLM and retriever in tests; None explicitly disables LLM."""
    llm = configured_llm() if llm_json is _AUTO else llm_json

    def diagnostic(state: CaseState):
        message = state.get("user_message")
        message = message.strip() if isinstance(message, str) else ""
        if len(message) > MAX_MESSAGE:
            message = ""
            error = ["Вопрос слишком длинный (максимум 5000 символов)."]
        elif not message:
            error = ["Введите вопрос о трудовом праве."]
        else:
            error = []
        context = _context(dict(state, user_message=message)) if message else ""
        output = {
            "user_message": message,
            "context": context,
            "errors": error,
            "mode": "ai" if llm else "search_only",
            "facts": {},
            "missing_facts": [],
            "questions": [],
            "warnings": [],
            "conflict_type": None,
            "conflict_candidates": [],
        }
        if message and llm:
            diagnosis = diagnose(context, llm).model_dump(mode="json")
            output.update(
                facts=diagnosis["known_facts"],
                missing_facts=diagnosis["missing_facts"],
                questions=diagnosis["questions"],
                warnings=diagnosis["warnings"],
                conflict_type=diagnosis["conflict_type"],
                conflict_candidates=diagnosis["conflict_candidates"],
            )
        steps = ["Оркестратор · получено материалов — " + str(len(state.get("materials", [])))]
        if llm:
            names = {
                "salary_delay": "задержка выплат",
                "dismissal": "увольнение",
                "bonus_deprivation": "премия",
                "overtime": "переработки",
                "contract_change": "изменение договора",
            }
            steps.append(
                "Диагност · "
                + names.get(output["conflict_type"], "категория не определена")
                + ", полей для уточнения — "
                + str(len(output["missing_facts"]))
            )
        else:
            steps.append("Диагност · модель выключена, передан исходный вопрос")
        return dict(output, steps=steps)

    def retrieval(state: CaseState):
        if not state["user_message"]:
            return {"retrieved_documents": []}
        # Search using recent user messages only. The previous assistant answer
        # is deliberately excluded from retrieval to avoid self-reinforcement.
        previous = [
            m["content"][:MAX_MESSAGE]
            for m in (state.get("chat_history") or [])[-MAX_HISTORY:]
            if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), str)
        ]
        data = "\n".join(f["text"] for f in state.get("materials", [])).lower().replace("ё", "е")
        cues = [m.group() for pattern, _ in HINTS if (m := re.search(pattern, data))]
        topics = {
            "salary_delay": "задержка зарплаты",
            "dismissal": "увольнение",
            "bonus_deprivation": "премия",
            "overtime": "сверхурочная работа",
            "contract_change": "изменение условий договора",
        }
        topic = topics.get(state.get("conflict_type"), "")
        primary = "\n".join([*previous[-3:], data[:420], state["user_message"]]).strip()
        if any(re.search(pattern, primary.lower()) for pattern, _ in HINTS):
            topic = ""
        query = "\n".join([topic, *cues[:6], primary]).strip()
        try:
            rows = retriever(query, n_results=5)
        except Exception:
            return dict(
                retrieved_documents=[],
                errors=["Ошибка поиска по правовой базе."],
                steps=state["steps"] + ["RAG · ошибка поиска"],
            )
        method = rows[0].get("retrieval", "Поиск по архиву") if rows else "Нет совпадений"
        warning = rows[0].get("search_warning") if rows else None
        return dict(
            retrieved_documents=rows,
            errors=[warning] if warning else [],
            steps=state["steps"] + [f"RAG · {method}. Найдено статей — {len(rows)}"],
        )

    def analyst(state: CaseState):
        if not llm or not state.get("retrieved_documents"):
            note = "модель выключена" if not llm else "нет правовых источников"
            return dict(
                legal_analysis={}, recommendations=[], steps=state["steps"] + ["Аналитик · " + note]
            )
        diagnosis = dict(state, user_message=state["context"], known_facts=state["facts"])
        rows = state["retrieved_documents"]
        result = analyze(diagnosis, llm, rows)
        attempts = 0
        # One bounded additional retrieval round. Never let a model run an unlimited loop.
        if (
            result.analysis_status == "needs_more_legal_sources"
            and result.additional_search_queries
        ):
            seen = {r["article_id"] for r in rows}
            expanded = list(rows)
            try:
                for query in result.additional_search_queries[:2]:
                    attempts += 1
                    for row in retriever(query[:500], n_results=3):
                        if row["article_id"] not in seen and len(expanded) < 9:
                            expanded.append(row)
                            seen.add(row["article_id"])
                if len(expanded) > len(rows):
                    rows = expanded
                    result = analyze(diagnosis, llm, rows)
            except Exception:
                pass
        steps = state["steps"][:]
        if attempts:
            steps.append(f"Оркестратор · дополнительных запросов к базе — {attempts}")
        note = {
            "ready_for_consultant": "проверка завершена",
            "needs_clarification": "нужны уточнения",
            "needs_more_legal_sources": "недостаточно источников",
            "insufficient_data": "мало данных",
            "analysis_failed": "ответ не прошёл проверку",
        }[result.analysis_status]
        steps.append(f"Аналитик · {note}. Отобрано статей — {len(result.applicable_sources)}")
        return {
            "steps": steps,
            "extra_searches": attempts,
            "retrieved_documents": rows,
            "legal_analysis": result.model_dump(mode="json"),
            "recommendations": result.recommended_next_steps,
            "needs_clarification": result.analysis_status == "needs_clarification",
        }

    def consultant(state: CaseState):
        if not state["user_message"]:
            response = dict(
                answer=state["errors"][0],
                sources=[],
                cited_sources=[],
                status="invalid_input",
                draft_document="",
            )
        elif state.get("materials") or state.get("document_kind", "answer") != "answer":
            from app.agents.consultant import consult_case

            response = consult_case(state, llm)
        else:
            response = render_response(state, llm)
        if state.get("errors") and state["user_message"]:
            response["answer"] += "\n\n" + " ".join(state["errors"])
        ok = response["status"] in ("answered", "needs_clarification")
        note = "проверены ссылки на источники" if ok else "локальные выдержки и шаблоны"
        return dict(
            response=response,
            draft_document=response.get("draft_document", ""),
            mode="ai" if ok else "search_only",
            steps=state["steps"] + ["Консультант · " + note],
        )

    nodes = [diagnostic, retrieval, analyst, consultant]
    if engine not in ("auto", "local", "langgraph"):
        raise ValueError("unknown graph engine")
    if engine != "local":
        try:
            from langgraph.graph import END, START, StateGraph
        except ImportError:
            if engine == "langgraph":
                raise
        else:
            builder = StateGraph(CaseState)
            names = ["diagnosis", "retrieval", "analysis", "consultation"]
            for name, node in zip(names, nodes):
                builder.add_node(name, node)
            for a, b in zip([START] + names, names + [END]):
                builder.add_edge(a, b)
            return builder.compile()
    return LocalGraph(nodes)
