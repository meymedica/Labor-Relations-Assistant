from typing import Any, TypedDict


class CaseState(TypedDict, total=False):
    session_id: str
    user_message: str
    chat_history: list[dict[str, str]]

    facts: dict[str, Any]
    missing_facts: list[str]
    conflict_type: str
    conflict_candidates: list[str]
    questions: list[str]
    warnings: list[str]
    needs_clarification: bool

    retrieved_documents: list[dict[str, Any]]
    legal_analysis: dict[str, Any]
    recommendations: list[str]
    draft_document: str

    errors: list[str]
