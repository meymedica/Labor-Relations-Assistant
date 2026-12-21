import json
import importlib.util
import pytest

from app.graph import build_graph
from app.rag.search import search_legal_docs


class FakeLLM:
    def __init__(self, *, bad_citation=False, failure=False, unknown_article=False):
        self.bad_citation=bad_citation
        self.failure=failure
        self.unknown_article=unknown_article
        self.calls=[]
    def __call__(self, system,user):
        self.calls.append((system,user))
        if self.failure: raise RuntimeError('mock timeout')
        if 'определить категорию' in system:
            return {'candidates':['salary_delay']}
        if 'Извлеки' in system:
            return {'facts':{'debt_amount':10000} if '10000' in user else {}}
        if 'роль юридического аналитика' in system:
            import re
            ids=re.findall(r'Статья со следующим айди - (doc_\d+)',user)
            return {'case_summary':'Задержка выплаты', 'source_assessments':[{'source_id':i,'relevance_status':'relevant' if n==0 else 'irrelevant','relevance_reason':'Тест'} for n,i in enumerate(ids)],
                    'fact_assessments':[], 'violation_assessments':[], 'clarification_questions':[], 'additional_search_queries':[], 'legal_reasoning':'Тестовый анализ','recommended_next_steps':[]}
        if 'Ты консультант' in system:
            return {'sections':[{'text':'Тестовый ответ, проверьте сроки выплаты.'+(' Статья 99999.' if self.unknown_article else ''),'source_ids':['doc_999' if self.bad_citation else 'doc_1']}], 'questions':[], 'draft':''}
        raise AssertionError('unexpected prompt')


def invoke(llm, **kwargs):
    return build_graph(llm_json=llm,engine='local').invoke({'user_message':'Работодатель задерживает зарплату',**kwargs})


def test_full_pipeline_mock():
    llm=FakeLLM()
    result=invoke(llm)
    response=result['response']
    assert response['status']=='answered'
    assert len(llm.calls)==4
    assert response['cited_sources']==['tk_rf:136']
    assert 'ст. 136 ТК РФ' in response['answer']
    assert 'Актуальность на сегодня не проверена' in response['answer']
    assert result['conflict_type']=='salary_delay'


def test_history_used_for_fact_extraction_and_search():
    llm=FakeLLM()
    r=invoke(llm,user_message='10000 рублей',chat_history=[{'role':'user','content':'Работодатель задерживает зарплату'}, {'role':'assistant','content':'Какая сумма?'}])
    assert r['facts']['debt_amount']==10000
    assert 'Какая сумма?' in llm.calls[1][1]
    assert 'tk_rf:136' in {x['article_id'] for x in r['retrieved_documents']}

@pytest.mark.parametrize('llm',[FakeLLM(bad_citation=True),FakeLLM(unknown_article=True),FakeLLM(failure=True),None])
def test_safe_failure(llm):
    r=invoke(llm)['response']
    assert r['status']=='search_only'
    assert r['sources'] and not r['cited_sources']
    assert 'Тестовый ответ' not in r['answer']


def test_empty_input_and_empty_corpus():
    llm=FakeLLM()
    assert invoke(llm,user_message='  ')['response']['status']=='invalid_input'
    assert not llm.calls
    r=build_graph(llm_json=llm,retriever=lambda *a,**k:[],engine='local').invoke({'user_message':'Вопрос'})['response']
    assert r['status']=='search_only' and r['sources']==[]


def test_missing_database():
    def broken(*a,**k): raise FileNotFoundError()
    r=build_graph(llm_json=None,retriever=broken,engine='local').invoke({'user_message':'Зарплата'})['response']
    assert 'Ошибка поиска' in r['answer']
    assert not r['sources']

@pytest.mark.skipif(importlib.util.find_spec('langgraph') is None, reason='LangGraph not installed')
def test_native_langgraph():
    r=build_graph(llm_json=FakeLLM(),engine='langgraph').invoke({'user_message':'Работодатель задерживает зарплату'})
    assert r['response']['status']=='answered'
