# запуск из корня проекта: python evaluation/metrics.py

import json
import statistics
import sys
import time
from pathlib import Path

# чтобы импорты app.* работали, даже если запускать прямо из папки evaluation
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Selecter import search_legal_docs
from app.llm import configured_llm
from app.node.analyst_node import make_analyst_node
from diagnostic_agents.diagnostician import diagnose

# пути по умолчанию
DEFAULT_CASES_PATH = ROOT / "evaluation" / "cases.jsonl"
DEFAULT_OUTPUT_PATH = ROOT / "evaluation" / "pipeline_results.json"

# целевые ориентиры (только для тех метрик, где порог имеет смысл)
TARGET_RAG_RECALL = 85.0
TARGET_ANALYST_PRECISION = 90.0
TARGET_MAX_TIME = 20.0
TARGET_MAX_NODES = 6

# фиксированное число узлов в этом оффлайн-прогоне: диагност -> селектор -> аналитик
AGENT_NODES_COUNT = 3


# достаем список статей из селектора (каждая статья — словарь с article_id, text и т.д.)
def rag_search(user_message):
    result = search_legal_docs(user_message, n_results=5)
    if isinstance(result, list):
        return result
    return []


# переводим doc_1, doc_2 обратно в tk_rf:142 по тем же правилам, что и в analyst.py
def map_doc_ids(retrieved_docs):
    doc_map = {}
    valid_source_ids = set()
    num = 1
    for doc in retrieved_docs:
        if not isinstance(doc, dict):
            continue
        text = doc.get("text")
        if not isinstance(text, str) or text.strip() == "":
            continue
        source_id = f"doc_{num}"
        valid_source_ids.add(source_id)
        article_id = doc.get("article_id")
        if article_id:
            doc_map[source_id] = article_id
        num += 1
    return doc_map, valid_source_ids


# проверяем только непустые булевы и числовые факты (свободный текст не трогаем)
def check_structured_facts(expected_facts, extracted_facts):
    matched = 0
    total = 0
    for key, exp_val in expected_facts.items():
        if exp_val is None:
            continue
        if isinstance(exp_val, bool):
            total += 1
            got_val = extracted_facts.get(key)
            if isinstance(got_val, bool) and got_val == exp_val:
                matched += 1
        elif isinstance(exp_val, (int, float)):
            total += 1
            got_val = extracted_facts.get(key)
            if not isinstance(got_val, bool) and isinstance(got_val, (int, float)):
                if abs(got_val - exp_val) < 1e-6:
                    matched += 1
    return matched, total


# короткая проверка, достигнута ли цель
def status(actual, target, is_less_better=False):
    if is_less_better:
        return "достигнут" if actual <= target else "не достигнут"
    return "достигнут" if actual >= target else "не достигнут"


# грузим кейсы из jsonl (если нужно быстро проверить, можно передать limit=2)
def load_cases(filepath, limit=None):
    cases = []
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            cases.append(json.loads(line))
            if limit is not None and len(cases) >= limit:
                break
    return cases


def run_evaluation(
    llm_json,
    filepath=DEFAULT_CASES_PATH,
    output_path=DEFAULT_OUTPUT_PATH,
    limit=None,
):
    print("Запуск теста (диагност -> RAG -> аналитик, без консультанта).\n")

    cases = load_cases(filepath, limit=limit)
    if not cases:
        print("Программа не обнаружила тесты.")
        return None

    # счетчики вызовов и ошибок внутри обертки над llm_json
    call_tracker = {
        "stage": "unknown",
        "calls": 0,
        "diagnostician_errors": 0,
        "analyst_llm_errors": 0,
    }

    def tracked_llm(system_prompt, user_prompt):
        call_tracker["calls"] += 1
        try:
            return llm_json(system_prompt, user_prompt)
        except Exception:
            if call_tracker["stage"] == "diagnostician":
                call_tracker["diagnostician_errors"] += 1
            elif call_tracker["stage"] == "analyst":
                call_tracker["analyst_llm_errors"] += 1
            raise

    analyst_node = make_analyst_node(tracked_llm)

    # общие накопители
    total_cases = 0
    sum_rag_recall = 0.0
    sum_rag_precision = 0.0
    rag_hit_count = 0
    sum_analyst_recall = 0.0
    sum_analyst_precision = 0.0
    valid_links_cases = 0

    cls_exact_count = 0
    cls_in_candidates_count = 0
    struct_facts_matched = 0
    struct_facts_total = 0

    clarification_match_count = 0
    ready_cases_count = 0

    pipeline_times = []
    llm_calls_list = []
    retrieval_modes = set()
    search_warnings = set()

    diag_error_cases = 0
    rag_error_cases = 0
    analyst_error_cases = 0
    crashed_cases = 0

    case_results = []

    for case in cases:
        case_id = case.get("case_id", "Unknown")
        query = case.get("user_message", "")
        expected_category = case.get("category")
        expected_facts = case.get("known_facts") or {}
        expected_sources = set(case.get("expected_sources") or [])
        clarification_required = case.get("clarification_required")

        # сбрасываем счетчики перед новым кейсом
        call_tracker["calls"] = 0
        call_tracker["diagnostician_errors"] = 0
        call_tracker["
