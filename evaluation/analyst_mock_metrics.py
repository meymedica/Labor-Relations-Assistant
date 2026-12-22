# запуск из корня: python evaluation/analyst_mock_metrics.py

from __future__ import annotations

import logging
import sys
import time
from dataclasses import dataclass
from datetime import date
from enum import Enum
from pathlib import Path
from typing import Any, Callable

# чтобы скрипт запускался и из корня, и из папки evaluation
_SCRIPT_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _SCRIPT_DIR.parent if _SCRIPT_DIR.name == "evaluation" else _SCRIPT_DIR
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.node.analyst_node import make_analyst_node
from app.schemas.analyst_schemas import AnalystOutput

VALID_OUTPUT_KEYS = {"legal_analysis", "needs_clarification", "recommendations"}


class _MockConflictType(str, Enum):
    DISMISSAL = "dismissal"
    SALARY_DELAY = "salary_delay"


@dataclass
class MockCase:
    case_id: str
    title: str
    state: dict[str, Any]
    llm_fn: Callable[[str, str], Any]
    expected_status: str
    expected_failure_reason: str | None = None
    expected_calls: int = 1
    expected_applicable: list[str] | None = None
    expected_irrelevant: list[str] | None = None
    check_fn: Callable[[dict[str, Any], list[str], list[str]], tuple[bool, str]] | None = None
    guardrails_total: int = 0
    guardrails_caught_fn: Callable[[dict[str, Any]], int] | None = None
    is_retry_case: bool = False
    is_error_case: bool = False


# хелперы для сборки входных доков и ответов ллм

def _doc(doc_title: str, article: str, text: str) -> dict[str, Any]: # без distance и rerank_score, их убрали из схемы
    return {
        "document_title": doc_title,
        "article": article,
        "url": None,
        "text": text,
    }


def _sa(source_id: str, status: str = "relevant", reason: str = "Статья применима к спору.") -> dict[str, Any]:
    return {
        "source_id": source_id,
        "relevance_status": status,
        "relevance_reason": reason,
    }


def _fa(
    fact_key: str,
    source_id: str = "doc_1",
    status: str = "satisfied",
    origin: str = "diagnosis",
    value: Any = True,
    condition: str = "Проверка условия нормы.",
) -> dict[str, Any]:
    return {
        "fact_key": fact_key,
        "fact_origin": origin,
        "fact_value": value,
        "legal_condition": condition,
        "status": status,
        "source_id": source_id,
        "explanation": "Сопоставлено с переданными фактами.",
    }


def _va(
    description: str,
    status: str = "confirmed_by_available_facts",
    sources: list[str] | None = None,
    facts: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "description": description,
        "status": status,
        "supporting_sources": ["doc_1"] if sources is None else sources,
        "supporting_facts": [] if facts is None else facts,
        "explanation": "Вывод опирается на проверенные источники и факты.",
    }


def _cq(field_key: str, blocking: bool = True, expected_type: str = "str") -> dict[str, Any]:
    return {
        "field_key": field_key,
        "question": f"Уточните значение параметра «{field_key}».",
        "why_needed": "Необходимо для точной юридической квалификации.",
        "expected_value_type": expected_type,
        "blocking": blocking,
    }


def _result(
    *,
    summary: str = "Краткое описание трудового спора.",
    sources: list[dict[str, Any]] | None = None,
    facts: list[dict[str, Any]] | None = None,
    violations: list[dict[str, Any]] | None = None,
    questions: list[dict[str, Any]] | None = None,
    queries: list[str] | None = None,
    steps: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "case_summary": summary,
        "source_assessments": [] if sources is None else sources,
        "fact_assessments": [] if facts is None else facts,
        "violation_assessments": [] if violations is None else violations,
        "clarification_questions": [] if questions is None else questions,
        "additional_search_queries": [] if queries is None else queries,
        "legal_reasoning": "Обоснование на основании переданных норм ТК РФ.",
        "recommended_next_steps": [] if steps is None else steps,
    }


def _static_llm(payload: Any) -> Callable[[str, str], Any]:
    def _fn(system_prompt: str, user_prompt: str) -> Any:
        return payload
    return _fn


def _sequence_llm(payloads: list[Any]) -> Callable[[str, str], Any]: # для ретраев чтобы на 1 и 2 вызове вернуть разное
    state = {"idx": 0}

    def _fn(system_prompt: str, user_prompt: str) -> Any:
        idx = state["idx"]
        state["idx"] += 1
        return payloads[idx]
    return _fn


def _raising_llm(exc: Exception) -> Callable[[str, str], Any]:
    def _fn(system_prompt: str, user_prompt: str) -> Any:
        raise exc
    return _fn


# 13 мок-кейсов под все ветки analyst.py и analyst_node.py

def build_mock_cases() -> list[MockCase]:
    doc_140 = _doc("ТК РФ", "140", "Выплата всех сумм при увольнении производится в день увольнения.")
    doc_236 = _doc("ТК РФ", "236", "Материальная ответственность работодателя за задержку выплаты.")
    doc_125 = _doc("ТК РФ", "125", "Разделение ежегодного оплачиваемого отпуска на части и отзыв.")
    doc_135 = _doc("ТК РФ", "135", "Установление заработной платы и систем премирования.")
    doc_74 = _doc("ТК РФ", "74", "Изменение определённых сторонами условий трудового договора.")
    doc_81 = _doc("ТК РФ", "81", "Расторжение трудового договора по инициативе работодателя.")

    def _count_guardrails_caught(la: dict[str, Any]) -> int:
        caught = 0
        sa_ids = [s["source_id"] for s in la["source_assessments"]]
        if "doc_99" not in sa_ids:
            caught += 1 # выдуманный source_id
        if sa_ids.count("doc_1") == 1:
            caught += 1 # дубликат source_id

        fa_keys = [f["fact_key"] for f in la["fact_assessments"]]
        if "fact_irrelevant_src" not in fa_keys:
            caught += 1 # факт из irrelevant статьи
        if "fact_fake_src" not in fa_keys:
            caught += 1 # факт с несуществующим id

        q_keys = [q["field_key"] for q in la["clarification_questions"]]
        if "still_working" not in q_keys:
            caught += 1 # вопрос по факту со статусом satisfied
        if "ghost_fact" not in q_keys:
            caught += 1 # вопрос по несуществующему факту

        v_descs = [v["description"] for v in la["violation_assessments"]]
        if "Нарушение без подтверждённых статей" not in v_descs:
            caught += 1 # нарушение без валидных источников

        valid_v = [v for v in la["violation_assessments"] if v["description"] == "Задержка расчёта"]
        if len(valid_v) == 1 and "invented_fact" not in valid_v[0]["supporting_facts"]:
            caught += 1 # выдуманный supporting_fact
        return caught

    def _check_clean_lists_m01(output: dict[str, Any], calls: list[str], initial_errors: list[str]) -> tuple[bool, str]:
        la = output["legal_analysis"]
        if la["additional_search_queries"] != []:
            return False, f"пробелы в queries не очистились: {la['additional_search_queries']}"
        expected_steps = ["Направить письменное требование работодателю."]
        if la["recommended_next_steps"] != expected_steps:
            return False, f"шаги не почистились: {la['recommended_next_steps']}"
        return True, "ok"

    def _check_clean_query_m05(output: dict[str, Any], calls: list[str], initial_errors: list[str]) -> tuple[bool, str]:
        la = output["legal_analysis"]
        expected = ["ТК РФ статья 72.1 перевод на другую работу"]
        if la["additional_search_queries"] != expected:
            return False, f"ожидался очищенный запрос {expected}, получено {la['additional_search_queries']}"
        return True, "ok"

    def _check_empty_query_m06(output: dict[str, Any], calls: list[str], initial_errors: list[str]) -> tuple[bool, str]:
        la = output["legal_analysis"]
        if la["additional_search_queries"] != []:
            return False, f"пробелы не отфильтровались: {la['additional_search_queries']}"
        return True, "ok"

    def _check_retry_prompt(output: dict[str, Any], calls: list[str], initial_errors: list[str]) -> tuple[bool, str]:
        if len(calls) != 2:
            return False, f"ожидалось 2 вызова, было {len(calls)}"
        if "doc_2" not in calls[1]:
            return False, "во 2 промпте не указан пропущенный doc_2"
        tail = calls[1].split("!ВАЖНО!:")[-1]
        if "doc_1" in tail:
            return False, "во 2 промпте лишний doc_1 в списке пропущенных"
        return True, "ok"

    def _check_no_leak_after_retry_fail(output: dict[str, Any], calls: list[str], initial_errors: list[str]) -> tuple[bool, str]:
        if len(calls) != 2:
            return False, f"ожидалось 2 вызова, было {len(calls)}"
        if "doc_2" not in calls[1]:
            return False, "во 2 промпте потерялся doc_2 (проверить сбор missed_str из llm_result)"
        la = output["legal_analysis"]
        empty_fields = [
            "source_assessments",
            "fact_assessments",
            "violation_assessments",
            "clarification_questions",
            "additional_search_queries",
            "recommended_next_steps",
            "applicable_sources",
            "irrelevant_sources",
        ]
        for field in empty_fields:
            if la[field] != []:
                return False, f"утечка данных в {field}: {la[field]}"
        if output["recommendations"] != []:
            return False, f"утечка в state['recommendations']: {output['recommendations']}"
        if output["needs_clarification"] is not False:
            return False, "needs_clarification должен быть False при сбое"
        if la["case_summary"] != "Не удалось выполнить анализ." or la["legal_reasoning"] != "Не удалось выполнить анализ.":
            return False, "текстовые поля не сброшены в заглушку"
        return True, "ok"

    def _check_errors_immutable(output: dict[str, Any], calls: list[str], initial_errors: list[str]) -> tuple[bool, str]:
        if initial_errors != ["selector: timeout"]:
            return False, "исходный state['errors'] мутирован"
        expected = ["selector: timeout", "analyst: llm_call_failed"]
        if output.get("errors") != expected:
            return False, f"ожидался errors={expected}, получено {output.get('errors')}"
        return True, "ok"

    def _check_normalization(output: dict[str, Any], calls: list[str], initial_errors: list[str]) -> tuple[bool, str]:
        prompt = calls[0]
        checks = [
            ("dismissal" in prompt, "Enum не раскрыт в 'dismissal'"),
            ("2026-12-01" in prompt, "date не переведён в '2026-12-01'"),
            ("severance_paid: False" in prompt, "False был отброшен"),
            ("debt_amount: 0" in prompt, "0 был отброшен"),
            ("order_date:" not in prompt, "None не убрался из known_facts"),
            ("bonus_terms_doc:" not in prompt, "пустая строка не убралась"),
            ("doc_1" in prompt and "doc_2" not in prompt, "битые доки не пропущены"),
            (initial_errors == ["diag: ok"], "исходный errors изменился"),
        ]
        for ok, msg in checks:
            if not ok:
                return False, msg
        return True, "ok"

    doc_81_with_extra = dict(doc_81, distance="n/a", rerank_score="bad") # на случай если Selector все таки пришлет старые поля

    return [
        MockCase(
            case_id="M01",
            title="Готово к консультанту + чистка пробелов",
            state={
                "user_message": "Вчера уволили, расчёт не перевели.",
                "conflict_type": "salary_delay",
                "facts": {"still_working": False, "has_contract": True},
                "missing_facts": ["debt_amount"],
                "retrieved_documents": [doc_140, doc_236, doc_125],
            },
            llm_fn=_static_llm(
                _result(
                    sources=[_sa("doc_1", "relevant"), _sa("doc_2", "partially_relevant"), _sa("doc_3", "irrelevant")],
                    facts=[_fa("still_working", "doc_1", "satisfied", value=False)],
                    violations=[_va("Невыплата расчёта в день увольнения", sources=["doc_1", "doc_2"], facts=["still_working"])],
                    queries=["   ", ""], # пробелы не должны уводить в needs_more_legal_sources
                    steps=["  Направить письменное требование работодателю.  ", "   ", ""],
                )
            ),
            expected_status="ready_for_consultant",
            expected_applicable=["doc_1", "doc_2"],
            expected_irrelevant=["doc_3"],
            check_fn=_check_clean_lists_m01,
        ),
        MockCase(
            case_id="M02",
            title="Блокирующий вопрос -> needs_clarification",
            state={
                "user_message": "Задержка зарплаты 17 дней, хочу не выходить на работу.",
                "conflict_type": "salary_delay",
                "facts": {"still_working": True},
                "missing_facts": [],
                "retrieved_documents": [doc_236],
            },
            llm_fn=_static_llm(
                _result(
                    sources=[_sa("doc_1", "relevant")],
                    facts=[_fa("employee_category", "doc_1", "unknown", origin="additional", value=None)],
                    violations=[_va("Возможное нарушение сроков выплаты", status="possible", sources=["doc_1"], facts=["employee_category"])],
                    questions=[_cq("employee_category", blocking=True)],
                    steps=["Уточнить категорию работника перед приостановлением работы."],
                )
            ),
            expected_status="needs_clarification",
            expected_applicable=["doc_1"],
            expected_irrelevant=[],
        ),
        MockCase(
            case_id="M03",
            title="Неблокирующий вопрос -> ready_for_consultant",
            state={
                "user_message": "Лишили премии, приказа не видел.",
                "conflict_type": "bonus_deprivation",
                "facts": {"bonus_amount": 30000},
                "missing_facts": [],
                "retrieved_documents": [doc_135],
            },
            llm_fn=_static_llm(
                _result(
                    sources=[_sa("doc_1", "relevant")],
                    facts=[_fa("deprivation_order_exists", "doc_1", "unknown", value=None)],
                    violations=[_va("Снижение премии", status="possible", sources=["doc_1"], facts=["deprivation_order_exists"])],
                    questions=[_cq("deprivation_order_exists", blocking=False, expected_type="bool")],
                    steps=["Запросить копию положения о премировании по ст. 62 ТК РФ."],
                )
            ),
            expected_status="ready_for_consultant",
            expected_applicable=["doc_1"],
            expected_irrelevant=[],
        ),
        MockCase(
            case_id="M04",
            title="Все статьи нерелевантны -> добор норм",
            state={
                "user_message": "Снижают оклад на 20% без уведомления за 2 месяца.",
                "conflict_type": "contract_change",
                "facts": {"notice_given": False},
                "retrieved_documents": [doc_125],
            },
            llm_fn=_static_llm(_result(sources=[_sa("doc_1", "irrelevant")])),
            expected_status="needs_more_legal_sources",
            expected_applicable=[],
            expected_irrelevant=["doc_1"],
        ),
        MockCase(
            case_id="M05",
            title="Доп. поисковые запросы -> добор норм",
            state={
                "user_message": "Меняют оклад и переводят в другой отдел.",
                "conflict_type": "contract_change",
                "facts": {"notice_given": False},
                "retrieved_documents": [doc_74],
            },
            llm_fn=_static_llm(
                _result(
                    sources=[_sa("doc_1", "relevant")],
                    facts=[_fa("notice_given", "doc_1", "not_satisfied", value=False)],
                    violations=[_va("Несоблюдение срока уведомления", sources=["doc_1"], facts=["notice_given"])],
                    queries=["  ТК РФ статья 72.1 перевод на другую работу  ", "   "],
                )
            ),
            expected_status="needs_more_legal_sources",
            expected_applicable=["doc_1"],
            expected_irrelevant=[],
            check_fn=_check_clean_query_m05,
        ),
        MockCase(
            case_id="M06",
            title="Пустой вход и пробелы -> insufficient_data",
            state={
                "user_message": "Помогите разобраться.",
                "conflict_type": None,
                "facts": {},
                "retrieved_documents": [],
            },
            llm_fn=_static_llm(_result(queries=["   ", ""])),
            expected_status="insufficient_data",
            expected_applicable=[],
            expected_irrelevant=[],
            check_fn=_check_empty_query_m06,
        ),
        MockCase(
            case_id="M07",
            title="Фильтр галлюцинаций (8 битых элементов)",
            state={
                "user_message": "Уволили, расчёт не выплатили.",
                "conflict_type": "salary_delay",
                "facts": {"still_working": False},
                "retrieved_documents": [doc_140, doc_125],
            },
            llm_fn=_static_llm(
                _result(
                    sources=[
                        _sa("doc_1", "relevant"),
                        _sa("doc_1", "irrelevant"), # дубликат
                        _sa("doc_2", "irrelevant"),
                        _sa("doc_99", "relevant"), # выдуманный id
                    ],
                    facts=[
                        _fa("still_working", "doc_1", "satisfied", value=False),
                        _fa("fact_irrelevant_src", "doc_2", "satisfied"),
                        _fa("fact_fake_src", "doc_404", "satisfied"),
                    ],
                    violations=[
                        _va("Задержка расчёта", sources=["doc_1", "doc_2"], facts=["still_working", "invented_fact"]),
                        _va("Нарушение без подтверждённых статей", sources=["doc_2", "doc_99"], facts=["still_working"]),
                    ],
                    questions=[
                        _cq("still_working", blocking=True),
                        _cq("ghost_fact", blocking=True),
                    ],
                )
            ),
            expected_status="ready_for_consultant",
            expected_applicable=["doc_1"],
            expected_irrelevant=["doc_2"],
            guardrails_total=8,
            guardrails_caught_fn=_count_guardrails_caught,
        ),
        MockCase(
            case_id="M08",
            title="Ретрай при пропуске статьи (успешный)",
            state={
                "user_message": "Не выплатили расчёт в день увольнения.",
                "conflict_type": "salary_delay",
                "facts": {"still_working": False},
                "retrieved_documents": [doc_140, doc_236],
            },
            llm_fn=_sequence_llm([
                _result(sources=[_sa("doc_1", "relevant")]),
                _result(
                    sources=[_sa("doc_1", "relevant"), _sa("doc_2", "partially_relevant")],
                    facts=[_fa("still_working", "doc_1", "satisfied", value=False)],
                    violations=[_va("Задержка расчёта", sources=["doc_1", "doc_2"], facts=["still_working"])],
                ),
            ]),
            expected_status="ready_for_consultant",
            expected_calls=2,
            expected_applicable=["doc_1", "doc_2"],
            expected_irrelevant=[],
            check_fn=_check_retry_prompt,
            is_retry_case=True,
        ),
        MockCase(
            case_id="M09",
            title="Ретрай исчерпан (без утечки частичных данных)",
            state={
                "user_message": "Не выплатили расчёт в день увольнения.",
                "conflict_type": "salary_delay",
                "facts": {"still_working": False},
                "retrieved_documents": [doc_140, doc_236],
            },
            # пихаем заполненные поля чтобы убедиться что при провале ретрая всё сбрасывается
            llm_fn=_sequence_llm([
                _result(
                    sources=[_sa("doc_1", "relevant")],
                    facts=[
                        _fa("still_working", "doc_1", "satisfied", value=False),
                        _fa("pay_date", "doc_1", "unknown", value=None),
                    ],
                    violations=[_va("Задержка расчёта", sources=["doc_1"], facts=["still_working"])],
                    questions=[_cq("pay_date", blocking=True)],
                    queries=["лишний запрос"],
                    steps=["Совет по неполным данным."],
                ),
                _result(
                    sources=[_sa("doc_1", "relevant")],
                    facts=[
                        _fa("still_working", "doc_1", "satisfied", value=False),
                        _fa("pay_date", "doc_1", "unknown", value=None),
                    ],
                    violations=[_va("Задержка расчёта", sources=["doc_1"], facts=["still_working"])],
                    questions=[_cq("pay_date", blocking=True)],
                    queries=["лишний запрос"],
                    steps=["Совет по неполным данным."],
                ),
            ]),
            expected_status="analysis_failed",
            expected_failure_reason="incomplete_source_assessments",
            expected_calls=2,
            check_fn=_check_no_leak_after_retry_fail,
            is_retry_case=True,
            is_error_case=True,
        ),
        MockCase(
            case_id="M10",
            title="Исключение в llm_json -> llm_call_failed",
            state={
                "user_message": "Уволили без объяснения.",
                "conflict_type": "dismissal",
                "facts": {},
                "retrieved_documents": [doc_81],
                "errors": ["selector: timeout"],
            },
            llm_fn=_raising_llm(RuntimeError("API 503")),
            expected_status="analysis_failed",
            expected_failure_reason="llm_call_failed",
            check_fn=_check_errors_immutable,
            is_error_case=True,
        ),
        MockCase(
            case_id="M11",
            title="Не словарь от LLM -> invalid_llm_output",
            state={
                "user_message": "Уволили без объяснения.",
                "conflict_type": "dismissal",
                "facts": {},
                "retrieved_documents": [doc_81],
            },
            llm_fn=_static_llm("```json {broken} ```"),
            expected_status="analysis_failed",
            expected_failure_reason="invalid_llm_output",
            is_error_case=True,
        ),
        MockCase(
            case_id="M12",
            title="Кривая схема -> schema_validation_failed",
            state={
                "user_message": "Уволили без объяснения.",
                "conflict_type": "dismissal",
                "facts": {},
                "retrieved_documents": [doc_81],
            },
            llm_fn=_static_llm({"case_summary": "только одно поле"}),
            expected_status="analysis_failed",
            expected_failure_reason="schema_validation_failed",
            is_error_case=True,
        ),
        MockCase(
            case_id="M13",
            title="Нормализация Enum, date, False, 0 и битых доков",
            state={
                "user_message": "Уволили за прогул во время больничного.",
                "conflict_type": _MockConflictType.DISMISSAL,
                "conflict_candidates": [_MockConflictType.DISMISSAL],
                "facts": {
                    "order_date": None,
                    "payment_due_date": date(2026, 12, 1),
                    "severance_paid": False,
                    "debt_amount": 0,
                    "bonus_terms_doc": "   ",
                },
                "retrieved_documents": [
                    "not_a_dict",
                    {"document_title": "ТК РФ", "article": "999", "text": "   "},
                    doc_81_with_extra,
                ],
                "errors": ["diag: ok"],
            },
            llm_fn=_static_llm(
                _result(
                    sources=[_sa("doc_1", "relevant")],
                    facts=[_fa("severance_paid", "doc_1", "not_satisfied", value=False)],
                    violations=[_va("Не выплачен расчёт", sources=["doc_1"], facts=["severance_paid"])],
                    steps=["Обратиться в ГИТ или суд."],
                )
            ),
            expected_status="ready_for_consultant",
            expected_applicable=["doc_1"],
            expected_irrelevant=[],
            check_fn=_check_normalization,
        ),
    ]


def _check_node_contract(output: dict[str, Any]) -> tuple[bool, str]: # сверка полей ответа ноды с контрактом графа
    missing = VALID_OUTPUT_KEYS - set(output.keys())
    if missing:
        return False, f"нет ключей {sorted(missing)}"
    try:
        validated = AnalystOutput.model_validate(output["legal_analysis"])
    except Exception as exc:
        return False, f"AnalystOutput невалиден: {type(exc).__name__}"
    if output["needs_clarification"] != (validated.analysis_status == "needs_clarification"):
        return False, "флаг needs_clarification расходится с analysis_status"
    if output["recommendations"] != validated.recommended_next_steps:
        return False, "recommendations не совпадают с recommended_next_steps"
    return True, "ok"


def run_mock_evaluation() -> dict[str, Any]:
    cases = build_mock_cases()

    status_ok_count = 0
    contract_ok_count = 0
    guardrails_total = 0
    guardrails_caught = 0
    retry_total = 0
    retry_ok = 0
    error_total = 0
    error_ok = 0
    latencies_ms: list[float] = []
    rows: list[dict[str, Any]] = []

    analyst_logger = logging.getLogger("app.agents.analyst")
    prev_level = analyst_logger.level
    analyst_logger.setLevel(logging.CRITICAL + 1) # глушим ворнинги от специально сломанных кейсов

    try:
        for case in cases:
            captured_prompts: list[str] = []
            initial_errors = list(case.state["errors"]) if isinstance(case.state.get("errors"), list) else []

            def _wrapped_llm(system_prompt: str, user_prompt: str, _fn=case.llm_fn, _log=captured_prompts) -> Any:
                _log.append(user_prompt)
                return _fn(system_prompt, user_prompt)

            node = make_analyst_node(_wrapped_llm)

            t0 = time.perf_counter()
            output = node(case.state)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(elapsed_ms)

            la = output["legal_analysis"]
            actual_status = la["analysis_status"]
            actual_reason = la["failure_reason"]

            contract_ok, contract_note = _check_node_contract(output)
            status_match = actual_status == case.expected_status and actual_reason == case.expected_failure_reason
            calls_match = len(captured_prompts) == case.expected_calls
            applicable_match = case.expected_applicable is None or la["applicable_sources"] == case.expected_applicable
            irrelevant_match = case.expected_irrelevant is None or la["irrelevant_sources"] == case.expected_irrelevant

            custom_ok, custom_note = (True, "")
            if case.check_fn is not None:
                custom_ok, custom_note = case.check_fn(output, captured_prompts, initial_errors)

            caught = 0
            if case.guardrails_caught_fn is not None:
                caught = case.guardrails_caught_fn(la)
                guardrails_total += case.guardrails_total
                guardrails_caught += caught

            guardrails_match = caught == case.guardrails_total
            case_ok = (
                status_match
                and contract_ok
                and calls_match
                and applicable_match
                and irrelevant_match
                and custom_ok
                and guardrails_match
            )

            if status_match:
                status_ok_count += 1
            if contract_ok:
                contract_ok_count += 1
            if case.is_retry_case:
                retry_total += 1
                if status_match and calls_match and custom_ok:
                    retry_ok += 1
            if case.is_error_case:
                error_total += 1
                if status_match and contract_ok and custom_ok and isinstance(output.get("errors"), list):
                    error_ok += 1

            note = ""
            if not status_match:
                note = f"статус {actual_status} ({actual_reason}), ждали {case.expected_status} ({case.expected_failure_reason})"
            elif not calls_match:
                note = f"вызовов {len(captured_prompts)}, ждали {case.expected_calls}"
            elif not applicable_match or not irrelevant_match:
                note = f"источники не совпали: app={la['applicable_sources']} irr={la['irrelevant_sources']}"
            elif not guardrails_match:
                note = f"отсеяно {caught}/{case.guardrails_total}"
            elif not custom_ok:
                note = custom_note
            elif not contract_ok:
                note = contract_note

            rows.append({
                "case_id": case.case_id,
                "title": case.title,
                "status": actual_status,
                "calls": len(captured_prompts),
                "ms": elapsed_ms,
                "ok": case_ok,
                "note": note,
            })
    finally:
        analyst_logger.setLevel(prev_level)

    total = len(cases)
    metrics = {
        "status_accuracy_pct": (status_ok_count / total) * 100.0,
        "guardrail_catch_pct": (guardrails_caught / guardrails_total) * 100.0 if guardrails_total else 0.0,
        "retry_recovery_pct": (retry_ok / retry_total) * 100.0 if retry_total else 0.0,
        "error_handling_pct": (error_ok / error_total) * 100.0 if error_total else 0.0,
        "node_contract_pct": (contract_ok_count / total) * 100.0,
        "avg_overhead_ms": sum(latencies_ms) / total,
    }

    _print_report(rows, metrics, {
        "status": f"{status_ok_count}/{total}",
        "guardrails": f"{guardrails_caught}/{guardrails_total}",
        "retry": f"{retry_ok}/{retry_total}",
        "errors": f"{error_ok}/{error_total}",
        "contract": f"{contract_ok_count}/{total}",
        "passed": sum(1 for r in rows if r["ok"]),
        "total": total,
    })

    return {"metrics": metrics, "cases": rows}


def _print_report(rows: list[dict[str, Any]], metrics: dict[str, float], counts: dict[str, Any]) -> None:
    for r in rows:
        res = "OK" if r["ok"] else "FAIL"
        print(f"{r['case_id']}  {r['title']:<49} {r['status']:<25} {r['calls']}  {r['ms']:>5.2f} мс  {res}")
        if not r["ok"] and r["note"]:
            print(f"     -> {r['note']}")

    print()
    print(f"Пройдено: {counts['passed']}/{counts['total']}")
    print()

    summary = [
        ("Точность маршрутизации", f"{metrics['status_accuracy_pct']:.1f}% ({counts['status']})"),
        ("Отсев галлюцинаций", f"{metrics['guardrail_catch_pct']:.1f}% ({counts['guardrails']})"),
        ("Обработка ретрая", f"{metrics['retry_recovery_pct']:.1f}% ({counts['retry']})"),
        ("Отказоустойчивость", f"{metrics['error_handling_pct']:.1f}% ({counts['errors']})"),
        ("Контракт узла", f"{metrics['node_contract_pct']:.1f}% ({counts['contract']})"),
        ("Среднее время (без LLM)", f"{metrics['avg_overhead_ms']:.2f} мс"),
    ]
    for label, value in summary:
        print(f"{label:<26} {value}")


if __name__ == "__main__":
    report = run_mock_evaluation()
    if not all(r["ok"] for r in report["cases"]):
        raise SystemExit(1)
