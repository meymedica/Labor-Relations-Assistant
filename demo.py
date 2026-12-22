
from app.agents.consultant import build_consultation


def demo_llm(system: str, user: str) -> str:
    """Имитация ответа языковой модели."""

    return (
        "### Результат демонстрационной консультации\n\n"
        "**Описание ситуации**\n\n"
        "Первоначальный вопрос и уточнение получены.\n\n"
        "**Правовая оценка**\n\n"
        "Для определения наличия нарушения необходимо "
        "проверить обстоятельства и нормативные документы.\n\n"
        "**Дальнейшие действия**\n\n"
        "Подготовьте относящиеся к ситуации документы "
        "для последующего анализа.\n\n"
        "Это тестовый ответ, а не результат правового анализа."
    )


def run_demo(
    question: str,
    clarification: str | None = None
) -> dict:
    """Демонстрация взаимодействия агентов."""

    if clarification is None:
        state = {
            "user_message": question,
            "needs_clarification": True,
            "questions": [
                "Когда произошла описанная ситуация?",
                "Какие документы у вас имеются?"
            ]
        }

        return build_consultation(state)

    state = {
        "user_message": question,
        "facts": {
            "clarification": clarification
        },
        "needs_clarification": False,
        "legal_analysis": {
            "analysis_status": "ready_for_consultant",
            "applicable_sources": ["doc_1"]
        },
        "retrieved_documents": [
            {
                "document_title": "Демонстрационный источник",
                "text": (
                    "Тестовый документ для проверки "
                    "отображения источников. "
                    "Не является нормативным актом."
                )
            }
        ]
    }

    return build_consultation(
        state,
        llm_text=demo_llm
    )
