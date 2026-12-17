"""Store-manager complete data endpoints (owner-authorized 2026-12-17).

All access is scoped to the manager's own store from the server session and is
audited for sensitive record/report/AI reads. No request parameter can select a
different store. Read-only: existing manager/legacy flows remain the write path.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.admin import _current_staff, normalize_staff_role
from app.api.admin_v2 import _require_store_data_reader, _staff_store_id
from app.db.session import get_db
from app.models import AuditLog
from app.services import manager_ai
from app.services import manager_records as records

router = APIRouter(prefix="/admin/v2/manager", tags=["manager-all-data"])


def _scope(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff = _current_staff(authorization, db)
    _require_store_data_reader(staff)
    return staff, _staff_store_id(staff)


def _only_query(request: Request, allowed: set[str]) -> None:
    if set(request.query_params) - allowed:
        raise HTTPException(422, "门店由当前登录身份确定，不接受额外门店或身份参数")


def _audit(db: Session, staff, store_id: int, action: str, entity_type: str, entity_id: str | int, detail: dict | None = None):
    actor_role = normalize_staff_role(getattr(staff, "role", None), getattr(staff, "technician_id", None)) or "manager"
    db.add(AuditLog(
        actor_type="staff", actor_id=str(staff.id), actor_role=actor_role, store_id=store_id,
        scope_type="store", scope_id=store_id, action=action, entity_type=entity_type,
        entity_id=str(entity_id), detail=detail or {},
    ))
    db.commit()


def _no_store(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


@router.get("/member-directory")
def member_directory(request: Request, response: Response, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    _no_store(response)
    _only_query(request, set())
    staff, store_id = _scope(authorization, db)
    result = records.member_directory(db, store_id)
    result["can_view_phone"] = True
    result["data_authorization"] = "店长本店全量数据授权（2026-12-17）"
    _audit(db, staff, store_id, "manager_view_member_directory", "store", store_id, {
        "member_count": result.get("total"), "can_view_phone": True,
    })
    return result


@router.get("/member-records/{member_id}")
def member_records(member_id: int, request: Request, response: Response, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    _no_store(response)
    _only_query(request, set())
    staff, store_id = _scope(authorization, db)
    result = records.member_record(db, store_id, member_id)
    if result is None:
        raise HTTPException(404, "本店没有该会员的档案")
    _audit(db, staff, store_id, "manager_view_member_record", "user", member_id, {
        "sections": ["member", "cards", "benefits", "consumption", "preferences", "profile_records", "service_records", "feedback", "followups", "recharges"],
        "authorization": "owner_authorized_manager_all_data_20261217",
    })
    result["data_authorization"] = "店长本店全量数据授权（2026-12-17）"
    return result


@router.get("/member-records/{member_id}/tcm-reports")
def member_tcm_reports(member_id: int, request: Request, response: Response, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    _no_store(response)
    _only_query(request, set())
    staff, store_id = _scope(authorization, db)
    result = records.member_tcm_list(db, store_id, member_id)
    if result is None:
        raise HTTPException(404, "本店没有该会员的档案")
    _audit(db, staff, store_id, "manager_view_member_tcm_list", "user", member_id, {"available": result.get("available"), "count": len(result.get("items") or [])})
    return result


@router.get("/member-records/{member_id}/tcm-reports/{report_id}")
def member_tcm_report(member_id: int, report_id: str, request: Request, response: Response, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    _no_store(response)
    _only_query(request, set())
    if not all(ch.isalnum() or ch in "_-" for ch in report_id) or not (1 <= len(report_id) <= 128):
        raise HTTPException(422, "报告编号无效")
    staff, store_id = _scope(authorization, db)
    try:
        result = records.member_tcm_detail(db, store_id, member_id, report_id)
    except LookupError as error:
        raise HTTPException(409, str(error)) from None
    if result is None:
        raise HTTPException(404, "本店没有该会员的档案")
    _audit(db, staff, store_id, "manager_view_member_tcm_report", "user", member_id, {
        "report_id": report_id, "includes_original_link": bool(result.get("original_report_url")),
    })
    result["data_authorization"] = "店长本店全量数据授权（2026-12-17）"
    result["notice"] = "报告来自检测方只读接口；当前来源返回 9 项体质倾向、按报告实际 13 或 14 项 risk_estimate 风险与生命体征，缺项不补造；原站链接仅用于店长服务参考。"
    return result


@router.get("/revenue-overview")
def revenue_overview(request: Request, response: Response, days: int = Query(30, ge=1, le=365), authorization: str | None = Header(None), db: Session = Depends(get_db)):
    _no_store(response)
    _only_query(request, {"days"})
    staff, store_id = _scope(authorization, db)
    result = records.revenue_overview(db, store_id, days=days)
    _audit(db, staff, store_id, "manager_view_revenue_overview", "store", store_id, {"days": days})
    return result


@router.get("/wellness-overview")
def wellness_overview(request: Request, response: Response, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    _no_store(response)
    _only_query(request, set())
    staff, store_id = _scope(authorization, db)
    result = records.wellness_overview(db, store_id)
    result["data_authorization"] = "店长本店全量数据授权（2026-12-17）"
    _audit(db, staff, store_id, "manager_view_wellness_overview", "store", store_id, {
        "members_with_reports": result.get("members_with_reports"),
    })
    return result


class MemberAnalysisIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    member_id: int = Field(gt=0)
    include_health: bool = True
    refresh: bool = False


class StoreAdviceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    signals: dict | None = None
    refresh: bool = False


class MemberSegmentsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh: bool = False


class AskIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=300)
    signals: dict | None = None


def _signals_allowed(signals: dict | None) -> dict | None:
    if signals is None:
        return None
    if len(json.dumps(signals, ensure_ascii=False, default=str)) > 24000:
        raise HTTPException(422, "页面摘要过大")
    return signals


def _ai_call(fn, db, staff, store_id, *args, **kwargs):
    try:
        result = fn(db, staff.id, store_id, *args, **kwargs)
    except manager_ai.ManagerAIError as error:
        raise HTTPException(error.status_code, detail={"code": error.code, "message": error.message}) from None
    return result


@router.post("/ai/member-analysis")
def ai_member_analysis(body: MemberAnalysisIn, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, store_id = _scope(authorization, db)
    result = _ai_call(manager_ai.member_analysis, db, staff, store_id, body.member_id, include_health=body.include_health, refresh=body.refresh)
    _audit(db, staff, store_id, "manager_ai_member_analysis", "user", body.member_id, {
        "include_health": body.include_health, "refresh": body.refresh, "cached": result.get("cached"), "priority": result.get("priority"),
    })
    return result


@router.post("/ai/store-advice")
def ai_store_advice(body: StoreAdviceIn = Body(default=StoreAdviceIn()), authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, store_id = _scope(authorization, db)
    result = _ai_call(manager_ai.store_advice, db, staff, store_id, signals=_signals_allowed(body.signals), refresh=body.refresh)
    _audit(db, staff, store_id, "manager_ai_store_advice", "store", store_id, {"cached": result.get("cached")})
    return result


@router.post("/ai/member-segments")
def ai_member_segments(body: MemberSegmentsIn = Body(default=MemberSegmentsIn()), authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, store_id = _scope(authorization, db)
    result = _ai_call(manager_ai.member_segments, db, staff, store_id, refresh=body.refresh)
    _audit(db, staff, store_id, "manager_ai_member_segments", "store", store_id, {
        "cached": result.get("cached"), "segments": len(result.get("segments") or []),
        "coverage_complete": result.get("coverage_complete"),
    })
    return result


@router.post("/ai/ask")
def ai_ask(body: AskIn, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, store_id = _scope(authorization, db)
    result = _ai_call(manager_ai.ask, db, staff, store_id, question=body.question, signals=_signals_allowed(body.signals))
    _audit(db, staff, store_id, "manager_ai_ask", "store", store_id, {"question": body.question[:120], "cached": result.get("cached")})
    return result
