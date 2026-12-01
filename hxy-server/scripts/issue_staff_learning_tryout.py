"""Issue one expiring lesson tryout to a named, verified store manager with a technician profile."""
import argparse
from datetime import UTC, datetime, timedelta
import hmac
import json
from uuid import UUID

from sqlalchemy import select, text

from app.api.learning_tryouts import ENTITY, INVITATION
from app.api.staff_learning import checked_content, content_hash
from app.core.config import settings
from app.db.session import SessionLocal
from app.domain.learning_content import applies_to_store
from app.models import AuditLog, Staff, StaffExternalIdentity
from app.models.staff_learning import LearningCourseVersion
from app.services import wecom_staff


def issue(db, *, key, store_id, name, course_code, version, expires_at, expected=None):
    now = datetime.now(UTC)
    if expires_at.tzinfo is None or not now < expires_at <= now + timedelta(days=7):
        raise ValueError("Expiry must be in the next seven days")
    if not settings.staff_learning_enabled or not settings.wecom_staff_enabled:
        raise ValueError("Learning and corporate login must be enabled")
    if expected and db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                   {"key": f"staff-learning-tryout:{key}"})
    query = select(StaffExternalIdentity).join(Staff, Staff.id == StaffExternalIdentity.staff_id).where(
        Staff.name == name, Staff.store_id == store_id, Staff.status == "active", Staff.role == "manager",
        Staff.technician_id.is_not(None), StaffExternalIdentity.technician_id == Staff.technician_id,
        StaffExternalIdentity.store_id == store_id, StaffExternalIdentity.corp_id == settings.wecom_corp_id,
        StaffExternalIdentity.provider == "wecom", StaffExternalIdentity.status == "active",
    )
    binding = db.execute(query.with_for_update() if expected else query).scalar_one()
    person = wecom_staff.local_binding(db, binding)
    wecom_staff.get_wecom_provider().verify_member(binding.userid, expected_name=name)
    course = db.execute(select(LearningCourseVersion).where(
        LearningCourseVersion.code == course_code, LearningCourseVersion.version == version,
        LearningCourseVersion.status == "published",
    )).scalar_one()
    if not course.approval_reference.strip() or not applies_to_store(checked_content(course), store_id):
        raise ValueError("Published lesson is unavailable in this store")
    detail = dict(staff_id=person.id, technician_id=person.technician_id,
                  wecom_binding=[binding.id, binding.binding_version], course_version_id=course.id,
                  content_sha256=course.content_sha256, expires_at=expires_at.astimezone(UTC).isoformat())
    fingerprint = content_hash({"key": str(key), "store_id": store_id, "name": name, "course": course_code,
                                "version": version, "detail": detail})
    if expected is not None and not hmac.compare_digest(expected, fingerprint):
        raise ValueError("Verified input differs from preview")
    previous = db.execute(select(AuditLog).where(
        AuditLog.entity_type == ENTITY, AuditLog.entity_id == str(key), AuditLog.action == INVITATION,
    )).scalar_one_or_none()
    if previous and (previous.store_id != store_id or previous.detail != detail):
        raise ValueError("Invitation identifier already belongs to a different plan")
    status = "already_issued" if previous else "preview"
    if expected and not previous:
        db.add(AuditLog(actor_type="system", actor_id="staff-learning-operator", store_id=store_id,
                        scope_type="store", scope_id=store_id, action=INVITATION, entity_type=ENTITY,
                        entity_id=str(key), detail=detail))
        db.flush()
        status = "issued"
    return {"status": status, "preview_sha256": fingerprint, "course": course_code, "version": version,
            "store_id": store_id, "sections": len(course.content["sections"]),
            "questions": len(course.content["questions"]), "expires_at": detail["expires_at"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", type=UUID, required=True)
    parser.add_argument("--store-id", type=int, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--course", dest="course_code", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--expires-at", type=datetime.fromisoformat, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--expect", dest="expected")
    args = vars(parser.parse_args())
    apply = args.pop("apply")
    if apply != bool(args["expected"]) or args["expected"] == "":
        parser.error("Use --apply and --expect together")
    with SessionLocal.begin() as db:
        result = issue(db, **args)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
