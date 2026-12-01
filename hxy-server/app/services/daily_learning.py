"""Store-approved daily enrollment; each run covers only the current Shanghai date."""
import asyncio
import logging
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.exc import OperationalError, TimeoutError as PoolTimeout

from app.core.config import settings
from app.core.workbench_scope import store_enabled
from app.db.session import SessionLocal
from app.domain.foot_practice_bank import PRACTICE_VERSION
from app.domain.learning_cycle import cycle_state
from app.domain.learning_daily import SHANGHAI, aware, normalize_plan
from app.models import AuditLog, Staff, Store
from app.models.staff_learning import LearningCourseVersion as Course, StaffLearningAssignment as Assignment, StaffLearningEvent as Event
from app.services.learning_assignments import assign_course, assignable_courses, checked_content, content_hash, error, roster_query
from app.services.learning_practice import plan_history
from app.services.member_followups import staff_for_store

logger = logging.getLogger(__name__)
POLICY_ACTION = "staff_learning_daily_policy"
CURRICULUM = (
    ("culture-hxy-01", "20261102-v1"), ("culture-hxy-02", "20261102-v1"),
    ("culture-hxy-03", "20261102-v1"), ("culture-hxy-04", "20261102-v1"),
    ("foot-landmarks-reflex-01", "20261201-v1"),
    ("culture-hxy-05", "20261102-v1"), ("culture-hxy-06", "20261102-v1"),
    ("handbook-brand", "20261119-v1.1"), ("handbook-consent", "20261119-v1.1"),
    ("handbook-handover", "20261119-v1.1"), ("handbook-spa", "20261119-v1.1"),
    ("handbook-footcare", "20261119-v1.1"),
)


def latest_policy(db, store_id):
    return db.scalar(select(AuditLog).where(AuditLog.store_id == store_id, AuditLog.action == POLICY_ACTION)
                     .order_by(AuditLog.id.desc()).limit(1))


def lock_store(db, store_id):
    return db.scalar(select(Store.id).where(Store.id == store_id, Store.status == "open").with_for_update(key_share=True))


def eligible_staff(db, staff_id, store_id, *, technician_id=None, role="technician", lock=False):
    staff = staff_for_store(db, staff_id, store_id, role=role, technician_id=technician_id, lock=lock)
    return staff if staff and staff.temporary_expires_at is None else None


def policy_view(db, store_id):
    policy = latest_policy(db, store_id)
    roster = [staff for staff in db.scalars(roster_query(store_id)) if eligible_staff(db, staff.id, store_id)]
    selected = dict(policy.detail["members"]) if policy else {}
    matched = [p.id for p in roster if selected.get(p.id) == p.technician_id]
    return {
        "storeId": store_id, "revision": policy.id if policy else 0, "enabled": bool(policy and policy.detail["enabled"]),
        "roster": [{"id": p.id, "name": p.name} for p in roster], "selected": matched,
        "unavailableCount": len(selected) - len(matched),
        "managerAvailable": not policy or bool(eligible_staff(db, int(policy.actor_id), store_id, role="manager")),
    }


def save_policy(db, manager, enabled, staff_ids, revision):
    store_id = manager.store_id
    if not lock_store(db, store_id) or not eligible_staff(db, manager.id, store_id, role="manager", lock=True):
        raise error(403, "LEARNING_MANAGER_REQUIRED", "请使用本店正式店长身份确认名单")
    previous = latest_policy(db, store_id)
    if len(set(staff_ids)) != len(staff_ids) or (enabled and not staff_ids):
        raise error(422, "LEARNING_ROSTER_INVALID", "请选择正式在岗技师，每人只选一次")
    if enabled:
        members = []
        for staff_id in sorted(staff_ids):
            staff = eligible_staff(db, staff_id, store_id, lock=True)
            if not staff:
                raise error(422, "LEARNING_ROSTER_INVALID", "名单有变化，请刷新后重新选择本店正式技师")
            members.append([staff.id, staff.technician_id])
    else:
        members = previous.detail["members"] if previous else []
    detail = {"enabled": enabled, "members": members}
    if previous and previous.detail == detail and previous.actor_id == str(manager.id):
        return
    if revision != (previous.id if previous else 0):
        raise error(409, "LEARNING_POLICY_CONFLICT", "另一位店长已更新名单，请重新查看")
    if not enabled and not previous:
        return
    db.add(AuditLog(actor_type="staff", actor_id=str(manager.id), actor_role="manager", store_id=store_id,
                    scope_type="store", scope_id=store_id, action=POLICY_ACTION, entity_type="daily_learning",
                    entity_id=str(store_id), detail=detail))
    db.flush()
    if enabled:
        previous_members = set()
        if previous and previous.detail["enabled"] and previous.actor_id == str(manager.id):
            previous_members = {tuple(member) for member in previous.detail["members"]}
        additions = {staff_id for staff_id, tech_id in members if (staff_id, tech_id) not in previous_members}
        if additions:
            assign_today(db, store_id, utc_now(), staff_ids=additions)


def approved_rotation(db, store_id):
    codes = [code for code, _ in CURRICULUM]
    rows = db.scalars(select(Course).where(Course.status == "published", Course.code.in_(codes)).with_for_update(read=True))
    eligible = {(c.code, c.version): c for c in assignable_courses(rows, store_id)}
    rotation = [eligible[key] for key in CURRICULUM if key in eligible]
    for course in rotation:
        checked_content(course)
    return rotation


def learning_for_day(db, learner, rotation, now):
    today = aware(now).astimezone(SHANGHAI).date().isoformat()
    previous = list(db.execute(select(Event, Assignment, Course)
        .join(Assignment, Assignment.id == Event.assignment_id).join(Course, Course.id == Assignment.course_version_id)
        .where(Event.store_id == learner.store_id, Assignment.store_id == learner.store_id,
               Assignment.staff_id == learner.id, Event.kind == "assign",
               Event.payload["daily_plan"]["learning_date"].as_string() <= today)))
    last_days = {}
    practice = []
    for plan, assignment, course in previous:
        day = plan.payload["daily_plan"]["learning_date"]
        if day == today:
            return None
        last_days[course.code] = max(last_days.get(course.code, ""), day)
        if plan.payload.get("practice_version") == PRACTICE_VERSION and course in rotation:
            practice.append((plan, assignment, course))
    firsts, events = plan_history(db, practice)
    for plan, _, _ in practice:
        history = events[plan.id]
        if cycle_state(firsts.get(plan.id), history, now)["stage"] == "retest":
            return None
        if any(e.kind == "retest" and aware(e.created_at).astimezone(SHANGHAI).date().isoformat() == today for e in history):
            return None
    return min(rotation, key=lambda c: last_days.get(c.code, ""), default=None)


def assign_today(db, store_id, now, *, staff_ids=None):
    if not settings.staff_learning_enabled or not store_enabled("training", store_id):
        return 0
    day = aware(now).astimezone(SHANGHAI).date()
    try:
        daily = normalize_plan(day, "23:59", now)
    except ValueError:
        return 0
    if not lock_store(db, store_id):
        return 0
    policy = latest_policy(db, store_id)
    if not policy or not policy.detail["enabled"]:
        return 0
    members = [(person, tech) for person, tech in policy.detail["members"] if staff_ids is None or person in staff_ids]
    if not members:
        return 0
    manager = eligible_staff(db, int(policy.actor_id), store_id, role="manager", lock=True)
    if not manager:
        return 0
    rotation = approved_rotation(db, store_id)
    if not rotation:
        raise error(409, "LEARNING_NO_DAILY_CURRICULUM", "本店缺少已发布的每日课程")
    created = 0
    for staff_id, tech_id in members:
        # Manual scheduling locks this same staff row before looking for an assignment.
        db.scalar(select(Staff.id).where(Staff.id == staff_id, Staff.store_id == store_id).with_for_update())
        learner = eligible_staff(db, staff_id, store_id, technician_id=tech_id, lock=True)
        if not learner:
            continue
        course = learning_for_day(db, learner, rotation, now)
        if course:
            key = f"system.daily.{store_id}.{staff_id}.{day.isoformat()}"
            assign_course(db, manager, learner, course, daily, key, content_hash([key, course.id, policy.id]),
                          policy_id=policy.id)
            created += 1
    return created


def catch_up_learner(db, learner, now):
    if not store_enabled("training", learner.store_id):
        return 0
    policy = latest_policy(db, learner.store_id)
    if not policy or not policy.detail["enabled"] or [learner.id, learner.technician_id] not in policy.detail["members"]:
        return 0
    return assign_today(db, learner.store_id, now, staff_ids={learner.id})


def utc_now():
    return datetime.now(UTC)


def next_midnight(now):
    day = aware(now).astimezone(SHANGHAI).date() + timedelta(days=1)
    return datetime.combine(day, time.min, SHANGHAI)


def run_once(store_ids=None, *, factory=SessionLocal):
    if store_ids is None:
        with factory() as db:
            store_ids = list(db.scalars(select(AuditLog.store_id).where(AuditLog.action == POLICY_ACTION).distinct()))
    failed = set()
    for store_id in store_ids:
        if not store_enabled("training", store_id):
            continue
        try:
            with factory.begin() as db:
                policy = latest_policy(db, store_id)
                if policy and policy.detail["enabled"]:
                    assign_today(db, store_id, utc_now())
        except (OperationalError, PoolTimeout):
            failed.add(store_id)
            logger.exception("Transient daily learning failure for store %s", store_id)
        except Exception:
            logger.exception("Daily learning scheduling failed for store %s", store_id)
    return failed


async def wait_until(stop, deadline):
    while not stop.is_set():
        seconds = (deadline - utc_now()).total_seconds()
        if seconds <= 0:
            return
        try:
            await asyncio.wait_for(stop.wait(), timeout=seconds)
        except TimeoutError:
            pass


async def run_worker(stop):
    while not stop.is_set():
        midnight = next_midnight(utc_now())
        failed = None
        for delay in (0, 10, 30):
            if delay:
                retry_at = utc_now() + timedelta(minutes=delay)
                if retry_at >= midnight:
                    break
                await wait_until(stop, retry_at)
            if stop.is_set():
                return
            if utc_now() >= midnight:
                break
            try:
                failed = await asyncio.to_thread(run_once, failed)
                if not failed:
                    break
            except (OperationalError, PoolTimeout):
                logger.exception("Daily learning scheduler could not read policies")
            except Exception:
                logger.exception("Daily learning scheduler stopped this day's run")
                break
        await wait_until(stop, midnight)
