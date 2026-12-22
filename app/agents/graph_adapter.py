
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from app.agents.demo import run_demo


# ==========================================
# 1. ЗАГРУЗКА НАСТРОЕК
# ==========================================

ROOT = Path(__file__).resolve().parents[2]

load_dotenv(ROOT / ".env")


# ==========================================
# 2. ОПРЕДЕЛЕНИЕ РЕЖИМА РАБОТЫ
# ==========================================

def get_work_mode() -> str:
    """Возвращает текущий режим работы."""

    mode = os.getenv(
        "LABOR_MODE",
        "demo"
    ).strip().lower()

    if mode not in ("demo", "production"):

        raise ValueError(
            "Неизвестный режим работы LaborAI."
        )

    return mode


# ==========================================
# 3. ПОДГОТОВКА СОСТОЯНИЯ ГРАФА
# ==========================================

def build_initial_state(
    question: str,
    clarification: str = "",
    chat_history: list | None = None
) -> dict:
    """Подготавливает данные для общего графа."""

    user_message = question.strip()

    if clarification.strip():

        user_message += (
            "\n\nДополнительные обстоятельства:\n"
            + clarification.strip()
        )

        return {
        "user_message": user_message,
        "chat_history": chat_history or [],
        "errors": []
    }


# ==========================================
# 4. ОБРАБОТКА РЕЗУЛЬТАТА ГРАФА
# ==========================================

def normalize_result(result: dict) -> dict:
    """Приводит результат к формату интерфейса."""

    if not isinstance(result, dict):

        raise TypeError(
            "Граф должен возвращать словарь."
        )

    status = result.get("status")
    answer = result.get("answer")

    if status not in (
        "ready",
        "needs_clarification",
        "needs_more_legal_sources",
        "insufficient_data",
        "analysis_failed",
        "consultant_failed",
        "error"
    ):

        raise ValueError(
            "Неизвестный статус результата."
        )

    if not isinstance(answer, str) or not answer.strip():

        raise ValueError(
            "Граф не сформировал текст ответа."
        )

    return {
        "status": status,
        "answer": answer,
        "sources": result.get("sources") or [],
        "legal_analysis": result.get("legal_analysis") or "",
        "draft_document": result.get("draft_document") or ""
    }


# ==========================================
# 5. ЗАПУСК РЕАЛЬНОГО ГРАФА
# ==========================================

def run_production(
    question: str,
    clarification: str = "",
    chat_history: list | None = None,
    graph: Any = None
) -> dict:
    """Запускает скомпилированный граф LangGraph."""

    if graph is None:

        raise RuntimeError(
            "Общий граф LaborAI ещё не подключён."
        )

    initial_state = build_initial_state(
        question=question,
        clarification=clarification,
        chat_history=chat_history
    )

    result = graph.invoke(initial_state)

    return normalize_result(result)


# ==========================================
# 6. ЕДИНАЯ ТОЧКА ВХОДА
# ==========================================

def process_request(
    question: str,
    clarification: str | None = None,
    chat_history: list | None = None,
    graph: Any = None
) -> dict:
    """Обрабатывает обращение пользователя."""

    question = question.strip()

    if not question:

        raise ValueError(
            "Введите описание трудовой ситуации."
        )

    mode = get_work_mode()

    if mode == "demo":

        result = run_demo(
            question=question,
            clarification=clarification
        )

        return normalize_result(result)

    return run_production(
        question=question,
        clarification=clarification or "",
        chat_history=chat_history,
        graph=graph
    )
