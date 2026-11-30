"""Dispatch personal workbench notices without blocking API requests."""
import asyncio
import logging

from app.core.config import settings
from app.services.member_followup_dispatch import dispatch_due_followups
from app.services.personal_training_delivery import dispatch_one, mark_stale_sends_unknown

logger = logging.getLogger(__name__)


def enabled() -> bool:
    return settings.wecom_staff_enabled and (
        settings.personal_training_delivery_enabled or settings.member_followup_delivery_enabled
    )


def dispatch_training() -> None:
    mark_stale_sends_unknown(enabled=True)
    for _ in range(12):
        if dispatch_one(enabled=True) in ("disabled", "empty"):
            break


async def run_worker(stop: asyncio.Event) -> None:
    while not stop.is_set():
        for active, send in (
            (settings.personal_training_delivery_enabled, dispatch_training),
            (settings.member_followup_delivery_enabled, dispatch_due_followups),
        ):
            if not active or stop.is_set():
                continue
            try:
                await asyncio.to_thread(send)
            except Exception as exc:
                logger.error("Workbench notification cycle failed in %s (%s)", send.__name__, type(exc).__name__)
        try:
            await asyncio.wait_for(stop.wait(), timeout=60)
        except asyncio.TimeoutError:
            continue
