"""Resolve confirmed meeting references against the store's business records."""
from datetime import UTC, datetime

from sqlalchemy import select

from app.api.learning_cycle import server_now, state_for, visible_plans, writable
from app.api.manager_supply import shelf_for_store
from app.core.config import settings
from app.core.workbench_scope import store_enabled
from app.domain.inspection_checklist import CHECKLISTS
from app.models import DailyMeetingSession, DailyStoreCheckin, Store
from app.models.store_inventory import StoreStockEvent
from app.services.inspection_issues import followups_by_root, issue_status, latest_review, roots_query
from app.services.inspection_reviews import review_view
from app.services.learning_practice import plan_history
from app.services.manager_supply_snapshot import STORE_MAP


def candidates(db, staff, kinds):
    rows = {}
    if "issue" in kinds:
        roots = db.execute(roots_query().where(DailyStoreCheckin.store_id == staff.store_id)
                           .order_by(DailyStoreCheckin.business_date, DailyStoreCheckin.id)).all()
        history = followups_by_root(db, [root.id for root, *_ in roots])
        for root, photo, day, _ in roots:
            last = latest_review(root, history[root.id])
            status = "reviewing" if review_view(last)["retry_scheduled"] else issue_status(last)
            area = CHECKLISTS[3][photo.area]
            rows["issue", str(root.id)] = {
                "title": f"{area} · {day.business_date} 第{photo.slot}张", "subject": area, "state": status,
                "detail": (last.result or root.result).get("action") or "", "done": status == "closed",
            }
    if "cycle" in kinds and settings.staff_learning_enabled and store_enabled("training", staff.store_id):
        plans = db.execute(visible_plans(staff, "manager")).all()
        first, events = plan_history(db, plans)
        now = server_now()
        for plan, assignment, course in plans:
            stage = state_for(plan, first.get(plan.id), events[plan.id], now)["stage"]
            if stage in ("first", "tracked_only") or not writable(course, staff.store_id):
                continue
            rows["cycle", plan.id] = {
                "subject": assignment.staff_name, "title": assignment.staff_name + " · " + course.content["title"],
                "detail": plan.payload["daily_plan"]["learning_date"], "state": stage, "done": stage == "complete",
            }
    if "stock" in kinds:
        store = db.get(Store, staff.store_id)
        if store and store.store_code in STORE_MAP:
            shelf = shelf_for_store(store)
            if shelf["available"] and not shelf["stale"]:
                for product in shelf["products"]:
                    rows["stock", product["code"]] = {
                        "subject": product["name"], "title": "盘点 · " + product["name"],
                        "detail": product["code"], "state": "count", "done": False,
                    }
    return rows


def eligible(item):
    return (item.status == "saved" and item.quality == "valid" and not item.purged
            and (item.decision or {}).get("work_version") == 1
            and (not item.appeal or item.appeal.get("resolved_at")))


def project(db, staff, capture=None):
    session = DailyMeetingSession
    if capture:
        items = [capture]
    else:
        items = db.scalars(select(session).where(
            session.store_id == staff.store_id, session.status == "saved", session.quality == "valid",
            session.retention_until > datetime.now(UTC), session.decision.is_not(None))
            .order_by(session.created_at.desc()))
    links = [(item, link) for item in items if eligible(item) for link in item.decision.get("links", [])]
    kinds = {"cycle", "stock", "issue"} if capture else {link["kind"] for _, link in links}
    sources = candidates(db, staff, kinds)
    counts = {}
    skus = {link["ref"] for _, link in links if link["kind"] == "stock"}
    if skus:
        events = db.scalars(select(StoreStockEvent).where(
            StoreStockEvent.store_id == staff.store_id, StoreStockEvent.sku.in_(skus),
            StoreStockEvent.kind == "count").order_by(StoreStockEvent.created_at))
        for event in events:
            counts.setdefault(event.sku, []).append(event)
    linked, assigned = [], set()
    for item, link in links:
        key = link["kind"], link["ref"]
        assigned.add(key)
        row = sources.get(key, {"title": link["title"], "state": "unavailable", "done": False, "detail": ""})
        if key[0] == "stock":
            for event in counts.get(key[1], []):
                if event.created_at.replace(tzinfo=event.created_at.tzinfo or UTC) > datetime.fromisoformat(link["at"]):
                    row = {**row, "state": "counted", "done": True,
                           "detail": f"{event.business_day} · {event.quantity.normalize():f} {event.stock_unit}"}
                    break
        linked.append({**row, "kind": key[0], "ref": key[1], "capture_id": item.capture_id, "day": item.business_date})
    choices = [{"kind": kind, "ref": ref, **row} for (kind, ref), row in sources.items()
               if capture and not row["done"] and (kind, ref) not in assigned]
    return {"store_id": staff.store_id, "staff_id": staff.id, "items": linked, "choices": choices}
