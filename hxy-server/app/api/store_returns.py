"""Manager-only physical return handoffs and original warehouse receipt progress."""
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.manager_purchase import check_store, scope
from app.api.manager_supply import shelf_for_store
from app.db.session import get_db
from app.models import Store
from app.services.store_returns import load_book, original_purchase, record_handoff

router = APIRouter(prefix="/admin/v2/manager/supply/purchases", tags=["manager-purchase"])


class HandoffInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: int = Field(gt=0)
    request_id: UUID
    shipment_id: str = Field(min_length=1, max_length=120)
    code: str = Field(min_length=1, max_length=100)
    unit: str = Field(min_length=1, max_length=50)
    packs: Annotated[Decimal, Field(gt=0, max_digits=16, decimal_places=4, allow_inf_nan=False)]


class ReturnActivity(BaseModel):
    kind: Literal["handoff", "warehouse"]
    at: datetime
    packs: str
    document: str | None


class ReturnLineView(BaseModel):
    code: str
    unit: str
    received_packs: str
    handed_packs: str
    warehouse_packs: str
    in_transit_packs: str
    remaining_packs: str
    blocked_reason: str | None
    events: list[ReturnActivity]


class ReturnedShipment(BaseModel):
    shipment_id: str
    lines: list[ReturnLineView]


class UnmatchedDocument(BaseModel):
    document: str
    shipment_id: str
    code: str
    reason: str


class PurchaseReturns(BaseModel):
    store_id: int
    purchase_id: UUID
    order_number: str
    as_of: datetime | None
    source_ready: bool
    shipments: list[ReturnedShipment]
    unmatched: list[UnmatchedDocument]


class HandoffResult(BaseModel):
    state: Literal["recorded", "already_recorded"]
    request_id: UUID


@router.get("/{purchase_id}/returns", response_model=PurchaseReturns)
def get_returns(purchase_id: UUID, actor=Depends(scope), db: Session = Depends(get_db)):
    store = db.get(Store, actor[1])
    purchase = original_purchase(db, store, purchase_id)
    return load_book(db, store, shelf_for_store(store)).view(purchase)


@router.post("/{purchase_id}/returns", response_model=HandoffResult)
def handoff_return(purchase_id: UUID, body: HandoffInput, actor=Depends(scope), db: Session = Depends(get_db)):
    check_store(body.store_id, actor)
    store = db.scalars(select(Store).where(Store.id == actor[1]).with_for_update()).one()
    purchase = original_purchase(db, store, purchase_id)
    return record_handoff(db, store, actor[0], purchase, body, shelf_for_store(store))
