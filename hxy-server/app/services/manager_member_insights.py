"""Read-only membership observations for the authenticated store manager."""
from collections import defaultdict
from datetime import date, time, timedelta
import re
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.config import settings
from app.domain.membership_entitlements import card_state
from app.models import MembershipCard, User
from app.models.member_consumption import MembershipConsumptionBatch as Batch, MembershipConsumptionBill as Bill, MembershipConsumptionLine as Line
from app.models.member_followup import MemberFollowupEvent, MemberFollowupTask
from app.services.customer_consumption import content_sha256_for
from app.services.member_followups import OPEN, member_label, utc
from app.services.next_project_evaluation import evaluate_next_project

LOCAL = ZoneInfo("Asia/Shanghai")


def evidence_window(batch):
    start = utc(batch.query_range_start).astimezone(LOCAL)
    end = utc(batch.query_range_end).astimezone(LOCAL)
    first = start.date() if start.time() == time.min else start.date() + timedelta(days=1)
    return first, end.date() - timedelta(days=1)


def _store_evidence(db, store_id, at):
    records = defaultdict(list)
    batches = list(db.scalars(select(Batch).where(
        Batch.store_id == store_id, Batch.source == settings.member_source, Batch.status == "applied",
        Batch.observed_at <= at, Batch.created_at <= at,
    ).order_by(Batch.query_range_end.desc(), Batch.observed_at.desc(), Batch.id.desc())))
    result = defaultdict(set)
    eligible = [b for b in batches if b.last_page_complete and b.page_count and b.page_count > 0
                and evidence_window(b)[0] <= evidence_window(b)[1]]
    if not eligible:
        return None, result, set(), records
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
    owners = dict(db.execute(select(MembershipCard.id, MembershipCard.user_id).where(
        MembershipCard.source == settings.member_source, MembershipCard.store_id == store_id,
        MembershipCard.observed_at <= at)).all())
    excluded_people = set()
    for group in groups.values():
        if len({(row.user_id, row.card_id, row.content_sha256) for row in group}) != 1 or any(
                (row.card_id is not None and owners.get(row.card_id) != row.user_id) or
                content_sha256_for(row, lines[row.id]) != row.content_sha256 for row in group):
            excluded_people.update(row.user_id for row in group if row.user_id is not None)
            continue
        row = group[0]
        day = utc(row.occurred_at).astimezone(LOCAL).date()
        if (first <= day <= last and row.user_id is not None and row.attribution_status == "owned"
                and row.bill_type == "service" and row.bill_status == "normal_settled"
                and row.refund_status not in ("refunded", "void") and row.currency == "CNY"):
            result[row.user_id].add(day)
            records[row.user_id].append((day, row, lines[row.id]))
    return coverage, result, excluded_people, records


def visit_evidence(db, store_id, at):
    return _store_evidence(db, store_id, at)[:3]


def fixed_window(days_by_user, through, lower, upper):
    eligible = returned = 0
    for dates in days_by_user.values():
        if not dates:
            continue
        anchor = min(dates)
        if anchor + timedelta(days=upper) > through:
            continue
        eligible += 1
        returned += any(lower <= (day - anchor).days <= upper for day in dates)
    return {"eligible": eligible, "returned": returned}


def observed_outcomes(coverage, days, conflicts, records):
    if not coverage:
        return None
    through = date.fromisoformat(coverage["through"])
    visits = {key: values for key, values in days.items() if key not in conflicts and values}
    positive = {key: {day for day, row, _ in records[key] if (row.settled_total_cents or 0) > 0}
                for key in visits}
    projects = defaultdict(lambda: defaultdict(set))
    for user_id in visits:
        for day, _, lines in records[user_id]:
            projects[user_id][day].update(line.description.strip() for line in lines if line.description.strip())
    return {
        "project_evaluation": evaluate_next_project(projects, through),
        "identified": len(visits),
        "repeat_visitors": sum(len(values) > 1 for values in visits.values()),
        "return_7": fixed_window(visits, through, 1, 7),
        "return_30": fixed_window(visits, through, 1, 30),
        "repeat_30": fixed_window(positive, through, 1, 30),
        "retained_31_60": fixed_window(visits, through, 31, 60),
        "partial": coverage["partial"] or coverage["newer_incomplete"] or bool(conflicts),
    }


def store_member_profile(db, store_id, user_id, at, offset, limit):
    belongs = db.scalar(select(MembershipCard.id).where(
        MembershipCard.store_id == store_id, MembershipCard.user_id == user_id,
        MembershipCard.source == settings.member_source, MembershipCard.observed_at <= at).limit(1))
    if belongs is None:
        return None
    coverage, days, conflicts, records = _store_evidence(db, store_id, at)
    bills = sorted(records[user_id], key=lambda item: (utc(item[1].occurred_at), item[1].id), reverse=True)
    items = []
    for _, bill, lines in bills[offset:offset + limit]:
        items.append({
            "occurred_at": utc(bill.occurred_at), "settled_cents": bill.settled_total_cents,
            "projects": [{"name": re.sub(r"\d{7,}", "…", line.description),
                          "quantity": float(line.quantity) if line.quantity is not None else None}
                         for line in lines],
        })
    return {
        "store_id": store_id, "member_id": user_id, "has_conflicts": user_id in conflicts,
        "through": coverage["through"] if coverage else None,
        "since": coverage["start"] if coverage else None,
        "visit_days": len(days[user_id]), "total": len(bills), "items": items,
    }


def member_insights(db, store_id, at, offset, limit):
    coverage, visits, conflicts, records = _store_evidence(db, store_id, at)
    outcomes = observed_outcomes(coverage, visits, conflicts, records)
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
    return {"store_id": store_id, "as_of": at, "coverage": period, "total": len(rows),
            "outcomes": outcomes, "items": page}
