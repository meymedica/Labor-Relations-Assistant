import json
from io import BytesIO
from urllib.error import HTTPError
import pytest
from app import llm


def test_json_adapter(monkeypatch):
    monkeypatch.setenv('LABOR_PROVIDER','openai')
    monkeypatch.setenv('OPENAI_API_KEY','fake-key')
    monkeypatch.setenv('OPENAI_MODEL','fake-model')
    monkeypatch.setenv('OPENAI_BASE_URL','https://example.invalid/v1')
    def fake(req,timeout):
        body=json.loads(req.data)
        assert body['model']=='fake-model'
        assert body['response_format']=={'type':'json_object'}
        assert req.full_url=='https://example.invalid/v1/chat/completions'
        return BytesIO(json.dumps({'choices':[{'message':{'content':'{"ok": true}'}}]}).encode())
    monkeypatch.setattr(llm,'urlopen',fake)
    assert llm.configured_llm()('system','user')=={'ok':True}


def test_http_error_is_sanitized(monkeypatch):
    monkeypatch.setenv('LABOR_PROVIDER','openai')
    monkeypatch.setenv('OPENAI_API_KEY','fake-key')
    monkeypatch.setenv('OPENAI_MODEL','fake-model')
    def fake(req,timeout): raise HTTPError(req.full_url,401,'private info',{},None)
    monkeypatch.setattr(llm,'urlopen',fake)
    with pytest.raises(RuntimeError,match='LLM HTTP 401'):
        llm.configured_llm()('system','user')
