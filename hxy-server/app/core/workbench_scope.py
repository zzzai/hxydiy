"""Per-store rollout for the technician workbench."""
from typing import Literal

from app.core.config import settings

Feature = Literal["training", "feedback", "followups"]


def store_enabled(feature: Feature, store_id: int | None) -> bool:
    if type(store_id) is not int or store_id < 1:
        return False
    configured = {
        "training": settings.technician_training_stores,
        "feedback": settings.technician_feedback_stores,
        "followups": settings.technician_followup_stores,
    }.get(feature)
    if not configured:
        return False
    values = [item.strip() for item in configured.split(",")]
    if not all(item.isascii() and item.isdecimal() and not item.startswith("0") for item in values):
        return False
    return str(store_id) in values
