
import pytest
from unittest.mock import patch

from app.agents.document_generator import (
    generate_document
)


def test_generate_document_demo():
    """Проверка создания документа без API."""

    result = generate_document(
        question="Работодатель задерживает зарплату",
        clarification="Задержка составляет 20 дней",
        demo_mode=True
    )

    assert isinstance(result, str)
    assert "ЗАЯВЛЕНИЕ" in result
    assert "Работодатель задерживает зарплату" in result
    assert "20 дней" in result


def test_empty_question():
    """Проверка обработки пустого обращения."""

    with pytest.raises(ValueError):

        generate_document(
            question="",
            demo_mode=True
        )


def test_document_without_clarification():
    """Проверка документа без уточнений."""

    result = generate_document(
        question="Задержка заработной платы",
        demo_mode=True
    )

    assert "Не указаны" in result


def test_missing_api_key(monkeypatch):
    """Проверка отсутствующего API-ключа."""

    monkeypatch.delenv(
        "GIGACHAT_CREDENTIALS",
        raising=False
    )

    with pytest.raises(RuntimeError):

        generate_document(
            question="Задержка зарплаты",
            demo_mode=False
        )


def test_gigachat_document_generation(monkeypatch):
    """Проверка генерации через имитацию GigaChat."""

    monkeypatch.setenv(
        "GIGACHAT_CREDENTIALS",
        "test-key"
    )

    with patch(
        "app.agents.document_generator.GigaChat"
    ) as mock_gigachat:

        client = (
            mock_gigachat.return_value
            .__enter__.return_value
        )

        client.chat.return_value.choices = [
            type(
                "Choice",
                (),
                {
                    "message": type(
                        "Message",
                        (),
                        {
                            "content": (
                                "ЗАЯВЛЕНИЕ\n"
                                "Прошу рассмотреть обращение."
                            )
                        }
                    )()
                }
            )()
        ]

        result = generate_document(
            question="Задержка зарплаты",
            legal_analysis="Тестовый правовой анализ",
            demo_mode=False
        )

        assert "ЗАЯВЛЕНИЕ" in result

        client.chat.assert_called_once()
