#Я старалась очень красиво называть переменные

from Selecter import search_legal_docs
from app.agents.consultant import get_consultant_response
import json
import time


#Ниже значения показателей, которые необходимо достичь
TARGET_PRECISION = 90.0
TARGET_RECALL = 85.0  
TARGET_MAX_TIME = 20.0 
TARGET_MAX_STEPS = 6   
TARGET_CSAT = 4.5     
TARGET_RESOLUTION = 80.0 

#ФУНКЦИЯ НИЖЕ НЕ БУДЕТ РАБОТАТЬ ПОКА АГЕНТ НЕ НАЧНЕТ ВОЗВРАЩАТЬ МАССИВ ИЗ НЕСКОЛЬКИХ СТАТЕЙ (не забудь пж поправить)
def rag_search(user_message):
    """Это функция для получения списка статей, которые выдал агент. Возвращает в виде массива."""
    result = search_legal_docs(user_message, n_results=5)
    if isinstance(result, dict) and "metadata" in result:
        source_id = result["metadata"].get("article_id") or result["metadata"].get("source")
        return [source_id] if source_id else []
    return []

#Это заглушка фидбэка
def mock_user_feedback():
    """ИМИТАЦИЯ ОЦЕНКИ ПОЛЬЗОВАТЕЛЯ (поставьте 5 пжшки)"""
    return 4.8 


def run_evaluation(filepath="evaluation/cases.jsonl"):
    print("Запуск теста.\n\n")
    
    total_cases = 0
    
    sum_precision = 0.0
    sum_recall = 0.0
    sum_generation_time = 0.0
    sum_steps = 0
    sum_csat = 0.0
    resolved_cases_count = 0
    

    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            case = json.loads(line.strip())
            case_id = case.get("case_id", "Unknown")
            query = case.get("user_message", "")
            expected_sources = set(case.get("expected_sources", []))
            
            # Измерение полноты ответа
            retrieved_sources = set(rag_search(query))
            found_expected = expected_sources.intersection(retrieved_sources)
            
            case_recall = len(found_expected) / len(expected_sources) if expected_sources else 0.0
            sum_recall += case_recall
            
            # Измерение скорости и количсетва шагов
            start_time = time.time()
            bot_response = get_consultant_response(query)
            end_time = time.time()
            
            generation_time = end_time - start_time
            sum_generation_time += generation_time
            sum_steps += 1                                     #единичку заменим потом bot_response["dialog_steps"], пока считаем один кейс один ответ
            
            # Измерение точности ответа
            cited_in_text = set(bot_response["cited_sources"])
            if len(cited_in_text) > 0:
                correct_citations = cited_in_text.intersection(expected_sources)
                case_precision = len(correct_citations) / len(cited_in_text)
            else:
                case_precision = 0.0
            sum_precision += case_precision
            
            # Измерение удовлетворенности
            if bot_response and not bot_response.startswith("Пока я не могу"):
                resolved_cases_count += 1
            sum_csat += mock_user_feedback()
            
            total_cases += 1

    if total_cases == 0:
        print("Программа не обнаружила тесты.\n")
        return

    #Считаем среднее и переводим в проценты
    avg_precision = (sum_precision / total_cases) * 100
    avg_recall = (sum_recall / total_cases) * 100
    avg_time = sum_generation_time / total_cases
    avg_steps = sum_steps / total_cases
    avg_csat = sum_csat / total_cases
    resolution_rate = (resolved_cases_count / total_cases) * 100

    print("Итоги проверки:")

    #Общая функция для вывода результата, чтобы сто раз одно и то же не писать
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

run_evaluation()
