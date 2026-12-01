"""One-time enrollment for the signed-in manager's own store."""
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from sqlalchemy.orm import Session

from app.api.staff_learning import actor, error, snapshot
from app.core.workbench_scope import store_enabled
from app.db.session import get_db
from app.services.daily_learning import catch_up_learner, eligible_staff, policy_view, save_policy, utc_now

router = APIRouter(prefix="/staff-learning", tags=["staff-learning"])


class DailyRoster(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool
    staff_ids: list[Annotated[StrictInt, Field(gt=0)]] = Field(max_length=200)
    expected_revision: StrictInt = Field(ge=0)


class RosterEntry(BaseModel):
    id: int
    name: str


class DailyPolicy(BaseModel):
    storeId: int
    revision: int
    enabled: bool
    roster: list[RosterEntry]
    selected: list[int]
    unavailableCount: int
    managerAvailable: bool


def current_manager(db, request, authorization):
    staff, role = actor(authorization, db, request)
    if not store_enabled("training", staff.store_id):
        raise error(404, "LEARNING_CYCLE_DISABLED", "本店尚未开放每日训练")
    if role != "manager" or not eligible_staff(db, staff.id, staff.store_id, role="manager"):
        raise error(403, "LEARNING_MANAGER_REQUIRED", "请使用本店正式店长身份确认名单")
    return staff


@router.get("/daily-automation", response_model=DailyPolicy)
def get_daily_automation(request: Request, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    manager = current_manager(db, request, authorization)
    return policy_view(db, manager.store_id)


@router.put("/daily-automation", response_model=DailyPolicy)
def update_daily_automation(body: DailyRoster, request: Request, authorization: str | None = Header(None),
                            db: Session = Depends(get_db)):
    manager = current_manager(db, request, authorization)
    save_policy(db, manager, body.enabled, body.staff_ids, body.expected_revision)
    result = policy_view(db, manager.store_id)
    db.commit()
    return result


class OpenToday(BaseModel):
    model_config = ConfigDict(extra="forbid")


@router.post("/today/open")
def open_today(request: Request, body: OpenToday, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, role = actor(authorization, db, request)
    if role != "technician":
        raise error(403, "LEARNING_TECHNICIAN_REQUIRED", "请由技师本人打开今日学习")
    result = snapshot(db, staff, role)
    if any(task.get("learningDate") == result["learningToday"] for task in result["dailyTasks"]):
        return result
    if catch_up_learner(db, staff, utc_now()):
        db.flush()
        result = snapshot(db, staff, role)
    db.commit()
    return result
