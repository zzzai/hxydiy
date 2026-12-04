"""The minimal store-specific supply snapshot. Inventory stays in its source system."""

import base64
import binascii
import math
import re
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

STORE_MAP = {"hxy-anyang-ziwei-001": ("KH-001", "紫薇壹号店"), "hxy-anyang-huafu-002": ("KH-002", "华富世家店")}
STATES = {"PENDING", "CONFIRMED", "PARTIALLY_SHIPPED", "SHIPPED", "RECEIVED", "COMPLETED", "CANCELLED"}
FORMAT = "hxy.manager.supply/1"
FORMAT_V2 = "hxy.manager.supply/2"
PACKS = re.compile(r"(?:0|[1-9][0-9]{0,11})(?:\.(?:[1-9]|[0-9][1-9]))?")
MAX_BYTES = 14 * 1024 * 1024


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Invalid timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not parsed.tzinfo:
        raise ValueError("Missing timezone")
    return parsed.astimezone(timezone.utc)


SHANGHAI = ZoneInfo("Asia/Shanghai")


def snapshot_stale(observed, now):
    """Yesterday's shelf stays valid until today's 06:00 run has had 30 minutes."""
    local = now.astimezone(SHANGHAI)
    expected = local.date() if local.time() >= time(6, 30) else local.date() - timedelta(days=1)
    return observed.astimezone(SHANGHAI).date() < expected


def _text(value, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError("Invalid text")
    return value


def _shape(item, keys):
    if not isinstance(item, dict) or set(item) != set(keys.split()):
        raise ValueError("Invalid snapshot shape")


def _rows(value, maximum):
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError("Invalid row count")
    return value


def _unique(rows, key):
    if len({r[key] for r in rows}) != len(rows):
        raise ValueError("Duplicate source identifier")


def _validate_returns(returns, seen_ids, seen_numbers, as_of):
    if not isinstance(returns, list):
        raise ValueError("Invalid warehouse return history")
    for doc in returns:
        _shape(doc, "id number order shipment recorded_at lines")
        for key in ("id", "number", "order", "shipment"):
            _text(doc[key], 120, True)
        if doc["id"] in seen_ids or doc["number"] in seen_numbers:
            raise ValueError("Duplicate warehouse return")
        seen_ids.add(doc["id"])
        seen_numbers.add(doc["number"])
        if timestamp(doc["recorded_at"]) > as_of:
            raise ValueError("Warehouse return postdates snapshot")
        if not isinstance(doc["lines"], list) or not doc["lines"]:
            raise ValueError("Missing warehouse return lines")
        seen_lines = set()
        for line in doc["lines"]:
            _shape(line, "code unit packs")
            key = (_text(line["code"], 100, True), _text(line["unit"], 50, True))
            packs = line["packs"]
            if (key in seen_lines or not isinstance(packs, str) or packs == "0"
                    or not PACKS.fullmatch(packs)):
                raise ValueError("Invalid warehouse return quantity or duplicate line")
            seen_lines.add(key)


def validate_snapshot(data):
    _shape(data, "format as_of products stores")
    if data["format"] not in (FORMAT, FORMAT_V2) or not isinstance(data["stores"], dict) or data["stores"].keys() != STORE_MAP.keys():
        raise ValueError("Invalid scope")
    as_of = timestamp(data["as_of"])
    products = _rows(data["products"], 3000)
    for row in products:
        _shape(row, "code name unit spec category image")
        _text(row["code"], 100, True)
        _text(row["name"], 200, True)
        _text(row["unit"], 50, True)
        _text(row["spec"], 350)
        _text(row["category"], 120)
        image = row["image"]
        if image is not None:
            prefix = "data:image/webp;base64,"
            if not isinstance(image, str) or len(image) > 44000 or not image.startswith(prefix):
                raise ValueError("Invalid image")
            try:
                content = base64.b64decode(image[len(prefix):], validate=True)
            except (ValueError, binascii.Error) as exc:
                raise ValueError("Invalid image data") from exc
            if len(content) < 16 or content[:4] != b"RIFF" or content[8:12] != b"WEBP":
                raise ValueError("Invalid thumbnail type")
    _unique(products, "code")
    seen_ids, seen_numbers = set(), set()
    for store_code, source in data["stores"].items():
        if data["format"] == FORMAT_V2:
            _shape(source, "source_code orders warehouse_returns")
            _validate_returns(source["warehouse_returns"], seen_ids, seen_numbers, as_of)
        else:
            _shape(source, "source_code orders")
        if source["source_code"] != STORE_MAP[store_code][0]:
            raise ValueError("Store mapping conflict")
        orders = _rows(source["orders"], 3000)
        for order in orders:
            _shape(order, "number status updated_at lines")
            _text(order["number"], 120, True)
            if order["status"] not in STATES:
                raise ValueError("Unknown source order state")
            timestamp(order["updated_at"])
            for item in _rows(order["lines"], 1200):
                _shape(item, "code name unit ordered shipped")
                for key, lim in (("code",100), ("name",200), ("unit",50)):
                    _text(item[key], lim, True)
                for key in ("ordered", "shipped"):
                    quantity = item[key]
                    if isinstance(quantity, bool) or not isinstance(quantity, (int, float)) or not math.isfinite(quantity) or quantity < 0:
                        raise ValueError("Invalid quantity")
        _unique(orders, "number")
    return data
