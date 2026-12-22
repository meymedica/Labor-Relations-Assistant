
from unittest.mock import patch

from app.node.consultant_node import (
    make_consultant_node
)


def test_consultant_node_ready():
    """Проверка успешной консультации."""

    with patch(
        "app.node.consultant_node.build_consultation"
    ) as mock_consultant:

        mock_consultant.return_value = {
            "answer": "Готовая консультация",
            "sources": [
                {"title": "Тестовый источник"}
            ],
            "status": "ready"
        }

        node = make_consultant_node()

        result = node({
            "user_message": "Задержка зарплаты"
        })

        assert result["status"] == "ready"
        assert result["answer"] == "Готовая консультация"
        assert result["needs_clarification"] is False
        assert len(result["sources"]) == 1

        mock_consultant.assert_called_once()


def test_consultant_node_clarification():
    """Проверка запроса уточнений."""

    node = make_consultant_node()

    result = node({
        "user_message": "Проблема на работе",
        "needs_clarification": True,
        "questions": [
            "Когда возникла проблема?"
        ]
    })

    assert result["status"] == "needs_clarification"
    assert result["needs_clarification"] is True
    assert "Когда возникла проблема?" in result["answer"]


def test_consultant_node_error():
    """Проверка сохранения ошибок."""

    with patch(
        "app.node.consultant_node.build_consultation"
    ) as mock_consultant:

        mock_consultant.return_value = {
            "answer": "Ошибка генерации",
            "sources": [],
            "status": "consultant_failed"
        }

        node = make_consultant_node()

        result = node({
            "errors": ["previous_error"]
        })

        assert result["status"] == "consultant_failed"

        assert result["errors"] == [
            "previous_error",
            "consultant: generation_failed"
        ]


def test_consultant_node_insufficient_data():
    """Проверка недостаточного правового анализа."""

    node = make_consultant_node()

    result = node({
        "user_message": "Трудовой спор",
        "legal_analysis": {
            "analysis_status": "insufficient_data"
        }
    })

    assert result["status"] == "insufficient_data"
    assert result["sources"] == []
    assert result["needs_clarification"] is False
