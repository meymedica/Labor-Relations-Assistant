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
        call_tracker["analyst_llm_errors"] = 0
        case_errors = []

        try:
            start_time = time.perf_counter()

            # 1. диагност
            call_tracker["stage"] = "diagnostician"
            diagnosis = diagnose(query, tracked_llm)

            # 2. поиск статей (RAG / селектор)
            call_tracker["stage"] = "rag"
            try:
                retrieved_docs = rag_search(query)
            except Exception as err:
                retrieved_docs = []
                rag_error_cases += 1
                case_errors.append(f"rag: {type(err).__name__}")

            if retrieved_docs and isinstance(retrieved_docs[0], dict):
                if retrieved_docs[0].get("retrieval"):
                    retrieval_modes.add(retrieved_docs[0]["retrieval"])
                if retrieved_docs[0].get("search_warning"):
                    search_warnings.add(retrieved_docs[0]["search_warning"])

            # 3. аналитик
            call_tracker["stage"] = "analyst"
            extracted_facts = diagnosis.known_facts.model_dump(mode="json")
            conflict_type = diagnosis.conflict_type.value if diagnosis.conflict_type else None
            conflict_candidates = [c.value for c in diagnosis.conflict_candidates]

            state = {
                "session_id": case_id,
                "user_message": diagnosis.user_message,
                "facts": extracted_facts,
                "missing_facts": diagnosis.missing_facts,
                "conflict_type": conflict_type,
                "conflict_candidates": conflict_candidates,
                "questions": diagnosis.questions,
                "warnings": diagnosis.warnings,
                "retrieved_documents": retrieved_docs,
                "errors": [],
            }
            state.update(analyst_node(state))

            pipeline_time = time.perf_counter() - start_time
            pipeline_times.append(pipeline_time)
            llm_calls_list.append(call_tracker["calls"])

            # считаем ошибки по этапам
            if call_tracker["diagnostician_errors"] > 0:
                diag_error_cases += 1
                case_errors.append(f"diagnostician_llm_errors: {call_tracker['diagnostician_errors']}")

            legal_analysis = state.get("legal_analysis") or {}
            analysis_status = legal_analysis.get("analysis_status", "")
            failure_reason = legal_analysis.get("failure_reason")

            if analysis_status == "analysis_failed":
                analyst_error_cases += 1
                case_errors.append(f"analyst: {failure_reason or 'unknown'}")

            # метрики поиска (RAG)
            retrieved_ids = {
                doc["article_id"]
                for doc in retrieved_docs
                if isinstance(doc, dict) and doc.get("article_id")
            }
            rag_found = expected_sources.intersection(retrieved_ids)
            rag_recall = len(rag_found) / len(expected_sources) if expected_sources else 0.0
            rag_precision = len(rag_found) / len(retrieved_ids) if retrieved_ids else 0.0
            rag_hit = len(rag_found) > 0

            sum_rag_recall += rag_recall
            sum_rag_precision += rag_precision
            if rag_hit:
                rag_hit_count += 1

            # метрики аналитика (переводим doc_1 -> tk_rf:...)
            doc_map, valid_source_ids = map_doc_ids(retrieved_docs)
            raw_applicable = legal_analysis.get("applicable_sources") or []
            invalid_links = [s for s in raw_applicable if s not in valid_source_ids]
            if not invalid_links:
                valid_links_cases += 1

            applicable_ids = {
                doc_map[source_id]
                for source_id in raw_applicable
                if source_id in doc_map
            }
            analyst_found = expected_sources.intersection(applicable_ids)
            analyst_recall = len(analyst_found) / len(expected_sources) if expected_sources else 0.0
            analyst_precision = len(analyst_found) / len(applicable_ids) if applicable_ids else 0.0

            sum_analyst_recall += analyst_recall
            sum_analyst_precision += analyst_precision

            # метрики диагноста: категория и структурированные факты (bool/числа)
            cls_exact = (conflict_type == expected_category)
            cls_in_candidates = (expected_category in conflict_candidates)
            if cls_exact:
                cls_exact_count += 1
            if cls_in_candidates:
                cls_in_candidates_count += 1

            matched_f, total_f = check_structured_facts(expected_facts, extracted_facts)
            struct_facts_matched += matched_f
            struct_facts_total += total_f

            # проверка выявления пробелов (уточнения) и готовности к консультанту
            predicted_clarification = (analysis_status == "needs_clarification")
            clarification_match = (predicted_clarification == clarification_required)
            if clarification_match:
                clarification_match_count += 1
            if analysis_status == "ready_for_consultant":
                ready_cases_count += 1

            total_cases += 1

            case_results.append({
                "case_id": case_id,
                "expected_category": expected_category,
                "predicted_category": conflict_type,
                "conflict_candidates": conflict_candidates,
                "classification_exact": cls_exact,
                "classification_in_candidates": cls_in_candidates,
                "structured_facts_matched": matched_f,
                "structured_facts_total": total_f,
                "expected_sources": sorted(expected_sources),
                "retrieved_sources": sorted(retrieved_ids),
                "applicable_sources": sorted(applicable_ids),
                "invalid_source_ids": invalid_links,
                "rag_recall": round(rag_recall, 4),
                "rag_precision": round(rag_precision, 4),
                "rag_hit": rag_hit,
                "analyst_recall": round(analyst_recall, 4),
                "analyst_precision": round(analyst_precision, 4),
                "analysis_status": analysis_status,
                "failure_reason": failure_reason,
                "clarification_required": clarification_required,
                "predicted_clarification": predicted_clarification,
                "clarification_match": clarification_match,
                "pipeline_time_sec": round(pipeline_time, 3),
                "agent_nodes_count": AGENT_NODES_COUNT,
                "llm_calls": call_tracker["calls"],
                "errors": case_errors,
            })

            print(
                f"{case_id} | cat={'OK' if cls_exact else 'ERR'} "
                f"| rag_rec={rag_recall:.2f} | an_rec={analyst_recall:.2f} | an_prec={analyst_precision:.2f} "
                f"| clar={'OK' if clarification_match else 'ERR'} | llm={call_tracker['calls']} "
                f"| {pipeline_time:.2f}s | {analysis_status}"
            )
            if case_errors:
                print(f"  ошибка: {'; '.join(case_errors)}")

        except Exception as err:
            # один упавший кейс не останавливает остальные
            crashed_cases += 1
            case_results.append({
                "case_id": case_id,
                "crashed": True,
                "error": f"{type(err).__name__}: {err}",
                "llm_calls": call_tracker["calls"],
            })
            print(f"{case_id} | CRASH | {type(err).__name__}: {err}")

    if total_cases == 0:
        print("\nНи один кейс не завершился успешно.")
        return None

    # считаем средние и переводим доли в проценты
    avg_rag_recall = (sum_rag_recall / total_cases) * 100
    avg_rag_precision = (sum_rag_precision / total_cases) * 100
    rag_hit_rate = (rag_hit_count / total_cases) * 100

    avg_analyst_recall = (sum_analyst_recall / total_cases) * 100
    avg_analyst_precision = (sum_analyst_precision / total_cases) * 100
    valid_links_rate = (valid_links_cases / total_cases) * 100

    cls_exact_rate = (cls_exact_count / total_cases) * 100
    cls_candidates_rate = (cls_in_candidates_count / total_cases) * 100
    struct_facts_rate = (struct_facts_matched / struct_facts_total) * 100 if struct_facts_total else 0.0

    clarification_acc = (clarification_match_count / total_cases) * 100
    analysis_ready_rate = (ready_cases_count / total_cases) * 100

    avg_time = sum(pipeline_times) / len(pipeline_times)
    median_time = statistics.median(pipeline_times)
    avg_llm_calls = sum(llm_calls_list) / len(llm_calls_list)
    total_llm_calls = sum(llm_calls_list)

    # считаем потолок Recall на текущем корпусе (без Пленума ВС РФ)
    max_recalls = []
    for case in cases:
        exp = case.get("expected_sources") or []
        if exp:
            avail = [s for s in exp if not s.startswith("vs_rf_plenum")]
            max_recalls.append(len(avail) / len(exp))
    recall_ceiling = (sum(max_recalls) / len(max_recalls)) * 100 if max_recalls else 100.0

    summary = {
        "cases_total": len(cases),
        "cases_evaluated": total_cases,
        "cases_crashed": crashed_cases,
        "retrieval_modes": sorted(retrieval_modes),
        "search_warnings": sorted(search_warnings),
        "rag_recall_pct": round(avg_rag_recall, 2),
        "rag_recall_ceiling_pct": round(recall_ceiling, 2),
        "rag_precision_pct": round(avg_rag_precision, 2),
        "rag_hit_rate_pct": round(rag_hit_rate, 2),
        "analyst_recall_pct": round(avg_analyst_recall, 2),
        "analyst_precision_pct": round(avg_analyst_precision, 2),
        "valid_links_rate_pct": round(valid_links_rate, 2),
        "classification_exact_pct": round(cls_exact_rate, 2),
        "classification_in_candidates_pct": round(cls_candidates_rate, 2),
        "structured_facts_recall_pct": round(struct_facts_rate, 2),
        "structured_facts_matched": struct_facts_matched,
        "structured_facts_total": struct_facts_total,
        "clarification_accuracy_pct": round(clarification_acc, 2),
        "analysis_ready_rate_pct": round(analysis_ready_rate, 2),
        "avg_pipeline_time_sec": round(avg_time, 3),
        "median_pipeline_time_sec": round(median_time, 3),
        "agent_nodes_count": AGENT_NODES_COUNT,
        "avg_llm_calls": round(avg_llm_calls, 2),
        "total_llm_calls": total_llm_calls,
        "errors_by_stage": {
            "diagnostician_llm_error_cases": diag_error_cases,
            "rag_error_cases": rag_error_cases,
            "analyst_failed_cases": analyst_error_cases,
            "crashed_cases": crashed_cases,
        },
        "csat": None,
    }

    print(f"\nИтоги проверки (кейсов: {total_cases}/{len(cases)}, упало: {crashed_cases}):")
    if retrieval_modes:
        print(f"Режим поиска: {', '.join(sorted(retrieval_modes))}")
    for w in sorted(search_warnings):
        print(f"Предупреждение поиска: {w}")

    print("\n1. Поиск (RAG):")
    print(f"   RAG Recall:         {avg_rag_recall:.1f}% (цель >= {TARGET_RAG_RECALL}%, потолок корпуса {recall_ceiling:.1f}%) | {status(avg_rag_recall, TARGET_RAG_RECALL)}")
    print(f"   RAG Precision:      {avg_rag_precision:.1f}%")
    print(f"   RAG Hit Rate:       {rag_hit_rate:.1f}% ({rag_hit_count}/{total_cases} кейсов)")

    print("\n2. Диагност:")
    print(f"   Точность категории: {cls_exact_rate:.1f}% ({cls_exact_count}/{total_cases}), в кандидатах: {cls_candidates_rate:.1f}% ({cls_in_candidates_count}/{total_cases})")
    print(f"   Факты (bool/числа): {struct_facts_rate:.1f}% ({struct_facts_matched}/{struct_facts_total})")

    print("\n3. Аналитик и ссылки:")
    print(f"   Analyst Recall:     {avg_analyst_recall:.1f}%")
    print(f"   Analyst Precision:  {avg_analyst_precision:.1f}% (цель >= {TARGET_ANALYST_PRECISION}%) | {status(avg_analyst_precision, TARGET_ANALYST_PRECISION)}")
    print(f"   Валидные source_id: {valid_links_rate:.1f}% ({valid_links_cases}/{total_cases})")

    print("\n4. Выявление пробелов (уточнения):")
    print(f"   Точность решения:   {clarification_acc:.1f}% ({clarification_match_count}/{total_cases})")
    print(f"   Готово к передаче:  {analysis_ready_rate:.1f}% ({ready_cases_count}/{total_cases}, справочно: часть кейсов требует уточнений)")

    print("\n5. Скорость и этапы:")
    print(f"   Время цепочки:      среднее {avg_time:.2f} сек, медиана {median_time:.2f} сек (цель <= {TARGET_MAX_TIME} сек) | {status(avg_time, TARGET_MAX_TIME, True)}")
    print(f"   Узлов пайплайна:    {AGENT_NODES_COUNT} (цель <= {TARGET_MAX_NODES}) | {status(AGENT_NODES_COUNT, TARGET_MAX_NODES, True)}")
    print(f"   Вызовов LLM:        в среднем {avg_llm_calls:.2f} на кейс (всего {total_llm_calls})")

    print("\n6. Ошибки по этапам:")
    print(f"   Диагност (LLM): {diag_error_cases} | RAG: {rag_error_cases} | Аналитик (failed): {analyst_error_cases} | Упало кейсов: {crashed_cases}")
    print("\n7. Удовлетворенность (CSAT): N/A (реальные отзывы пока не собираются)")

    # сохраняем подробный отчет, чтобы не гонять API лишний раз и разбирать провалы
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    report = {"summary": summary, "cases": case_results}
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nПодробный отчет сохранен в: {output_path}")
    return report


if __name__ == "__main__":
    llm_json = configured_llm()
    if llm_json is None:
        print("Не найден ключ для модели в .env (проверь GIGACHAT_CREDENTIALS или OPENAI_API_KEY).")
        raise SystemExit(1)

    run_evaluation(llm_json)
