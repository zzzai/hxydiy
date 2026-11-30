"""Constrain the optional model to approved, de-identified source phrases."""

import json
import re

from app.core.config import settings
from app.services.learning_ai import LearningAIError, LearningAIProvider

# Exact clauses preserve negation and avoid sending names, private notes or contact details.
CLAUSES = {
    "今天想安静": "customer_request", "今天想轻一点": "customer_request", "今天水温有点高": "customer_request",
    "力度轻一点": "customer_request", "今天想暖一点": "customer_request", "先问我力度": "customer_request",
    "已经调轻力度": "action", "已经调低水温": "action", "已放慢节奏": "action", "我把力度调轻了": "action",
    "顾客说合适": "response", "顾客说舒服一些": "response", "顾客说还想再轻一点": "response",
    "顾客没有回答": "response", "没有得到回答": "response", "下次也想安静": "customer_request",
}


def provider():
    return LearningAIProvider() if settings.learning_ai_ready else None


def draft(text, ai):
    parts = list(dict.fromkeys(s.strip() for s in re.split(r"[。！？；，、,;！?\n]+", text) if s.strip() in CLAUSES))
    if not ai or not parts:
        return {"available": False, "items": []}
    try:
        reply = ai.chat([
            {"role": "system", "content": "整理已经脱敏的本次短句。只挑原句填入 JSON 的 items 字符串数组，不改写、不推断。"},
            {"role": "user", "content": json.dumps(parts, ensure_ascii=False)},
        ], response_format={"type": "json_object"})
        selected = json.loads(reply.content)["items"]
        if not isinstance(selected, list) or any(not isinstance(x, str) or x not in parts for x in selected):
            raise ValueError
        # Silence or a phrase about next time is never promoted into a confirmed preference.
        return {"available": True, "items": [{"field": CLAUSES[x], "source": x} for x in dict.fromkeys(selected)]}
    except (LearningAIError, ValueError, KeyError, TypeError):
        return {"available": False, "items": []}
