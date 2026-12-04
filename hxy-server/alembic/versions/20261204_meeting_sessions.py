"""Add store-scoped recording sessions and their acknowledged WAV parts."""

from alembic import op
import sqlalchemy as sa


revision = "20261204_meeting_sessions"
down_revision = "20261201_learning_cycle"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "daily_meeting_sessions",
        sa.Column("capture_id", sa.String(36), primary_key=True),
        sa.Column("store_id", sa.Integer, sa.ForeignKey("stores.id"), nullable=False),
        sa.Column("staff_id", sa.Integer, sa.ForeignKey("staff.id"), nullable=False),
        sa.Column("business_date", sa.Date, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("saved_at", sa.DateTime(timezone=True)),
        sa.Column("retention_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("purged", sa.Boolean, nullable=False),
        sa.Column("parent_id", sa.String(36), sa.ForeignKey("daily_meeting_sessions.capture_id", ondelete="SET NULL")),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("quality", sa.String(12), nullable=False),
        sa.Column("reason", sa.String(400), nullable=False),
        sa.Column("interrupted", sa.Boolean, nullable=False),
        sa.Column("hard_failure", sa.Boolean, nullable=False),
        sa.Column("audio_hash", sa.String(64), unique=True),
        sa.Column("duplicate_of", sa.String(36), sa.ForeignKey("daily_meeting_sessions.capture_id", ondelete="SET NULL")),
        sa.Column("technical_issues", sa.JSON, nullable=False),
        sa.Column("original_result", sa.JSON),
        sa.Column("reviews", sa.JSON, nullable=False),
        sa.Column("appeal", sa.JSON),
        sa.Column("decision", sa.JSON),
        sa.CheckConstraint("status IN ('open','saved') AND quality IN ('pending','review','valid','invalid')", name="ck_meeting_session_state"),
    )
    op.create_index("ix_meeting_store_day", "daily_meeting_sessions", ["store_id", "business_date"])
    op.create_index("ix_meeting_expiry", "daily_meeting_sessions", ["retention_until"])
    op.create_table(
        "daily_meeting_parts",
        sa.Column("capture_id", sa.String(36), sa.ForeignKey("daily_meeting_sessions.capture_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("index", sa.Integer, primary_key=True),
        sa.Column("media_id", sa.Integer, sa.ForeignKey("media_assets.id"), unique=True, nullable=False),
        sa.Column("duration_seconds", sa.Float, nullable=False),
        sa.Column("pcm_hash", sa.String(64), nullable=False),
        sa.Column("block_hashes", sa.String, nullable=False),
        sa.Column("silent", sa.Boolean, nullable=False),
        sa.Column("asr_status", sa.String(16), nullable=False),
        sa.Column("asr_started_at", sa.DateTime(timezone=True)),
        sa.Column("transcript", sa.String),
        sa.CheckConstraint('"index" >= 0 AND duration_seconds > 0', name="ck_meeting_part_samples"),
    )


def downgrade():
    db = op.get_bind()
    if db.dialect.name == "postgresql":
        db.execute(sa.text("LOCK TABLE daily_meeting_sessions, daily_meeting_parts IN ACCESS EXCLUSIVE MODE"))
    elif db.dialect.name == "sqlite":
        db.execute(sa.text("UPDATE daily_meeting_sessions SET status = status WHERE 0"))
    if db.execute(sa.text("SELECT 1 FROM daily_meeting_sessions LIMIT 1")).first():
        raise RuntimeError("Refusing to remove meeting receipts")
    op.drop_table("daily_meeting_parts")
    op.drop_table("daily_meeting_sessions")
