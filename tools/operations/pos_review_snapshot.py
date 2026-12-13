"""Build per-store aggregate files from sealed local receipts. No database or network access."""
from collections import Counter
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from app.domain.pos_review import CHANNELS, TENDERS, amounts, day_of, item_units, payments_review, period
from contracts import STORES, TZ, require
from store_ledger import NORMAL, coupon_counts, rows

PRIVATE = Path("/root/hxy-diy-private-operations")


def receipt(folder):
    inventory = json.loads((folder / "receipt-sha256.json").read_bytes())

    def get(name):
        path = folder / name
        require(not path.is_symlink() and path.resolve().is_relative_to(folder.resolve()), "invalid_source_path")
        content = path.read_bytes()
        require(sha256(content).hexdigest() == inventory[name], "invalid_source_hash")
        return json.loads(content)

    result, summary, packet = map(get, ("PRODUCTION-RESULT.json", "source-summary.json", "packet.json"))
    require(result["status"] in ("applied_verified", "no_new") and result["old_data_unchanged"] is True
            and result["runtime_unchanged"] is True and result["input_sha256"] == inventory["packet.json"]
            and result["manifest_sha256"] == summary["manifest_sha256"] == packet["manifest_sha256"]
            and packet["last_page_complete"] is True, "incomplete_finance_receipt")
    index = get("source-index.json")
    require(set(index) == {"collection-pass1.json", "collection-pass2.json", "ledger-pass1.json",
                           "payments-pass1.json"}, "invalid_source_index")
    encoded = json.dumps(index, sort_keys=True, separators=(",", ":")).encode()
    require(sha256(encoded).hexdigest() == packet["source_snapshot_sha256"] == summary["source_snapshot_sha256"]
            and all(inventory["source/" + k] == v["sha256"] for k, v in index.items()), "receipt_mismatch")
    return packet, summary, get


def owners(packet, store_id, bills):
    result = {}
    for person in packet["bills"]:
        bill = person["bill"]
        number = bill["source_bill_no"]
        phone = person["phone"]
        require(bill["store_id"] == store_id and bill["attribution_status"] == "owned"
                and bill["bill_type"] == "service" and bill["bill_status"] == "normal_settled"
                and number not in result and re.fullmatch(r"1[3-9]\d{9}", phone), "owner_scope")
        if number not in bills:
            continue
        row = bills[number]
        settled = datetime.fromisoformat(bill["settled_at"]).astimezone(TZ)
        require(settled.strftime("%Y-%m-%d %H:%M:%S") == row["结账时间"]
                and bill["settled_total_cents"] == amounts(row)[0], "ownership_mismatch")
        # Private grouping key only for previously confirmed, single-person service bills.
        result[number] = phone, settled.date()
    return result


def summarize(store_id, ledger, payments, collection, packet, origin, *, project=None):
    shop_id, code, name = STORES[store_id]
    scope = collection["scope"]
    start, end = map(datetime.fromisoformat, ledger["query_dates"])
    through = end.date() - timedelta(days=1)
    require(start.time() == datetime.min.time() and start.date() <= through
            and scope["store_id"] == store_id and scope["shop_id"] == shop_id and scope["store_code"] == code
            and scope["tenant_id"] == 1581452 and scope["source"] == "meiguanjia_export"
            and ledger["store_name"] == name, "unsupported_scope")
    dates = ledger["query_dates"]
    raw = list(rows(ledger, "ledger", dates, {"单号", "状态", "消费门店", "消费内容", "数量", "金额总计",
                                             "入账", "结账时间", *TENDERS}, shop_id=shop_id))
    payments = list(rows(payments, "payment", dates, {"transaction", "amount", "method", "status", "time",
                         "association", "refund_time"}, shop_id=shop_id))
    types = {r["bill_no"]: tuple(x["type"] for x in r["items"]) for h in collection["histories"].values()
             for page in h["pages"] for r in page["rows"]}
    versions = Counter(r["单号"] for r in raw)
    fragments = []
    for page in ledger["pages"]:
        require(len(page["store_rows"]) == len(page["content_cells"]), "line_page_mismatch")
        fragments.extend(page["content_cells"])
    counts, bills, methods, items = Counter(), {}, {}, []
    for row, cells in zip(raw, fragments, strict=True):
        number = row["单号"]
        require(number and row["消费门店"] == name, "wrong_store")
        day = day_of(row["结账时间"])
        if day > through:
            continue
        counts["closed_rows"] += 1
        if versions[number] != 1 or row["状态"] != NORMAL:
            counts["excluded"] += 1
            continue
        total, tenders = amounts(row)
        kind, units = item_units(row, cells, types.get(number))
        counts[kind] += 1
        bills[number] = row
        methods[number] = tenders
        items.append((day, row, total, tenders, units, "卡" in types.get(number, ())))
    identities = owners(packet, store_id, bills)
    channels = {k: coupon_counts(bills, label, identities, through) for k, label in CHANNELS.items()}

    def week(offset):
        last = through - timedelta(days=offset)
        first = last - timedelta(days=6)
        return period(items, first, last) if first >= start.date() else None

    observed = datetime.fromisoformat(ledger["observed_at"])
    require(observed.tzinfo is not None and observed.astimezone(TZ).date() > through, "day_not_closed")
    kinds = ("closed_rows", "excluded", "paired", "no_quantity", "package", "unpaired")
    review = dict(version=1, store_id=store_id, store_code=code, origin=origin, observed=observed.isoformat(),
                full=period(items, start.date(), through), recent=week(0), previous=week(7),
                quality={k: counts[k] for k in kinds}, payments=payments_review(payments, methods, through),
                channels=channels)
    return review if project is None else (review, project(items))


def assemble(folder, *, project=None):
    packet, summary, get = receipt(folder)
    info = summary.get("store")
    if info is None:
        return None  # Legacy receipts have no all-store observations.
    require(info["schema"] == "store-reconciliation@1", "unknown_source_summary")
    ledger, payments = get("source/ledger-pass1.json"), get("source/payments-pass1.json")
    window = [datetime.fromisoformat(packet[k]).astimezone(TZ).strftime("%Y-%m-%d %H:%M")
              for k in ("query_range_start", "query_range_end")]
    require(window == ledger["query_dates"] and info["ledger_rows"] == ledger["source_total"]
            and info["payment_rows"] == payments["source_total"]
            and info["window"] == ledger["query_dates"]
            and packet["batch_key"] == "scheduled-finance-" + folder.name.removeprefix("scheduled-"),
            "source_summary_mismatch")
    return summarize(info["store_id"], ledger, payments, get("source/collection-pass2.json"), packet, "scheduled", project=project)


def publish(directory, value, now):
    observed = datetime.fromisoformat(value["observed"])
    require(observed <= now and value["full"]["through"] < now.date().isoformat(), "future_review")
    target = directory / (str(value["store_id"]) + ".json")
    if target.exists():
        old = json.loads(target.read_bytes())
        require(old["store_code"] == value["store_code"], "store_changed")
        if (datetime.fromisoformat(old["observed"]) >= observed
                or old["full"]["through"] > value["full"]["through"]):
            return False
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as fp:
        try:
            json.dump(value, fp, sort_keys=True, ensure_ascii=False)
            fp.flush()
            os.fsync(fp.fileno())
            os.replace(fp.name, target)
        finally:
            Path(fp.name).unlink(missing_ok=True)
    return True


def refresh(base, directory, now):
    found = set()
    errors = 0
    # Nightly run IDs are UTC. A 02:00 Shanghai batch is filed under the preceding UTC date.
    for offset in range(3):
        path = base / ("member-history-" + (now.date() - timedelta(days=offset)).strftime("%Y%m%d"))
        for receipt_path in sorted(path.glob("scheduled-*/receipt-sha256.json"), reverse=True):
            folder = receipt_path.parent
            try:
                require(re.fullmatch(r"scheduled-\d{8}T\d{6}Z-[a-f0-9]{8}", folder.name)
                        and not folder.is_symlink() and not receipt_path.is_symlink(), "invalid_receipt_folder")
                value = assemble(folder)
                if value is not None and value["store_id"] not in found:
                    publish(directory, value, now)
                    found.add(value["store_id"])
            except (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError, OverflowError):
                errors += 1
        if found == set(STORES):
            break
    print("accepted stores", len(found), "invalid receipts", errors)
    return errors


if __name__ == "__main__":
    if refresh(PRIVATE, Path(os.environ["STATE_DIRECTORY"]), datetime.now(TZ)):
        raise SystemExit(1)
