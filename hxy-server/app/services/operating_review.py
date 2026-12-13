"""Evidence for an HQ decision. No messages, assignments, grades or customer data."""
from collections import defaultdict
from datetime import datetime, time, timedelta

from sqlalchemy import select

from app.core.config import settings
from app.domain.inspection_checklist import CHECKLISTS
from app.models import DailyAreaPhoto, DailyAreaPhotoReview, DailyStoreCheckin, MediaAsset, Store
from app.models.member_consumption import MembershipConsumptionBatch as Batch
from app.services.inspection_issues import STORE_CODES, verdict
from app.services.manager_member_insights import LOCAL, evidence_window, visit_evidence
from app.services.member_followups import utc
from app.services.pos_review import read_trade


def _checkpoint(batches, at):
    visible = [b for b in batches if utc(b.created_at) <= at and utc(b.observed_at) <= at]
    target = at.date() - timedelta(days=1)
    batch = next((b for b in visible if b.last_page_complete and (b.page_count or 0) > 0
                  and utc(b.query_range_end) <= at and evidence_window(b)[0] <= evidence_window(b)[1]), None)
    through = evidence_window(batch)[1] if batch else None
    lag = max(0, (target - through).days) if through else None
    if not visible:
        state = "unknown"
    elif batch is None or batch.id != visible[0].id:
        state = "incomplete"
    elif lag:
        state = "late"
    else:
        state = "on_time"
    return {"date": at.date().isoformat(), "through": through.isoformat() if through else None,
            "state": state, "days_behind": lag}


def _cohort(before, after):
    baseline, old, excluded = before
    latest, new, conflicts = after
    if (not baseline or not latest or baseline["start"] != latest["start"]
            or latest["through"] <= baseline["through"]
            or baseline["newer_incomplete"] or latest["newer_incomplete"]):
        return None
    initial = {key for key, days in old.items() if key not in excluded and len(days) == 1}
    still_one = additional = changed = 0
    for key in initial:
        days = new.get(key, set())
        if key in conflicts or {d for d in days if d.isoformat() <= baseline["through"]} != old[key]:
            changed += 1
        elif len(days) > 1:
            additional += 1
        else:
            still_one += 1
    return {"start": baseline["start"], "before": baseline["through"], "through": latest["through"],
            "initial": len(initial), "additional": additional, "still_one": still_one, "excluded": changed}


def _membership(db, store_id, now, check_at):
    batches = list(db.scalars(select(Batch).where(
        Batch.store_id == store_id, Batch.status == "applied", Batch.source == settings.member_source,
        Batch.created_at <= now, Batch.observed_at <= now,
    ).order_by(Batch.query_range_end.desc(), Batch.observed_at.desc(), Batch.id.desc())))
    history = [_checkpoint(batches, check_at - timedelta(days=i)) for i in range(6, -1, -1)]
    current = _checkpoint(batches, now)
    if now.date() > check_at.date() and current["state"] == "late" and current["days_behind"] == 1:
        current["state"] = "before_check"
    pair = None
    if current["state"] == "on_time" and current["through"]:
        previous = check_at - timedelta(days=7)
        if _checkpoint(batches, previous)["state"] in ("on_time", "late"):
            pair = _cohort(visit_evidence(db, store_id, previous), visit_evidence(db, store_id, now))
    return {"current": current, "checks": history, "cohort": pair,
            "partial": bool(batches and (batches[0].coverage_gaps or batches[0].coverage_gaps is None))}


def _area_status(records):
    if not records:
        return "unknown"
    if "fix" in records:
        return "fix"
    if "retake" in records:
        return "retake"
    return "pass" if all(v == "pass" for v in records) else "unknown"


def _inspection(db, store_id, now):
    day, photo, review, media = DailyStoreCheckin, DailyAreaPhoto, DailyAreaPhotoReview, MediaAsset
    days = list(db.scalars(select(day).where(
        day.store_id == store_id, day.status == "submitted", day.submitted_at <= now, day.created_at <= now,
        day.business_date <= now.date(), day.business_date >= now.date() - timedelta(days=89),
    ).order_by(day.business_date.desc()).limit(2)))
    result = {"dates": [d.business_date.isoformat() for d in days], "areas": [], "repeated": []}
    if not days:
        return result
    rows = db.execute(select(photo.checkin_id, photo.area, review).select_from(photo)
        .join(media, media.id == photo.media_id)
        .outerjoin(review, (photo.id == review.photo_id) & (photo.media_id == review.media_id))
        .where(photo.checkin_id.in_([d.id for d in days]), photo.created_at <= now,
               media.store_id == store_id, media.purpose == "daily_area", media.media_type == "image",
               media.deleted_at.is_(None), media.created_at <= now))
    values, rubrics, manual = defaultdict(list), defaultdict(set), defaultdict(set)
    for cid, area, item in rows:
        key = (cid, area)
        ready = item and utc(item.created_at) <= now and item.finished_at and utc(item.finished_at) <= now
        value = verdict(item) if ready and isinstance(item.result, dict) else None
        values[key].append(value)
        if value == "fix" and item.rubric and item.rubric.strip():
            rubrics[key].add(item.rubric)
        if ready and item.manual_verdict and item.manual_at and utc(item.manual_at) <= now:
            if item.manual_verdict in ("fix", "pass", "retake"):
                manual[key].add(item.manual_verdict)
    checklist = CHECKLISTS.get(days[0].checklist_version or 1, {})
    prior = CHECKLISTS.get(days[1].checklist_version or 1, {}) if len(days) == 2 else {}
    for area, label in checklist.items():
        current = (days[0].id, area)
        earlier = (days[1].id, area) if area in prior else None
        new = _area_status(values[current])
        old = _area_status(values[earlier]) if earlier else None
        comparable = bool(earlier and old == new == "fix" and rubrics[current] & rubrics[earlier])
        if comparable:
            result["repeated"].append(label)
        result["areas"].append({"area": label, "earlier": old, "latest": new, "repeat": comparable,
                                "earlier_manual": sorted(manual[earlier]), "latest_manual": sorted(manual[current])})
    return result


def operating_review(db, at: datetime):
    now = utc(at).astimezone(LOCAL)
    check_at = datetime.combine(now.date(), time(10), LOCAL)
    if check_at > now:
        check_at -= timedelta(days=1)
    stores = db.scalars(select(Store).where(Store.store_code.in_(STORE_CODES),
                        Store.status.in_(("open", "trial_open"))).order_by(Store.id)).all()
    return {"version": 1, "as_of": now.isoformat(), "checkpoint": check_at.isoformat(),
            "stores": [{"store_id": s.id, "name": s.name, "membership": _membership(db, s.id, now, check_at),
                        "trade": read_trade(s.id, s.store_code, now),
                        "inspection": _inspection(db, s.id, now)} for s in stores]}
