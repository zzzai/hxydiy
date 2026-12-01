"""Learning history and automatic practice for explicitly enrolled daily plans."""
from collections import defaultdict

import sqlalchemy as sa

from app.domain import foot_practice_bank as bank
from app.models.learning_cycle import LearningPracticeEvent as Practice
from app.models.staff_learning import StaffLearningEvent as Event
from app.services.learning_assignments import content_hash
from app.services.learning_cycle_coach import recommend_order


def plan_history(db, plans):
    first, practice = {}, defaultdict(list)
    if not plans:
        return first, practice
    plan_owners = {plan.id: (assignment.id, assignment.staff_id, assignment.store_id) for plan, assignment, _ in plans}
    assignments = {a.id for _, a, _ in plans}
    for event in db.scalars(sa.select(Event).where(Event.assignment_id.in_(assignments), Event.kind == "submit")
                             .order_by(Event.assignment_revision, Event.id)):
        key = event.payload.get("daily_plan_id")
        if plan_owners.get(key) == (event.assignment_id, event.actor_id, event.store_id):
            first.setdefault(key, event)
    for event in db.scalars(sa.select(Practice).where(Practice.plan_id.in_(plan_owners)).order_by(Practice.id)):
        if (event.staff_id, event.store_id) == plan_owners[event.plan_id][1:]:
            practice[event.plan_id].append(event)
    return first, practice


def add_automatic_practice(db, plan, assignment, first, trigger, skills, now):
    if not plan.payload.get("automatic_policy_id") or plan.payload.get("practice_version") != bank.PRACTICE_VERSION:
        return None
    payload = recommend_order(skills, allow_ai=False)
    payload.update(version=bank.PRACTICE_VERSION, first_attempt_id=first.id, origin="daily_automation")
    event = Practice(store_id=assignment.store_id, staff_id=assignment.staff_id, plan_id=plan.id,
                     actor_id=plan.actor_id, kind="recommend", request_id=f"auto.{trigger.kind}.{trigger.id}",
                     fingerprint=content_hash([plan.id, trigger.kind, trigger.id, skills]),
                     payload=payload, created_at=now)
    db.add(event)
    db.flush()
    return event
