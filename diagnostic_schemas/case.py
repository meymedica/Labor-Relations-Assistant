"""Схемы данных для диагностического модуля трудовых конфликтов."""
from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Optional, List, Dict

from pydantic import BaseModel, Field


class ConflictType(str, Enum):
    DISMISSAL = "dismissal"
    SALARY_DELAY = "salary_delay"
    BONUS_DEPRIVATION = "bonus_deprivation"
    OVERTIME = "overtime"
    CONTRACT_CHANGE = "contract_change"


CONFLICT_LABELS: Dict[ConflictType, str] = {
    ConflictType.DISMISSAL: "Увольнение",
    ConflictType.SALARY_DELAY: "Задержка зарплаты",
    ConflictType.BONUS_DEPRIVATION: "Лишение премии",
    ConflictType.OVERTIME: "Переработки",
    ConflictType.CONTRACT_CHANGE: "Изменение трудового договора",
}


class CaseFacts(BaseModel):
    """Все факты, которые модуль может извлечь из сообщения пользователя."""

    # Увольнение
    dismissal_reason: Optional[str] = None
    order_date: Optional[date] = None
    familiarized_with_order: Optional[bool] = None
    severance_paid: Optional[bool] = None
    work_book_entry_correct: Optional[bool] = None

    # Задержка зарплаты
    payment_due_date: Optional[date] = None
    debt_amount: Optional[float] = None
    has_contract: Optional[bool] = None
    still_working: Optional[bool] = None
    written_claim_sent: Optional[bool] = None

    # Лишение премии
    bonus_terms_doc: Optional[str] = None
    bonus_amount: Optional[float] = None
    deprivation_reason: Optional[str] = None
    deprivation_order_exists: Optional[bool] = None

    # Переработки
    overtime_hours: Optional[float] = None
    overtime_paid: Optional[bool] = None
    overtime_consent: Optional[bool] = None
    overtime_period: Optional[str] = None

    # Изменение договора
    change_description: Optional[str] = None
    notice_given: Optional[bool] = None
    employee_consented: Optional[bool] = None


class DiagnosisResult(BaseModel):
    """Результат работы diagnostician.diagnose()."""

    conflict_type: Optional[ConflictType] = Field(
        default=None,
        description="Определённая категория конфликта.",
    )
    conflict_candidates: List[ConflictType] = Field(
        default_factory=list,
        description="Все подходящие категории (если ситуация неоднозначная).",
    )
    known_facts: CaseFacts = Field(default_factory=CaseFacts)
    missing_facts: List[str] = Field(
        default_factory=list,
        description="Машинные ключи недостающих обязательных фактов.",
    )
    questions: List[str] = Field(
        default_factory=list,
        description="Человекочитаемые уточняющие вопросы.",
    )
    warnings: List[str] = Field(
        default_factory=list,
        description="Противоречия и подозрительные комбинации фактов.",
    )