"""Read a workbook locally and emit a restricted opening manifest or aggregate preview."""

import argparse
import hashlib
import json
import re
import sys
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from catalog import MAX_AMOUNT_FEN
from phonebook import mobile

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
                yield [xlrd.xldate_as_datetime(cell.value, book.datemode)
                       if cell.ctype == xlrd.XL_CELL_DATE else cell.value for cell in sheet.row(i)]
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
    if not amount.is_finite() or amount != amount.to_integral_value() or not 0 <= amount <= MAX_AMOUNT_FEN:
        raise ValueError("Money cells require nonnegative exact cent values")
    return int(amount)


def profile_cell(value):
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == datetime.min.time() else value.isoformat(sep=" ")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return text(value)


def prepare(path, *, profiles=False):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    data = iter(sheets(path))
    headers = [text(x) for x in next(data)]
    required = REQUIRED
    if profiles:
        from member_profile import FIELDS
        required = FIELDS
    if not required <= set(headers) or any(headers.count(k) != 1 for k in required):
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
        if profiles:
            cards.append({label: profile_cell(row[label]) for label in headers if label in required})
            continue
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
    if profiles:
        return {"sha256": digest, "profiles": cards}
    return dict(sha256=digest, source_rows=total_rows, excluded=total_rows-len(cards), cards=cards)


def contacts(path):
    rows = iter(sheets(path))
    headers = [text(v) for v in next(rows)]
    if any(headers.count(field) != 1 for field in ("卡号", "手机号")):
        raise ValueError("A verified original card number and mobile column are required")
    opening = REQUIRED <= set(headers)
    if not opening and set(headers) != {"卡号", "手机号"}:
        raise ValueError("Use the original opening workbook or an explicit two-column verified contact list")
    found = []
    for line, values in enumerate(rows, 2):
        row = dict(zip(headers, values))
        if not any(text(v) for v in values):
            continue
        if opening and (text(row["卡名称"]), text(row["卡类型"])) != ("尊享卡", "储值消费卡"):
            continue
        raw = row["手机号"]
        if isinstance(raw, float) and raw.is_integer():
            raw = int(raw)
        number, phone = row["卡号"], mobile(text(raw))
        if not phone and opening:
            continue
        if not phone or not isinstance(number, str) or not re.fullmatch(r"[0-9]{4,32}", number.strip()):
            raise ValueError(f"Row {line}: a full mobile and an exact text card number are required")
        found.append({"number": number.strip(), "phone": phone})
    return {"sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(), "contacts": found}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--manifest", action="store_true", help="Private opening import pipe")
    output.add_argument("--contacts", action="store_true", help="Verified phone bindings for a private import pipe")
    output.add_argument("--profiles", action="store_true", help="Original member records for a private import pipe")
    args = parser.parse_args()
    if args.contacts or args.profiles:
        if sys.stdout.isatty():
            parser.error("Pipe the private manifest directly to the server")
        data = contacts(args.path) if args.contacts else prepare(args.path, profiles=True)
        print(json.dumps(data, ensure_ascii=True, separators=(",", ":")))
        sys.exit(0)
    batch = prepare(args.path)
    if args.manifest:
        # ASCII JSON preserves Unicode through SSH on Windows.
        print(json.dumps(batch, ensure_ascii=True, separators=(",", ":")))
    else:
        print(json.dumps(dict(sha256=batch["sha256"], source_rows=batch["source_rows"],
                              excluded=batch["excluded"], accepted=len(batch["cards"]),
                              positive=sum(c["opening"] > 0 for c in batch["cards"]),
                              opening_sum=sum(c["opening"] for c in batch["cards"]))))
