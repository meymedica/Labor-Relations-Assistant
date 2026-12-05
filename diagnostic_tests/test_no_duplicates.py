import pytest
from unittest.mock import MagicMock
from diagnostic_agents.diagnostician import diagnose
from diagnostic_schemas.case import CaseFacts, ConflictType


@pytest.fixture
def mock_llm_json():
    def _mock(system_prompt, user_message):
        if "Классифицируй" in system_prompt or "candidates" in system_prompt.lower():
            return {"candidates": ["salary_delay"]}
        
        if "Извлеки" in system_prompt:
            if "1 декабря" in user_message:
                return {"facts": {"payment_due_date": "2026-12-01"}}
            return {"facts": {}}
        return {}
    return _mock


def test_no_duplicate_date_question(mock_llm_json):
    result_1 = diagnose("Задержали зарплату", mock_llm_json)
    
    assert "payment_due_date" in result_1.missing_facts
    
    result_2 = diagnose(
        "1 декабря", 
        mock_llm_json, 
        known_facts=result_1.known_facts
    )
    
    assert "payment_due_date" not in result_2.missing_facts
    assert str(result_2.known_facts.payment_due_date) == "2026-12-01"
