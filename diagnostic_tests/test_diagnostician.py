"""Тесты диагностического модуля на моке LLM."""
from __future__ import annotations

from typing import Any, Callable, Dict, Set, Optional

import pytest

from diagnostic_agents.diagnostician import diagnose
from diagnostic_schemas.case import ConflictType


def _make_llm(classifier: Dict[str, Any], extractor: Dict[str, Any]) -> Callable[[str, str], Dict[str, Any]]:
    def llm_json(system_prompt: str, user_message: str) -> Dict[str, Any]:
        if "определить категорию" in system_prompt:
            return classifier if isinstance(classifier, dict) else {}
        
        if not extractor:
            return {"facts": {}}
        return extractor
    return llm_json


CASES = [
    (
        "salary_simple",
        "Не платят зарплату с марта, работаю до сих пор",
        {"candidates": ["salary_delay"]},
        {"facts": {"still_working": True}},
        ConflictType.SALARY_DELAY,
        {"payment_due_date", "debt_amount"},
    ),
    (
        "dismissal_no_reason",
        "Уволили без объяснений, расчёт не дали",
        {"candidates": ["dismissal"]},
        {"facts": {}},
        ConflictType.DISMISSAL,
        {"dismissal_reason", "order_date", "severance_paid"},
    ),
    (
        "bonus",
        "Лишили премии за опоздание, хотя в договоре про это ничего нет",
        {"candidates": ["bonus_deprivation"]},
        {"facts": {"deprivation_reason": "опоздание"}},
        ConflictType.BONUS_DEPRIVATION,
        {"bonus_terms_doc"},
    ),
    (
        "overtime",
        "Заставляют работать сверхурочно без оплаты, 20 часов за месяц",
        {"candidates": ["overtime"]},
        {"facts": {"overtime_hours": 20}},
        ConflictType.OVERTIME,
        {"overtime_paid"},
    ),
    (
        "contract_change",
        "Хотят изменить оклад без моего согласия",
        {"candidates": ["contract_change"]},
        {"facts": {}},
        ConflictType.CONTRACT_CHANGE,
        {"change_description", "notice_given"},
    ),
    (
        "incomplete",
        "Уволили, что делать?",
        {"candidates": ["dismissal"]},
        {"facts": {}},
        ConflictType.DISMISSAL,
        {"dismissal_reason", "order_date", "severance_paid"},
    ),
    (
        "contradictory",
        "Уволили, но продолжаю работать, зарплату задерживают",
        {"candidates": ["dismissal", "salary_delay"]},
        {"facts": {"still_working": True}},
        ConflictType.DISMISSAL,
        {"dismissal_reason", "order_date", "severance_paid"},
    ),
    (
        "vacation_pay",
        "Задержали отпускные на 10 дней, сумма 30 000",
        {"candidates": ["salary_delay"]},
        {"facts": {"debt_amount": 30000}},
        ConflictType.SALARY_DELAY,
        {"payment_due_date", "has_contract", "still_working"},
    ),
    (
        "dismissal_order_no_familiarization",
        "Приказ об увольнении есть, но ознакомиться не дали",
        {"candidates": ["dismissal"]},
        {"facts": {"familiarized_with_order": False}},
        ConflictType.DISMISSAL,
        {"dismissal_reason", "order_date", "severance_paid"},
    ),
    (
        "transfer_lower_salary",
        "Меня переводят в другой отдел с меньшей зарплатой, уведомление за месяц",
        {"candidates": ["contract_change"]},
        {"facts": {"notice_given": True}},
        ConflictType.CONTRACT_CHANGE,
        {"change_description"},
    ),
    (
        "empty",
        "",
        {},
        {},
        None,
        {"__any__"},
    ),
    (
        "unknown_category",
        "Просто спросить, как дела",
        {"candidates": []},
        {"facts": {}},
        None,
        {"__any__"},
    ),
    (
        "sick_leave",
        "Не оплатили больничный лист",
        {"candidates": ["salary_delay"]},
        {"facts": {}},
        ConflictType.SALARY_DELAY,
        {"payment_due_date"},
    ),
    (
        "no_contract",
        "Работаю без трудового договора, зарплату не платят",
        {"candidates": ["salary_delay"]},
        {"facts": {"has_contract": False}},
        ConflictType.SALARY_DELAY,
        {"payment_due_date", "debt_amount"},
    ),
    (
        "vacation_denied",
        "Не пускают в отпуск, хотя график утвержден",
        {"candidates": ["contract_change"]},
        {"facts": {}},
        ConflictType.CONTRACT_CHANGE,
        {"change_description"},
    ),
    (
        "dismissal_pregnant",
        "Увольняют, потому что я беременна",
        {"candidates": ["dismissal"]},
        {"facts": {}},
        ConflictType.DISMISSAL,
        {"dismissal_reason", "order_date"},
    ),
    (
        "fine_illegal",
        "Оштрафовали на 5000 за опоздание",
        {"candidates": ["bonus_deprivation"]},
        {"facts": {}},
        ConflictType.BONUS_DEPRIVATION,
        {"bonus_terms_doc"},
    ),
    (
        "overtime_no_consent",
        "Заставили работать в выходной без согласия",
        {"candidates": ["overtime"]},
        {"facts": {"overtime_consent": False}},
        ConflictType.OVERTIME,
        {"overtime_paid", "overtime_hours"},
    ),
    (
        "contract_change_salary",
        "Снижают зарплату без предупреждения",
        {"candidates": ["contract_change"]},
        {"facts": {"notice_given": False}},
        ConflictType.CONTRACT_CHANGE,
        {"change_description"},
    ),
    (
        "mixed_dismissal",
        "Уволили и не отдали трудовую книжку",
        {"candidates": ["dismissal"]},
        {"facts": {"work_book_entry_correct": False}},
        ConflictType.DISMISSAL,
        {"dismissal_reason", "order_date"},
    ),
]


@pytest.mark.parametrize(
    "case_id, text, classifier, extractor, expected_type, expected_missing",
    CASES,
    ids=[c[0] for c in CASES],
)
def test_diagnose(
    case_id: str, 
    text: str, 
    classifier: Dict[str, Any], 
    extractor: Dict[str, Any], 
    expected_type: Optional[ConflictType], 
    expected_missing: Set[str]
) -> None:
    
    result = diagnose(text, _make_llm(classifier, extractor))

    if expected_type is not None:
        assert result.conflict_type == expected_type

    if "__any__" not in expected_missing:
        assert expected_missing.issubset(set(result.missing_facts))
        assert len(result.questions) == len(result.missing_facts)

    assert result.user_message == text.strip()


def test_contradiction_warning() -> None:
    result = diagnose(
        "Уволили, но продолжаю работать",
        _make_llm({"candidates": ["dismissal"]}, {"facts": {"still_working": True}}),
    )
    assert any("продолжаете работать" in w for w in result.warnings)


def test_multiple_candidates_warning() -> None:
    result = diagnose(
        "Уволили и не выплатили зарплату",
        _make_llm({"candidates": ["dismissal", "salary_delay"]}, {"facts": {}}),
    )
    assert result.conflict_candidates == [
        ConflictType.DISMISSAL,
        ConflictType.SALARY_DELAY,
    ]
    assert any("несколько категорий" in w for w in result.warnings)


def test_multi_turn_dialog_memory() -> None:
    llm_step1 = _make_llm({"candidates": ["salary_delay"]}, {"facts": {}})
    result_1 = diagnose("Задерживают зарплату", llm_step1)
    
    assert "payment_due_date" in result_1.missing_facts

    llm_step2 = _make_llm({"candidates": ["salary_delay"]}, {"facts": {"payment_due_date": "2026-12-01"}})
    result_2 = diagnose(
        "1 декабря", 
        llm_step2, 
        known_facts=result_1.known_facts
    )
    
    assert "payment_due_date" not in result_2.missing_facts
    assert result_2.known_facts.payment_due_date is not None
