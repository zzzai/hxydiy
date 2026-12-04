"""Schema additions excluded when constructing pre-workbench migration fixtures."""

EXPECTED_HEAD = "20261204_meeting_sessions"

LATER_WORKBENCH_TABLES = {
    "training_observations", "personal_training_goals", "training_notification_outbox",
    "technician_service_grants", "technician_service_notes", "technician_service_handoffs",
    "member_followup_tasks", "member_followup_events", "member_followup_deliveries",
    "learning_activity_spans", "learning_practice_events",
    "daily_meeting_sessions", "daily_meeting_parts",
}
