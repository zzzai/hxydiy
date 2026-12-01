"""Track measured study intervals and supervised practice in new tables."""

from alembic import op
import sqlalchemy as sa


revision = "20261201_learning_cycle"
down_revision = "20261201_member_followups"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("learning_activity_spans",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("store_id", sa.Integer, sa.ForeignKey("stores.id"), nullable=False),
        sa.Column("staff_id", sa.Integer, sa.ForeignKey("staff.id"), nullable=False),
        sa.Column("plan_id", sa.String(36), sa.ForeignKey("staff_learning_events.id"), nullable=False),
        sa.Column("session_id", sa.String(36), nullable=False),
        sa.Column("sequence", sa.Integer, nullable=False), sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("staff_id", "session_id", "sequence", name="uq_learning_span_sequence"),
        sa.CheckConstraint("kind IN ('start','pulse','stop') AND sequence >= 0 AND started_at <= observed_at", name="ck_learning_span"))
    op.create_index("ix_learning_span_latest", "learning_activity_spans", ["store_id", "staff_id", "id"])
    op.create_index("ix_learning_span_plan_time", "learning_activity_spans", ["plan_id", "observed_at"])
    op.create_table("learning_practice_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("store_id", sa.Integer, sa.ForeignKey("stores.id"), nullable=False),
        sa.Column("staff_id", sa.Integer, sa.ForeignKey("staff.id"), nullable=False),
        sa.Column("plan_id", sa.String(36), sa.ForeignKey("staff_learning_events.id"), nullable=False),
        sa.Column("actor_id", sa.Integer, sa.ForeignKey("staff.id"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False), sa.Column("request_id", sa.String(100), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False), sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("plan_id", "actor_id", "request_id", name="uq_learning_practice_request"),
        sa.CheckConstraint("kind IN ('recommend','practice','retest','onsite')", name="ck_learning_practice_kind"))
    op.create_index("ix_learning_practice_plan", "learning_practice_events", ["plan_id", "id"])
    op.create_index("ix_learning_practice_store_time", "learning_practice_events", ["store_id", "created_at"])


def downgrade():
    connection = op.get_bind()
    tables = ("learning_practice_events", "learning_activity_spans")
    if connection.dialect.name == "postgresql":
        connection.execute(sa.text("LOCK TABLE learning_activity_spans, learning_practice_events IN ACCESS EXCLUSIVE MODE"))
    elif connection.dialect.name == "sqlite":
        connection.execute(sa.text("UPDATE learning_activity_spans SET id = id WHERE 0"))
    if any(connection.execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first() for table in tables):
        raise RuntimeError("Refusing to remove learning records")
    for table in tables:
        op.drop_table(table)
