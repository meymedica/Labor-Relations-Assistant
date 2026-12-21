from typing import Any, TypedDict


class CaseState(TypedDict, total=False):
    session_id: str
    user_message: str
    chat_history: list[dict[str, str]]
    context: str
    facts: dict[str, Any]
    missing_facts: list[str]
    conflict_type: str | None
    conflict_candidates: list[str]
    questions: list[str]
    warnings: list[str]
    needs_clarification: bool
    retrieved_documents: list[dict[str, Any]]
    legal_analysis: dict[str, Any]
    recommendations: list[str]
    draft_document: str
    errors: list[str]
    mode: str
    response: dict[str, Any]
    materials: list[dict[str, Any]]
    document_kind: str
    steps: list[str]
    extra_searches: int
