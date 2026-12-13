"""One store snapshot. Keep raw codes in private evidence only, never in metrics or customer identities."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
import re

from contracts import SHOP, SHOP_ID, TARGET_STORE_ID, require

CHANNELS = {"meituan": "美团点评", "douyin": "抖音团购"}
NORMAL = "正常单(已结账)"


def rows(dataset, kind, dates, columns, *, shop_id=SHOP_ID):
    size = 10 if kind == "ledger" else 15
    total = dataset["source_total"]
    pages = dataset["pages"]
    require(dataset["schema"] == f"source-{kind}-observation@1" and dataset["shop_id"] == shop_id
            and dataset["query_dates"] == dates and dataset["status"] == "collected_unverified"
            and dataset["business_writes"] == 0 and len(pages) == max(1, (total + size - 1) // size),
            "store_snapshot_scope")
    for index, page in enumerate(pages):
        facts = page.get("store_rows")
        require(isinstance(facts, list) and len(facts) == page["source_rows"] == min(size, total - size * index)
                and page["number"] == index + 1 and page["last"] is (index + 1 == len(pages)),
                "store_snapshot_page")
        for row in facts:
            require(columns <= row.keys(), "store_snapshot_fields")
            stamp = row["结账时间" if kind == "ledger" else "time"]
            require(isinstance(stamp, str) and re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", stamp)
                    and dates[0] <= stamp[:16] <= dates[1], "store_snapshot_time")
            yield row


def coupon_counts(bills, label, identities, through):
    occurrences = Counter()
    markers = {}
    missing = 0
    for number, row in bills.items():
        value = row[label]
        if not value:
            continue
        match = re.fullmatch(r"[￥¥]\d+(?:\.\d{1,2})?[(（]券码[:：]([^()（）]*)[)）]", value)
        parts = re.split("[，,]", match[1]) if match else [""]
        codes = [v.strip() for v in parts if re.fullmatch(r"[0-9]{8,32}", v.strip())]
        missing += len(parts) - len(codes)
        occurrences.update(codes)
        markers[number] = codes
    confirmed = {number for number, codes in markers.items() if any(occurrences[c] == 1 for c in codes)}
    visits = defaultdict(set)
    first_coupon = {}
    for number, (identity, day) in identities.items():
        if number not in bills or day > through:
            continue
        visits[identity].add(day)
        if number in confirmed:
            first_coupon[identity] = min(first_coupon.get(identity, day), day)
    mature = {k: day for k, day in first_coupon.items() if day + timedelta(days=30) <= through}
    return {
        "marked_bills": len(markers), "bills_with_unique_code": len(confirmed),
        "unique_codes": sum(n == 1 for n in occurrences.values()),
        "repeated_codes": sum(n > 1 for n in occurrences.values()), "missing_codes": missing,
        "identified": len(first_coupon), "eligible_30": len(mature),
        "returned_30": sum(any(1 <= (v - day).days <= 30 for v in visits[k]) for k, day in mature.items()),
    }


def paired_line_counts(pages, bills):
    paired = line_count = 0
    for page in pages:
        cells = page.get("content_cells")
        require(isinstance(cells, list) and len(cells) == len(page["store_rows"]), "ledger_content_page")
        for row, fragments in zip(page["store_rows"], cells):
            if row["单号"] not in bills:
                continue
            names, quantities = fragments["消费内容"], fragments["数量"]
            if (not names or len(names) != len(quantities) or "".join(names) != row["消费内容"]
                    or "".join(quantities) != row["数量"]
                    or not all(re.fullmatch(r"[xX×][1-9]\d*", s) for s in quantities)):
                continue
            paired += 1
            line_count += len(names)
    return {"bills": paired, "lines": line_count, "unpaired_bills": len(bills) - paired}


def store_summary(ledger, payments, identities):
    dates = ledger["query_dates"]
    start, end = map(datetime.fromisoformat, dates)
    require(start < end and ledger.get("store_name") == SHOP, "store_snapshot_interval")
    through = end.date() - timedelta(days=1)
    groups = defaultdict(list)
    for row in rows(ledger, "ledger", dates, {"单号", "状态", "消费门店", "结账时间", "消费内容", "数量",
                                             "金额总计", "入账", *CHANNELS.values()}):
        require(row["消费门店"] == SHOP and row["单号"], "store_snapshot_bill")
        groups[row["单号"]].append(row)
    # Do not pick a winning version for a cancelled and reissued number.
    bills = {k: v[0] for k, v in groups.items() if len(v) == 1 and v[0]["状态"] == NORMAL}
    transactions = Counter()
    receipts = []
    for row in rows(payments, "payment", dates, {"transaction", "amount", "method", "status", "time",
                                                  "association", "refund_time", "matched"}):
        require(row["transaction"] and row["status"], "store_snapshot_receipt")
        transactions[row["transaction"]] += 1
        receipts.append(row)
    successful = [r for r in receipts if r["status"] == "支付成功" and transactions[r["transaction"]] == 1]
    linked = sum(re.split(r"[(（]", r["association"], maxsplit=1)[0] in bills for r in successful)
    return {
        "schema": "store-reconciliation@1", "store_id": TARGET_STORE_ID, "window": dates,
        "cohort_through": through.isoformat(), "ledger_rows": ledger["source_total"],
        "single_normal_bills": len(bills), "version_conflicts": sum(len(v) > 1 for v in groups.values()),
        "with_contents": sum(bool(r["消费内容"]) for r in bills.values()),
        "paired_contents": paired_line_counts(ledger["pages"], bills),
        "payment_rows": len(receipts), "unique_successful_payments": len(successful),
        "linked_payments": linked, "refund_rows": sum("退款" in r["status"] for r in receipts),
        "channels": {name: coupon_counts(bills, label, identities, through) for name, label in CHANNELS.items()},
    }
