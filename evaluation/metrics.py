            total_cases += 1

    if total_cases == 0:
        print("Программа не обнаружила тесты.\n")
        return

    # Считаем среднее и переводим в проценты
    avg_precision = (sum_precision / total_cases) * 100
    avg_recall = (sum_recall / total_cases) * 100
    avg_time = sum_generation_time / total_cases
    avg_steps = sum_steps / total_cases if graph is not None else None
    avg_csat = sum_csat / csat_count if csat_count else None
    resolution_rate = (resolved_cases_count / resolution_count) * 100 if resolution_count else None

    print("Итоги проверки:")
    print("Полная оценка ассистента" if graph is not None else "Оценка только RAG-поиска")
    print(f"Количество кейсов: {total_cases}")

    # Общая функция для вывода результата, чтобы сто раз одно и то же не писать
    def status(actual, target, is_less_better=False):
        if actual is None:
            return "Нет данных для оценки"
        if is_less_better:
            return "Показатель достигнут" if actual <= target else "Показатель не достигнут (эх жизнь моя жестянка)"
        return "Показатель достигнут" if actual >= target else "Показатель не достигнут (эх жизнь моя жестянка)"

    print(f"1. Точность:            {avg_precision:.1f}% (Цель: >= {TARGET_PRECISION}%) | {status(avg_precision, TARGET_PRECISION)}")
    if graph is not None:
        print(f"   Точность отбора аналитика: {(sum_analyst_precision / total_cases) * 100:.1f}%")
    print(f"2. Полнота:             {avg_recall:.1f}% (Цель: >= {TARGET_RECALL}%) | {status(avg_recall, TARGET_RECALL)}")
    if graph is not None:
        print(f"3. Скорость (время):    {avg_time:.2f} сек (Цель: <= {TARGET_MAX_TIME}с) | {status(avg_time, TARGET_MAX_TIME, True)}")
        print(f"   Скорость (этапы):    {avg_steps:.1f} (Цель: <= {TARGET_MAX_STEPS}) | {status(avg_steps, TARGET_MAX_STEPS, True)}")
        print("   Этапы считаются по журналу оркестратора, а не по сообщениям пользователя.")
        print(f"   Получено итоговых ответов: {answered_cases_count}/{total_cases}")
    else:
        print(f"3. Скорость поиска:     {avg_time:.2f} сек (время полного ответа не измерялось)")

    if avg_csat is not None:
        print(f"4. Удовлетворенность:   {avg_csat:.1f} / 5 (Цель: >= {TARGET_CSAT}) | {status(avg_csat, TARGET_CSAT)}")
    else:
        print("4. Удовлетворенность:   Нет данных для оценки")
    if resolution_rate is not None:
        print(f"   Доведено до решения: {resolution_rate:.1f}% (Цель: >= {TARGET_RESOLUTION}%) | {status(resolution_rate, TARGET_RESOLUTION)}")
    else:
        print("   Доведено до решения: Нет данных для оценки")

    return {
        "mode": "full" if graph is not None else "retrieval",
        "cases": total_cases,
        "k": k,
        "macro_precision": avg_precision / 100,
        "macro_recall": avg_recall / 100,
        "macro_analyst_precision": sum_analyst_precision / total_cases if graph is not None else None,
        "mean_retrieval_seconds": avg_time if graph is None else None,
        "mean_generation_seconds": avg_time if graph is not None else None,
        "mean_steps": avg_steps,
        "max_steps": max((row["steps"] for row in results), default=None) if graph is not None else None,
        "csat": avg_csat,
        "csat_count": csat_count,
        "resolution_rate": resolution_rate,
        "resolution_count": resolution_count,
        "answered_cases_count": answered_cases_count if graph is not None else None,
        "missing_from_corpus": sorted({
            source for row in results for source in row["expected"]
            if not source.startswith("tk_rf:")
        }),
        "results": results,
    }


if __name__ == "__main__":
    # Вызов llm_json
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", default="evaluation/cases.jsonl")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    llm_json = configured_llm() if args.full else None
    if args.full and llm_json is None:
        parser.exit(2, "Для полной оценки настройте GigaChat в .env\n")
    result = run_evaluation(llm_json, filepath=args.cases, k=args.k)
    if args.output and result is not None:
        args.output.parent.mkdir(exist_ok=True, parents=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
