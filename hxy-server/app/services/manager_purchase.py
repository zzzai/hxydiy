"""Call the separately credentialed supplier checkout. Prices are integer milli-yuan."""
import json
import re
import ssl
import socket
import stat
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError, field_validator, model_validator

from app.services.manager_supply_snapshot import STATES, STORE_MAP


CREDENTIALS = Path("/run/secrets/hxy-manager-purchase.json")
CHECKOUT_SOCKET = Path("/run/hxy-manager-purchase/checkout.sock")
MAX_REPLY_BYTES = 512 * 1024
QuoteId = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Quantity = Annotated[Decimal, Field(gt=0, le=Decimal("9999.99"), max_digits=6, decimal_places=2)]
Money = Annotated[StrictInt, Field(ge=0, le=9_007_199_254_740_991)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Item(StrictModel):
    code: Annotated[str, Field(min_length=1, max_length=120)]
    qty: Quantity


class Preview(StrictModel):
    store_id: Annotated[int, Field(gt=0)]
    request_id: UUID
    items: Annotated[list[Item], Field(min_length=1, max_length=100)]

    @model_validator(mode="after")
    def unique_codes(self):
        if len({item.code for item in self.items}) != len(self.items):
            raise ValueError("购物车商品不能重复")
        return self

    def cart(self):
        return [{"code": item.code, "qty": float(item.qty)} for item in sorted(self.items, key=lambda row: row.code)]


class Confirm(StrictModel):
    store_id: Annotated[int, Field(gt=0)]
    confirmed: Literal[True]
    quote_id: QuoteId

    @field_validator("confirmed", mode="before")
    @classmethod
    def explicit_confirmation(cls, value):
        if value is not True:
            raise ValueError("需要店长明确确认")
        return value


class PriceLine(Item):
    name: Annotated[str, Field(min_length=1, max_length=300)]
    unit: Annotated[str, Field(min_length=1, max_length=50)]
    unit_price_milli: Money
    amount_milli: Money


class Quote(StrictModel):
    id: QuoteId
    total_milli: Money
    lines: Annotated[list[PriceLine], Field(min_length=1, max_length=100)]
    warnings: Annotated[list[Annotated[str, Field(max_length=500)]], Field(max_length=100)]


class ShippedLine(StrictModel):
    line_id: Annotated[str, Field(min_length=1, max_length=120)]
    order_item_id: Annotated[str, Field(min_length=1, max_length=120)]
    code: Annotated[str, Field(min_length=1, max_length=120)]
    name: Annotated[str, Field(min_length=1, max_length=300)]
    unit: Annotated[str, Field(min_length=1, max_length=50)]
    shipped_qty: Quantity


class Shipment(StrictModel):
    shipment_id: Annotated[str, Field(min_length=1, max_length=120)]
    shipment_no: Annotated[str, Field(min_length=1, max_length=120)]
    status: Literal["SHIPPED", "RECEIVED"]
    shipped_at: datetime
    received_at: datetime | None
    all_lines_visible: bool
    lines: Annotated[list[ShippedLine], Field(min_length=1, max_length=500)]


class Unavailable(Exception):
    pass


class SupplierError(Exception):
    pass


class ConfigurationMissing(Unavailable):
    pass


def connection(store_code: str):
    source_code = STORE_MAP[store_code][0]
    try:
        if CHECKOUT_SOCKET.exists() and stat.S_ISSOCK(CHECKOUT_SOCKET.stat().st_mode):
            return CHECKOUT_SOCKET, None, None
        config = json.loads(CREDENTIALS.read_text())
        endpoint = config["url"]
        uri = urlsplit(endpoint)
        token = config["tokens"][source_code]
        if (uri.scheme != "https" or not uri.hostname or uri.username or uri.password or uri.query or uri.fragment
                or uri.path != "/api/internal/diy-purchase" or not re.fullmatch(r"[a-zA-Z0-9_-]{43,128}", token)
                or token in [value for key, value in config["tokens"].items() if key != source_code]):
            raise ValueError("Invalid checkout configuration")
        context = ssl.create_default_context(cafile=config.get("ca_file"))
        return endpoint, token, context
    except (KeyError, OSError, TypeError, ValueError) as error:
        raise ConfigurationMissing from error


def exchange(store_code: str, request_id: str, action: str, **payload):
    url, token, context = connection(store_code)
    source_code = STORE_MAP[store_code][0]
    body = {"action": action, "store_code": source_code, "request_id": request_id, **payload}
    try:
        if isinstance(url, Path):
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(35.0)
                client.connect(str(url))
                client.sendall(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode())
                client.shutdown(socket.SHUT_WR)
                with client.makefile("rb") as stream:
                    reply = stream.read(MAX_REPLY_BYTES + 1)
                if len(reply) > MAX_REPLY_BYTES:
                    raise Unavailable
                envelope = json.loads(reply)
                return _read_result(envelope["status"], envelope["data"], action, source_code, request_id)
        with httpx.Client(verify=context, trust_env=False, follow_redirects=False,
                          timeout=httpx.Timeout(25.0, connect=5.0)) as client:
            with client.stream("POST", url, json=body, headers={
                "Authorization": "Bearer " + token, "X-HXY-Store": source_code,
            }) as response:
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data) > MAX_REPLY_BYTES:
                        raise Unavailable
        return _read_result(response.status_code, json.loads(data), action, source_code, request_id)
    except (httpx.HTTPError, KeyError, TypeError, ValueError, OSError) as error:
        raise Unavailable from error


def _read_result(status, result, action, source_code, request_id):
    if status in {403, 404, 409, 422} and action in {"preview", "order_lookup", "receive"}:
        detail = result.get("error")
        if isinstance(detail, str) and 0 < len(detail) <= 500:
            raise SupplierError(detail)
    if status != 200 or result["store_code"] != source_code or result["request_id"] != request_id:
        raise Unavailable
    return result


def read_quote(response, items):
    try:
        if response["state"] != "quoted":
            raise Unavailable
        quote = Quote.model_validate(response["quote"])
        quantities = {item["code"]: Decimal(str(item["qty"])) for item in items}
        if (len(quantities) != len(quote.lines) or {line.code: line.qty for line in quote.lines} != quantities
                or sum(line.amount_milli for line in quote.lines) != quote.total_milli):
            raise Unavailable
        result = quote.model_dump()
        for line in result["lines"]:
            line["qty"] = float(line["qty"])
        return result
    except (KeyError, TypeError, ValidationError) as error:
        raise Unavailable from error


def read_shipments(response):
    batches, batch_ids, line_ids = [], set(), set()
    for raw in response.get("shipments", []):
        batch = Shipment.model_validate(raw)
        if (batch.shipment_id in batch_ids or batch.shipped_at.tzinfo is None
                or ((batch.received_at is not None) != (batch.status == "RECEIVED"))
                or (batch.received_at and batch.received_at.tzinfo is None)):
            raise Unavailable
        batch_ids.add(batch.shipment_id)
        data = batch.model_dump(mode="json")
        for line in data["lines"]:
            if line["line_id"] in line_ids:
                raise Unavailable
            line_ids.add(line["line_id"])
            line["shipped_qty"] = float(line["shipped_qty"])
        batches.append(data)
    return batches


def _shipment_action(store_code, order_no, action, **payload):
    if store_code not in STORE_MAP or not re.fullmatch(r"HXY[0-9]{8}-[0-9]{4}", order_no):
        raise SupplierError("供货单号或门店不正确")
    key = str(uuid5(NAMESPACE_URL, "hxy/purchase/" + store_code + "/" + order_no + "/" + payload.get("shipment_id", "")))
    response = exchange(store_code, key, action, order_no=order_no, **payload)
    try:
        if (response["state"] != "shipment_snapshot" or response["order_no"] != order_no
                or response["source_status"] not in STATES or datetime.fromisoformat(response["source_updated_at"]).tzinfo is None
                or not isinstance(response["shipments"], list)):
            raise Unavailable
        return {"store_code": store_code, "source_code": STORE_MAP[store_code][0], "order_no": order_no,
                "source_status": response["source_status"], "source_updated_at": response["source_updated_at"],
                "shipments": read_shipments(response)}
    except (TypeError, ValueError, KeyError) as error:
        raise Unavailable from error


def shipment_snapshot(store_code, order_no):
    return _shipment_action(store_code, order_no, "order_lookup")


def receive_shipment(store_code, order_no, shipment_id, lines):
    return _shipment_action(store_code, order_no, "receive", shipment_id=shipment_id, lines=lines)


def read_receipt(response, quote):
    try:
        if response["quote_id"] != quote["id"]:
            raise Unavailable
        if response["state"] == "ordered":
            number, total = response["order_no"], response["total_milli"]
            if (not isinstance(number, str) or not re.fullmatch(r"HXY[0-9]{8}-[0-9]{4}", number)
                    or type(total) is not int or total != quote["total_milli"]):
                raise Unavailable
            status, stamp = response["source_status"], response["source_updated_at"]
            if status not in STATES or not isinstance(stamp, str) or datetime.fromisoformat(stamp).tzinfo is None:
                raise Unavailable
            return "ordered", {"order_no": number, "total_milli": total, "source_status": status, "source_updated_at": stamp,
                               "shipments": read_shipments(response)}
        if response["state"] == "rejected":
            message = response["message"]
            if isinstance(message, str) and 0 < len(message) <= 500:
                return "rejected", {"message": message}
        raise Unavailable
    except (KeyError, TypeError, ValueError) as error:
        raise Unavailable from error
