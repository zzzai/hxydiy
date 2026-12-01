"""Shared enrollment rules for manager and scheduled learning assignments."""
import hashlib
import json
import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.domain.learning_content import applies_to_store
from app.domain.learning_cycle import new_daily_payload
from app.models import Staff
from app.models.operations import Technician
from app.models.staff_learning import StaffLearningAssignment, StaffLearningEvent


def error(status, code, message):
    return HTTPException(status, detail={"code": code, "message": message})


def content_hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def available(course):
    return course.status == "published" and bool(course.approval_reference.strip()) or (
        course.status == "pilot" and settings.environment in {"local", "test"}
    )


def assignable_courses(courses, store_id):
    active = [c for c in courses if available(c) and applies_to_store(c.content, store_id)]
    replaced = {(c.code, c.content["replacesVersion"]) for c in active if "replacesVersion" in c.content}
    eligible = [c for c in active if (c.code, c.version) not in replaced]
    return sorted(eligible, key=lambda c: "storeIds" not in c.content)


def checked_content(course):
    if content_hash(course.content) != course.content_sha256:
        raise error(409, "LEARNING_CONTENT_CHANGED", "课程版本内容需要核验，请联系课程负责人")
    return course.content


def roster_query(store_id):
    return select(Staff).join(Technician, Staff.technician_id == Technician.id).where(
        Staff.store_id == store_id, Technician.store_id == store_id,
        Staff.role == "technician", Staff.status == "active", Technician.status.in_(["available", "busy"])
    ).order_by(Staff.id)


def record(db, staff, assignment, kind, request_id, fingerprint, payload):
    event = StaffLearningEvent(id=str(uuid.uuid4()), store_id=staff.store_id, assignment_id=assignment.id,
        actor_id=staff.id, actor_name=staff.name, request_id=request_id, assignment_revision=assignment.revision,
        fingerprint=fingerprint, kind=kind, payload=payload)
    db.add(event)
    return event


def assign_course(db, staff, learner, course, plan, request_id, fingerprint, *, policy_id=None):
    item = db.scalar(select(StaffLearningAssignment).where(
        StaffLearningAssignment.store_id == staff.store_id, StaffLearningAssignment.staff_id == learner.id,
        StaffLearningAssignment.course_version_id == course.id
    ).with_for_update())
    if not item:
        # A savepoint handles two managers assigning the same course concurrently.
        try:
            with db.begin_nested():
                item = StaffLearningAssignment(id=str(uuid.uuid4()), store_id=staff.store_id, staff_id=learner.id,
                    staff_name=learner.name, course_version_id=course.id, assigned_by=staff.id, revision=0, sections_read=[])
                db.add(item)
                db.flush()
        except IntegrityError:
            item = db.scalar(select(StaffLearningAssignment).where(
                StaffLearningAssignment.store_id == staff.store_id, StaffLearningAssignment.staff_id == learner.id,
                StaffLearningAssignment.course_version_id == course.id
            ))
            if item is None:
                raise
    payload = {}
    if plan is not None:
        existing = next((event for event in db.scalars(select(StaffLearningEvent).where(
            StaffLearningEvent.assignment_id == item.id, StaffLearningEvent.kind == "assign"
        )) if event.payload.get("daily_plan", {}).get("learning_date") == plan["learning_date"]), None)
        if existing:
            if existing.payload["daily_plan"] != plan:
                raise error(409, "LEARNING_DATE_ALREADY_ASSIGNED", "这一天已安排本课，请保留原截止时间")
            payload = {"daily_plan_replay": existing.id}
        else:
            item.revision += 1
            payload = new_daily_payload(plan, course, staff.store_id)
    if policy_id is not None:
        payload["automatic_policy_id"] = policy_id
    return record(db, staff, item, "assign", request_id, fingerprint, payload)
