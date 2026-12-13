"""Closed Shanghai days only. All monetary columns are integer fen."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
import re

PROJECTS = (
    "精选草本泡", "招牌草本泡", "现煮草本泡", "现熬草本泡", "草本足护-女神专享",
    "60分钟精油SPA", "90分钟精油SPA", "采耳", "足部精修", "头疗", "局部推拿",
    "精油开背", "腰臀舒理疗", "肩颈通理疗", "局部疼痛缓解", "荷小推", "拔罐", "刮痧",
)
TENDERS = ("现金", "银联", "微信", "支付宝", "抖音团购", "美团点评", "商城订单", "卡金",
           "赠送金", "套餐卡金", "套餐赠金", "代金券", "优惠券", "积分", "免单")
CHANNELS = {"meituan": "美团点评", "douyin": "抖音团购"}


def cents(value, *, bare=False):
    pattern = r"(\d{1,10}(?:\.\d{1,2})?)" if bare else r"[￥¥](\d{1,10}(?:\.\d{1,2})?)(?:\([^\n]*\))?"
    match = re.fullmatch(pattern, value)
    if not match:
        raise ValueError("unsupported_amount")
    return int(Decimal(match[1]) * 100)


def amounts(row):
    total = cents(row["金额总计"])
    methods = {k: cents(row[k]) if row[k] else 0 for k in TENDERS}
    if total != cents(row["入账"]) or total != sum(methods.values()):
        raise ValueError("ledger_columns_disagree")
    return total, methods


def item_units(row, cells, types):
    names, quantities = cells["消费内容"], cells["数量"]
    if not quantities and not row["数量"]:
        return "no_quantity", {}
    if types and "套" in types and "项" not in types and set(types) <= {"卡", "套", ""}:
        return "package", {}
    if (not names or len(names) != len(quantities) or "".join(names) != row["消费内容"]
            or "".join(quantities) != row["数量"] or (types and not set(types) <= {"项", "卖"})
            or not all(re.fullmatch(r"[xX×][1-9]\d{0,4}", q) for q in quantities)):
        return "unpaired", {}
    result = Counter()
    for name, qty in zip(names, quantities):
        if name in PROJECTS:
            result[name] += int(qty[1:])
    return "paired", result


def period(items, start, through):
    units = Counter()
    counts = Counter()
    for day, row, total, methods, projects, card in items:
        if not start <= day <= through:
            continue
        counts["bills"] += 1
        counts["gross_cents"] += total
        if card:
            counts["card_bills"] += 1
            counts["card_cents"] += total
        units.update(projects)
        counts["project_bills"] += bool(projects)
        counts["dual"] += all(row[label] for label in CHANNELS.values())
        for key, label in CHANNELS.items():
            counts[key] += bool(row[label])
            counts[key + "_cents"] += methods[label]
    keys = ("bills", "gross_cents", "project_bills", "card_bills", "card_cents", "meituan", "douyin", "dual", "meituan_cents", "douyin_cents")
    return dict(start=start.isoformat(), through=through.isoformat(), projects=dict(units),
                **{key: counts[key] for key in keys})


def payments_review(receipts, bills, through):
    # One ledger cell may be backed by several receipts. Count it only after conserving the whole amount.
    occurrences = Counter(r["transaction"] for r in receipts)
    groups = defaultdict(list)
    paid = refunds = failed = ignored = linked = 0
    for row in receipts:
        if day_of(row["time"]) > through:
            continue
        if "退款" in row["status"] or row["refund_time"]:
            refunds += 1
            continue
        if row["status"] != "支付成功":
            failed += 1
            continue
        if not row["transaction"] or occurrences[row["transaction"]] != 1:
            ignored += 1
            continue
        paid += 1
        ref = re.fullmatch(r"([^()（）]+)[(（](\d+(?:\.\d{1,2})?)[)）]", row["association"])
        if ref and ref[1] in bills and row["method"] in ("微信", "支付宝"):
            linked += 1
            groups[ref[1], row["method"]].append((cents(row["amount"], bare=True), cents(ref[2], bare=True)))
    matched = matched_cents = 0
    for (number, method), pairs in groups.items():
        amount = sum(a for a, _ in pairs)
        if amount > 0 and amount == bills[number][method] and all(a == b for a, b in pairs):
            matched += len(pairs)
            matched_cents += amount
    return dict(paid=paid, linked=linked, matched=matched, matched_cents=matched_cents, refunds=refunds,
                other=failed, duplicate=ignored)


def day_of(stamp):
    return datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S").date()
