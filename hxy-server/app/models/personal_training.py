from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column
from datetime import datetime
from app.db.session import Base


class TrainingObservation(Base):
    __tablename__ = 'training_observations'
    __table_args__ = (UniqueConstraint('store_id', 'actor_id', 'request_id', name='uq_training_observation_request'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey('stores.id'), index=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey('staff.id'), index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey('staff.id'))
    request_id: Mapped[str] = mapped_column(String(100))
    fingerprint: Mapped[str] = mapped_column(String(64))
    goal_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    kind: Mapped[str] = mapped_column(String(32), default='initial')
    context: Mapped[str] = mapped_column(String(200))
    strength: Mapped[str] = mapped_column(String(500), default='')
    action: Mapped[str] = mapped_column(String(500))
    observed_on: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PersonalTrainingGoal(Base):
    __tablename__ = 'personal_training_goals'
    __table_args__ = (
        UniqueConstraint('store_id', 'actor_id', 'request_id', name='uq_personal_training_request'),
        Index('uq_personal_training_active', 'store_id', 'staff_id', unique=True, postgresql_where=text("status = 'active'"), sqlite_where=text("status = 'active'")),
        CheckConstraint("status IN ('active','complete','cancelled')", name='ck_personal_training_status'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey('stores.id'), index=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey('staff.id'), index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey('staff.id'))
    request_id: Mapped[str] = mapped_column(String(100))
    fingerprint: Mapped[str] = mapped_column(String(64))
    observation_id: Mapped[str] = mapped_column(ForeignKey('training_observations.id'))
    course_version_id: Mapped[str] = mapped_column(ForeignKey('learning_course_versions.id'))
    assignment_id: Mapped[str] = mapped_column(ForeignKey('staff_learning_assignments.id'))
    daily_plan_id: Mapped[str] = mapped_column(ForeignKey('staff_learning_events.id'))
    action: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), default='active')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TrainingNotification(Base):
    __tablename__ = 'training_notification_outbox'
    __table_args__ = (
        UniqueConstraint('goal_id', 'staff_id', name='uq_training_notification_goal_staff'),
        CheckConstraint("status IN ('pending','sending','accepted','rejected','unknown','blocked','cancelled')", name='ck_training_notification_status'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey('stores.id'), index=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey('staff.id'), index=True)
    goal_id: Mapped[str] = mapped_column(ForeignKey('personal_training_goals.id'))
    status: Mapped[str] = mapped_column(String(16), default='pending')
    identity_id: Mapped[int | None] = mapped_column(ForeignKey('staff_external_identities.id'), nullable=True)
    binding_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    receipt: Mapped[dict] = mapped_column(JSON, default=dict)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
