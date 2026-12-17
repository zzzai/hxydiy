"""Manager-authorized complete store records (store-scoped, read-only).

The product owner explicitly authorized store managers to view all store data
on 2026-12-17. Access is still strictly limited to the manager's own store from
the authenticated staff session, never a request parameter. Sensitive report
reads are audited by the API layer.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from time import monotonic
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select

from app.core.config import settings
from app.models import (
    CustomerProfileCurrent,
    CustomerProfileRecord,
    MembershipBalanceSnapshot,
    MembershipBenefitGrant,
    MembershipCard,
    MembershipConsumptionBill,
    MembershipConsumptionLine,
    MemberFollowupEvent,
    MemberFollowupTask,
    Recharge,
    SelectionSession,
    ServiceFeedback,
    User,
    VisitFeedback,
)
from app.services import member_followups
from app.services.manager_member_insights import member_insights
from app.services.tcm_reports import read_report_source

LOCAL = ZoneInfo("Asia/Shanghai")
UTC = timezone.utc
CARD_TYPE = {"annual": "年卡", "stored": "储值卡"}
CARD_STATUS = {"active": "有效", "expired": "已到期", "paused": "已暂停", "cancelled": "已取消"}
STAGE = {"returning": "回头客", "first_visible": "首次到店", "card_only": "仅持卡", "unavailable": "数据待核对"}
STRATEGY = {"observe": "观察", "second_visit": "二次到店", "service_first": "服务优先"}

# TCM source is a local read-only service; a short cache avoids 33 member lookups
# on every dashboard open. It is never a source of truth for writes.
_TCM_CACHE: dict[int, tuple[float, dict]] = {}
_TCM_TTL_SECONDS = 180


def utcnow() -> datetime:
    return datetime.now(UTC)


def _local_day(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(LOCAL).date().isoformat()


def _dt(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def mask_phone(phone: str | None) -> str:
    value = (phone or "").strip()
    if len(value) < 7:
        return "未登记"
    return value[:3] + "****" + value[-4:]


def _store_cardholders(db, store_id: int) -> list[int]:
    return sorted(set(db.scalars(select(MembershipCard.user_id).where(MembershipCard.store_id == store_id))))


def _member_cards(db, store_id: int, user_id: int) -> list[MembershipCard]:
    return list(db.scalars(select(MembershipCard).where(
        MembershipCard.store_id == store_id, MembershipCard.user_id == user_id,
    ).order_by(MembershipCard.id)))


def _require_member(db, store_id: int, user_id: int):
    user = db.get(User, user_id)
    if user is None or not _member_cards(db, store_id, user_id):
        return None, None
    return user, _member_cards(db, store_id, user_id)


def _valid_bills(db, store_id: int, user_id: int | None = None) -> list[MembershipConsumptionBill]:
    query = select(MembershipConsumptionBill).where(
        MembershipConsumptionBill.store_id == store_id,
        MembershipConsumptionBill.source == settings.member_source,
        MembershipConsumptionBill.bill_type == "service",
        MembershipConsumptionBill.bill_status == "normal_settled",
        MembershipConsumptionBill.currency == "CNY",
        MembershipConsumptionBill.refund_status.not_in(("refunded", "void")),
        MembershipConsumptionBill.attribution_status == "owned",
    )
    if user_id is not None:
        query = query.where(MembershipConsumptionBill.user_id == user_id)
    rows = list(db.scalars(query.order_by(MembershipConsumptionBill.occurred_at.desc(), MembershipConsumptionBill.id.desc())))
    # Source sync can hold multiple versions of one bill; show/aggregate only the newest version.
    seen: set[str] = set()
    result = []
    for row in rows:
        if row.source_bill_no in seen:
            continue
        seen.add(row.source_bill_no)
        result.append(row)
    return result


def _lines_by_bill(db, bill_ids: list[int]) -> dict[int, list[MembershipConsumptionLine]]:
    result: dict[int, list[MembershipConsumptionLine]] = defaultdict(list)
    if not bill_ids:
        return result
    for start in range(0, len(bill_ids), 400):
        for line in db.scalars(select(MembershipConsumptionLine).where(
            MembershipConsumptionLine.bill_id.in_(bill_ids[start:start + 400]),
        ).order_by(MembershipConsumptionLine.bill_id, MembershipConsumptionLine.line_order, MembershipConsumptionLine.id)):
            result[line.bill_id].append(line)
    return result


def _bill_view(bill: MembershipConsumptionBill, lines: list[MembershipConsumptionLine]) -> dict:
    return {
        "id": bill.id,
        "occurred_at": _dt(bill.occurred_at),
        "settled_at": _dt(bill.settled_at),
        "settled_cents": bill.settled_total_cents,
        "store_price_cents": bill.store_price_total_cents,
        "projects": [
            {
                "name": line.description,
                "quantity": float(line.quantity) if line.quantity is not None else None,
                "settled_cents": line.settled_cents,
            }
            for line in lines
        ],
        "payment": {
            "principal_cents": bill.card_principal_debit_cents,
            "bonus_cents": bill.card_bonus_debit_cents,
            "cash_cents": bill.cash_payment_cents,
            "coupon_cents": bill.coupon_payment_cents,
            "discount_cents": bill.price_plan_discount_cents,
            "other_cents": bill.other_payment_cents,
        },
        "refund_status": bill.refund_status,
        "source": bill.source,
    }


def _cards_view(db, cards: list[MembershipCard]) -> list[dict]:
    snapshots: dict[int, MembershipBalanceSnapshot] = {}
    if cards:
        for snap in db.scalars(select(MembershipBalanceSnapshot).where(
            MembershipBalanceSnapshot.card_id.in_([card.id for card in cards]),
        ).order_by(MembershipBalanceSnapshot.observed_at.desc(), MembershipBalanceSnapshot.id.desc())):
            snapshots.setdefault(snap.card_id, snap)
    return [
        {
            "id": card.id,
            "card_type": card.card_type,
            "card_type_label": CARD_TYPE.get(card.card_type, card.card_type),
            "status": card.status,
            "status_label": CARD_STATUS.get(card.status, card.status),
            "started_at": _dt(card.started_at),
            "expires_at": _dt(card.expires_at),
            "balance_cents": card.balance_cents,
            "observed_at": _dt(card.observed_at),
            "snapshot": {
                "observed_at": _dt(snapshots[card.id].observed_at),
                "principal_cents": snapshots[card.id].principal_cents,
                "bonus_cents": snapshots[card.id].bonus_cents,
                "total_cents": snapshots[card.id].total_cents,
            } if card.id in snapshots else None,
        }
        for card in cards
    ]


def member_directory(db, store_id: int, at: datetime | None = None) -> dict:
    """All cardholders of the manager's store with cards/balance/consumption."""
    at = at or utcnow()
    ids = _store_cardholders(db, store_id)
    if not ids:
        return {"store_id": store_id, "as_of": at, "total": 0, "items": []}
    users = {user.id: user for user in db.scalars(select(User).where(User.id.in_(ids)))}
    insight = member_insights(db, store_id, at, 0, 200)
    insight_map = {item["id"]: item for item in insight.get("items", [])}
    cards_by_user: dict[int, list[MembershipCard]] = defaultdict(list)
    for card in db.scalars(select(MembershipCard).where(MembershipCard.store_id == store_id, MembershipCard.user_id.in_(ids))):
        cards_by_user[card.user_id].append(card)
    stopped = set(db.scalars(select(MemberFollowupEvent.customer_id).where(
        MemberFollowupEvent.store_id == store_id, MemberFollowupEvent.kind == "do_not_contact")))
    bills = _valid_bills(db, store_id)
    member_id_set = set(ids)
    totals: dict[int, dict] = defaultdict(lambda: {"settled_cents": 0, "bills": 0, "days": set(), "last": None})
    for bill in bills:
        if bill.user_id not in member_id_set:
            continue
        item = totals[bill.user_id]
        item["settled_cents"] += int(bill.settled_total_cents or 0)
        item["bills"] += 1
        day = _local_day(bill.occurred_at)
        if day:
            item["days"].add(day)
            if item["last"] is None or day > item["last"]:
                item["last"] = day
    items = []
    for user_id in ids:
        user = users.get(user_id)
        if user is None:
            continue
        cards = cards_by_user.get(user_id, [])
        ins = insight_map.get(user_id, {})
        balance = sum(int(card.balance_cents or 0) for card in cards)
        total = totals.get(user_id, {"settled_cents": 0, "bills": 0, "days": set(), "last": None})
        items.append({
            "id": user_id,
            "member": member_followups.member_label(user),
            "phone": user.phone or "",
            "phone_masked": mask_phone(user.phone),
            "is_member": user.is_member,
            "member_type": user.member_type,
            "member_expire_at": _dt(user.member_expire_at),
            "stage": ins.get("stage", "card_only"),
            "stage_label": STAGE.get(ins.get("stage", "card_only"), ins.get("stage", "仅持卡")),
            "strategy": ins.get("strategy", "observe"),
            "strategy_label": STRATEGY.get(ins.get("strategy", "observe"), ins.get("strategy", "观察")),
            "visit_days": len(total["days"]) or ins.get("visit_days", 0),
            "latest": total["last"] or ins.get("latest"),
            "cards": [
                {"id": card.id, "card_type": card.card_type, "label": CARD_TYPE.get(card.card_type, card.card_type),
                 "balance_cents": card.balance_cents, "status": card.status,
                 "expires_at": _dt(card.expires_at)}
                for card in cards
            ],
            "card_types": sorted({card.card_type for card in cards}),
            "balance_cents": balance,
            "total_settled_cents": total["settled_cents"],
            "bills": total["bills"],
            "do_not_contact": user_id in stopped,
        })
    items.sort(key=lambda row: (row["do_not_contact"], -row["balance_cents"], -row["total_settled_cents"], row["id"]))
    return {"store_id": store_id, "as_of": at, "total": len(items), "items": items,
            "coverage": insight.get("coverage")}


def member_record(db, store_id: int, member_id: int, at: datetime | None = None) -> dict | None:
    """Full store-scoped member record: cards, balances, consumption, profile, service, feedback, tasks."""
    at = at or utcnow()
    user, cards = _require_member(db, store_id, member_id)
    if user is None:
        return None

    bills = _valid_bills(db, store_id, member_id)
    lines = _lines_by_bill(db, [bill.id for bill in bills])
    bill_views = [_bill_view(bill, lines.get(bill.id, [])) for bill in bills]
    total_cents = sum(int(view["settled_cents"] or 0) for view in bill_views)
    visit_days = sorted({_local_day(view["occurred_at"]) for view in bill_views if view["occurred_at"]})

    benefits = list(db.scalars(select(MembershipBenefitGrant).where(
        MembershipBenefitGrant.store_id == store_id, MembershipBenefitGrant.user_id == member_id,
    ).order_by(MembershipBenefitGrant.id.desc())))
    preference_rows = list(db.scalars(select(CustomerProfileCurrent).where(
        CustomerProfileCurrent.store_id == store_id, CustomerProfileCurrent.customer_id == member_id,
        CustomerProfileCurrent.status == "active",
    ).order_by(CustomerProfileCurrent.last_confirmed_at.desc(), CustomerProfileCurrent.id.desc())))
    profile_records = list(db.scalars(select(CustomerProfileRecord).where(
        CustomerProfileRecord.store_id == store_id, CustomerProfileRecord.user_id == member_id,
    ).order_by(CustomerProfileRecord.created_at.desc(), CustomerProfileRecord.id.desc()).limit(50)))
    selections = []
    for session in db.scalars(select(SelectionSession).where(
        SelectionSession.store_id == store_id, SelectionSession.customer_id == member_id,
    ).order_by(SelectionSession.created_at.desc()).limit(80)):
        if isinstance(session.items, list) and len(session.items):
            selections.append({
                "id": session.id, "status": session.status, "created_at": _dt(session.created_at),
                "submitted_at": _dt(session.submitted_at), "items": session.items,
                "store_total_cents": session.store_total_cents, "member_total_cents": session.member_total_cents,
                "source": session.source,
            })
    feedback = []
    for row in db.scalars(select(ServiceFeedback).where(
        ServiceFeedback.store_id == store_id, ServiceFeedback.customer_id == member_id,
    ).order_by(ServiceFeedback.created_at.desc()).limit(30)):
        feedback.append({"type": "服务评价", "id": row.id, "rating": row.rating, "note": row.note,
                         "tags": list(row.tags or []), "created_at": _dt(row.created_at),
                         "follow_up_status": row.follow_up_status, "follow_up_note": row.follow_up_note,
                         "followed_up_at": _dt(row.followed_up_at)})
    for row in db.scalars(select(VisitFeedback).where(
        VisitFeedback.store_id == store_id, VisitFeedback.customer_id == member_id,
    ).order_by(VisitFeedback.created_at.desc()).limit(30)):
        feedback.append({"type": "到店反馈", "id": row.id, "rating": row.rating, "note": row.note,
                         "tags": list(row.tags or []), "created_at": _dt(row.created_at),
                         "follow_up_status": row.follow_up_status, "follow_up_note": row.follow_up_note,
                         "followed_up_at": _dt(row.followed_up_at), "source": row.source})
    feedback.sort(key=lambda item: item["created_at"] or at, reverse=True)
    tasks = list(db.scalars(select(MemberFollowupTask).where(
        MemberFollowupTask.store_id == store_id, MemberFollowupTask.customer_id == member_id,
    ).order_by(MemberFollowupTask.created_at.desc()).limit(20)))
    dnc = db.scalar(select(MemberFollowupEvent).where(
        MemberFollowupEvent.store_id == store_id, MemberFollowupEvent.customer_id == member_id,
        MemberFollowupEvent.kind == "do_not_contact",
    ).order_by(MemberFollowupEvent.version.desc()).limit(1))
    recharges = list(db.scalars(select(Recharge).where(Recharge.user_id == member_id).order_by(Recharge.created_at.desc()).limit(20)))

    return {
        "store_id": store_id,
        "as_of": at,
        "member": {
            "id": user.id,
            "member": member_followups.member_label(user),
            "nickname": user.nickname or "",
            "phone": user.phone or "",
            "phone_masked": mask_phone(user.phone),
            "is_member": user.is_member,
            "member_type": user.member_type,
            "member_expire_at": _dt(user.member_expire_at),
            "balance_cents": user.balance_cents,
            "annual_membership_cycle_id": user.annual_membership_cycle_id,
            "membership_store_id": user.membership_store_id,
            "created_at": _dt(user.created_at),
            "last_login_at": _dt(user.last_login_at),
            "do_not_contact": dnc is not None,
            "do_not_contact_since": _dt(dnc.created_at) if dnc is not None else None,
        },
        "cards": _cards_view(db, cards),
        "benefits": [
            {"id": row.id, "benefit_type": row.benefit_type, "status": row.status,
             "membership_cycle_id": row.membership_cycle_id,
             "membership_started_at": _dt(row.membership_started_at),
             "membership_expires_at": _dt(row.membership_expires_at),
             "used_at": _dt(row.used_at), "used_service_line_id": row.used_service_line_id,
             "rights_confirmed": row.rights_confirmed, "cycle_state": row.cycle_state}
            for row in benefits
        ],
        "consumption": {
            "total_bills": len(bill_views),
            "total_settled_cents": total_cents,
            "visit_days": len(visit_days),
            "first_visit": visit_days[0] if visit_days else None,
            "last_visit": visit_days[-1] if visit_days else None,
            "items": bill_views,
        },
        "preferences": [
            {"id": row.id, "profile_code": row.profile_code, "profile_value_key": row.profile_value_key,
             "profile_value": row.profile_value_json, "body_area_code": row.body_area_code,
             "body_side": row.body_side, "last_confirmed_at": _dt(row.last_confirmed_at),
             "first_confirmed_at": _dt(row.first_confirmed_at), "confirmation_count": row.confirmation_count,
             "valid_until": _dt(row.valid_until), "sensitivity_level": row.sensitivity_level}
            for row in preference_rows
        ],
        "profile_records": [
            {"id": row.id, "profile": row.profile, "signals": row.signals, "note": row.note,
             "customer_confirmed": row.customer_confirmed, "confirmed_at": _dt(row.confirmed_at),
             "created_at": _dt(row.created_at), "source": row.source}
            for row in profile_records
        ],
        "service_records": selections,
        "feedback": feedback,
        "followups": [
            {"id": task.id, "status": task.status, "reason": task.reason, "channel": task.channel,
             "due_at": _dt(task.due_at), "created_at": _dt(task.created_at),
             "owner_role": task.owner_role, "owner_staff_id": task.owner_staff_id}
            for task in tasks
        ],
        "recharges": [
            {"id": row.id, "amount_cents": row.amount_cents, "gift_cents": row.gift_cents,
             "status": row.status, "created_at": _dt(row.created_at)}
            for row in recharges
        ],
    }


def revenue_overview(db, store_id: int, at: datetime | None = None, days: int = 30) -> dict:
    """Store revenue from settled member consumption bills (real, no invented totals)."""
    at = at or utcnow()
    bills = _valid_bills(db, store_id)
    lines = _lines_by_bill(db, [bill.id for bill in bills])
    today = at.astimezone(LOCAL).date()
    start_day = today - timedelta(days=max(days, 1) - 1)

    def summarize(rows):
        return {
            "settled_cents": sum(int(row.settled_total_cents or 0) for row in rows),
            "bills": len(rows),
            "members": len({row.user_id for row in rows if row.user_id is not None}),
            "avg_cents": (sum(int(row.settled_total_cents or 0) for row in rows) // len(rows)) if rows else 0,
        }

    last_rows = [bill for bill in bills if (_local_day(bill.occurred_at) or "") >= start_day.isoformat()]
    daily = []
    for offset in range(days):
        day = start_day + timedelta(days=offset)
        day_rows = [bill for bill in bills if _local_day(bill.occurred_at) == day.isoformat()]
        daily.append({"date": day.isoformat(), **summarize(day_rows)})
    projects: dict[str, dict] = {}
    for row in last_rows:
        for line in lines.get(row.id, []):
            key = line.description.strip() or "未命名项目"
            entry = projects.setdefault(key, {"name": key, "settled_cents": 0, "quantity": 0.0, "bills": 0})
            entry["settled_cents"] += int(line.settled_cents or 0)
            entry["quantity"] += float(line.quantity or 0)
            entry["bills"] += 1
    project_rows = sorted(projects.values(), key=lambda row: row["settled_cents"], reverse=True)
    users = {user.id: member_followups.member_label(user) for user in db.scalars(select(User).where(
        User.id.in_({row.user_id for row in bills if row.user_id is not None})))}
    rows = []
    for bill in bills:
        rows.append({
            "date": _local_day(bill.occurred_at), "member_id": bill.user_id,
            "member": users.get(bill.user_id, "顾客"),
            "settled_cents": bill.settled_total_cents,
            "projects": [line.description for line in lines.get(bill.id, [])],
        })
    return {
        "store_id": store_id,
        "as_of": at,
        "source": "会员消费流水（会员卡/储值结算）",
        "note": "按会员消费账单实收合计；不含未接入的外部收银与其他收入。已按账单号去重，只统计正常结算且非退款的记录。",
        "all_time": {**summarize(bills), "first": _local_day(bills[-1].occurred_at) if bills else None,
                     "last": _local_day(bills[0].occurred_at) if bills else None},
        "last_30_days": summarize(last_rows),
        "period": {"start": start_day.isoformat(), "through": today.isoformat(), "days": days},
        "daily": daily,
        "projects": project_rows[:12],
        "recent": rows[:12],
        "recent_total": len(rows),
    }


def _tcm_items(phone: str) -> tuple[bool, list[dict], str | None]:
    try:
        data = read_report_source(phone, limit=20)
        return True, list(data.get("items") or []), None
    except Exception as error:  # HTTPException or source errors are reported as availability state
        detail = getattr(error, "detail", None)
        if isinstance(detail, dict):
            return False, [], str(detail.get("message") or detail.get("code") or "报告服务暂不可用")
        return False, [], "报告服务暂不可用"


def member_tcm_list(db, store_id: int, member_id: int) -> dict | None:
    user, cards = _require_member(db, store_id, member_id)
    if user is None:
        return None
    if not (user.phone or "").strip():
        return {"available": True, "member_id": member_id, "items": [], "reason": "会员未登记手机号，无法读取体质检测报告"}
    ok, items, error = _tcm_items(user.phone.strip())
    return {"available": ok, "member_id": member_id, "items": items, "reason": error, "source": "检测方只读报告接口"}


def member_tcm_detail(db, store_id: int, member_id: int, report_id: str) -> dict | None:
    user, cards = _require_member(db, store_id, member_id)
    if user is None:
        return None
    if not (user.phone or "").strip():
        raise LookupError("会员未登记手机号")
    data = read_report_source(user.phone.strip(), report_id=report_id, include_risks=True)
    return {"member_id": member_id, **data, "source": "检测方只读报告接口"}


def wellness_overview(db, store_id: int, at: datetime | None = None) -> dict:
    """Real TCM coverage and 9 physique tendencies for the store (current source has no 14-risk fields)."""
    at = at or utcnow()
    now = monotonic()
    cached = _TCM_CACHE.get(store_id)
    if cached and now - cached[0] < _TCM_TTL_SECONDS:
        return cached[1]
    ids = _store_cardholders(db, store_id)
    users = list(db.scalars(select(User).where(User.id.in_(ids)))) if ids else []
    phones = [(user.id, (user.phone or "").strip(), member_followups.member_label(user)) for user in users if (user.phone or "").strip()]

    def load(user_id: int, phone: str, label: str):
        ok, items, error = _tcm_items(phone)
        if not ok or not items:
            return {"member_id": user_id, "member": label, "ok": ok, "items": [], "error": error}
        latest = items[0]
        try:
            detail = read_report_source(phone, report_id=latest["report_id"], include_risks=True)
            return {"member_id": user_id, "member": label, "ok": True, "items": items, "detail": detail}
        except Exception as error:
            detail = getattr(error, "detail", None)
            return {"member_id": user_id, "member": label, "ok": False, "items": items,
                    "error": detail.get("message") if isinstance(detail, dict) else "报告详情暂不可用"}

    with ThreadPoolExecutor(max_workers=6) as pool:
        loaded = list(pool.map(lambda item: load(*item), phones)) if phones else []
    physique_scores: dict[str, list[float]] = defaultdict(list)
    risk_counts: dict[str, dict] = {}
    heart: list[float] = []
    oxygen: list[float] = []
    moisture: list[int] = []
    members_with = []
    for row in loaded:
        detail = row.get("detail")
        if not detail:
            continue
        members_with.append({
            "member_id": row["member_id"], "member": row["member"],
            "reports_count": len(row["items"]), "latest_report_id": detail.get("report_id"),
            "reported_at": detail.get("reported_at"),
            "top_physiques": sorted(
                [p for p in (detail.get("physiques") or []) if p.get("score") is not None],
                key=lambda p: p.get("score") or 0, reverse=True,
            )[:3],
            "heart_rate": detail.get("heart_rate"), "blood_oxygen": detail.get("blood_oxygen"),
            "moisture": detail.get("moisture"),
        })
        for item in detail.get("physiques") or []:
            if item.get("score") is not None:
                physique_scores[item.get("name") or "未命名"].append(float(item["score"]))
        for risk in detail.get("risk_estimate") or []:
            name = risk.get("name")
            if not name:
                continue
            entry = risk_counts.setdefault(name, {"name": name, "members": 0, "normal": 0, "light": 0, "medium": 0, "heavy": 0, "other": 0, "abnormal": 0})
            entry["members"] += 1
            value = str(risk.get("value") or "")
            if value == "正常":
                entry["normal"] += 1
            elif "轻" in value:
                entry["light"] += 1
            elif "中" in value:
                entry["medium"] += 1
            elif "重" in value:
                entry["heavy"] += 1
            else:
                entry["other"] += 1
            if value != "正常":
                entry["abnormal"] += 1
        if detail.get("heart_rate") is not None:
            heart.append(float(detail["heart_rate"]))
        if detail.get("blood_oxygen") is not None:
            oxygen.append(float(detail["blood_oxygen"]))
        if detail.get("moisture") is not None:
            moisture.append(int(detail["moisture"]))
    def avg(values):
        return round(sum(values) / len(values), 1) if values else None
    result = {
        "available": any(row.get("ok") for row in loaded) or not loaded,
        "store_id": store_id, "as_of": at,
        "source": "检测方只读报告接口（9 项体质倾向 + 13/14 项风险 + 心率/血氧/湿气）",
        "note": "风险评估来自检测方原始报告：女性报告通常返回 14 项，男性/无妇科项报告返回 13 项；本页按每份报告实际返回项展示，不补造缺失项。以下为每位会员最新一份报告的聚合，仅作服务参考，不是诊断。",
        "members_total": len(ids), "with_phone": len(phones), "members_with_reports": len(members_with),
        "reports_total": sum(len(row["items"]) for row in loaded if row.get("items")),
        "physiques": [
            {"name": name, "members": len(scores), "avg_score": avg(scores), "highest": max(scores)}
            for name, scores in sorted(physique_scores.items(), key=lambda item: (-len(item[1]), item[0]))
        ],
        "risks": sorted(risk_counts.values(), key=lambda row: (-row["abnormal"], row["name"])),
        "risk_members": len(members_with),
        "risk_note": "检测方 risk_estimate（按报告实际 13 或 14 项）；正常/轻风险/中风险/重风险为报告原值",
        "vitals": {"heart_rate_avg": avg(heart), "blood_oxygen_avg": avg(oxygen), "moisture_avg": avg(moisture)},
        "members_with": sorted(members_with, key=lambda row: row["reported_at"] or "", reverse=True),
        "unavailable_members": [{"member_id": row["member_id"], "member": row["member"], "reason": row.get("error") or "暂无报告"} for row in loaded if not row.get("detail")],
        "cache_seconds": _TCM_TTL_SECONDS,
    }
    _TCM_CACHE[store_id] = (now, result)
    return result


def ai_member_context(db, store_id: int, member_id: int) -> dict | None:
    """Non-identifying member context for AI analysis: no phone, nickname, or raw IDs in the prompt."""
    record = member_record(db, store_id, member_id)
    if record is None:
        return None
    member = record["member"]
    tcm = member_tcm_list(db, store_id, member_id)
    tcm_summary = []
    if tcm and tcm.get("available") and tcm.get("items"):
        try:
            detail = member_tcm_detail(db, store_id, member_id, tcm["items"][0]["report_id"])
            tcm_summary = [{
                "reported_at": detail.get("reported_at"),
                "physiques": [{"name": p.get("name"), "score": p.get("score")} for p in (detail.get("physiques") or [])],
                "risk_estimate": [{"name": r.get("name"), "value": r.get("value"), "value_desp": r.get("value_desp")} for r in (detail.get("risk_estimate") or [])],
                "heart_rate": detail.get("heart_rate"), "blood_oxygen": detail.get("blood_oxygen"),
                "moisture": detail.get("moisture"),
            }]
        except Exception:
            tcm_summary = []
    return {
        "member_ref": f"会员{member_id}",
        "cards": [{"type": card["card_type_label"], "status": card["status_label"],
                   "balance_cents": card["balance_cents"], "expires_at": card["expires_at"]} for card in record["cards"]],
        "benefits": [{"type": row["benefit_type"], "status": row["status"]} for row in record["benefits"]],
        "consumption": {"total_bills": record["consumption"]["total_bills"],
                        "total_settled_cents": record["consumption"]["total_settled_cents"],
                        "visit_days": record["consumption"]["visit_days"],
                        "first_visit": record["consumption"]["first_visit"],
                        "last_visit": record["consumption"]["last_visit"],
                        "recent": [{"date": _local_day(item["occurred_at"]),
                                    "settled_cents": item["settled_cents"],
                                    "projects": [p["name"] for p in item["projects"]]}
                                   for item in record["consumption"]["items"][:8]]},
        "preferences": [{"code": row["profile_code"], "value": row["profile_value"]} for row in record["preferences"]],
        "profile_records": [{"note": row["note"], "confirmed": row["customer_confirmed"]} for row in record["profile_records"][:5]],
        "feedback": [{"type": row["type"], "rating": row["rating"], "note": row["note"], "tags": row["tags"]} for row in record["feedback"][:5]],
        "followups": [{"status": row["status"], "reason": row["reason"]} for row in record["followups"][:5]],
        "do_not_contact": member["do_not_contact"],
        "tcm_latest": tcm_summary,
    }
