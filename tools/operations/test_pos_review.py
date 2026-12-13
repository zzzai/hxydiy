"""No external service, real customer records or scheduler needed."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/member_sync"), str(ROOT / "hxy-server")]

from app.domain.pos_review import TENDERS
from app.services import pos_review
from tools.operations import pos_review_snapshot as job


NOW = datetime.fromisoformat("2026-12-13T10:00:00+08:00")


def fixture(store=1):
    shop, code, name = job.STORES[store]
    dates = ["2026-10-01 00:00", "2026-12-13 02:00"]
    times = ["2026-11-01 09:00:00", "2026-11-07 18:00:00", "2026-12-12 21:00:00",
             "2026-12-12 22:00:00", "2026-12-13 00:30:00"]
    bills, parts = [], []
    for i, at in enumerate(times):
        row = dict.fromkeys(TENDERS, "")
        row.update({"单号": "PRIVATE" + str(i), "状态": job.NORMAL, "结账时间": at, "消费门店": name,
                    "数量": "x2", "消费内容": "精选草本泡", "金额总计": "￥89.50", "入账": "￥89.5", "微信": "￥89.5"})
        bills.append(row)
        parts.append({"数量": ["x2"], "消费内容": ["精选草本泡"]})
    bills[0].update({"微信": "", "美团点评": "￥39.5(券码:123456789，123456788)", "抖音团购": "￥50(券码:88889999)"})
    bills[2].update({"数量": "", "消费内容": "PRIVATE"})
    parts[2] = {"数量": [], "消费内容": ["PRIVATE"]}
    bills[3].update({"消费内容": "PRIVATE精选草本泡"})
    parts[3]["消费内容"].insert(0, "PRIVATE")
    receipts = [dict(transaction="P" + str(i), time=times[1], method="微信", amount=amount, status="支付成功",
                     refund_time="", association="PRIVATE1(" + amount + ")")
                for i, amount in enumerate(("55", "34.5"))]

    def dataset(kind, items):
        return dict(schema="source-" + kind + "-observation@1", shop_id=shop, store_name=name,
                    query_dates=dates, observed_at="2026-12-13T02:05:00+08:00", status="collected_unverified",
                    business_writes=0, source_total=len(items), pages=[dict(number=1, source_rows=len(items),
                    last=True, store_rows=items, content_cells=parts)])

    packet = dict(bills=[dict(phone="13900000000", bill=dict(source_bill_no="PRIVATE" + str(i),
                  store_id=store, attribution_status="owned", bill_type="service", bill_status="normal_settled",
                  settled_at=times[i].replace(" ", "T") + "+08:00", settled_total_cents=8950)) for i in range(2)])
    history = dict(pages=[dict(rows=[dict(bill_no="PRIVATE2", items=[dict(type="卡")]),
                                    dict(bill_no="PRIVATE3", items=[dict(type="卡"), dict(type="套")])])])
    collection = dict(scope=dict(store_id=store, shop_id=shop, store_code=code, tenant_id=1581452,
                      source="meiguanjia_export"), histories={"13900000000": history})
    return store, dataset("ledger", bills), dataset("payment", receipts), collection, packet, "scheduled"


@pytest.mark.parametrize("store", [1, 2])
def test_closed_days_no_double_counting(store):
    report = job.summarize(*fixture(store))
    assert report["full"]["bills"] == 4 and report["full"]["gross_cents"] == 35800
    assert report["full"]["projects"] == {"精选草本泡": 4}
    assert report["full"]["dual"] == 1 and report["full"]["meituan_cents"] == 3950
    assert report["recent"]["card_cents"] == 17900 and report["previous"]["gross_cents"] == 0
    assert report["quality"]["package"] == report["quality"]["no_quantity"] == 1
    assert report["payments"]["matched"] == 2 and report["payments"]["matched_cents"] == 8950
    ch = report["channels"]["meituan"]
    assert ch["unique_codes"] == 2 and ch["identified"] == ch["eligible_30"] == ch["returned_30"] == 1
    assert not any(v in json.dumps(report) for v in ("123456789", "13900000000", "PRIVATE"))


def test_contradictions_and_partial_windows():
    args = fixture()
    page = args[1]["pages"][0]
    page["store_rows"][3]["单号"] = "PRIVATE2"
    args[2]["pages"][0]["store_rows"][0]["amount"] = "10"
    report = job.summarize(*args)
    assert report["quality"]["excluded"] == 2 and report["full"]["bills"] == 2
    assert report["payments"]["linked"] == 2 and report["payments"]["matched"] == 0
    args[1]["query_dates"][0] = "2026-12-09 00:00"
    with pytest.raises(ValueError):
        job.summarize(*args)


def test_unproven_scope_and_bad_money():
    for key, value in (("消费门店", "PRIVATE"), ("入账", "￥12"), ("金额总计", "￥89.5 + 3")):
        args = fixture()
        args[1]["pages"][0]["store_rows"][0][key] = value
        with pytest.raises(ValueError):
            job.summarize(*args)
    args = fixture()
    args[4]["bills"][1]["bill"]["store_id"] = 2
    with pytest.raises(ValueError):
        job.summarize(*args)


def test_protected_output(tmp_path, monkeypatch):
    report = job.summarize(*fixture())
    monkeypatch.setattr(pos_review, "ROOT", tmp_path)
    code = job.STORES[1][1]
    assert job.publish(tmp_path, report, NOW)
    path = tmp_path / "1.json"
    assert path.stat().st_mode & 0o777 == 0o600
    assert not job.publish(tmp_path, report, NOW)
    assert pos_review.read_trade(1, code, NOW)["full"]["bills"] == 4
    assert pos_review.read_trade(2, code, NOW) is None
    assert pos_review.read_trade(1, "other", NOW) is None
    assert pos_review.read_trade(1, code, NOW.replace(hour=1)) is None
    for field in ("private", "full", "payments", "channels"):
        value = job.summarize(*fixture())
        value.get(field, value)["private"] = "SECRET"
        path.write_text(json.dumps(value))
        assert pos_review.read_trade(1, code, NOW) is None
    report["full"]["projects"]["13900000000"] = 2
    path.write_text(json.dumps(report))
    assert pos_review.read_trade(1, code, NOW) is None


def save_receipt(base, store, status):
    _, ledger, payments, collection, packet, _ = fixture(store)
    run = "20261212T18000" + str(store) + "Z-aabbccdd"
    root = base / "member-history-20261212" / ("scheduled-" + run)
    (root / "source").mkdir(parents=True)
    inventory = {}

    def write(name, data):
        value = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        (root / name).write_bytes(value)
        inventory[name] = sha256(value).hexdigest()
        return inventory[name]

    index = {k: {"sha256": write("source/" + k, v)} for k, v in (
        ("ledger-pass1.json", ledger), ("payments-pass1.json", payments), ("collection-pass1.json", collection),
        ("collection-pass2.json", collection))}
    digest = write("source-index.json", index)
    packet.update(manifest_sha256="0"*64, source_snapshot_sha256=digest, last_page_complete=True,
                  batch_key="scheduled-finance-" + run, query_range_start="2026-09-30T16:00:00Z",
                  query_range_end="2026-12-12T18:00:00Z")
    write("source-summary.json", dict(manifest_sha256="0"*64, source_snapshot_sha256=digest, store=dict(
          schema="store-reconciliation@1", store_id=store, ledger_rows=5, payment_rows=2, window=ledger["query_dates"])))
    write("PRODUCTION-RESULT.json", dict(status=status, manifest_sha256="0"*64, runtime_unchanged=True,
          input_sha256=write("packet.json", packet), old_data_unchanged=True))
    write("receipt-sha256.json", inventory)
    return root


def test_nightly_refresh_finds_utc_receipts_and_isolates_corruption(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    bad = save_receipt(tmp_path, 1, "applied_verified")
    save_receipt(tmp_path, 2, "no_new")
    src = bad / "source/ledger-pass1.json"
    raw = src.read_bytes()
    src.write_bytes(raw + b" ")
    assert job.refresh(tmp_path, state, NOW) == 1
    assert (state / "2.json").exists() and not (state / "1.json").exists()
    src.write_bytes(raw)
    assert job.refresh(tmp_path, state, NOW) == 0
    before = (state / "1.json").stat().st_mtime_ns
    assert job.refresh(tmp_path, state, NOW) == 0
    assert before == (state / "1.json").stat().st_mtime_ns
    assert len(list(state.iterdir())) == 2
    inventory = json.loads((bad / "receipt-sha256.json").read_bytes())
    src.write_bytes(raw + b" ")
    inventory["source/ledger-pass1.json"] = sha256(src.read_bytes()).hexdigest()
    (bad / "receipt-sha256.json").write_text(json.dumps(inventory))
    assert job.refresh(tmp_path, state, NOW) == 1
    assert before == (state / "1.json").stat().st_mtime_ns


def test_duplicate_codes_do_not_create_guests_and_uncertain_items_do_not_add_units():
    args = fixture()
    page = args[1]["pages"][0]
    page["store_rows"][0]["美团点评"] = "￥39.5(券码:123456789，123456789)"
    page["store_rows"][0]["消费内容"] = "PRIVATE"
    data = job.summarize(*args)
    assert data["channels"]["meituan"]["identified"] == 0
    assert data["channels"]["douyin"]["identified"] == 1
    assert data["quality"]["unpaired"] == 1
    assert data["full"]["projects"] == {"精选草本泡": 2}
