# Тестовый набор `evaluation/cases.jsonl`

20 кейсов (по одной JSON-строке на кейс) для сквозной проверки цепочки **Диагност → Селектор → Аналитик → Консультант**.

## Поля кейса

* `case_id` — идентификатор кейса (`case_01`–`case_20`).
* `category` — категория спора строго из `ConflictType` Диагноста (5 значений).
* `user_message` — исходное сообщение пользователя.
* `known_facts` — эталонные факты строго по схеме `CaseFacts` Диагноста (одинаковый набор ключей внутри каждой категории). Если данных в сообщении нет — `null`.
* `expected_sources` — ожидаемые нормы права в формате `tk_rf:142`, `vs_rf_plenum_2004_2:22`.
* `must_include_reasons` — ключевые юридические тезисы, которые должны быть в разборе.
* `is_complete_info` — хватает ли фактов для содержательного **юридического** ответа (`true`/`false`). Не привязано к чек-листу `REQUIRED_FACTS` Диагноста.
* `clarification_required` — нужно ли задать уточняющие вопросы до окончательного вывода.
* `clarification_targets` — эталонные ключи обстоятельств, которые должен уточнить **Аналитик**. Могут не входить в `CaseFacts`, потому что Аналитик сам вытаскивает дополнительные факты из текста (`fact_origin="additional"`).

## Категории и схемы фактов (20 кейсов)

В `known_facts` перечислены все поля категории из `CaseFacts` (21 поле суммарно). В скобках отмечено, какие из них входят в обязательный чек-лист `REQUIRED_FACTS` Диагноста — по ним он формирует свои вопросы.

| Категория | Кейсы (кол-во) | Поля `known_facts` (из `CaseFacts`) |
| :--- | :--- | :--- |
| `salary_delay` | `case_01`–`case_04` (4) | `payment_due_date`, `debt_amount`, `has_contract`, `still_working`, `written_claim_sent` *(обязательные: первые 4)* |
| `dismissal` | `case_07`–`case_11` (5) | `dismissal_reason`, `order_date`, `familiarized_with_order`, `severance_paid`, `work_book_entry_correct` *(обязательные: `dismissal_reason`, `order_date`, `severance_paid`)* |
| `overtime` | `case_05`, `case_12`, `case_13` (3) | `overtime_hours`, `overtime_paid`, `overtime_consent`, `overtime_period` *(обязательные: `overtime_hours`, `overtime_paid`)* |
| `bonus_deprivation` | `case_06`, `case_14`–`case_16` (4) | `bonus_terms_doc`, `bonus_amount`, `deprivation_reason`, `deprivation_order_exists` *(обязательные: `bonus_terms_doc`, `deprivation_reason`)* |
| `contract_change` | `case_17`–`case_20` (4) | `change_description`, `notice_given`, `employee_consented` *(обязательные: `change_description`, `notice_given`)* |

## Особенности и пометки для тестов

Диагност и Аналитик полностью согласованы по 5 категориям и 21 полю `known_facts`. Ниже — просто рабочие нюансы, чтобы не путаться при разборе прогонов:

* **Почему нет некоторых тем:** из старого набора убраны удержания/недостача, график и отзыв из отпуска и самостоятельные выговоры — текущий Диагност работает только с 5 категориями выше. Снижение премии из-за выговора или «штрафа» (`case_14`, `case_15`) проверяется внутри `bonus_deprivation`.
* **Что Диагност не вытаскивает в `known_facts`, но Аналитик видит:** детали вроде извещения по ст. 142 (`case_01`), дат больничного/отпуска (`case_03`, `case_04`), беременности (`case_08`), принуждения (`case_07`), вакансий (`case_10`) и больничного при прогуле (`case_11`) не входят в базовую схему `CaseFacts` — они остаются в `user_message`, и Аналитик достаёт их сам (`fact_origin="additional"`).
* **Проверить на живом прогоне (`case_12`):** работа в выходной день в тестах Диагноста отнесена к `overtime`, но в его системном промпте слово «выходной» прямо не упомянуто. Поскольку работа ещё не состоялась, часы и факт оплаты в `known_facts` оставлены `null`.
* **`notice_given` в `contract_change`:** по формулировке вопроса Диагноста это уведомление именно **за два месяца**, поэтому в `case_18` (предупредили за неделю) стоит `false`.
* **`is_complete_info` vs `REQUIRED_FACTS`:** в `case_02`, `case_08`, `case_12` стоит `is_complete_info: true` (ответить по сути можно), хотя часть полей `REQUIRED_FACTS` не заполнена. В `case_18` наоборот: обязательные поля Диагноста заполнены, но для полного правового вывода данных мало.
* **Сверка `expected_sources` и `clarification_targets`:** Аналитик перенумеровывает статьи в `doc_1`, `doc_2`… — в тестах их нужно сопоставлять обратно с `expected_sources` по `document_title` и `article` из `retrieved_documents`. Ключи дополнительных уточнений (`fact_origin="additional"`) Аналитик придумывает в `snake_case`, поэтому их лучше сверять по смыслу, а не точным совпадением строки.
* **Что сейчас читает `evaluation/metrics.py`:** только `case_id`, `user_message` и `expected_sources`; остальные поля заготовлены под расширенную проверку.
