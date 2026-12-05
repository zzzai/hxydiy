"""Read-only membership observations for the authenticated store manager."""
from collections import defaultdict
from datetime import time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.config import settings
from app.domain.membership_entitlements import card_state
from app.models import MembershipCard, User
from app.models.member_consumption import MembershipConsumptionBatch as Batch, MembershipConsumptionBill as Bill, MembershipConsumptionLine as Line
from app.models.member_followup import MemberFollowupEvent, MemberFollowupTask
from app.services.customer_consumption import content_sha256_for
from app.services.member_followups import OPEN, member_label, utc

LOCAL = ZoneInfo("Asia/Shanghai")


def evidence_window(batch):
    start = utc(batch.query_range_start).astimezone(LOCAL)
    end = utc(batch.query_range_end).astimezone(LOCAL)
    first = start.date() if start.time() == time.min else start.date() + timedelta(days=1)
    return first, end.date() - timedelta(days=1)


def visit_evidence(db, store_id, at):
    batches = list(db.scalars(select(Batch).where(
        Batch.store_id == store_id, Batch.source == settings.member_source, Batch.status == "applied",
        Batch.observed_at <= at, Batch.created_at <= at,
    ).order_by(Batch.query_range_end.desc(), Batch.observed_at.desc(), Batch.id.desc())))
    result = defaultdict(set)
    if not batches:
        return None, result, set()
    eligible = [b for b in batches if b.last_page_complete and b.page_count and b.page_count > 0
                and evidence_window(b)[0] <= evidence_window(b)[1]]
    if not eligible:
        return None, result, set()
    batch = eligible[0]
    first, last = evidence_window(batch)
    coverage = {"start": first.isoformat(), "through": last.isoformat(), "receipt": batch.manifest_sha256,
                "newer_incomplete": batch.id != batches[0].id,
                "partial": bool(batch.coverage_gaps) or batch.coverage_gaps is None}
    groups = defaultdict(list)
    lines = defaultdict(list)
    rows = list(db.scalars(select(Bill).where(Bill.batch_id.in_([b.id for b in eligible if utc(b.observed_at) <= utc(batch.observed_at)]),
                                              Bill.store_id == store_id, Bill.source == settings.member_source)))
    for row in rows:
        groups[row.source_bill_no].append(row)
    for start in range(0, len(rows), 400):
        ids = [row.id for row in rows[start:start + 400]]
        for line in db.scalars(select(Line).where(Line.bill_id.in_(ids)).order_by(Line.bill_id, Line.line_order, Line.id)):
            lines[line.bill_id].append(line)
    excluded_people = set()
    for group in groups.values():
        if len({row.content_sha256 for row in group}) != 1 or any(
                content_sha256_for(row, lines[row.id]) != row.content_sha256 for row in group):
            excluded_people.update(row.user_id for row in group if row.user_id is not None)
            continue
        row = group[0]
        day = utc(row.occurred_at).astimezone(LOCAL).date()
        if (first <= day <= last and row.user_id is not None and row.attribution_status == "owned"
                and row.bill_type == "service" and row.bill_status == "normal_settled"
                and row.refund_status not in ("refunded", "void") and row.currency == "CNY"):
            result[row.user_id].add(day)
    return coverage, result, excluded_people

def member_insights(db, store_id, at, offset, limit):
    coverage, visits, conflicts = visit_evidence(db, store_id, at)
    active = defaultdict(set)
    for card in db.scalars(select(MembershipCard).where(MembershipCard.store_id == store_id,
            MembershipCard.source == settings.member_source, MembershipCard.observed_at <= at)):
        if card_state(card, at) == "active":
            active[card.user_id].add(card.card_type)
    stopped = set(db.scalars(select(MemberFollowupEvent.customer_id).where(
        MemberFollowupEvent.store_id == store_id, MemberFollowupEvent.kind == "do_not_contact")))
    commitments = set(db.scalars(select(MemberFollowupTask.customer_id).where(
        MemberFollowupTask.store_id == store_id, MemberFollowupTask.status.in_(OPEN))))
    current = bool(coverage and not coverage["newer_incomplete"] and not coverage["partial"]
                   and coverage["through"] >= (at.astimezone(LOCAL).date() - timedelta(days=1)).isoformat())
    rows = []
    for user_id, cards in active.items():
        if user_id in stopped:
            continue
        dates = sorted(visits[user_id])
        if user_id in conflicts:
            stage, strategy = "unavailable", "observe"
            dates = []
        else:
            stage = "returning" if len(dates) > 1 else "first_visible" if dates else "card_only"
            strategy = "second_visit" if current and stage == "first_visible" else "observe"
        if user_id in commitments:
            strategy = "service_first"
        rows.append({"id": user_id, "cards": sorted(cards), "stage": stage, "strategy": strategy,
                     "visit_days": len(dates), "latest": dates[-1].isoformat() if dates else None})
    rows.sort(key=lambda row: ({"service_first": 0, "second_visit": 1, "observe": 2}[row["strategy"]], row["id"]))
    page = rows[offset:offset + limit]
    labels = {user.id: member_label(user) for user in db.scalars(
        select(User).where(User.id.in_([row["id"] for row in page])))}
    for row in page:
        row["member"] = labels.get(row["id"], "会员")
    period = {"start": coverage["start"], "through": coverage["through"], "complete": current} if coverage else None
    return {"store_id": store_id, "as_of": at, "coverage": period, "total": len(rows), "items": page}
