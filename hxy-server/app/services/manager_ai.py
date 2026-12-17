"""Manager AI analyses over real store data, using the existing server-side AI provider.

All prompts are built server-side from store-scoped data. Member analyses avoid
phone, nickname and raw user identifiers; the prompt itself is treated as
service reference, not medical diagnosis. AI output is validated before use.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timezone
from time import monotonic
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.models import MemberFollowupTask, ServiceFeedback, VisitFeedback
from app.services import member_followups
from app.services.learning_ai import LearningAIError, LearningAIProvider
from app.services.manager_records import (
    ai_member_context,
    member_directory,
    revenue_overview,
    wellness_overview,
)

LOCAL = ZoneInfo("Asia/Shanghai")
_CACHE: dict[str, tuple[float, dict]] = {}
_MEMBER_TTL = 600
_STORE_TTL = 300
_DAILY_COUNTS: dict[tuple[str, int], int] = {}
DAILY_LIMIT = 80


class ManagerAIError(RuntimeError):
    def __init__(self, code: str, message: str, status_code: int = 503):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _provider(max_tokens: int = 1400) -> LearningAIProvider:
    if not settings.learning_ai_ready:
        raise ManagerAIError("MANAGER_AI_DISABLED", "门店分析暂未启用", 503)
    # Segmentation over the full member portfolio needs a larger reasoning +
    # output budget; the provider counts reasoning tokens in max_tokens, so the
    # default 2600 produced finish_reason=length with empty content in testing.
    timeout = 120.0 if max_tokens >= 6000 else 45.0
    return LearningAIProvider(max_tokens=max_tokens, timeout=timeout)


def _check_quota(staff_id: int) -> None:
    key = (date.today().isoformat(), staff_id)
    if _DAILY_COUNTS.get(key, 0) >= DAILY_LIMIT:
        raise ManagerAIError("MANAGER_AI_DAILY_LIMIT", "今日分析次数已达上限，请明日再试", 429)
    _DAILY_COUNTS[key] = _DAILY_COUNTS.get(key, 0) + 1


def _hash(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:24]


def _parse_json(content: str) -> dict:
    text = (content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except Exception as exc:
        raise ManagerAIError("MANAGER_AI_INVALID_RESPONSE", "分析结果格式不正确，请重试", 502) from exc
    if not isinstance(data, dict):
        raise ManagerAIError("MANAGER_AI_INVALID_RESPONSE", "分析结果格式不正确，请重试", 502)
    return data


def _text(value, limit: int, fallback: str = "") -> str:
    if not isinstance(value, str):
        return fallback
    return value.strip()[:limit]


def _list(value, limit: int, item_limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        text = _text(item, item_limit)
        if text and text not in result:
            result.append(text)
        if len(result) >= limit:
            break
    return result


_FOLLOW_UP_VALUES = ("建议跟进", "先观察", "暂不联系")


def _follow_up(value, do_not_contact: bool = False) -> dict:
    """Normalize AI follow-up strategy; DNC always forces no-contact."""
    if do_not_contact:
        return {
            "should_follow_up": "暂不联系",
            "timing": "",
            "channel": "不联系",
            "approach": "",
            "avoid": "顾客已要求不再联系；禁止电话/到店回访，不生成触达话术。",
        }
    data = value if isinstance(value, dict) else {}
    should = data.get("should_follow_up") if data.get("should_follow_up") in _FOLLOW_UP_VALUES else "先观察"
    return {
        "should_follow_up": should,
        "timing": _text(data.get("timing"), 80),
        "channel": _text(data.get("channel"), 100),
        "approach": _text(data.get("approach"), 160),
        "avoid": _text(data.get("avoid"), 160),
    }


def _call(messages: list[dict], *, max_tokens: int = 1400) -> tuple[str, dict]:
    provider = _provider(max_tokens=max_tokens)
    last_error: LearningAIError | None = None
    # The upstream gateway occasionally returns a transient 5xx/timeout for a
    # first store-level request while the immediately following call succeeds
    # (observed in production 2026-12-17). Retry provider errors once; disabled
    # config is never retried, and content parsing/validation is unchanged.
    for attempt in range(2):
        try:
            reply = provider.chat(messages, response_format={"type": "json_object"})
            return reply.content, reply.usage or {}
        except LearningAIError as error:
            if error.code == "LEARNING_AI_DISABLED":
                raise ManagerAIError("MANAGER_AI_DISABLED", "门店分析暂未启用", 503) from error
            last_error = error
            if attempt == 0:
                continue
    raise ManagerAIError("MANAGER_AI_UNAVAILABLE", "分析服务暂时不可用，请稍后重试", 503) from last_error


def _store_signals(db, store_id: int) -> dict:
    directory = member_directory(db, store_id)
    revenue = revenue_overview(db, store_id)
    # wellness is cached by member_records; it only reads the local TCM source.
    try:
        wellness = wellness_overview(db, store_id)
    except Exception:
        wellness = {"available": False, "members_with_reports": 0, "physiques": []}
    feedback_count = db.query(ServiceFeedback).filter(ServiceFeedback.store_id == store_id).count() + db.query(VisitFeedback).filter(VisitFeedback.store_id == store_id).count()
    open_followups = db.query(MemberFollowupTask).filter(MemberFollowupTask.store_id == store_id, MemberFollowupTask.status.not_in(("completed", "cancelled", "stopped"))).count()
    card_counts: dict[str, int] = {}
    for item in directory["items"]:
        for card in item["cards"]:
            label = card["label"]
            card_counts[label] = card_counts.get(label, 0) + 1
    return {
        "store_id": store_id,
        "as_of": datetime.now(timezone.utc).isoformat(),
        "members": {
            "total": directory["total"],
            "card_counts": card_counts,
            "balance_cents_total": sum(item["balance_cents"] for item in directory["items"]),
            "consumption_cents_total": sum(item["total_settled_cents"] for item in directory["items"]),
            "do_not_contact": sum(1 for item in directory["items"] if item["do_not_contact"]),
            "stage_counts": {label: sum(1 for item in directory["items"] if item["stage_label"] == label)
                             for label in sorted({item["stage_label"] for item in directory["items"]})},
            "recent_members": [
                {"member_ref": f"会员{item['id']}", "cards": [c["label"] for c in item["cards"]],
                 "balance_cents": item["balance_cents"], "consumption_cents": item["total_settled_cents"],
                 "visit_days": item["visit_days"], "stage": item["stage_label"],
                 "latest": item["latest"], "do_not_contact": item["do_not_contact"]}
                for item in directory["items"][:16]
            ],
        },
        "revenue_30d": {
            "settled_cents": revenue["last_30_days"]["settled_cents"],
            "bills": revenue["last_30_days"]["bills"],
            "members": revenue["last_30_days"]["members"],
            "avg_cents": revenue["last_30_days"]["avg_cents"],
            "projects": revenue["projects"][:8],
            "source": revenue["source"],
            "note": revenue["note"],
        },
        "wellness": {
            "available": wellness.get("available"),
            "members_with_reports": wellness.get("members_with_reports"),
            "members_total": wellness.get("members_total"),
            "physiques": wellness.get("physiques", [])[:9],
            "risks": wellness.get("risks", [])[:16],
            "risk_note": wellness.get("risk_note"),
            "vitals": wellness.get("vitals", {}),
            "note": "当前检测来源返回 9 项体质倾向、按报告返回的 13/14 项风险（risk_estimate，原值：正常/轻风险/中风险/重风险）与生命体征；缺项不补造。",
        },
        "feedback_count": feedback_count,
        "open_followups": open_followups,
    }


def member_analysis(db, staff_id: int, store_id: int, member_id: int, include_health: bool = True) -> dict:
    context = ai_member_context(db, store_id, member_id)
    if context is None:
        raise ManagerAIError("MEMBER_NOT_FOUND", "本店没有该会员的完整档案", 404)
    if not include_health:
        context = {**context, "tcm_latest": []}
    directory = member_directory(db, store_id)
    _, rule_member_map = _rule_segments(directory)
    rule_segment = (rule_member_map.get(int(member_id)) or {}).get("segment_name") or "待人工确认"
    context = {**context, "rule_segment": rule_segment}
    key = "m3:" + _hash({"c": context, "h": include_health})
    cached = _CACHE.get(key)
    if cached and monotonic() - cached[0] < _MEMBER_TTL:
        return {**cached[1], "cached": True}
    _check_quota(staff_id)
    messages = [
        {"role": "system", "content": (
            "你是荷小悦门店的服务分析助手，只能基于用户提供的门店真实数据做非医疗、非诊断的服务参考。"
            "严禁做疾病诊断、禁止处方/治疗/疗效承诺、禁止编造数据；健康相关内容只按检测数据的服务参考表述。"
            "检测报告可能返回 13 或 14 项风险（risk_estimate，含正常/轻风险/中风险/重风险），只能引用实际返回的项，不补造缺失项。"
            "金额单位是分，输出分析时换算为元。若顾客要求不再联系，只能建议不联系。"
            f"会员分层已由本店会员规则判定为「{rule_segment}」，不要更改或重新命名分层，也不要输出 segment 字段。"
            "输出中不要出现 AI、模型、DeepSeek、生成等字样，使用门店经营/服务语言。"
            "只输出一个 JSON 对象，不要 markdown。字段必须为："
            "summary（<=180字，会员概况与关键变化）、priority（high|medium|low）、"
            "reasons（2-4条，基于数据的依据）、next_action（<=120字，一个具体建议）、"
            "suggested_services（1-3条到店服务参考，不是医疗建议；无依据可为空数组）、"
            "followup_script（<=160字，若可联系则给一句自然、不推高客单的参考话术；不可联系则为空字符串）、"
            "follow_up（对象，必须含 should_follow_up：建议跟进|先观察|暂不联系、timing<=60字、channel<=80字、approach<=120字、avoid<=120字；"
            "是否跟进先看到店间隔、余额/权益、会员阶段与联系授权，报告仅作到店服务参考，不决定是否跟进；若顾客要求不再联系则必须为暂不联系）、"
            "cautions（1-3条风险/数据边界）、data_gaps（0-3条数据缺口）。"
        )},
        {"role": "user", "content": json.dumps(context, ensure_ascii=False, default=str)},
    ]
    data: dict | None = None
    usage: dict = {}
    for attempt in range(2):
        # Provider reasoning tokens count toward max_tokens; with the strategy
        # fields added, 2200 truncated after ~5000 reasoning tokens (empty/short
        # content, finish_reason=length). 8000 covers reasoning + full JSON.
        content, usage = _call(messages, max_tokens=8000)
        try:
            data = _parse_json(content)
            break
        except ManagerAIError:
            if attempt == 1:
                raise
    assert data is not None
    priority = data.get("priority") if data.get("priority") in ("high", "medium", "low") else "medium"
    result = {
        "member_id": member_id,
        "segment": rule_segment,
        "summary": _text(data.get("summary"), 260, "分析未返回摘要，请重试。"),
        "priority": priority,
        "priority_label": {"high": "优先跟进", "medium": "可安排跟进", "low": "常规观察"}[priority],
        "reasons": _list(data.get("reasons"), 4, 160),
        "next_action": _text(data.get("next_action"), 180),
        "suggested_services": _list(data.get("suggested_services"), 3, 100),
        "followup_script": _text(data.get("followup_script"), 240) if not context.get("do_not_contact") else "",
        "follow_up": _follow_up(data.get("follow_up"), bool(context.get("do_not_contact"))),
        "cautions": _list(data.get("cautions"), 3, 180),
        "data_gaps": _list(data.get("data_gaps"), 3, 160),
        "include_health": bool(include_health and context.get("tcm_latest")),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "provider": "门店经营分析",
        "cached": False,
        "usage": {key: value for key, value in usage.items() if key in ("prompt_tokens", "completion_tokens", "total_tokens")},
        "disclaimer": "基于本店数据的服务参考，不是诊断或治疗建议；服务/话术请店长核对后使用。",
    }
    _CACHE[key] = (monotonic(), result)
    return result


_SEGMENT_META: dict[str, dict] = {
    "high_balance_dormant": {
        "name": "高余额未到店", "priority": "high", "should": "建议跟进",
        "description": "储值余额较高但尚未到店，需优先核实卡权益并邀约体验。",
        "follow_up": {"timing": "本周内优先", "channel": "电话或企微（先确认联系意愿）",
                      "approach": "核实卡内权益与使用方式，邀约首次到店体验并记录顾客偏好。",
                      "avoid": "不假设已到店，不直接推销新卡或高客单套餐。"},
    },
    "core_repeat": {
        "name": "核心复购", "priority": "high", "should": "建议跟进",
        "description": "多次到店、消费稳定，重点维护体验与复购节奏。",
        "follow_up": {"timing": "到店后 7–14 天", "channel": "电话或企微（先确认联系意愿）",
                      "approach": "感谢复购，确认本次体验与下次时间，延续已认可的项目。",
                      "avoid": "不频繁打扰，不承诺疗效，不用健康风险推销。"},
    },
    "first_visit_recent": {
        "name": "首访高潜", "priority": "medium", "should": "建议跟进",
        "description": "首访后 14 天内，适合做体验回访与二次到店邀约。",
        "follow_up": {"timing": "首访后 7–14 天", "channel": "电话或企微（先确认联系意愿）",
                      "approach": "回访首访体验，按需预约二次到店，延续已验证的项目。",
                      "avoid": "不推高客单，不做疗效承诺，不推销未体验项目。"},
    },
    "annual_unused": {
        "name": "年卡未激活", "priority": "medium", "should": "建议跟进",
        "description": "持有年卡但尚未到店使用，需说明预约方式与卡权益。",
        "follow_up": {"timing": "本周内", "channel": "电话或企微（先确认是否方便）",
                      "approach": "说明年卡使用方式与预约入口，了解未到店原因并邀约体验。",
                      "avoid": "不催核销，不假定顾客已知权益，不频繁打扰。"},
    },
    "first_visit_dormant": {
        "name": "首访待唤醒", "priority": "medium", "should": "建议跟进",
        "description": "首访已超过 14 天，适合轻回访了解未复购原因。",
        "follow_up": {"timing": "本周内一次轻回访", "channel": "电话或企微（先确认联系意愿）",
                      "approach": "了解首访后未再来的原因，按需提供预约帮助，不施压。",
                      "avoid": "不连续追问，不推套餐，不把未复购直接当流失结论。"},
    },
    "low_balance_card_only": {
        "name": "小额余额待激活", "priority": "low", "should": "先观察",
        "description": "小额储值且未到店，先低打扰观察，不急于推高客单。",
        "follow_up": {"timing": "暂不主动联系，先核对", "channel": "门店内部核对；顾客主动到店再沟通",
                      "approach": "核实卡状态与联系授权，确有需要再做低打扰触达。",
                      "avoid": "不优先占用回访人力，不推高客单，不群发。"},
    },
    "pending_review": {
        "name": "待人工确认", "priority": "low", "should": "先观察",
        "description": "暂未匹配明确分层，需人工核对后再决定是否跟进。",
        "follow_up": {"timing": "先核对资料", "channel": "暂不主动联系", "approach": "核对会员卡与最近消费后再决定。",
                      "avoid": "未核对前不联系、不推销、不写标签。"},
    },
    "do_not_contact": {
        "name": "暂不联系", "priority": "low", "should": "暂不联系",
        "description": "顾客已要求不再联系；仅保留内部服务记录，不主动触达。",
        "follow_up": {"timing": "", "channel": "不联系", "approach": "",
                      "avoid": "顾客已要求不再联系；禁止电话/到店回访，不生成触达话术。"},
    },
}
_SEGMENT_ORDER = ["high_balance_dormant", "core_repeat", "first_visit_recent", "annual_unused",
                  "first_visit_dormant", "low_balance_card_only", "pending_review", "do_not_contact"]


def _yuan(cents) -> str:
    return f"¥{int(cents or 0) / 100:,.2f}"


def _day_value(value):
    if not value:
        return None
    try:
        text = str(value)[:10]
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        try:
            return datetime.fromisoformat(str(value)).astimezone(LOCAL).date()
        except (TypeError, ValueError):
            return None


def _member_metrics(item: dict, today) -> dict:
    cards = item.get("cards") or []
    latest_day = _day_value(item.get("latest"))
    return {
        "id": int(item["id"]),
        "member": item.get("member") or f"顾客 {item['id']}",
        "stage": item.get("stage") or "",
        "stage_label": item.get("stage_label") or "",
        "bills": int(item.get("bills") or 0),
        "visit_days": int(item.get("visit_days") or 0),
        "balance_cents": int(item.get("balance_cents") or 0),
        "settled_cents": int(item.get("total_settled_cents") or 0),
        "latest": str(item.get("latest"))[:10] if item.get("latest") else None,
        "recency_days": max(0, (today - latest_day).days) if latest_day else None,
        "has_annual": any(card.get("card_type") == "annual" for card in cards),
        "has_stored": any(card.get("card_type") == "stored" for card in cards),
        "do_not_contact": bool(item.get("do_not_contact")),
    }


def _classify_member(metrics: dict) -> str:
    """RFM-style, stable, explainable priority rules (health data never used)."""
    if metrics["do_not_contact"]:
        return "do_not_contact"
    if metrics["visit_days"] >= 2 or metrics["stage"] == "returning":
        return "core_repeat"
    if metrics["bills"] == 0 and metrics["balance_cents"] >= 100000:
        return "high_balance_dormant"
    if metrics["stage"] == "first_visible" or (metrics["bills"] >= 1 and metrics["visit_days"] == 1):
        recency = metrics["recency_days"]
        return "first_visit_recent" if recency is not None and recency <= 14 else "first_visit_dormant"
    if metrics["bills"] == 0 and metrics["has_annual"] and metrics["balance_cents"] == 0:
        return "annual_unused"
    if metrics["bills"] == 0 and metrics["balance_cents"] > 0:
        return "low_balance_card_only"
    return "pending_review"


def _range_text(values: list) -> str:
    values = [value for value in values if value is not None]
    if not values:
        return "—"
    low, high = min(values), max(values)
    return f"{low}" if low == high else f"{low}–{high}"


def _segment_evidence(key: str, rows: list[dict]) -> str:
    count = len(rows)
    balance = sum(row["balance_cents"] for row in rows)
    settled = sum(row["settled_cents"] for row in rows)
    max_balance = max((row["balance_cents"] for row in rows), default=0)
    recency = _range_text([row["recency_days"] for row in rows])
    latest = max((row["latest"] for row in rows if row["latest"]), default=None)
    if key == "high_balance_dormant":
        return f"{count} 位；卡内余额合计 {_yuan(balance)}；均为 0 到店、0 消费；最高余额 {_yuan(max_balance)}"
    if key == "core_repeat":
        return f"{count} 位；累计消费 {_yuan(settled)}；最近到店 {latest or '—'}；到店天数合计 {sum(row['visit_days'] for row in rows)} 天"
    if key == "first_visit_recent":
        return f"{count} 位；首访距今 {recency} 天；累计消费 {_yuan(settled)}；卡内余额 {_yuan(balance)}"
    if key == "annual_unused":
        return f"{count} 位年卡会员；0 到店、0 消费；年卡尚未使用"
    if key == "first_visit_dormant":
        return f"{count} 位；首访距今 {recency} 天；累计消费 {_yuan(settled)}；卡内余额 {_yuan(balance)}"
    if key == "low_balance_card_only":
        balances = [row["balance_cents"] for row in rows]
        return f"{count} 位；余额合计 {_yuan(balance)}（单卡 {_yuan(min(balances))}–{_yuan(max(balances))}）；均 0 到店、0 消费"
    if key == "do_not_contact":
        return f"{count} 位；顾客已要求不再联系"
    return f"{count} 位；暂未匹配明确规则，需人工核对"


def _rule_segments(directory: dict) -> tuple[list[dict], dict[int, dict]]:
    """Return deterministic, mutually-exclusive segments and a member_id -> info map."""
    today = datetime.now(LOCAL).date()
    groups: dict[str, list[dict]] = {key: [] for key in _SEGMENT_ORDER}
    member_map: dict[int, dict] = {}
    for item in directory.get("items", []):
        metrics = _member_metrics(item, today)
        key = _classify_member(metrics)
        metrics["segment_key"] = key
        metrics["segment_name"] = _SEGMENT_META[key]["name"]
        groups[key].append(metrics)
        member_map[metrics["id"]] = metrics
    segments: list[dict] = []
    for key in _SEGMENT_ORDER:
        rows = groups[key]
        if not rows:
            continue
        meta = _SEGMENT_META[key]
        segments.append({
            "key": key,
            "name": meta["name"],
            "description": meta["description"],
            "member_ids": [row["id"] for row in rows],
            "count": len(rows),
            "priority": meta["priority"],
            "follow_up": {"should_follow_up": meta["should"], **meta["follow_up"]},
            "evidence": _segment_evidence(key, rows),
            "_metrics": {
                "count": len(rows),
                "balance_cents": sum(row["balance_cents"] for row in rows),
                "settled_cents": sum(row["settled_cents"] for row in rows),
                "bills": sum(row["bills"] for row in rows),
                "visit_days": sum(row["visit_days"] for row in rows),
                "max_balance_cents": max((row["balance_cents"] for row in rows), default=0),
                "recency_min": min((row["recency_days"] for row in rows if row["recency_days"] is not None), default=None),
                "recency_max": max((row["recency_days"] for row in rows if row["recency_days"] is not None), default=None),
            },
        })
    return segments, member_map


def _default_next_focus(segments: list[dict]) -> str:
    for segment in segments:
        if segment["follow_up"]["should_follow_up"] == "建议跟进" and segment["priority"] == "high":
            return f"先处理「{segment['name']}」{segment['count']} 位：{segment['follow_up']['timing']}，{segment['follow_up']['approach']}"
    for segment in segments:
        if segment["follow_up"]["should_follow_up"] == "建议跟进":
            return f"先处理「{segment['name']}」{segment['count']} 位：{segment['follow_up']['timing']}"
    return "先核对会员卡状态与联系授权，再决定是否安排回访。"


def member_segments(db, staff_id: int, store_id: int, refresh: bool = False) -> dict:
    """Rules-first member segmentation with optional assisted strategy wording.

    RFM-style visit frequency/recency, stored balance, annual-card state and
    lifecycle decide the mutually-exclusive groups, priorities and whether to
    follow up. The model may only polish descriptions and timing/channel/approach
    /avoid wording per fixed segment; it cannot add/remove members, rename a
    segment or change priority/should_follow_up. If the strategy call is
    unavailable the deterministic rule result is returned without error.
    """
    directory = member_directory(db, store_id)
    items = directory.get("items", [])
    segments, member_map = _rule_segments(directory)
    valid_ids = set(member_map)
    total = len(items)
    if not segments:
        return {
            "store_id": store_id, "headline": "暂无会员可分层", "summary": "本店当前没有可识别的持卡会员，暂不生成分层与跟进策略。",
            "segments": [], "total_members": 0, "assigned_count": 0, "coverage_complete": True, "missing_member_ids": [],
            "next_focus": "", "cautions": ["暂无会员数据。"], "data_gaps": ["本店会员目录为空"],
            "generated_at": datetime.now(timezone.utc).isoformat(), "provider": "规则分层", "cached": False,
            "strategy_enhanced": False, "usage": {}, "method": "rules_first_priority",
            "disclaimer": "会员分层由本店会员数据规则判定；跟进策略仅为经营/服务参考，不写入会员标签、不自动外发或联系顾客。",
        }
    assigned = [member_id for segment in segments for member_id in segment["member_ids"]]
    missing = sorted(valid_ids - set(assigned))
    context = {
        "store_scope": "current store only", "as_of": directory.get("as_of"),
        "totals": {"members": total, "balance_cents": sum(row["balance_cents"] for row in member_map.values()),
                   "settled_cents": sum(row["settled_cents"] for row in member_map.values()),
                   "bills": sum(row["bills"] for row in member_map.values()),
                   "do_not_contact": sum(1 for row in member_map.values() if row["do_not_contact"])},
        "segments": [{key: value for key, value in segment.items() if key != "_metrics"}
                     | {"metrics": segment["_metrics"]} for segment in segments],
    }
    key_hash = "seg3:" + _hash(context)
    cached = _CACHE.get(key_hash)
    if not refresh and cached and monotonic() - cached[0] < (60 if not cached[1].get("strategy_enhanced") else _MEMBER_TTL):
        return {**cached[1], "cached": True}

    base_result = {
        "store_id": store_id,
        "headline": f"本店 {total} 位会员，按 {len(segments)} 类分层推进跟进",
        "summary": f"共 {total} 位会员：建议跟进 {sum(1 for s in segments if s['follow_up']['should_follow_up'] == '建议跟进' for _ in s['member_ids'])} 位、先观察 {sum(1 for s in segments if s['follow_up']['should_follow_up'] == '先观察' for _ in s['member_ids'])} 位。分层规则覆盖全部会员，可点开每层查看成员与跟进策略。",
        "segments": [{**{k: v for k, v in segment.items() if k != "_metrics"}, "follow_up": dict(segment["follow_up"])} for segment in segments],
        "total_members": total, "assigned_count": len(assigned), "coverage_complete": not missing,
        "missing_member_ids": missing, "next_focus": _default_next_focus(segments),
        "cautions": ["会员分层由储值余额、到店、消费与卡类型等本店数据按规则判定；健康报告仅作到店服务参考，不参与分层，也不决定是否跟进。"],
        "data_gaps": [], "generated_at": datetime.now(timezone.utc).isoformat(), "provider": "规则分层",
        "cached": False, "strategy_enhanced": False, "usage": {}, "method": "rules_first_priority",
        "disclaimer": "会员分层由本店会员数据规则判定；跟进策略仅为经营/服务参考，不写入会员标签、不自动外发或联系顾客；请人工核对后使用。",
    }
    try:
        _check_quota(staff_id)
        messages = [
            {"role": "system", "content": (
                "你是荷小悦门店的会员经营分析助手。下面给出已按规则判定好的互斥会员分层（人数、成员、优先级、是否跟进、分层依据均已固定）。"
                "你只能润色每层的经营含义与跟进时机/渠道/做法/不要做，并提炼门店 headline、summary、本周优先动作；"
                "绝对不得更改分层名称、成员、人数、优先级、是否跟进或分层依据，不得新增/删除分层；"
                "不得使用健康或体质风险决定分层/跟进，不得编造数据、承诺疗效；DNC 层保持暂不联系。"
                "输出中不要出现 AI、模型、DeepSeek、生成等字样，用门店经营语言。金额单位为分，输出时换算为元。"
                "只输出一个 JSON 对象，不要 markdown。字段必须为："
                "headline（<=30字）、summary（<=140字）、next_focus（<=70字）、"
                "segments（与输入 key 一一对应的数组，每项含 key、description<=60字、"
                "follow_up（timing<=40字、channel<=50字、approach<=70字、avoid<=70字））、"
                "cautions（0-2条，每条<=80字）、data_gaps（0-2条，每条<=80字）。"
            )},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False, default=str)},
        ]
        data = None
        usage: dict = {}
        for attempt in range(2):
            try:
                content, usage = _call(messages, max_tokens=3000)
                data = _parse_json(content)
                break
            except ManagerAIError:
                if attempt == 1:
                    raise
        assert data is not None
        ai_segments = data.get("segments") if isinstance(data.get("segments"), list) else []
        ai_by_key = {str(row.get("key")): row for row in ai_segments if isinstance(row, dict)}
        for segment in base_result["segments"]:
            row = ai_by_key.get(segment["key"])
            if not isinstance(row, dict):
                continue
            description = _text(row.get("description"), 120)
            if description:
                segment["description"] = description
            follow = row.get("follow_up") if isinstance(row.get("follow_up"), dict) else None
            if follow and segment["key"] != "do_not_contact":
                for field, limit in (("timing", 80), ("channel", 100), ("approach", 160), ("avoid", 160)):
                    text = _text(follow.get(field), limit)
                    if text:
                        segment["follow_up"][field] = text
        base_result["headline"] = _text(data.get("headline"), 60, base_result["headline"])
        base_result["summary"] = _text(data.get("summary"), 300, base_result["summary"])
        base_result["next_focus"] = _text(data.get("next_focus"), 140, base_result["next_focus"])
        base_result["cautions"] = _list(data.get("cautions"), 2, 160) or base_result["cautions"]
        base_result["data_gaps"] = _list(data.get("data_gaps"), 2, 160)
        base_result["strategy_enhanced"] = True
        base_result["provider"] = "规则分层 · 经营策略辅助"
        base_result["usage"] = {key: value for key, value in usage.items() if key in ("prompt_tokens", "completion_tokens", "total_tokens")}
    except ManagerAIError:
        # Rules remain fully usable when the wording service is unavailable/quota-limited.
        base_result["strategy_enhanced"] = False
        base_result["provider"] = "规则分层"
    _CACHE[key_hash] = (monotonic(), base_result)
    return base_result


def store_advice(db, staff_id: int, store_id: int, signals: dict | None = None, refresh: bool = False) -> dict:
    context = _store_signals(db, store_id)
    if isinstance(signals, dict):
        context = {**context, "live_page_signals": signals}
    key = "s:" + _hash(context)
    cached = _CACHE.get(key)
    if not refresh and cached and monotonic() - cached[0] < _STORE_TTL:
        return {**cached[1], "cached": True}
    _check_quota(staff_id)
    messages = [
        {"role": "system", "content": (
            "你是荷小悦的门店经营分析助手，只能基于给定真实数据作经营分析与服务建议，不做医疗诊断、不编造数据、不承诺疗效。输出中不要出现 AI、模型、DeepSeek、生成等字样，使用门店经营语言。"
            "不得泄露或编造会员手机号/姓名；用会员编号称呼。金额单位分，输出时换算元。"
            "检测来源返回 9 项体质倾向、按报告返回的 13/14 项风险（risk_estimate）与生命体征；只能使用实际返回项，缺项不补造。"
            "只输出一个 JSON 对象，不要 markdown。字段必须为："
            "headline（<=40字，今日/近期最值得关注的结论）、summary（<=220字）、"
            "findings（2-5条，带数据依据的发现）、actions（2-5条，可执行且负责到人的建议）、"
            "cautions（1-3条边界/风险）、data_gaps（0-3条数据缺口）。"
        )},
        {"role": "user", "content": json.dumps(context, ensure_ascii=False, default=str)},
    ]
    # Store-level answers cover more findings/actions; the provider's reasoning
    # tokens count toward max_tokens, so allow enough room for a complete JSON
    # object (1400 truncated mid-JSON in production acceptance).
    content, usage = _call(messages, max_tokens=3200)
    data = _parse_json(content)
    result = {
        "headline": _text(data.get("headline"), 60, "门店经营建议"),
        "summary": _text(data.get("summary"), 300),
        "findings": _list(data.get("findings"), 5, 220),
        "actions": _list(data.get("actions"), 5, 220),
        "cautions": _list(data.get("cautions"), 3, 200),
        "data_gaps": _list(data.get("data_gaps"), 3, 180),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "provider": "门店经营建议",
        "cached": False,
        "usage": {key: value for key, value in usage.items() if key in ("prompt_tokens", "completion_tokens", "total_tokens")},
        "disclaimer": "经营建议基于本店数据与页面实时摘要；请店长核对后决策，不替代财务/医疗专业意见。",
    }
    _CACHE[key] = (monotonic(), result)
    return result


def ask(db, staff_id: int, store_id: int, question: str, signals: dict | None = None) -> dict:
    question = (question or "").strip()
    if not question or len(question) > 300:
        raise ManagerAIError("QUESTION_INVALID", "请输入 1–300 字的问题", 422)
    context = _store_signals(db, store_id)
    if isinstance(signals, dict):
        context = {**context, "live_page_signals": signals}
    key = "q:" + _hash({"q": question, "c": context})
    cached = _CACHE.get(key)
    if cached and monotonic() - cached[0] < _STORE_TTL:
        return {**cached[1], "cached": True}
    _check_quota(staff_id)
    messages = [
        {"role": "system", "content": (
            "你是荷小悦店长端的经营与服务分析助手，只能回答门店数据相关的问题。"
            "基于提供的本店真实数据回答；数据不足就明确说缺什么，不编造。"
            "不做医疗诊断、不给处方/疗效承诺；不泄露/不编造手机号或姓名，统一用“会员编号”称呼。"
            "金额单位分，请换算为元。回答简洁、可执行、用中文。"
            "只输出一个 JSON 对象，不要 markdown。字段：answer（<=600字）、"
            "sources（1-5条数据来源名称）、cautions（0-2条边界）、data_gaps（0-3条数据缺口）。"
        )},
        {"role": "user", "content": json.dumps({"question": question, "store_context": context}, ensure_ascii=False, default=str)},
    ]
    # Q&A carries the live-page signals plus the store context; give the model
    # enough completion budget so reasoning + the full JSON answer are not cut off.
    content, usage = _call(messages, max_tokens=3200)
    data = _parse_json(content)
    result = {
        "question": question,
        "answer": _text(data.get("answer"), 900, "分析未返回有效回答，请重试。"),
        "sources": _list(data.get("sources"), 5, 80),
        "cautions": _list(data.get("cautions"), 2, 160),
        "data_gaps": _list(data.get("data_gaps"), 3, 160),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "provider": "门店问答",
        "cached": False,
        "usage": {key: value for key, value in usage.items() if key in ("prompt_tokens", "completion_tokens", "total_tokens")},
        "disclaimer": "回答基于本店数据，仅供经营/服务参考；不是医疗诊断，请核对后使用。",
    }
    _CACHE[key] = (monotonic(), result)
    return result
