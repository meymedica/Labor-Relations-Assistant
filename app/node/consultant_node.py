
"""Узел агента-консультанта для LangGraph."""

from typing import Any

from app.agents.consultant import (
    LLMText,
    build_consultation,
    gigachat_text
)

from app.schemas.state import CaseState


def make_consultant_node(
    llm_text: LLMText = gigachat_text
):
    """Создаёт узел консультанта для общего графа."""

    def consultant_node(
        state: CaseState
    ) -> dict[str, Any]:

        # Получаем консультацию на основе
        # результатов предыдущих агентов
        result = build_consultation(
            state=state,
            llm_text=llm_text
        )

        # Подготавливаем обновление состояния
        new_output = {
            "answer": result["answer"],
            "sources": result.get("sources", []),
            "status": result["status"],
            "needs_clarification": (
                result["status"] == "needs_clarification"
            )
        }

        # Сохраняем информацию об ошибке
        if result["status"] == "consultant_failed":

            existing_errors = list(
                state.get("errors") or []
            )

            existing_errors.append(
                "consultant: generation_failed"
            )

            new_output["errors"] = existing_errors

        return new_output

    return consultant_node
