from typing import TypedDict


class LegalDocumentMetadata(TypedDict):
    """
    Метаданные правового документа,
    используемые для RAG-поиска.
    """

    document_title: str
    article: str
    url: str
    edition: str
    checked_at: str
