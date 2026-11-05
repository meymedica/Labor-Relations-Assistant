"""Справочник обязательных фактов и уточняющих вопросов по категориям."""
from __future__ import annotations

from typing import Dict, List
from diagnostic_schemas.case import ConflictType

FIELD_QUESTIONS: Dict[str, str] = {
    # Увольнение
    "dismissal_reason": "По какой причине вас уволили? Что написано в приказе?",
    "order_date": "Каким числом издан приказ об увольнении?",
    "familiarized_with_order": "Вас ознакомили с приказом об увольнении под подпись?",
    "severance_paid": "Вам выплатили расчёт в день увольнения?",
    "work_book_entry_correct": "Запись в трудовой книжке совпадает с приказом?",
    # Задержка зарплаты
    "payment_due_date": "Когда вам должны были выплатить зарплату?",
    "debt_amount": "Какая сумма не выплачена?",
    "has_contract": "Есть ли у вас на руках трудовой договор?",
    "still_working": "Вы сейчас продолжаете работать в этой компании?",
    "written_claim_sent": "Вы обращались к работодателю письменно по поводу долга?",
    # Лишение премии
    "bonus_terms_doc": "Где прописаны условия премии — в договоре или локальном акте?",
    "bonus_amount": "Какая премия должна была быть выплачена?",
    "deprivation_reason": "Какую причину лишения премии назвал работодатель?",
    "deprivation_order_exists": "Был ли издан приказ о лишении премии?",
    # Переработки
    "overtime_hours": "Сколько часов переработки накопилось?",
    "overtime_paid": "Переработку оплатили или предоставили отгулы?",
    "overtime_consent": "Было ли ваше письменное согласие на переработку?",
    "overtime_period": "За какой период эти переработки?",
    # Изменение договора
    "change_description": "Что именно хотят изменить в договоре?",
    "notice_given": "Вас уведомили об изменении за два месяца?",
    "employee_consented": "Вы согласны на эти изменения?",
}

REQUIRED_FACTS: Dict[ConflictType, List[str]] = {
    ConflictType.DISMISSAL: [
        "dismissal_reason",
        "order_date",
        "severance_paid",
    ],
    ConflictType.SALARY_DELAY: [
        "payment_due_date",
        "debt_amount",
        "has_contract",
        "still_working",
    ],
    ConflictType.BONUS_DEPRIVATION: [
        "bonus_terms_doc",
        "deprivation_reason",
    ],
    ConflictType.OVERTIME: [
        "overtime_hours",
        "overtime_paid",
    ],
    ConflictType.CONTRACT_CHANGE: [
        "change_description",
        "notice_given",
    ],
}