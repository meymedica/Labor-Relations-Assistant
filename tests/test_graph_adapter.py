
import pytest

from unittest.mock import Mock, patch

from app.agents.graph_adapter import (
    get_work_mode,
    build_initial_state,
    normalize_result,
    process_request,
    run_production
)


def test_demo_mode(monkeypatch):
    """Проверка демонстрационного режима."""

    monkeypatch.setenv("LABOR_MODE", "demo")

    assert get_work_mode() == "demo"


def test_production_mode(monkeypatch):
    """Проверка рабочего режима."""

    monkeypatch.setenv(
        "LABOR_MODE",
        "production"
    )

    assert get_work_mode() == "production"


def test_invalid_mode(monkeypatch):
    """Проверка неправильной настройки."""

    monkeypatch.setenv(
        "LABOR_MODE",
        "unknown"
    )

    with pytest.raises(ValueError):

        get_work_mode()


def test_build_initial_state():
    """Проверка формирования состояния графа."""

    result = build_initial_state(
        question="Задержка зарплаты",
        clarification="20 дней",
        chat_history=[]
    )

    assert "Задержка зарплаты" in result["user_message"]
    assert "20 дней" in result["user_message"]
    assert result["chat_history"] == []


def test_normalize_result():
    """Проверка формата ответа."""

    result = normalize_result({
        "status": "ready",
        "answer": "Тестовая консультация",
        "sources": []
    })

    assert result["status"] == "ready"
    assert result["answer"] == "Тестовая консультация"
    assert result["sources"] == []


def test_invalid_result():
    """Проверка некорректного результата графа."""

    with pytest.raises(ValueError):

        normalize_result({
            "status": "unknown",
            "answer": ""
        })


def test_empty_question():
    """Проверка пустого обращения."""

    with pytest.raises(ValueError):

        process_request("")


def test_demo_request(monkeypatch):
    """Проверка вызова демонстрационного модуля."""

    monkeypatch.setenv("LABOR_MODE", "demo")

    with patch(
        "app.agents.graph_adapter.run_demo"
    ) as mock_demo:

        mock_demo.return_value = {
            "status": "needs_clarification",
            "answer": "Уточните обстоятельства.",
            "sources": []
        }

        result = process_request(
            "Задержка зарплаты"
        )

        assert (
            result["status"]
            == "needs_clarification"
        )

        mock_demo.assert_called_once()


def test_production_graph():
    """Проверка взаимодействия с общим графом."""

    mock_graph = Mock()

    mock_graph.invoke.return_value = {
        "status": "ready",
        "answer": "Правовая консультация",
        "sources": [],
        "legal_analysis": "Результат анализа"
    }

    result = run_production(
        question="Задержка зарплаты",
        clarification="20 дней",
        graph=mock_graph
    )

    assert result["status"] == "ready"

    assert (
        result["legal_analysis"]
        == "Результат анализа"
    )

    mock_graph.invoke.assert_called_once()


def test_missing_graph():
    """Проверка отсутствующего общего графа."""

    with pytest.raises(RuntimeError):

        run_production(
            question="Задержка зарплаты"
        )
