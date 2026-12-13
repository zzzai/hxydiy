"""Only validated, aggregate-only POS snapshots can enter the headquarters projection."""
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.domain.pos_review import PROJECTS

ROOT = Path("/var/lib/hxy-pos-review")
Count = Annotated[int, Field(ge=0, le=2**53 - 1)]


class Aggregate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Period(Aggregate):
    start: date
    through: date
    bills: Count
    gross_cents: Count
    card_bills: Count
    card_cents: Count
    project_bills: Count
    projects: dict[str, Count]
    meituan: Count
    douyin: Count
    dual: Count
    meituan_cents: Count
    douyin_cents: Count

    @model_validator(mode="after")
    def valid(self):
        if (self.start > self.through or not self.projects.keys() <= set(PROJECTS)
                or self.project_bills > min(self.bills, sum(self.projects.values()))
                or self.card_bills > self.bills or self.card_cents > self.gross_cents
                or self.dual > min(self.meituan, self.douyin)
                or self.meituan + self.douyin - self.dual > self.bills
                or self.meituan_cents + self.douyin_cents > self.gross_cents):
            raise ValueError("inconsistent POS period")
        return self


class Quality(Aggregate):
    closed_rows: Count
    excluded: Count
    paired: Count
    no_quantity: Count
    package: Count
    unpaired: Count


class Channel(Aggregate):
    marked_bills: Count
    bills_with_unique_code: Count
    unique_codes: Count
    repeated_codes: Count
    missing_codes: Count
    identified: Count
    eligible_30: Count
    returned_30: Count

    @model_validator(mode="after")
    def valid(self):
        if not (self.returned_30 <= self.eligible_30 <= self.identified <= self.bills_with_unique_code
                <= min(self.marked_bills, self.unique_codes)):
            raise ValueError("invalid POS cohort")
        return self


class Channels(Aggregate):
    meituan: Channel
    douyin: Channel


class Payments(Aggregate):
    paid: Count
    linked: Count
    matched: Count
    matched_cents: Count
    refunds: Count
    other: Count
    duplicate: Count


class StoreTrade(Aggregate):
    version: Literal[1]
    store_id: Count
    store_code: str
    observed: AwareDatetime
    origin: Literal["scheduled", "verified_replay"]
    full: Period
    recent: Period | None
    previous: Period | None
    channels: Channels
    quality: Quality
    payments: Payments

    @model_validator(mode="after")
    def valid(self):
        p, q, total = self.payments, self.quality, self.full
        if (q.closed_rows - q.excluded != total.bills
                or q.paired + q.package + q.unpaired + q.no_quantity != total.bills
                or total.project_bills > q.paired or not p.matched <= p.linked <= p.paid
                or total.meituan != self.channels.meituan.marked_bills
                or total.douyin != self.channels.douyin.marked_bills):
            raise ValueError("inconsistent POS counts")
        for offset, week in ((0, self.recent), (7, self.previous)):
            last = total.through - timedelta(days=offset)
            first = last - timedelta(days=6)
            if ((first >= total.start) != bool(week)
                    or week and (week.start != first or week.through != last
                                 or week.bills > total.bills or week.gross_cents > total.gross_cents)):
                raise ValueError("inconsistent POS week")
        return self


def read_trade(store_id: int, code: str, now: datetime):
    path = ROOT / f"{store_id}.json"
    try:
        if path.is_symlink() or path.stat().st_size > 65536:
            return None
        data = StoreTrade.model_validate_json(path.read_bytes())
        if (data.store_id != store_id or data.store_code != code or data.observed > now
                or data.full.through >= data.observed.astimezone(now.tzinfo).date()):
            return None
        return data.model_dump(mode="json", exclude={"version", "store_id", "store_code"})
    except (OSError, ValueError, OverflowError):
        return None
