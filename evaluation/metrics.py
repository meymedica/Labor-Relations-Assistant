import json
import time

from Selecter import search_legal_docs
from app.nodes.analyst_node import make_analyst_node
from diagnostic_agents.diagnostician import diagnose

# Ниже значения показателей, которые необходимо достичь
TARGET_PRECISION = 90.0
TARGET_RECALL = 85.0
TARGET_MAX_TIME = 20.0
TARGET_MAX_STEPS = 6
TARGET_CSAT = 4.5
TARGET_RESOLUTION = 80.0


# ФУНКЦИЯ НИЖЕ НЕ БУДЕТ РАБОТАТЬ ПОКА АГЕНТ НЕ НАЧНЕТ ВОЗВРАЩАТЬ МАССИВ ИЗ НЕСКОЛЬКИХ СТАТЕЙ (не забудь пж поправить)
def rag_search(user_message):
    """Это функция для получения списка статей, которые выдал агент. Возвращает в виде массива."""
    result = search_legal_docs(user_message, n_results=5)
    if isinstance(result, dict) and "metadata" in result:
        source_id = result["metadata"].get("article_id") or result["metadata"].get("source")
        return [source_id] if source_id else []
    return []


# Это заглушка фидбэка
def mock_user_feedback():
    """ИМИТАЦИЯ ОЦЕНКИ ПОЛЬЗОВАТЕЛЯ (поставьте 5 пжшки)"""
    return 4


def run_evaluation(llm_json, filepath="evaluation/cases.jsonl"):
    print("Запуск теста.\n\n")

    analyst_node = make_analyst_node(llm_json)

    total_cases = 0
    sum_precision = 0.0
    sum_recall = 0.0
    sum_generation_time = 0.0
    sum_steps = 0
    sum_csat = 0.0
    resolved_cases_count = 0

    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            case = json.loads(line)
            case_id = case.get("case_id", "Unknown")
            query = case.get("user_message", "")
            expected_sources = set(case.get("expected_sources", []))

            # Измерение скорости и количества шагов (Диагност -> Селектор -> Аналитик)
            start_time = time.time()

            diagnosis = diagnose(query, llm_json)
            steps = 1

            retrieved_sources = set(rag_search(query))
            steps += 1

            state = {
                "session_id": case_id,
                "user_message": diagnosis.user_message,
                "facts": diagnosis.known_facts.model_dump(),
                "missing_facts": diagnosis.missing_facts,
                "conflict_type": diagnosis.conflict_type.value if diagnosis.conflict_type else None,
                "conflict_candidates": [c.value for c in diagnosis.conflict_candidates],
                "questions": diagnosis.questions,
                "warnings": diagnosis.warnings,
                "retrieved_documents": [], 
                "errors": [],
            }
            state.update(analyst_node(state))
            steps += 1

            end_time = time.time()

            generation_time = end_time - start_time
            sum_generation_time += generation_time
            sum_steps += steps

            # Измерение полноты ответа
            found_expected = expected_sources.intersection(retrieved_sources)
            case_recall = len(found_expected) / len(expected_sources) if expected_sources else 0.0
            sum_recall += case_recall

            # Измерение точности ответа (без документов от Selecter.py здесь [] или doc_1, doc_2...)
            legal_analysis = state["legal_analysis"]
            cited_in_text = set(legal_analysis["applicable_sources"])
            if len(cited_in_text) > 0:
                correct_citations = cited_in_text.intersection(expected_sources)
                case_precision = len(correct_citations) / len(cited_in_text)
            else:
                case_precision = 0.0
            sum_precision += case_precision

            if legal_analysis["analysis_status"] == "ready_for_consultant":
                resolved_cases_count += 1
            sum_csat += mock_user_feedback()

            total_cases += 1

    if total_cases == 0:
        print("Программа не обнаружила тесты.\n")
        return

    # Считаем среднее и переводим в проценты
    avg_precision = (sum_precision / total_cases) * 100
    avg_recall = (sum_recall / total_cases) * 100
    avg_time = sum_generation_time / total_cases
    avg_steps = sum_steps / total_cases
    avg_csat = sum_csat / total_cases
    resolution_rate = (resolved_cases_count / total_cases) * 100

    print("Итоги проверки:")

    def status(actual, target, is_less_better=False):
        if is_less_better:
            return "Показатель достигнут" if actual <= target else "Показатель не достигнут (эх жизнь моя жестянка)"
        return "Показатель достигнут" if actual >= target else "Показатель не достигнут (эх жизнь моя жестянка)"

    print(f"1. Точность:            {avg_precision:.1f}% (Цель: >= {TARGET_PRECISION}%) | {status(avg_precision, TARGET_PRECISION)}")
    print(f"2. Полнота:             {avg_recall:.1f}% (Цель: >= {TARGET_RECALL}%) | {status(avg_recall, TARGET_RECALL)}")
    print(f"3. Скорость (время):    {avg_time:.2f} сек (Цель: <= {TARGET_MAX_TIME}с)  | {status(avg_time, TARGET_MAX_TIME, True)}")
    print(f"   Скорость (шаги):     {avg_steps:.1f} (Цель: <= {TARGET_MAX_STEPS})       | {status(avg_steps, TARGET_MAX_STEPS, True)}")
    print(f"4. Удовлетворенность:   {avg_csat:.1f} / 5 (Цель: >= {TARGET_CSAT})    | {status(avg_csat, TARGET_CSAT)}")
    print(f"   Доведено до решения: {resolution_rate:.1f}% (Цель: >= {TARGET_RESOLUTION}%) | {status(resolution_rate, TARGET_RESOLUTION)}")


if __name__ == "__main__":
    # Вызов llm_json
    # print(run_evaluation(llm_json))
