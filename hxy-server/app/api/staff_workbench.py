from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.api.admin import _current_staff, normalize_staff_role
from app.api.technician import current_technician
from app.core.config import settings
from app.core.workbench_scope import store_enabled
from app.db.session import get_db

router = APIRouter(prefix="/staff-workbench", tags=["staff-workbench"])


@router.get("/capabilities")
def capabilities(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    actor = _current_staff(authorization, db)
    role = normalize_staff_role(actor.role, actor.technician_id)
    if role not in {"manager", "technician"} or not actor.store_id:
        raise HTTPException(403, "请进入本店员工工作台")
    if role == "technician":
        current_technician(authorization, db)
    return {
        "staff_id": actor.id, "store_id": actor.store_id,
        "training": bool(settings.staff_learning_enabled and store_enabled("training", actor.store_id)),
        "feedback": store_enabled("feedback", actor.store_id),
        "followups": store_enabled("followups", actor.store_id),
    }
