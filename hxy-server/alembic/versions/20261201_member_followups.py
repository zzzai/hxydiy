"""Store-owned follow-up promises, results and personal reminder receipts."""

from alembic import op
import sqlalchemy as sa


revision = "20261201_member_followups"
down_revision = "20261201_service_feedback"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("member_followup_tasks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("grant_id", sa.Integer, sa.ForeignKey("technician_service_grants.id"), nullable=False),
        sa.Column("store_id", sa.Integer, sa.ForeignKey("stores.id"), nullable=False),
        sa.Column("customer_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("reason", sa.String(200), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("staff.id"), nullable=False),
        sa.Column("owner_staff_id", sa.Integer, sa.ForeignKey("staff.id")),
        sa.Column("owner_technician_id", sa.Integer, sa.ForeignKey("technicians.id")),
        sa.Column("owner_role", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True)),
        sa.Column("original_due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("store_id", "grant_id", name="uq_followup_store_grant"),
        sa.CheckConstraint("status IN ('pending','awaiting_reply','replied','closed','stopped')", name="ck_followup_status"),
        sa.CheckConstraint("owner_role IN ('technician','manager')", name="ck_followup_owner_role"))
    op.create_index("ix_followup_due", "member_followup_tasks", ["status", "due_at"])
    op.create_index("ix_followup_owner", "member_followup_tasks", ["store_id", "owner_staff_id"])
    op.create_table("member_followup_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("task_id", sa.String(36), sa.ForeignKey("member_followup_tasks.id"), nullable=False),
        sa.Column("store_id", sa.Integer, sa.ForeignKey("stores.id"), nullable=False),
        sa.Column("customer_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("actor_id", sa.Integer, sa.ForeignKey("staff.id")),
        sa.Column("owner_staff_id", sa.Integer, sa.ForeignKey("staff.id")),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("note", sa.String(500), nullable=False),
        sa.Column("next_at", sa.DateTime(timezone=True)),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("request_key", sa.String(96)), sa.Column("request_hash", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("store_id", "actor_id", "request_key", name="uq_followup_actor_request"))
    op.create_index("ix_followup_stop", "member_followup_events", ["store_id", "customer_id", "kind"])
    predicate = sa.text("kind NOT IN ('matched','opening_draft')")
    op.create_index("uq_followup_event_version", "member_followup_events", ["task_id", "version"],
                    unique=True, postgresql_where=predicate, sqlite_where=predicate)
    op.create_table("member_followup_deliveries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("task_id", sa.String(36), sa.ForeignKey("member_followup_tasks.id"), nullable=False),
        sa.Column("task_version", sa.Integer, nullable=False),
        sa.Column("staff_id", sa.Integer, sa.ForeignKey("staff.id"), nullable=False),
        sa.Column("binding_id", sa.Integer, sa.ForeignKey("staff_external_identities.id"), nullable=False),
        sa.Column("binding_version", sa.Integer, nullable=False),
        sa.Column("state", sa.String(16), nullable=False), sa.Column("opened_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("task_id", "task_version", name="uq_followup_delivery_cycle"),
        sa.CheckConstraint("state IN ('claimed','accepted','rejected','unknown','suppressed')", name="ck_followup_delivery_state"))


def downgrade():
    connection = op.get_bind()
    names = ("member_followup_deliveries", "member_followup_events", "member_followup_tasks")
    if connection.dialect.name == "postgresql":
        connection.execute(sa.text("LOCK TABLE member_followup_tasks, member_followup_events, member_followup_deliveries IN ACCESS EXCLUSIVE MODE"))
    if connection.dialect.name == "sqlite":
        # Acquire the write lock even if the table is empty.
        connection.execute(sa.text("UPDATE member_followup_tasks SET version = version WHERE 0"))
    for name in names:
        if connection.execute(sa.text(f"SELECT 1 FROM {name} LIMIT 1")).first():
            raise RuntimeError("Refusing to remove recorded follow-up data")
    for name in names:
        op.drop_table(name)
