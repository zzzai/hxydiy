"""Store-manager purchase carts, explicit confirmation and recovery by original request ID."""
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.admin import _current_staff
from app.db.session import get_db
from app.models import Store
from app.models.manager_purchase import ManagerPurchaseRequest as Purchase
from app.services import manager_purchase as supply
from app.services.manager_supply_snapshot import STORE_MAP


def scope(request: Request, response: Response, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "private, no-store"
    staff = _current_staff(authorization, db)
    if staff.role != "manager" or not staff.store_id:
        raise HTTPException(403, "仅本店店长可办理采购")
    if request.query_params:
        raise HTTPException(422, "采购门店由当前身份确定")
    store = db.get(Store, staff.store_id)
    if not store or store.store_code not in STORE_MAP:
        raise HTTPException(403, "本店尚未接入采购")
    return staff.id, store.id, store.store_code


router = APIRouter(prefix="/admin/v2/manager/supply/purchases", tags=["manager-purchase"])


def check_store(expected, actor):
    if expected != actor[1]:
        raise HTTPException(403, "无权操作其他门店的采购车")


def owned(db, key, actor):
    return db.scalar(select(Purchase).where(Purchase.request_id == str(key),
                     Purchase.store_id == actor[1], Purchase.staff_id == actor[0]).with_for_update()
                     .execution_options(populate_existing=True))


def require_owned(db, key, actor):
    row = owned(db, key, actor)
    if row is None:
        raise HTTPException(404, "本账号没有这份采购请求")
    return row


def view(row, message=None, retry=False):
    return {"store_id": row.store_id, "request_id": row.request_id, "status": row.status, "items": row.items,
            "quote": row.quote, "receipt": row.receipt, "message": message, "can_retry": retry}


def changed(db, row):
    row.updated_at = datetime.now(UTC)
    db.commit()


def with_receiving(db, data):
    from app.services.store_receiving import receiving_progress
    data["local_receiving"] = (receiving_progress(db, data["store_id"], data["request_id"])
                               if data["status"] == "ordered" else {})
    return data


def apply_receipt(db, row, response):
    status, receipt = supply.read_receipt(response, row.quote)
    if row.status == "ordered" and (status != "ordered" or row.receipt["order_no"] != receipt["order_no"]):
        raise supply.Unavailable
    if (row.status, row.receipt) != (status, receipt):
        row.status, row.receipt = status, receipt
        changed(db, row)
    return view(row)


@router.post("/preview")
def preview(body: supply.Preview, actor=Depends(scope), db: Session = Depends(get_db)):
    check_store(body.store_id, actor)
    items = body.cart()
    row = owned(db, body.request_id, actor)
    if row is None:
        now = datetime.now(UTC)
        row = Purchase(request_id=str(body.request_id), store_id=actor[1], staff_id=actor[0],
                       items=items, status="draft", created_at=now, updated_at=now)
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
        row = require_owned(db, body.request_id, actor)
    if row.items != items:
        raise HTTPException(409, "同一采购请求号的商品或数量不同")
    if row.status in {"pending", "ordered", "rejected"}:
        return view(row)
    try:
        result = supply.exchange(actor[2], row.request_id, "preview", items=items)
        row.quote = supply.read_quote(result, items)
        row.status = "quoted"
        message = None
    except (supply.Unavailable, supply.SupplierError) as error:
        row.quote, row.status = None, "draft"
        message = str(error) if isinstance(error, supply.SupplierError) else "实时采购暂不可用，采购车已保存，尚未下单"
    changed(db, row)
    return view(row, message)


def lookup(db, row, actor):
    if row.status not in {"pending", "ordered"}:
        return view(row)
    try:
        result = supply.exchange(actor[2], row.request_id, "lookup")
        if result.get("state") == "absent" and row.status == "pending":
            return view(row, "供货方暂未查到这份请求，可用原请求号再次确认", retry=True)
        return apply_receipt(db, row, result)
    except supply.Unavailable:
        if row.status == "ordered":
            return view(row, "实时状态暂未更新，以下是上次已核对的供货回执")
        return view(row, "尚未取到供货回执，请用原请求号再查一次")


@router.get("/current")
def current(actor=Depends(scope), db: Session = Depends(get_db)):
    row = db.scalar(select(Purchase).where(Purchase.store_id == actor[1], Purchase.staff_id == actor[0],
                    Purchase.status == "pending").order_by(Purchase.created_at.desc()).limit(1))
    return {"purchase": view(row) if row else None}


@router.get("/orders")
def orders(actor=Depends(scope), db: Session = Depends(get_db)):
    rows = db.scalars(select(Purchase).where(Purchase.store_id == actor[1], Purchase.status == "ordered")
                      .order_by(Purchase.created_at.desc(), Purchase.request_id.desc()).limit(31)).all()
    return {"orders": [{"request_id": row.request_id, "order_no": row.receipt["order_no"],
                        "source_status": row.receipt.get("source_status")} for row in rows[:30]], "more": len(rows) > 30}


@router.get("/orders/{order_no}")
def by_order(order_no: str, actor=Depends(scope), db: Session = Depends(get_db)):
    row = db.scalar(select(Purchase).where(Purchase.store_id == actor[1], Purchase.status == "ordered",
                    Purchase.receipt["order_no"].as_string() == order_no).with_for_update())
    return {"purchase": with_receiving(db, lookup(db, row, actor)) if row else None}


@router.get("/{request_id}")
def receipt(request_id: UUID, actor=Depends(scope), db: Session = Depends(get_db)):
    row = db.scalar(select(Purchase).where(Purchase.request_id == str(request_id), Purchase.store_id == actor[1],
                    (Purchase.staff_id == actor[0]) | (Purchase.status == "ordered")).with_for_update())
    if row is None:
        raise HTTPException(404, "本账号没有这份采购请求")
    return with_receiving(db, lookup(db, row, actor))


@router.post("/{request_id}/confirm")
def confirm(request_id: UUID, body: supply.Confirm, actor=Depends(scope), db: Session = Depends(get_db)):
    check_store(body.store_id, actor)
    row = require_owned(db, request_id, actor)
    if not row.quote or row.quote["id"] != body.quote_id:
        raise HTTPException(409, "请先预览本次采购的最新金额")
    if row.status in {"ordered", "rejected"}:
        return view(row)
    if row.status == "pending":
        state = lookup(db, row, actor)
        if not state["can_retry"]:
            return state
    else:
        try:
            supply.connection(actor[2])
        except supply.ConfigurationMissing:
            row.status, row.quote = "draft", None
            changed(db, row)
            return view(row, "采购通道尚未就绪，采购车已保存，尚未下单")
        row.status = "pending"
        changed(db, row)
    # Persist the pending claim before any network write, including if this worker is interrupted.
    row = require_owned(db, request_id, actor)
    if row.status != "pending":
        return view(row)
    try:
        response = supply.exchange(actor[2], row.request_id, "confirm", items=row.items, quote_id=body.quote_id)
        return apply_receipt(db, row, response)
    except supply.Unavailable:
        return view(row, "已记录本次确认，供货回执待查询。请保留原请求号")
