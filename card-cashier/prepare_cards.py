"""Read a workbook locally and emit a restricted opening manifest or aggregate preview."""

import argparse
import hashlib
import json
import re
import sys
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

REQUIRED = {"会员姓名", "手机号", "卡号", "卡名称", "卡类型", "总额", "卡内余额", "赠送金余额", "到期日期", "门店"}


def sheets(path):
    with Path(path).open("rb") as source:
        signature = source.read(8)
    if signature == bytes.fromhex("d0cf11e0a1b11ae1"):
        import xlrd
        book = xlrd.open_workbook(str(path), on_demand=True)
        try:
            if book.nsheets != 1:
                raise ValueError("Expected one worksheet")
            sheet = book.sheet_by_index(0)
            for i in range(sheet.nrows):
                yield sheet.row_values(i)
        finally:
            book.release_resources()
    elif signature.startswith(b"PK"):
        import openpyxl
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            if len(book.worksheets) != 1:
                raise ValueError("Expected one worksheet")
            yield from book.worksheets[0].values
        finally:
            book.close()
    else:
        raise ValueError("Unsupported workbook format")


def text(value):
    return str(value).strip() if value is not None else ""


def cents(value):
    try:
        amount = Decimal(text(value)) * 100
    except InvalidOperation:
        raise ValueError("Invalid opening money cell") from None
    if not amount.is_finite() or amount != amount.to_integral_value() or not 0 <= amount <= 10**12:
        raise ValueError("Money cells require nonnegative exact cent values")
    return int(amount)


def prepare(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    data = iter(sheets(path))
    headers = [text(x) for x in next(data)]
    if not REQUIRED <= set(headers) or any(headers.count(k) != 1 for k in REQUIRED):
        raise ValueError("Unexpected workbook headers")
    cards, seen, stores = [], set(), set()
    total_rows = 0
    for index, values in enumerate(data, start=2):
        if not any(text(x) for x in values):
            continue
        total_rows += 1
        row = dict(zip(headers, values))
        stores.add(text(row["门店"]))
        if text(row["卡名称"]) != "尊享卡" or text(row["卡类型"]) != "储值消费卡":
            continue
        number = row["卡号"]
        if not isinstance(number, str) or not re.fullmatch(r"[0-9]{4,32}", number.strip()):
            raise ValueError(f"Row {index}: a text card identifier is required")
        number = number.strip()
        if number in seen:
            raise ValueError(f"Row {index}: duplicate card")
        seen.add(number)
        opening = cents(row["卡内余额"])
        if cents(row["总额"]) != opening + cents(row["赠送金余额"]):
            raise ValueError(f"Row {index}: balance components do not reconcile")
        expiry = row["到期日期"]
        if isinstance(expiry, datetime):
            expiry = expiry.date()
        expiry = date.fromisoformat(text(expiry)).isoformat() if text(expiry) else ""
        holder, phone = text(row["会员姓名"]), text(row["手机号"])
        masked = (holder[0] + "＊") if holder and not holder[0].isdigit() else "已隐去"
        tail = re.search(r"[0-9]{4}$", phone)
        cards.append(dict(number=number, name="尊享卡", type="储值消费卡", holder=masked,
                          phone=tail[0] if tail else "", expiry=expiry, opening=opening))
    if len(stores) != 1 or "" in stores or not cards:
        raise ValueError("Expected eligible cards from one identified source store")
    return dict(sha256=digest, source_rows=total_rows, excluded=total_rows-len(cards), cards=cards)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("--manifest", action="store_true", help="Private import pipe; do not log its contents")
    args = parser.parse_args()
    batch = prepare(args.path)
    if args.manifest:
        # ASCII JSON preserves Unicode through SSH on Windows.
        print(json.dumps(batch, ensure_ascii=True, separators=(",", ":")))
    else:
        print(json.dumps(dict(sha256=batch["sha256"], source_rows=batch["source_rows"],
                              excluded=batch["excluded"], accepted=len(batch["cards"]),
                              positive=sum(c["opening"] > 0 for c in batch["cards"]),
                              opening_sum=sum(c["opening"] for c in batch["cards"]))))
