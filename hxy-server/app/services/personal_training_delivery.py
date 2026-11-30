"""Claim once before sending; ambiguous outcomes are never retried automatically."""
from urllib.parse import urlsplit
from datetime import UTC, datetime, timedelta
from fastapi import HTTPException
from sqlalchemy import select
from app.core.config import settings
from app.core.workbench_scope import store_enabled
from app.db.session import SessionLocal
from app.models import Staff, Technician
from app.api.staff_learning import assignable_courses, checked_content
from app.models.staff_learning import LearningCourseVersion
from app.models.personal_training import PersonalTrainingGoal, TrainingNotification
from app.models.staff_external_identity import StaffExternalIdentity
from app.services.wecom_staff import WecomMessageRejected, WecomProviderError, get_wecom_provider, local_binding, configured_urls


def dispatch_one(enabled=False):
    if not enabled or not settings.personal_training_delivery_enabled:
        return 'disabled'
    with SessionLocal() as db:
        delivery = db.scalar(select(TrainingNotification).where(TrainingNotification.status == 'pending').order_by(TrainingNotification.created_at, TrainingNotification.id).with_for_update(skip_locked=True))
        if not delivery:
            return 'empty'
        delivery.status = 'sending'; delivery.claimed_at = datetime.now(UTC)
        delivery_id = delivery.id
        db.commit()
    with SessionLocal() as db:
        delivery = db.get(TrainingNotification, delivery_id)
        if not delivery or delivery.status != 'sending':
            return 'unavailable'
        person = db.scalar(select(Staff).where(Staff.id == delivery.staff_id).with_for_update())
        tech = db.scalar(select(Technician).where(Technician.id == person.technician_id).with_for_update()) if person and person.technician_id else None
        goal = db.scalar(select(PersonalTrainingGoal).where(PersonalTrainingGoal.id == delivery.goal_id).with_for_update())
        binding = db.scalar(select(StaffExternalIdentity).where(StaffExternalIdentity.staff_id == delivery.staff_id, StaffExternalIdentity.store_id == delivery.store_id, StaffExternalIdentity.provider == 'wecom', StaffExternalIdentity.corp_id == settings.wecom_corp_id, StaffExternalIdentity.status == 'active').with_for_update())
        delivery = db.scalar(select(TrainingNotification).where(TrainingNotification.id == delivery_id).with_for_update().execution_options(populate_existing=True))
        if not delivery or delivery.status != 'sending':
            return 'unavailable'
        if not settings.personal_training_delivery_enabled:
            delivery.status = 'pending'; delivery.claimed_at = None; db.commit(); return 'disabled'
        if not store_enabled('training', delivery.store_id):
            delivery.status = 'blocked'; delivery.receipt = {'reason': 'store_disabled'}; db.commit(); return 'blocked'
        origin = urlsplit(settings.wecom_callback_url)
        if not person or person.status != 'active' or person.store_id != delivery.store_id or person.role != 'technician' or not tech or tech.store_id != delivery.store_id or tech.status not in ('available','busy') or not goal or goal.status != 'active' or not binding or origin.scheme != 'https' or not origin.netloc:
            delivery.status = 'blocked'; delivery.receipt = {'reason': 'identity_unavailable'}; db.commit(); return 'blocked'
        try:
            configured_urls()
            course = db.get(LearningCourseVersion, goal.course_version_id)
            if not course: raise HTTPException(status_code=409)
            versions = list(db.scalars(select(LearningCourseVersion).where(LearningCourseVersion.code == course.code)))
            if course.status != 'published' or not course.approval_reference.strip() or course.id not in {entry.id for entry in assignable_courses(versions, goal.store_id)}:
                raise HTTPException(status_code=409)
            checked_content(course)
            local_binding(db, binding)
            get_wecom_provider().verify_member(binding.userid)
        except (WecomProviderError, HTTPException):
            delivery.status = 'blocked'; delivery.receipt = {'reason': 'verification_unavailable'}; db.commit(); return 'blocked'
        delivery.identity_id = binding.id; delivery.binding_version = binding.binding_version
        url = f'{origin.scheme}://{origin.netloc}/technician/wecom?training={delivery.id}'
        try:
            receipt = get_wecom_provider().send_textcard([binding.userid], '有一项新的学习安排', '打开查看本人的学习任务。', url, '查看学习')
            delivery.status = 'accepted' if receipt.status == 'accepted' and receipt.accepted_count == 1 else 'rejected'
            delivery.receipt = {'accepted': receipt.accepted_count, 'invalid': receipt.invalid_count}
        except WecomMessageRejected:
            delivery.status, delivery.receipt = 'rejected', {'reason': 'provider_rejected'}
        except WecomProviderError:
            delivery.status, delivery.receipt = 'unknown', {'reason': 'ambiguous_send'}
        status = delivery.status
        db.commit()
        return status


def mark_stale_sends_unknown(enabled=False):
    if not enabled or not settings.personal_training_delivery_enabled:
        return 0
    threshold = datetime.now(UTC) - timedelta(minutes=5)
    with SessionLocal() as db:
        rows = list(db.scalars(select(TrainingNotification).where(TrainingNotification.status == 'sending', TrainingNotification.claimed_at < threshold).with_for_update(skip_locked=True)))
        for delivery in rows:
            delivery.status = 'unknown'; delivery.receipt = {'reason': 'interrupted_send'}
        db.commit()
        return len(rows)
