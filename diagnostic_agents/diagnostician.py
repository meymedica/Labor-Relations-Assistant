"""Диагностический модуль."""
from __future__ import annotations

import json
import logging
from typing import Any, Callable, Dict, List, Optional

from diagnostic_agents.prompts import (
    CLASSIFY_SYSTEM_PROMPT,
    EXTRACT_FACTS_SYSTEM_PROMPT,
)
from diagnostic_data.required_facts import FIELD_QUESTIONS, REQUIRED_FACTS
from diagnostic_schemas.case import CaseFacts, ConflictType, DiagnosisResult

logger = logging.getLogger(__name__)

LLMJson = Callable[[str, str], Dict[str, Any]]

CATEGORY_TEMPLATES = {
    ConflictType.DISMISSAL: ["dismissal_reason", "order_date", "familiarized_with_order", "severance_paid", "work_book_entry_correct"],
    ConflictType.SALARY_DELAY: ["payment_due_date", "debt_amount", "has_contract", "still_working", "written_claim_sent"],
    ConflictType.BONUS_DEPRIVATION: ["bonus_terms_doc", "bonus_amount", "deprivation_reason", "deprivation_order_exists"],
    ConflictType.OVERTIME: ["overtime_hours", "overtime_paid", "overtime_consent", "overtime_period"],
    ConflictType.CONTRACT_CHANGE: ["change_description", "notice_given", "employee_consented"],
}


def diagnose(
    user_message: str, 
    llm_json: LLMJson, 
    known_facts: Optional[CaseFacts] = None
) -> DiagnosisResult:
    text = (user_message or "").strip()
    if not text:
        return DiagnosisResult(
            user_message=text,
            warnings=["Пустой запрос: уточните ситуацию."],
            questions=["Опишите, что случилось с работодателем."],
        )

    if known_facts is None:
        known_facts = CaseFacts()

    candidates = _classify(text, llm_json)
    if not candidates:
        return DiagnosisResult(
            user_message=text,
            conflict_candidates=[],
            warnings=["Не удалось определить категорию конфликта."],
            questions=["Уточните: это увольнение, задержка выплат, "
                       "лишение премии, переработки или изменение договора?"],
        )

    primary = candidates[0]
    
    new_facts = _extract_facts(text, primary, llm_json)
    merged_facts = _merge_facts(known_facts, new_facts)
    
    missing = _detect_missing(primary, merged_facts)
    questions = _build_questions(missing)
    warnings = _detect_contradictions(merged_facts, primary, candidates)

    return DiagnosisResult(
        user_message=text,
        conflict_type=primary,
        conflict_candidates=candidates,
        known_facts=merged_facts,
        missing_facts=missing,
        questions=questions,
        warnings=warnings,
    )


def _classify(text: str, llm_json: LLMJson) -> List[ConflictType]:
    try:
        raw = llm_json(CLASSIFY_SYSTEM_PROMPT, text)
    except Exception:
        logger.exception("classify: LLM error")
        return []

    if not isinstance(raw, dict):
        return []

    result: List[ConflictType] = []
    candidates_list = raw.get("candidates", [])
    
    if not isinstance(candidates_list, list):
         return []

    for item in candidates_list:
        try:
            candidate = ConflictType(item)
            if candidate not in result:
                result.append(candidate)
        except (ValueError, TypeError):
            logger.warning("Unknown conflict type: %s", item)
    return result


def _extract_facts(
    text: str,
    conflict_type: ConflictType,
    llm_json: LLMJson,
) -> CaseFacts:
    if hasattr(CaseFacts, "model_json_schema"):
        schema_json = json.dumps(CaseFacts.model_json_schema(), ensure_ascii=False)
    else:
        schema_json = json.dumps(CaseFacts.schema(), ensure_ascii=False)
        
    prompt = EXTRACT_FACTS_SYSTEM_PROMPT.format(
        conflict_type=conflict_type.value,
        schema_json=schema_json,
    )
    try:
        raw = llm_json(prompt, text)
    except Exception:
        logger.exception("extract_facts: LLM error")
        return CaseFacts()

    if not isinstance(raw, dict):
        return CaseFacts()
        
    if "facts" in raw:
        facts_data = raw["facts"]
    else:
        facts_data = {}
        
    if not isinstance(facts_data, dict):
        return CaseFacts()
        
    try:
        if hasattr(CaseFacts, "model_validate"):
            return CaseFacts.model_validate(facts_data)
        else:
            return CaseFacts.parse_obj(facts_data)
    except Exception as e:
        logger.warning("LLM facts validation error: %s", type(e).__name__)
        return CaseFacts()


def _merge_facts(old_facts: CaseFacts, new_facts: CaseFacts) -> CaseFacts:
    if hasattr(old_facts, "model_dump"):
        merged_data = old_facts.model_dump()
        new_data = new_facts.model_dump()
    else:
        merged_data = old_facts.dict()
        new_data = new_facts.dict()
    
    for key, value in new_data.items():
        if value is not None:
            merged_data[key] = value
            
    if hasattr(CaseFacts, "model_validate"):
        return CaseFacts.model_validate(merged_data)
    else:
        return CaseFacts.parse_obj(merged_data)


def _detect_missing(
    conflict_type: ConflictType,
    facts: CaseFacts,
) -> List[str]:
    required = REQUIRED_FACTS.get(conflict_type, [])
    return [field for field in required if getattr(facts, field, None) is None]


def _build_questions(missing: List[str]) -> List[str]:
    return [FIELD_QUESTIONS[f] for f in missing if f in FIELD_QUESTIONS]


def _detect_contradictions(
    facts: CaseFacts,
    primary: ConflictType,
    candidates: List[ConflictType],
) -> List[str]:
    warnings: List[str] = []

    if len(candidates) > 1:
        names = ", ".join(c.value for c in candidates)
        warnings.append(f"Ситуация похожа сразу на несколько категорий: {names}.")

    if (
        facts.severance_paid is None
        and facts.still_working is True
        and primary == ConflictType.DISMISSAL
    ):
        warnings.append(
            "Указано увольнение, но вы продолжаете работать — уточните статус."
        )

    return warnings
