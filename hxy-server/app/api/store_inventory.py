"""Manager-only branch stock observations and estimates."""
import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.admin import _current_staff
from app.api.manager_supply import shelf_for_store
from app.db.session import get_db
from app.models import Store
from app.models.store_inventory import StoreStockEvent, StoreStockRule, StoreTrafficDay
from app.services.manager_supply_snapshot import SHANGHAI, STORE_MAP
from app.services.store_inventory import inventory_view
from app.services.store_receiving import business_day, confirm_delivery

router = APIRouter(prefix="/admin/v2/manager/supply/inventory", tags=["manager-supply"])
Quantity = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=4, allow_inf_nan=False)]
Code = Annotated[str, Field(min_length=1, max_length=100)]


class StockInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: UUID
    store_id: int = Field(gt=0)


class RuleInput(StockInput):
    sku: Code
    area: str = Field(min_length=1, max_length=64)
    basis: Literal["guest", "manual"]
    stock_unit: str = Field(min_length=1, max_length=32)
    purchase_unit: str = Field(min_length=1, max_length=50)
    pack_size: Quantity
    per_guest: Quantity
    safety: Quantity
    target: Quantity
    previous_rule_id: UUID | None = None


class EventInput(StockInput):
    sku: Code
    day: date
    kind: Literal["count", "receipt", "issue", "loss"]
    quantity: Quantity
    stock_unit: str = Field(min_length=1, max_length=50)
    order: str | None = Field(None, min_length=1, max_length=120)
    note: str = Field("", max_length=200)
    previous_count_id: UUID | None = None


class ReceiptLine(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    code: Code
    unit: str = Field(min_length=1, max_length=50)
    quantity: Quantity


class ShipmentInput(StockInput):
    purchase_id: UUID
    shipment_id: str = Field(min_length=1, max_length=120)
    lines: list[ReceiptLine] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def distinct_skus(self):
        if len({line.code for line in self.lines}) != len(self.lines):
            raise ValueError("实收清单中同一货号须汇总。")
        return self


class TrafficInput(StockInput):
    day: date
    guests: int = Field(strict=True, ge=0, le=1000000)
    previous_revision: int = Field(ge=0)
    evidence: str = Field(min_length=1, max_length=200)


def _scope(db, token, requested=None, lock=False):
    staff = _current_staff(token, db)
    if staff.role != "manager":
        raise HTTPException(403, "仅本店店长可办理货品管理。")
    if not staff.store_id or (requested is not None and requested != staff.store_id):
        raise HTTPException(403, "请回到当前门店重新打开货架。")
    stmt = select(Store).where(Store.id == staff.store_id)
    store = db.scalar(stmt.with_for_update() if lock else stmt)
    if not store or store.store_code not in STORE_MAP:
        raise HTTPException(403, "该门店未开通耗材管理。")
    return staff, store


def _today(store):
    return business_day(store.store_code, datetime.now(SHANGHAI))


def _fingerprint(body):
    values = body.model_dump()
    def serial(value):
        if isinstance(value, Decimal):
            return format(value.normalize(), "f")
        return str(value)
    return hashlib.sha256(json.dumps(values, sort_keys=True, ensure_ascii=False, default=serial).encode()).hexdigest()


def _existing(db, model, body, staff):
    row = db.get(model, str(body.request_id))
    if row is None:
        return None
    if row.store_id != body.store_id or row.staff_id != staff.id or row.request_hash != _fingerprint(body):
        raise HTTPException(409, "此操作编号已使用，请刷新本店记录。")
    return {"request_id": row.request_id, "saved": True}


def _save(db, row):
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "这条记录已变化，请刷新后核对。")
    return {"request_id": row.request_id, "saved": True}


def _base(body, staff):
    return dict(request_id=str(body.request_id), request_hash=_fingerprint(body), store_id=body.store_id,
                staff_id=staff.id, created_at=datetime.now(UTC))


def _catalog(store, sku):
    shelf = shelf_for_store(store)
    if not shelf["available"] or shelf["stale"]:
        raise HTTPException(409, "当日供货资料尚未更新，稍后再登记。")
    product = next((p for p in shelf["products"] if p["code"] == sku), None)
    if not product:
        raise HTTPException(422, "该货号不在当前门店的供货目录。")
    return shelf, product


def _latest_rule(db, store_id, sku, day=None):
    stmt = select(StoreStockRule).where(StoreStockRule.store_id == store_id, StoreStockRule.sku == sku)
    if day is not None:
        stmt = stmt.where(StoreStockRule.effective_on <= day)
    return db.scalar(stmt.order_by(StoreStockRule.effective_on.desc(), StoreStockRule.revision.desc()).limit(1))


def _last_count(db, store_id, sku):
    return db.scalar(select(StoreStockEvent).where(StoreStockEvent.store_id == store_id,
        StoreStockEvent.sku == sku, StoreStockEvent.kind == "count").order_by(
        StoreStockEvent.business_day.desc(), StoreStockEvent.created_at.desc(), StoreStockEvent.request_id.desc()).limit(1))


@router.get("")
def get_inventory(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    _, store = _scope(db, authorization)
    shelf = shelf_for_store(store)
    if not shelf["available"]:
        raise HTTPException(503, "暂时无法读取供货目录。")
    return inventory_view(db, store.id, shelf, _today(store))


@router.post("/rules")
def set_rule(body: RuleInput, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, store = _scope(db, authorization, body.store_id, True)
    previous = _existing(db, StoreStockRule, body, staff)
    if previous:
        return previous
    _, product = _catalog(store, body.sku)
    if product["unit"] != body.purchase_unit or body.pack_size <= 0 or body.target < body.safety:
        raise HTTPException(422, "请核对订货单位、包装换算、预警线和补至数量。")
    if body.basis == "guest" and (product["category"] != "耗材类" or body.per_guest <= 0):
        raise HTTPException(422, "仅已确认分类的耗材可以按客量估用，每客用量须大于零。")
    if body.basis == "manual" and body.per_guest != 0:
        raise HTTPException(422, "按实领登记时，每客用量应为零。")
    last = _latest_rule(db, store.id, body.sku)
    expected = str(body.previous_rule_id) if body.previous_rule_id else None
    if (last.request_id if last else None) != expected:
        raise HTTPException(409, "用量规则已更新，请核对最新版。")
    if last is None:
        counted = _last_count(db, store.id, body.sku)
        if counted is not None and body.stock_unit != counted.stock_unit:
            raise HTTPException(409, f"最近实盘使用「{counted.stock_unit}」。请沿用此单位，或按新单位重新实盘。")
    if last and last.stock_unit != body.stock_unit:
        raise HTTPException(409, "已有记录使用另一盘点单位，请沿用原单位。")
    today = _today(store)
    closed = db.scalar(select(StoreTrafficDay.request_id).where(StoreTrafficDay.store_id == store.id,
                                                                StoreTrafficDay.business_day == today).limit(1))
    effective = today + timedelta(days=1) if closed and last else today
    revision = last.revision + 1 if last and last.effective_on == effective else 1
    values = body.model_dump(include={"sku","area","basis","stock_unit","purchase_unit","pack_size","per_guest","safety","target"})
    return _save(db, StoreStockRule(**_base(body, staff), effective_on=effective, revision=revision, **values))


@router.post("/events")
def stock_event(body: EventInput, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, store = _scope(db, authorization, body.store_id, True)
    previous = _existing(db, StoreStockEvent, body, staff)
    if previous:
        return previous
    if body.kind == "receipt":
        raise HTTPException(409, "请打开本店采购单，按原发货批次核对实收。")
    if body.day > _today(store) or (body.kind != "count" and body.quantity <= 0):
        raise HTTPException(422, "请核对营业日和数量。")
    rule = _latest_rule(db, store.id, body.sku, body.day)
    if rule is None and body.kind == "count":
        rule = _latest_rule(db, store.id, body.sku)
    if rule is None:
        if body.kind != "count":
            raise HTTPException(409, "请先为这件商品登记库存单位和用量规则。")
        _catalog(store, body.sku)
        if len(body.stock_unit) > 32:
            raise HTTPException(422, "盘点单位最多 32 个字。")
    latest_count = _last_count(db, store.id, body.sku)
    if body.kind == "count":
        if (latest_count.request_id if latest_count else None) != (str(body.previous_count_id) if body.previous_count_id else None):
            raise HTTPException(409, "盘点已由其他人更新，请刷新后核对。")
        if latest_count and body.day < latest_count.business_day:
            raise HTTPException(422, "盘点日期早于最近一次实盘。")
    elif not latest_count or body.day < latest_count.business_day:
        raise HTTPException(409, "请先登记本店的起始实盘，领用与报损日期须在该次盘点当天或之后。")
    if body.order or (rule is not None and body.stock_unit != rule.stock_unit):
        raise HTTPException(422, "请使用已登记的盘点单位。")
    if body.kind in {"issue","loss"} and not body.note:
        raise HTTPException(422, "请写明额外领用或报损原因，便于对账。")
    return _save(db, StoreStockEvent(**_base(body, staff), sku=body.sku, business_day=body.day, kind=body.kind,
        quantity=body.quantity, stock_unit=body.stock_unit, note=body.note))


@router.post("/receipts")
def shipment_receipt(body: ShipmentInput, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, store = _scope(db, authorization, body.store_id)
    return confirm_delivery(db, staff.id, store, body)


@router.get("/traffic")
def get_traffic(day: date, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    _, store = _scope(db, authorization)
    if day > _today(store):
        raise HTTPException(422, "不能读取未来营业日客量。")
    row = db.scalar(select(StoreTrafficDay).where(StoreTrafficDay.store_id == store.id,
        StoreTrafficDay.business_day == day).order_by(StoreTrafficDay.revision.desc()).limit(1))
    return dict(day=day, guests=row.guests if row else None, revision=row.revision if row else 0,
                source=row.source if row else None, evidence=row.evidence if row else None)


@router.post("/traffic")
def set_traffic(body: TrafficInput, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    staff, store = _scope(db, authorization, body.store_id, True)
    previous = _existing(db, StoreTrafficDay, body, staff)
    if previous:
        return previous
    if body.day > _today(store):
        raise HTTPException(422, "营业日尚未结束。")
    last = db.scalar(select(StoreTrafficDay).where(StoreTrafficDay.store_id == store.id,
        StoreTrafficDay.business_day == body.day).order_by(StoreTrafficDay.revision.desc()).limit(1))
    if (last.revision if last else 0) != body.previous_revision:
        raise HTTPException(409, "该日客量已更新，请先核对已有数字。")
    return _save(db, StoreTrafficDay(**_base(body, staff), business_day=body.day, revision=body.previous_revision+1,
        guests=body.guests, source="manager_daily_total", evidence=body.evidence))
