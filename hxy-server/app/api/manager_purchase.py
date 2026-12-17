"""Store-manager purchase carts, explicit confirmation and recovery by original request ID."""
from datetime import UTC, datetime
from time import monotonic
from uuid import NAMESPACE_URL, UUID, uuid5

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

_PRICE_CACHE: dict[int, tuple[float, dict]] = {}
_PRICE_TTL = 600


def _last_reference_quote(db: Session, store_id: int, codes: set[str]):
    """Last successful all-SKU 1-unit quote for this store, used only as a
    clearly-labelled stale shelf reference while the supplier is unreachable."""
    rows = db.scalars(select(Purchase).where(
        Purchase.store_id == store_id, Purchase.status == "quoted",
    ).order_by(Purchase.updated_at.desc()).limit(30)).all()
    for row in rows:
        items = row.items or []
        if len(items) != len(codes):
            continue
        try:
            item_codes = {str(item["code"]) for item in items}
            all_one = all(float(item["qty"]) == 1 for item in items)
        except (KeyError, TypeError, ValueError):
            continue
        if item_codes != codes or not all_one:
            continue
        quote = row.quote if isinstance(row.quote, dict) else None
        lines = quote.get("lines") if quote else None
        if not isinstance(lines, list) or len(lines) != len(codes):
            continue
        try:
            line_codes = {str(line["code"]) for line in lines}
            total = sum(int(line.get("amount_milli") or 0) for line in lines)
        except (KeyError, TypeError, ValueError):
            continue
        if line_codes != codes or total != int(quote.get("total_milli") or 0):
            continue
        public = {key: value for key, value in quote.items() if key != "id"}
        return public, row.updated_at
    return None, None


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


@router.get("/price-list")
def price_list(actor=Depends(scope), db: Session = Depends(get_db)):
    """Real supplier unit prices for the current shelf (1 sales unit per SKU).

    The supplier protocol has no bulk catalogue-price action; a bulk preview is
    the only real price source. We back it with a per-store 10-minute cache and
    a deterministic request id (per staff + hour + catalogue) so normal page
    loads do not create endless quotes. This is a reference only — the cart's
    own preview quote remains the amount that is confirmed.
    """
    from app.api.manager_supply import shelf_for_store

    store_id = actor[1]
    cached = _PRICE_CACHE.get(store_id)
    if cached and monotonic() - cached[0] < _PRICE_TTL:
        return {**cached[1], "cached": True}
    store = db.get(Store, store_id)
    if store is None:
        raise HTTPException(404, "门店不存在")
    shelf = shelf_for_store(store)
    products = shelf.get("products") or []
    if not shelf.get("available") or not products:
        raise HTTPException(503, "供货目录暂不可用，无法获取实时报价")
    codes = sorted(product["code"] for product in products)
    slot = datetime.now(UTC).strftime("%Y%m%d%H")
    request_id = uuid5(NAMESPACE_URL, f"hxy/price-list/{actor[2]}/{actor[0]}/{slot}/" + ",".join(codes))
    try:
        body = supply.Preview(
            store_id=store_id,
            request_id=request_id,
            items=[supply.Item(code=product["code"], qty=1) for product in products],
        )
        result = preview(body, actor, db)
    except HTTPException as error:
        if error.status_code == 409:
            # Catalogue changed within the same hour: do not reuse the old quote row.
            request_id = uuid5(NAMESPACE_URL, f"hxy/price-list/{actor[2]}/{actor[0]}/{slot}/" + ",".join(codes) + "/retry")
            body = supply.Preview(
                store_id=store_id, request_id=request_id,
                items=[supply.Item(code=product["code"], qty=1) for product in products],
            )
            result = preview(body, actor, db)
        else:
            raise
    quote = result.get("quote")
    public_quote = None
    stale = False
    stale_at = None
    if isinstance(quote, dict):
        public_quote = {key: value for key, value in quote.items() if key != "id"}
    elif quote is None and result.get("message") in (None, "实时采购暂不可用，采购车已保存，尚未下单"):
        # Reference prices are read-only and can safely fall back to the last
        # successful full-shelf quote; never reuse this path for an orderable
        # cart quote and always mark it stale in the response/UI.
        public_quote, stale_at = _last_reference_quote(db, store_id, set(codes))
        stale = public_quote is not None
    if public_quote is not None and stale:
        message = "供货方实时询价暂不可用；以下为上次成功参考价，仅供参照，最终以采购车实时报价为准"
    elif public_quote is not None:
        message = None
    else:
        message = "供货方实时询价暂不可用，请稍后刷新重试；货架暂不展示参考价"
    data = {
        "store_id": store_id,
        "as_of": shelf.get("as_of"),
        "generated_at": datetime.now(UTC).isoformat(),
        "cached": False,
        "reference_qty": 1,
        "quote": public_quote,
        "message": message,
        "stale": stale,
        "quote_updated_at": stale_at.isoformat() if stale_at else None,
        "unavailable": public_quote is None,
        "note": "按每款 1 个销售单位向供货方实时询价，仅作货架参考；最终单价、起订、库存与合计以采购车实时报价和供货回执为准。",
    }
    if public_quote is not None and not stale:
        _PRICE_CACHE[store_id] = (monotonic(), data)
    return data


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
