"""Match a confirmed original-store customer export to the transferred primary-card ledger."""
import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from phonebook import mobile
from prepare_cards import profile_cell, sheets


def rows(path, fields):
    data = iter(sheets(path))
    header = [profile_cell(v) for v in next(data)]
    if len(header) != len(set(header)) or not fields.issubset(header):
        raise ValueError("Missing or duplicate source headers")
    return [(i, dict(zip(header, map(profile_cell, values)))) for i, values in enumerate(data, 2)
            if any(profile_cell(v) for v in values)]


def original_mask(raw):
    phone = mobile(raw)
    if phone and phone.isascii():
        return phone[:3] + "****" + phone[-4:]
    return raw if re.fullmatch(r"1[3-9][0-9]\*{4}[0-9]{4}", raw) else None


def match(cards, customers):
    candidates, owners = defaultdict(set), defaultdict(set)
    for _, row in customers:
        phone = mobile(row["手机号"])
        if phone and phone.isascii():
            identity = row["门店"], row["会员姓名"]
            candidates[(*identity, original_mask(phone))].add(phone)
            owners[phone].add(identity)
    def identity(row):
        return row["门店"], row["会员姓名"], original_mask(row["手机号"])
    card_counts = Counter(identity(row) for _, row in cards)
    contacts, exceptions, seen = [], [], set()
    for line, row in cards:
        if (row["卡名称"], row["卡类型"]) != ("尊享卡", "储值消费卡"):
            continue
        number = row["卡号"]
        if not re.fullmatch("[0-9]{4,32}", number) or number in seen:
            raise ValueError(f"Invalid or duplicate primary card in opening row {line}")
        seen.add(number)
        store, name, mask = key = identity(row)
        numbers = candidates[key]
        if not mask:
            reason = "原卡没有完整号码或可核对的前三后四位"
        elif not store or not name or "*" in name or name.isdecimal() or name in {"散客","匿名","未知","无","-"}:
            reason = "原档姓名或门店不足以交叉核对"
        elif card_counts[key] != 1:
            reason = "同门店同姓名与手机号特征对应多张原卡"
        elif len(numbers) != 1:
            reason = "两表未能匹配唯一完整手机号"
        else:
            phone, = numbers
            if len(owners[phone]) != 1:
                reason = "同一完整号码在顾客表中对应不同持卡人"
            elif mobile(row["手机号"]) and mobile(row["手机号"]) != phone:
                reason = "原留完整号码与顾客表冲突"
            else:
                contacts.append({"number": number, "phone": phone})
                continue
        exceptions.append((line, "尾号 " + number[-4:], reason))
    return contacts, exceptions


def reconcile(opening, customer):
    card_rows = rows(opening, {"卡号","卡名称","卡类型","门店","会员姓名","手机号"})
    customer_rows = rows(customer, {"门店","会员姓名","手机号"})
    contacts, exceptions = match(card_rows, customer_rows)
    opening_sha = hashlib.sha256(opening.read_bytes()).hexdigest()
    customer_sha = hashlib.sha256(customer.read_bytes()).hexdigest()
    digest = hashlib.sha256((opening_sha + ":" + customer_sha).encode("ascii")).hexdigest()
    return {"sha256": digest, "opening_sha256": opening_sha, "contacts": contacts}, exceptions


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("opening", type=Path)
    parser.add_argument("customer", type=Path)
    parser.add_argument("--manifest", action="store_true")
    parser.add_argument("--exceptions", type=Path)
    args = parser.parse_args()
    batch, exceptions = reconcile(args.opening, args.customer)
    if args.exceptions:
        with args.exceptions.open("x", encoding="utf-8-sig", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(["会员卡原表行号","卡号后四位","待核对原因"])
            writer.writerows(exceptions)
    if args.manifest:
        if sys.stdout.isatty():
            parser.error("Pipe the private contact manifest directly to the server")
        print(json.dumps(batch, separators=(",", ":")))
    else:
        print(json.dumps({"sha256":batch["sha256"],"opening_sha256":batch["opening_sha256"],
                          "matched":len(batch["contacts"]),"held":len(exceptions),
                          "reasons":dict(Counter(x[2] for x in exceptions))}, ensure_ascii=False))
