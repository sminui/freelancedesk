import json
import os
import re
import time

import httpx
from pydantic import ValidationError

from .schemas import AIAnalysis


class LLMError(Exception):
    def __init__(self, msg: str, raw: str = ""):
        super().__init__(msg)
        self.raw = raw


SYSTEM = (
    "Ты помощник фрилансера-разработчика. Разбери ТЗ заказчика. "
    "Верни ТОЛЬКО JSON без пояснений и markdown в формате: "
    '{"stages":[{"title":str,"hours":number}],"risks":[str],'
    '"questions":[str],"reply_draft":str}. '
    "Этапов от 3 до 10, часы реалистичные, вопросы к клиенту по неясным местам, "
    "reply_draft это короткий отклик на заказ на русском."
)


def build_user_message(brief: str, rate: int) -> str:
    return f"Ставка исполнителя: {rate} руб/час.\n\nТЗ:\n{brief}"


def build_prompt(brief: str, rate: int) -> str:
    return f"{SYSTEM}\n\n{build_user_message(brief, rate)}"


def _extract_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise LLMError("В ответе модели нет JSON", text)
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise LLMError(f"Невалидный JSON: {e}", text)


def _mock_answer() -> str:
    return json.dumps(
        {
            "stages": [
                {"title": "Анализ требований", "hours": 3},
                {"title": "Backend", "hours": 12},
                {"title": "Frontend", "hours": 8},
                {"title": "Тесты и сдача", "hours": 4},
            ],
            "risks": ["Требования могут измениться"],
            "questions": ["Есть ли готовый дизайн?"],
            "reply_draft": "Здравствуйте! Готов взяться за задачу.",
        },
        ensure_ascii=False,
    )


def analyze_brief(brief: str, rate: int) -> dict:
    prompt = build_prompt(brief, rate)
    started = time.monotonic()
    model, tin, tout = "mock", None, None

    if os.getenv("LLM_MODE", "live") == "mock":
        raw = _mock_answer()
    else:
        url = os.getenv("LLM_API_URL")
        key = os.getenv("LLM_API_KEY")
        model = os.getenv("LLM_MODEL", "")
        if not url or not model:
            raise LLMError("LLM не настроен: задайте LLM_API_URL и LLM_MODEL в .env")
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": build_user_message(brief, rate)},
            ],
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
        }
        try:
            r = httpx.post(
                url,
                headers=headers,
                json=payload,
                timeout=float(os.getenv("LLM_TIMEOUT", "180")),
            )
            r.raise_for_status()
            data = r.json()
            raw = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
            tin, tout = usage.get("prompt_tokens"), usage.get("completion_tokens")
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise LLMError(f"Ошибка запроса к LLM: {type(e).__name__}")

    try:
        analysis = AIAnalysis.model_validate(_extract_json(raw))
    except ValidationError as e:
        raise LLMError(f"Ответ не прошёл валидацию: {e.error_count()} ошибок", raw)

    return {
        "analysis": analysis,
        "prompt": prompt,
        "raw": raw,
        "model": model,
        "input_tokens": tin,
        "output_tokens": tout,
        "duration_ms": int((time.monotonic() - started) * 1000),
    }