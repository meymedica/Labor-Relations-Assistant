"""GigaChat and optional OpenAI JSON adapters; no network calls at import time."""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def configured_llm():
    load_dotenv(ROOT / ".env", override=False)
    try:
        timeout = float(os.getenv("LABOR_LLM_TIMEOUT", "45"))
        if not 0 < timeout <= 300:
            raise ValueError
    except ValueError:
        timeout = 45.0

    provider = os.getenv("LABOR_PROVIDER", "gigachat").lower().strip()
    if provider == "gigachat":
        from app.giga import cached_client

        credentials = os.getenv("GIGACHAT_CREDENTIALS", "").strip()
        if not credentials:
            return None
        return cached_client(
            credentials,
            os.getenv("GIGACHAT_SCOPE") or "GIGACHAT_API_PERS",
            os.getenv("GIGACHAT_MODEL") or "GigaChat-2-Pro",
            os.getenv("GIGACHAT_CA_FILE", "").strip(),
            timeout,
        )
    if provider != "openai":
        return None
    key = os.getenv("OPENAI_API_KEY", "").strip()
    model = os.getenv("OPENAI_MODEL", "").strip()
    if not key or not model:
        return None
    base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")

    def llm_json(system_prompt: str, user_prompt: str) -> dict:
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
        }
        request = Request(
            base + "/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode(),
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                envelope = json.load(response)
            message = envelope["choices"][0]["message"]["content"]
            result = json.loads(message)
            if not isinstance(result, dict):
                raise ValueError("JSON is not an object")
            return result
        except HTTPError as exc:
            raise RuntimeError(f"LLM HTTP {exc.code}") from None
        except (URLError, TimeoutError, ValueError, KeyError, IndexError, TypeError):
            raise RuntimeError("LLM недоступна или вернула некорректный JSON") from None

    return llm_json
