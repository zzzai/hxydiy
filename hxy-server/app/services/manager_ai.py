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
        raise ManagerAIError("MANAGER_AI_DISABLED", "门店 AI 分析暂未启用", 503)
    # Segmentation over the full member portfolio needs a larger reasoning +
    # output budget; the provider counts reasoning tokens in max_tokens, so the
    # default 2600 produced finish_reason=length with empty content in testing.
    timeout = 120.0 if max_tokens >= 6000 else 45.0
    return LearningAIProvider(max_tokens=max_tokens, timeout=timeout)


def _check_quota(staff_id: int) -> None:
    key = (date.today().isoformat(), staff_id)
    if _DAILY_COUNTS.get(key, 0) >= DAILY_LIMIT:
        raise ManagerAIError("MANAGER_AI_DAILY_LIMIT", "今日 AI 分析次数已达上限，请明日再试", 429)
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
        raise ManagerAIError("MANAGER_AI_INVALID_RESPONSE", "AI 返回格式不正确，请重试", 502) from exc
    if not isinstance(data, dict):
        raise ManagerAIError("MANAGER_AI_INVALID_RESPONSE", "AI 返回格式不正确，请重试", 502)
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
                raise ManagerAIError("MANAGER_AI_DISABLED", "门店 AI 分析暂未启用", 503) from error
            last_error = error
            if attempt == 0:
                continue
    raise ManagerAIError("MANAGER_AI_UNAVAILABLE", "AI 服务暂时不可用，请稍后重试", 503) from last_error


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
    key = "m2:" + _hash({"c": context, "h": include_health})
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
            "只输出一个 JSON 对象，不要 markdown。字段必须为："
            "segment（<=20字，AI 智能分层名称，如高余额待激活/复购维护/首次体验/稳定老客/流失预警/暂不联系）、"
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
        "segment": _text(data.get("segment"), 24, "未分层"),
        "summary": _text(data.get("summary"), 260, "AI 未返回摘要，请重试。"),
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
        "provider": "DeepSeek · " + (settings.learning_ai_model or "model"),
        "cached": False,
        "usage": {key: value for key, value in usage.items() if key in ("prompt_tokens", "completion_tokens", "total_tokens")},
        "disclaimer": "AI 仅基于本店数据的服务参考，不是诊断或治疗建议；服务/话术请店长核对后使用。",
    }
    _CACHE[key] = (monotonic(), result)
    return result


def member_segments(db, staff_id: int, store_id: int, refresh: bool = False) -> dict:
    """AI-generated mutually-exclusive member segments + per-segment follow-up strategy.

    The model receives a compact, store-scoped, PII-free member portfolio (no
    phone/name). Server-side validation guarantees every real member is
    accounted for, DNC members are never placed in a contactable segment, and
    every reported count is computed from the validated member ids.
    """
    directory = member_directory(db, store_id)
    items = directory.get("items", [])
    valid_ids = {int(item["id"]) for item in items}
    dnc_ids = {int(item["id"]) for item in items if item.get("do_not_contact")}
    if not items:
        return {
            "store_id": store_id, "headline": "暂无会员可分层", "summary": "本店当前没有可识别的持卡会员，暂不生成分层与跟进策略。",
            "segments": [], "total_members": 0, "assigned_count": 0, "coverage_complete": True, "missing_member_ids": [],
            "next_focus": "", "cautions": ["暂无会员数据，未调用 AI。"], "data_gaps": ["本店会员目录为空"],
            "generated_at": datetime.now(timezone.utc).isoformat(), "provider": "DeepSeek · " + (settings.learning_ai_model or "model"),
            "cached": False, "usage": {}, "disclaimer": "AI 分层与跟进策略仅为经营/服务参考，不写入会员标签、不自动外发或联系顾客。",
        }
    context = {
        "store_scope": "current store only",
        "as_of": directory.get("as_of"),
        "totals": {
            "members": len(items),
            "balance_cents": sum(int(item.get("balance_cents") or 0) for item in items),
            "settled_cents": sum(int(item.get("total_settled_cents") or 0) for item in items),
            "bills": sum(int(item.get("bills") or 0) for item in items),
            "do_not_contact": len(dnc_ids),
            "stage_counts": dict(sorted({label: sum(1 for item in items if item.get("stage_label") == label) for label in {item.get("stage_label") for item in items}}.items())),
        },
        "members": [
            {
                "member_id": item["id"],
                "stage_hint": item.get("stage_label"),
                "cards": [card.get("label") for card in (item.get("cards") or [])],
                "balance_cents": item.get("balance_cents"),
                "settled_cents": item.get("total_settled_cents"),
                "bills": item.get("bills"),
                "visit_days": item.get("visit_days"),
                "latest": item.get("latest") or None,
                "member_type": item.get("member_type"),
                "member_expire_at": item.get("member_expire_at"),
                "do_not_contact": bool(item.get("do_not_contact")),
            }
            for item in items
        ],
    }
    key = "seg2:" + _hash(context)
    cached = _CACHE.get(key)
    if not refresh and cached and monotonic() - cached[0] < _MEMBER_TTL:
        return {**cached[1], "cached": True}
    _check_quota(staff_id)
    messages = [
        {"role": "system", "content": (
            "你是荷小悦的门店会员运营分析助手。只基于用户提供的本店真实数据做“AI 会员智能分层与 AI 跟进策略”，"
            "不做医疗诊断、不编造数据、不承诺疗效、不得泄露或编造姓名/手机号。金额单位分，输出解释时换算为元。"
            "会员分层必须由数据驱动、互斥且覆盖全部会员：把 3-6 个分层放入 segments，每个 member_id 只能出现一次，"
            "必须覆盖所有输入会员；不得按健康风险决定是否跟进，健康检测仅作到店服务参考；do_not_contact=true 的会员必须放进“暂不联系”分层。"
            "跟进策略用于人工参考，不自动联系、不自动发消息、不自动写标签。"
            "只输出一个 JSON 对象，不要 markdown。字段必须为："
            "headline（<=30字）、summary（<=150字，说明本店整体分层判断）、"
            "segments（4-6项，每项含 key（英文snake_case<=32）、name（<=16字的中文分层名）、description（<=60字）、"
            "member_ids（整数数组，会员编号）、priority（high|medium|low）、"
            "follow_up（对象：should_follow_up=建议跟进|先观察|暂不联系、timing<=40字、channel<=50字、approach<=70字、avoid<=70字）、"
            "evidence（<=80字，引用本层真实数据依据））、"
            "cautions（0-2条，每条<=80字）、data_gaps（0-2条，每条<=80字）、next_focus（<=60字，店长/店员下一步先做什么）。"
            "输出务必简洁、完整、JSON 可解析；不要重复解释。"
        )},
        {"role": "user", "content": json.dumps(context, ensure_ascii=False, default=str)},
    ]
    data: dict | None = None
    usage: dict = {}
    for attempt in range(2):
        content, usage = _call(messages, max_tokens=8000)
        try:
            data = _parse_json(content)
            break
        except ManagerAIError:
            if attempt == 1:
                raise
    assert data is not None
    raw_segments = data.get("segments")
    if not isinstance(raw_segments, list):
        raise ManagerAIError("MANAGER_AI_INVALID_RESPONSE", "AI 返回格式不正确，请重试", 502)
    used_keys: set[str] = set()
    assigned: set[int] = set()
    segments: list[dict] = []
    for index, raw in enumerate(raw_segments[:6]):
        if not isinstance(raw, dict):
            continue
        follow = _follow_up(raw.get("follow_up"))
        member_ids: list[int] = []
        raw_ids = raw.get("member_ids")
        if isinstance(raw_ids, list):
            for value in raw_ids:
                if isinstance(value, bool):
                    continue
                try:
                    member_id = int(value)
                except (TypeError, ValueError):
                    continue
                if member_id in valid_ids and member_id not in assigned and member_id not in member_ids:
                    member_ids.append(member_id)
        if follow["should_follow_up"] != "暂不联系":
            member_ids = [member_id for member_id in member_ids if member_id not in dnc_ids]
        if not member_ids:
            continue
        base_key = re.sub(r"[^a-z0-9_]+", "_", str(raw.get("key") or "").lower()).strip("_")[:32] or f"segment_{index + 1}"
        segment_key = base_key
        suffix = 2
        while segment_key in used_keys:
            segment_key = f"{base_key[:28]}_{suffix}"
            suffix += 1
        used_keys.add(segment_key)
        assigned.update(member_ids)
        segments.append({
            "key": segment_key,
            "name": _text(raw.get("name"), 24, f"分层 {index + 1}"),
            "description": _text(raw.get("description"), 160),
            "member_ids": member_ids,
            "count": len(member_ids),
            "priority": raw.get("priority") if raw.get("priority") in ("high", "medium", "low") else "medium",
            "follow_up": follow,
            "evidence": _text(raw.get("evidence"), 220),
        })
    if not segments:
        raise ManagerAIError("MANAGER_AI_INVALID_RESPONSE", "AI 返回的分层没有覆盖到本店会员，请重试", 502)
    # DNC members that the model accidentally put in a contactable segment were
    # removed above; keep them visible in one explicit no-contact segment.
    dnc_unassigned = sorted(dnc_ids - assigned)
    if dnc_unassigned:
        assigned.update(dnc_unassigned)
        segments.append({
            "key": "do_not_contact",
            "name": "暂不联系（DNC）",
            "description": "顾客已要求不再联系；仅保留内部服务记录，不主动触达。",
            "member_ids": dnc_unassigned,
            "count": len(dnc_unassigned),
            "priority": "low",
            "follow_up": _follow_up(None, True),
            "evidence": "本店会员 DNC 标记",
        })
    missing = sorted(valid_ids - assigned)
    if missing:
        segments.append({
            "key": "pending_review",
            "name": "待人工确认",
            "description": "AI 本次未给出明确分层，需人工核对后再决定是否跟进。",
            "member_ids": missing,
            "count": len(missing),
            "priority": "low",
            "follow_up": {
                "should_follow_up": "先观察",
                "timing": "",
                "channel": "",
                "approach": "先核对会员档案与最近消费，不自动触达。",
                "avoid": "未核对前不联系、不推销、不写标签。",
            },
            "evidence": "系统校验发现未分配会员",
        })
    priority_order = {"high": 0, "medium": 1, "low": 2}
    segments.sort(key=lambda row: (priority_order.get(row["priority"], 1), -row["count"]))
    result = {
        "store_id": store_id,
        "headline": _text(data.get("headline"), 60, "AI 会员智能分层"),
        "summary": _text(data.get("summary"), 300),
        "segments": segments,
        "total_members": len(valid_ids),
        "assigned_count": len(assigned),
        "coverage_complete": not missing,
        "missing_member_ids": missing,
        "next_focus": _text(data.get("next_focus"), 140),
        "cautions": _list(data.get("cautions"), 3, 200),
        "data_gaps": _list(data.get("data_gaps"), 3, 180),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "provider": "DeepSeek · " + (settings.learning_ai_model or "model"),
        "cached": False,
        "usage": {key: value for key, value in usage.items() if key in ("prompt_tokens", "completion_tokens", "total_tokens")},
        "disclaimer": "AI 分层与跟进策略仅为经营/服务参考，不写入会员标签、不自动外发或联系顾客；请人工核对后使用；DNC 顾客不联系，报告仅作服务参考、不是诊断。",
    }
    _CACHE[key] = (monotonic(), result)
    return result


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
            "你是荷小悦的门店经营分析助手，只能基于给定真实数据作经营分析与服务建议，不做医疗诊断、不编造数据、不承诺疗效。"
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
        "provider": "DeepSeek · " + (settings.learning_ai_model or "model"),
        "cached": False,
        "usage": {key: value for key, value in usage.items() if key in ("prompt_tokens", "completion_tokens", "total_tokens")},
        "disclaimer": "AI 经营建议基于本店数据与页面实时摘要；请店长核对后决策，不替代财务/医疗专业意见。",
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
        "answer": _text(data.get("answer"), 900, "AI 未返回有效回答，请重试。"),
        "sources": _list(data.get("sources"), 5, 80),
        "cautions": _list(data.get("cautions"), 2, 160),
        "data_gaps": _list(data.get("data_gaps"), 3, 160),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "provider": "DeepSeek · " + (settings.learning_ai_model or "model"),
        "cached": False,
        "usage": {key: value for key, value in usage.items() if key in ("prompt_tokens", "completion_tokens", "total_tokens")},
        "disclaimer": "AI 回答基于本店数据，仅供经营/服务参考；不是医疗诊断，请核对后使用。",
    }
    _CACHE[key] = (monotonic(), result)
    return result
