"""Store-scoped counts for both customer review channels."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select, union_all
from sqlalchemy.orm import Session

from app.models import ServiceFeedback, VisitFeedback


def review_totals(
    db: Session, store_ids: Sequence[int], start_at: datetime | None = None, end_at: datetime | None = None,
) -> dict[int, dict[str, int]]:
    if not store_ids:
        return {}
    sources = []
    for model in (ServiceFeedback, VisitFeedback):
        query = select(model.store_id, model.rating, model.follow_up_status).where(model.store_id.in_(store_ids))
        if start_at is not None:
            query = query.where(model.created_at >= start_at)
        if end_at is not None:
            query = query.where(model.created_at < end_at)
        sources.append(query)
    reviews = union_all(*sources).subquery()
    low = reviews.c.rating <= 2
    groups = select(
        reviews.c.store_id,
        func.count().label("review_count"),
        func.sum(reviews.c.rating).label("rating_sum"),
        func.count().filter(low).label("low_rating_count"),
        func.count().filter(low, reviews.c.follow_up_status == "open").label("pending_low_rating_count"),
    ).group_by(reviews.c.store_id)
    totals = {}
    for row in db.execute(groups).mappings():
        values = dict(row)
        totals[values.pop("store_id")] = values
    return totals
