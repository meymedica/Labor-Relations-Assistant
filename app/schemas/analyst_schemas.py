from __future__ import annotations # питон будет проверять связь между классами только когда полностью прочтет файл (не будет орать если один из них был объявлен позже) и позволяет юзать синтаксис для любых версий питона 
from typing import Literal # аннотация чтобы нейронка чушь не писала в поля
from pydantic import BaseModel, Field, field_validator # удобный класс с удобными методами чтобы плодить наследников и штука для строгого задания полей

class RetrievedDocument(BaseModel): # карточка для полученного от исследователя закона (не найден закон - не создается карточка), заполняет сам питон
    source_id: str # сгенерим сами в основном коде аналитика
    document_title: str | None = None # это откуда вообще взята статья (законы рф или тк рф)
    article: str | None = None # номер статьи
    url: str | None = None # ссылка на статью
    text: str # сам текст статьи

class SourceAssessment(BaseModel): # карточка для оценки актуальности статьи в данной ситуации, фуллово заполняет нейронка
    source_id: str = Field(..., description="Точный source_id из списка входных данных (например, 'doc_1'). Скопировать без изменений.")
    relevance_status: Literal["relevant", "partially_relevant", "irrelevant"] = Field(..., description="'relevant' если статья напрямую регулирует спор, 'partially_relevant' если статья затрагивает отдельные условия или исключения, 'irrelevant' если статья не относится к данной ситуации.")
    relevance_reason: str = Field(..., description="Краткое объяснение на 2 предложения, почему статье был присвоен тот или иной статус.")

class FactAssessment(BaseModel): # проверка одного условия закона c фактами пользователя, фуллово заполняет нейронка
    fact_key: str = Field(..., description="Ключ факта из входного списка фактов пользователя (например, has_contract). Если нужного факта в списке нет - придумай новый понятный ключ на английском в стиле snake_case.")
    fact_origin: Literal["diagnosis", "additional"] = Field(..., description="'diagnosis' если этот fact_key уже был во входном списке фактов от диагноста, 'additional' если факта не было у диагноста, но ты сам извлёк его из исходного сообщения пользователя.")
    fact_value: str | int | float | bool | None = Field(..., description="Значение факта для любого fact_origin: для 'diagnosis' перенеси точное значение из входного словаря фактов, для 'additional' сохрани значение, извлечённое из сообщения пользователя (дату передавай строкой YYYY-MM-DD). Если значение неизвестно — верни None.")
    legal_condition: str = Field(..., description="Одно условие, которое сверяется с соответствующим фактом пользователя.")
    status: Literal["satisfied", "not_satisfied", "unknown"] = Field(..., description="'satisfied' если факт пользователя полностью выполняет данное условие закона, 'not_satisfied' если факт пользователя не выполняет или опровергает данное условие, 'unknown' если соответствующая информация (факт) о пользователе отсутствует.")
    source_id: str = Field(..., description="Точный source_id статьи из которой взято данное условие.")
    explanation: str = Field(..., description="Краткое объяснение на 2 предложения, почему условию был присвоен тот или иной статус.")

class ClarificationQuestion(BaseModel): # один уточняющий вопрос пользователю, фуллово заполняет нейронка
    field_key: str = Field(..., description="Точный fact_key из списка проверенных условий (FactAssessment), у которого стоит статус 'unknown'. Скопировать без изменений.")
    question: str = Field(..., description="Ясно сформулированный понятным языком вопрос, который необходимо задать пользователю для уточнения недостающего факта.")
    why_needed: str = Field(..., description="Объяснение зачем ответ на данный вопрос необходим для дальнейших выводов.")
    expected_value_type: Literal["str", "int", "float", "bool", "date"] = Field(..., description="Ожидаемый тип значения ответа пользователя ('str', 'int', 'float', 'bool' или 'date'), чтобы Оркестратор правильно сохранил его в словарь фактов.")
    blocking: bool = Field(..., description="Мешает ли отсутствие ответа на данный вопрос сделать точный вывод.")

class ViolationAssessment(BaseModel): # оценка наличия или отсутствия нарушения прав, фуллово заполняет нейронка
    description: str = Field(..., description="Четкое описание проверяемого потенциального нарушения прав работодателем.")
    status: Literal["confirmed_by_available_facts", "possible", "no_violation", "not_established"] = Field(..., description="'confirmed_by_available_facts' если имеющиеся факты подтверждают нарушение, 'possible' если есть конкретные признаки нарушения, но одно или несколько важных условий пока неизвестны, 'no_violation' если имеющихся фактов достаточно для вывода об отсутствии нарушения, 'not_established' если данных недостаточно даже для обоснованной оценки вероятности нарушения.")
    supporting_sources: list[str] = Field(..., description="Список source_id статей, на которые ты опирался при присвоении того или иного статуса.")
    supporting_facts: list[str] = Field(..., description="Список fact_key фактов, на которые ты опирался при присвоении того или иного статуса.")
    explanation: str = Field(..., description="Краткое объяснение на 2 предложения, почему был присвоен тот или иной статус.")

class AnalystResult(BaseModel): # итоговый отчет от нейронки по всему кейсу, фуллово заполняет нейронка
    case_summary: str = Field(..., description="Краткое описание ситуации пользователя на 2-3 предложения: в чем суть спора и чего хочет работник.")
    source_assessments: list[SourceAssessment] = Field(..., description="Список оценок для КАЖДОГО переданного документа из входных данных. Ни одну статью не пропускать!!")
    fact_assessments: list[FactAssessment] = Field(..., description="Список проверенных условий из относящихся к ситуации (актуальных) статей и их сверка с фактами пользователя. Если подходящих статей нет - верни пустой список.")
    violation_assessments: list[ViolationAssessment] = Field(..., description="Список оценок потенциальных нарушений со стороны работодателя. Если действие работодателя проверялось и нарушения нет - верни объект со статусом 'no_violation'. Пустой список возвращай только если по имеющимся статьям вообще нечего проверять.")
    clarification_questions: list[ClarificationQuestion] = Field(..., description="Список уточняющих вопросов по важным фактам со статусом 'unknown'. Если данных достаточно для точного вывода - верни пустой список.")
    additional_search_queries: list[str] = Field(..., description="Если переданных статей не хватает для полного анализа и остался существенный пробел в правовом покрытии, сформулируй 1-3 конкретных поисковых запроса для поиска недостающих правовых норм и релевантных судебных разъяснений. Если статей достаточно - верни пустой список.")
    legal_reasoning: str = Field(..., description="Связное юридическое обоснование твоих выводов понятным языком со ссылками на конкретные статьи и факты пользователя.")
    recommended_next_steps: list[str] = Field(..., description="Конкретные практические шаги, которые пользователю стоит сделать далее (например, какие документы запросить, куда и в какой срок обратиться). Если данных слишком мало для советов - верни пустой список.")

    @field_validator("additional_search_queries", "recommended_next_steps", mode="after")
    @classmethod
    def clean_str_list(cls, value: list[str]) -> list[str]:
        return [item.strip() for item in value if item.strip() != ""]

class AnalystOutput(AnalystResult): # итоговый объект от агента для записи в CaseState["legal_analysis"], заполняет сам питон
    analysis_status: Literal["ready_for_consultant", "needs_clarification", "needs_more_legal_sources", "insufficient_data", "analysis_failed"] # статус для маршрутизации в оркестраторе
    failure_reason: Literal["llm_call_failed", "invalid_llm_output", "schema_validation_failed", "incomplete_source_assessments"] | None = Field(default=None, description="Техническая причина сбоя, если analysis_status == 'analysis_failed'.")
    applicable_sources: list[str] = Field(default_factory=list) # source_id подходящих статей
    irrelevant_sources: list[str] = Field(default_factory=list) # source_id отбракованных статей
