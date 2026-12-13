from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import create_access_token
from app.db.session import Base, get_db
from app.main import app
from app.models import (
    MembershipCard,
    MembershipConsumptionBatch,
    MembershipConsumptionBill,
    MembershipConsumptionLine,
    Store,
    User,
)
from app.services.customer_consumption import content_sha256_for


@pytest.fixture
def consumption_env():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def fk(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(UTC)
    with factory() as db:
        store = Store(store_code="consumption-1", name="紫薇壹号店", address="Synthetic")
        other_store = Store(store_code="consumption-2", name="Other", address="Synthetic")
        db.add_all([store, other_store]); db.flush()
        owner = User(openid="consumption-owner", nickname="阿悦", phone="13800138001")
        other = User(openid="consumption-other", nickname="另一位", phone="13800138002")
        db.add_all([owner, other]); db.flush()
        db.add(MembershipCard(user_id=owner.id, store_id=store.id, source="meiguanjia_export",
                              source_card_key="stored-owner", card_type="stored",
                              started_at=now - timedelta(days=20), expires_at=None,
                              balance_cents=15000, status="active", observed_at=now))
        db.flush()
        batch = MembershipConsumptionBatch(
            source="meiguanjia_export", store_id=store.id, batch_key="SYN-BATCH",
            source_snapshot_sha256="s" * 64, manifest_sha256="m" * 64,
            query_range_start=now - timedelta(days=90), query_range_end=now,
            last_page_complete=True, observed_at=now, status="applied", evidence_ref="redacted-ref",
        )
        db.add(batch); db.flush()

        def add_bill(bill_no, *, user_id=None, store_id=None, bill_type="service",
                     bill_status="normal_settled", attribution="owned", refund="none",
                     currency="CNY", store_total=30000, settled=24000, coupon=9000,
                     card_principal=15000, line_price=30000, line_settled=24000,
                     quantity=1, payment_complete=True, source_row=None):
            bill = MembershipConsumptionBill(
                batch_id=batch.id, source="meiguanjia_export",
                store_id=store_id if store_id is not None else store.id,
                source_bill_no=bill_no, bill_type=bill_type, bill_status=bill_status,
                occurred_at=now - timedelta(days=1), settled_at=now - timedelta(days=1),
                currency=currency, store_price_total_cents=store_total, settled_total_cents=settled,
                payment_evidence_complete=payment_complete, coupon_payment_cents=coupon,
                card_principal_debit_cents=card_principal, card_bonus_debit_cents=0,
                cash_payment_cents=0, other_payment_cents=0,
                user_id=user_id if user_id is not None else owner.id,
                attribution_status=attribution, refund_status=refund,
                source_row_sha256=source_row or f"row-{bill_no}", content_sha256="",
                raw_evidence_ref="redacted",
            )
            db.add(bill); db.flush()
            line = MembershipConsumptionLine(
                bill_id=bill.id, line_order=1, description="合成服务",
                quantity=quantity, store_price_cents=line_price, settled_cents=line_settled,
                line_sha256=f"line-{bill_no}",
            )
            db.add(line); db.flush()
            bill.content_sha256 = content_sha256_for(bill, [line])
            return bill

        add_bill("SYN-V1")  # savings 6000
        add_bill("SYN-V2", store_total=11900, settled=7900, coupon=0, card_principal=7900,
                 line_price=11900, line_settled=7900)  # savings 4000
        # conflict group: same bill number, different semantic content, both valid hashes
        add_bill("SYN-CONFLICT")
        add_bill("SYN-CONFLICT", settled=23000, coupon=9000, card_principal=14000, line_settled=23000)
        add_bill("SYN-SHARED", attribution="shared")
        add_bill("SYN-OTHER", user_id=other.id)
        add_bill("SYN-OTHER-STORE", store_id=other_store.id)
        db.commit()
        owner_token = create_access_token(str(owner.id), owner.openid, owner.customer_login_version)
        other_token = create_access_token(str(other.id), other.openid, other.customer_login_version)

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    with TestClient(app) as client:
        yield client, factory, owner_token, other_token, owner.id, other.id
    app.dependency_overrides.pop(get_db, None)
    engine.dispose()


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def _get(client, token):
    return client.get("/api/v1/auth/h5/membership-consumption", headers=_headers(token))


def _bill(body, bill_no):
    return next((b for b in body["bills"] if b["source_bill_no"] == bill_no), None)


def test_positive_baseline_verified_savings(consumption_env):
    client, factory, owner_token, other_token, owner_id, other_id = consumption_env
    body = _get(client, owner_token).json()
    assert body["coverage"]["history"] == "returned"
    assert body["coverage"]["applied_batch_count"] == 1
    assert body["coverage"]["complete"] is True
    assert body["coverage"]["query_range_start"] and body["coverage"]["query_range_end"]
    assert body["coverage"]["conflict_bill_groups"] == 1
    assert {b["source_bill_no"] for b in body["bills"]} == {"SYN-V1", "SYN-V2"}
    assert _bill(body, "SYN-V1")["savings"] == {"status": "verified", "amount_cents": 6000, "reason": None}
    assert _bill(body, "SYN-V2")["savings"]["amount_cents"] == 4000
    assert body["savings"]["amount_cents"] == 10000
    assert body["savings"]["bill_count"] == 2


def test_preview_batch_does_not_become_customer_facts(consumption_env):
    client, factory, owner_token, other_token, owner_id, other_id = consumption_env
    with factory() as db:
        for batch in db.scalars(select(MembershipConsumptionBatch)):
            batch.status = "preview"
        db.commit()
    body = _get(client, owner_token).json()
    assert body["bills"] == []
    assert body["savings"]["amount_cents"] is None
    assert body["coverage"]["history"] == "no_source_data"
    assert body["coverage"]["applied_batch_count"] == 0


def test_cross_owner_conflicting_version_excluded(consumption_env):
    client, factory, owner_token, other_token, owner_id, other_id = consumption_env
    with factory() as db:
        row = db.scalar(select(MembershipConsumptionBill).where(MembershipConsumptionBill.source_bill_no == "SYN-V1"))
        line = db.scalar(select(MembershipConsumptionLine).where(MembershipConsumptionLine.bill_id == row.id))
        copy = MembershipConsumptionBill(
            batch_id=row.batch_id, source=row.source, store_id=row.store_id,
            source_bill_no=row.source_bill_no, bill_type=row.bill_type, bill_status=row.bill_status,
            occurred_at=row.occurred_at, settled_at=row.settled_at, currency=row.currency,
            store_price_total_cents=row.store_price_total_cents, settled_total_cents=row.settled_total_cents,
            payment_evidence_complete=row.payment_evidence_complete,
            coupon_payment_cents=row.coupon_payment_cents, card_principal_debit_cents=row.card_principal_debit_cents,
            card_bonus_debit_cents=0, cash_payment_cents=0, other_payment_cents=0,
            user_id=other_id, attribution_status="owned", refund_status="none",
            source_row_sha256=row.source_row_sha256, content_sha256="", raw_evidence_ref="redacted",
        )
        db.add(copy); db.flush()
        copy_line = MembershipConsumptionLine(
            bill_id=copy.id, line_order=1, description=line.description, quantity=line.quantity,
            store_price_cents=line.store_price_cents, settled_cents=line.settled_cents, line_sha256="line-copy",
        )
        db.add(copy_line); db.flush()
        copy.content_sha256 = content_sha256_for(copy, [copy_line])
        db.commit()
    body = _get(client, owner_token).json()
    assert _bill(body, "SYN-V1") is None  # alternate-owner conflict excludes the whole group
    assert body["savings"]["amount_cents"] == 4000  # only SYN-V2 remains verified


def test_fractional_quantity_is_unknown_not_verified(consumption_env):
    client, factory, owner_token, other_token, owner_id, other_id = consumption_env
    with factory() as db:
        line = db.scalar(select(MembershipConsumptionLine).join(MembershipConsumptionBill).where(MembershipConsumptionBill.source_bill_no == "SYN-V1"))
        line.quantity = Decimal("1.5")
        bill = line.bill_id and db.get(MembershipConsumptionBill, line.bill_id)
        bill.content_sha256 = content_sha256_for(bill, [line])
        db.commit()
    body = _get(client, owner_token).json()
    v1 = _bill(body, "SYN-V1")
    assert v1 is not None
    assert v1["savings"]["amount_cents"] is None
    assert v1["savings"]["status"] != "verified"


def test_known_bill_visible_when_payment_evidence_incomplete(consumption_env):
    client, factory, owner_token, other_token, owner_id, other_id = consumption_env
    with factory() as db:
        row = db.scalar(select(MembershipConsumptionBill).where(MembershipConsumptionBill.source_bill_no == "SYN-V1"))
        row.payment_evidence_complete = False
        row.content_sha256 = content_sha256_for(row, list(db.scalars(select(MembershipConsumptionLine).where(MembershipConsumptionLine.bill_id == row.id))))
        db.commit()
    body = _get(client, owner_token).json()
    v1 = _bill(body, "SYN-V1")
    assert v1 is not None  # still visible history
    assert v1["savings"]["amount_cents"] is None
    assert v1["savings"]["status"] == "unknown"
    assert body["savings"]["amount_cents"] == 4000
    assert v1["price_comparison"]["amount_cents"] == 6000
    assert body["store_price_comparison"]["amount_cents"] == 10000


def test_foreign_currency_not_mixed_into_cny_savings(consumption_env):
    client, factory, owner_token, other_token, owner_id, other_id = consumption_env
    with factory() as db:
        row = db.scalar(select(MembershipConsumptionBill).where(MembershipConsumptionBill.source_bill_no == "SYN-V1"))
        row.currency = "USD"
        row.content_sha256 = content_sha256_for(row, list(db.scalars(select(MembershipConsumptionLine).where(MembershipConsumptionLine.bill_id == row.id))))
        db.commit()
    body = _get(client, owner_token).json()
    v1 = _bill(body, "SYN-V1")
    assert v1 is not None
    assert v1["currency"] == "USD"
    assert v1["savings"]["amount_cents"] is None
    assert v1["savings"]["status"] != "verified"
    assert body["savings"]["amount_cents"] == 4000  # only CNY SYN-V2


def test_stale_content_sha256_quarantines_tampered_facts(consumption_env):
    client, factory, owner_token, other_token, owner_id, other_id = consumption_env
    with factory() as db:
        row = db.scalar(select(MembershipConsumptionBill).where(MembershipConsumptionBill.source_bill_no == "SYN-V1"))
        row.payment_evidence_complete = False  # mutate fact without updating persisted digest
        db.commit()
    body = _get(client, owner_token).json()
    # A stale digest means facts diverged from the persisted hash; the whole
    # group is quarantined (honest unknown), never shown with tampered facts.
    assert _bill(body, "SYN-V1") is None
    assert body["savings"]["amount_cents"] == 4000  # only SYN-V2 remains verified


def test_auth_required_and_other_user_isolated(consumption_env):
    client, factory, owner_token, other_token, owner_id, other_id = consumption_env
    assert client.get("/api/v1/auth/h5/membership-consumption").status_code == 401
    body = _get(client, other_token).json()
    assert {b["source_bill_no"] for b in body["bills"]} == {"SYN-OTHER"}
    assert body["savings"]["amount_cents"] == 6000
    # spoofed params must not select another customer
    spoof = _get(client, owner_token).json()
    assert {b["source_bill_no"] for b in spoof["bills"]} == {"SYN-V1", "SYN-V2"}


def test_no_write(consumption_env):
    client, factory, owner_token, other_token, owner_id, other_id = consumption_env
    with factory() as db:
        before = [b.id for b in db.scalars(select(MembershipConsumptionBill).order_by(MembershipConsumptionBill.id))]
    _get(client, owner_token)
    with factory() as db:
        after = [b.id for b in db.scalars(select(MembershipConsumptionBill).order_by(MembershipConsumptionBill.id))]
    assert after == before


@pytest.mark.parametrize("refund", ["unknown", "partial", "refunded"])
def test_price_comparison_uses_existing_facts_without_refund_backfill(consumption_env, refund):
    client, factory, owner_token, other_token, owner_id, other_id = consumption_env
    with factory() as db:
        row = db.scalar(select(MembershipConsumptionBill).where(MembershipConsumptionBill.source_bill_no == "SYN-V1"))
        row.refund_status = refund
        row.payment_evidence_complete = False
        row.card_principal_debit_cents = None
        row.content_sha256 = content_sha256_for(row, list(db.scalars(select(MembershipConsumptionLine).where(MembershipConsumptionLine.bill_id == row.id))))
        db.commit()
        original_sha = row.content_sha256
    body = _get(client, owner_token).json()
    assert body["store_price_comparison"]["basis"] == "historical_store_price_minus_settlement"
    assert body["store_price_comparison"]["refund_policy"] == "not_deducted"
    assert body["store_price_comparison"]["amount_cents"] == 10000
    assert body["store_price_comparison"]["bill_count"] == 2
    assert body["store_price_comparison"]["unverified_bill_count"] == 0
    assert body["savings"]["amount_cents"] == 4000
    assert _bill(body, "SYN-V1")["savings"]["amount_cents"] is None
    with factory() as db:
        row = db.scalar(select(MembershipConsumptionBill).where(MembershipConsumptionBill.source_bill_no == "SYN-V1"))
        assert row.refund_status == refund
        assert row.payment_evidence_complete is False
        assert row.card_principal_debit_cents is None
        assert row.content_sha256 == original_sha


def test_manager_visit_evidence_requires_eligible_batches_and_owned_days(consumption_env):
    from app.services.manager_member_insights import member_insights

    _, factory, _, _, owner, _ = consumption_env
    at = datetime.now(UTC) + timedelta(seconds=2)
    with factory.begin() as db:
        batch = db.scalar(select(MembershipConsumptionBatch))
        store_id = batch.store_id
        batch.page_count = None
        assert member_insights(db, store_id, at, 0, 10)["coverage"] is None
        batch.page_count = 1
        batch.coverage_gaps = {}
        db.flush()
        data = member_insights(db, store_id, at, 0, 10)
        assert data["coverage"] is not None
        row = next(item for item in data["items"] if item["id"] == owner)
        assert row["stage"] == "unavailable" and row["visit_days"] == 0
        conflict = db.scalars(select(MembershipConsumptionBill).where(MembershipConsumptionBill.source_bill_no == "SYN-CONFLICT")).first()
        conflict.source_bill_no = "SYN-SEPARATE"
        lines = list(db.scalars(select(MembershipConsumptionLine).where(MembershipConsumptionLine.bill_id == conflict.id)))
        conflict.content_sha256 = content_sha256_for(conflict, lines)
        db.flush()
        row = member_insights(db, store_id, at, 0, 10)["items"][0]
        assert row["visit_days"] == 1 and row["stage"] == "first_visible"
        bill = db.scalar(select(MembershipConsumptionBill).where(MembershipConsumptionBill.user_id == owner))
        bill.content_sha256 = "0" * 64
        db.flush()
        row = member_insights(db, store_id, at, 0, 10)["items"][0]
        assert row["stage"] == "unavailable" and row["latest"] is None and row["strategy"] == "observe"


def test_verified_second_store_cannot_mix_batches_or_owners(consumption_env):
    client, factory, owner_token, other_token, owner_id, other_id = consumption_env
    with factory() as db:
        db.get(Store, 2).store_code = "hxy-anyang-huafu-002"
        db.commit()
    before = _get(client, owner_token).json()
    assert before["coverage"]["complete"] is False
    assert not _bill(before, "SYN-OTHER-STORE")
    with factory() as db:
        original = db.scalar(select(MembershipConsumptionBatch))
        second = MembershipConsumptionBatch(
            source=original.source, store_id=2, batch_key="SYN-BATCH-HF",
            source_snapshot_sha256="a" * 64, manifest_sha256="b" * 64,
            query_range_start=original.query_range_start + timedelta(days=1),
            query_range_end=original.query_range_end,
            last_page_complete=True, observed_at=original.observed_at, status="applied", evidence_ref="synthetic",
        )
        db.add(second)
        db.flush()
        bill = db.scalar(select(MembershipConsumptionBill).where(
            MembershipConsumptionBill.source_bill_no == "SYN-OTHER-STORE"))
        bill.batch_id = second.id
        bill.source_bill_no = "SYN-V1"
        lines = list(db.scalars(select(MembershipConsumptionLine).where(MembershipConsumptionLine.bill_id == bill.id)))
        bill.content_sha256 = content_sha256_for(bill, lines)
        db.commit()
    body = _get(client, owner_token).json()
    assert body["coverage"]["store_ids"] == [1, 2]
    assert not body["coverage"]["complete"]
    assert sorted(x["store_id"] for x in body["bills"] if x["source_bill_no"] == "SYN-V1") == [1, 2]
    assert not _bill(_get(client, other_token).json(), "SYN-V1")


def test_scoped_profile_separates_conflicts_and_never_follows_phone(consumption_env):
    from app.services.manager_member_insights import store_member_profile, member_insights

    _, factory, _, _, owner, other = consumption_env
    at = datetime.now(UTC) + timedelta(seconds=2)
    with factory.begin() as db:
        batch = db.scalar(select(MembershipConsumptionBatch))
        batch.page_count = 1
        card = db.scalar(select(MembershipCard))
        for bill in db.scalars(select(MembershipConsumptionBill)):
            bill.card_id = card.id
            lines = list(db.scalars(select(MembershipConsumptionLine).where(MembershipConsumptionLine.bill_id == bill.id)))
            bill.content_sha256 = content_sha256_for(bill, lines)
        db.flush()
        assert store_member_profile(db, 2, owner, at, 0, 5) is None
        assert store_member_profile(db, 1, other, at, 0, 5) is None
        profile = store_member_profile(db, 1, owner, at, 0, 1)
        assert profile["total"] == 2 and profile["visit_days"] == 1
        assert profile["has_conflicts"] and len(profile["items"]) == 1
        assert sorted([profile["items"][0]["settled_cents"],
                       store_member_profile(db, 1, owner, at, 1, 1)["items"][0]["settled_cents"]]) == [7900, 24000]
        assert profile["items"][0]["projects"] == [{"name": "合成服务", "quantity": 1}]
        assert not any(key in str(profile) for key in ("SYN-", "138001", "tcm", "report", "source_card"))
        assert member_insights(db, 1, at, 0, 10)["outcomes"]["identified"] == 0
        card.user_id = other
        db.flush()
        assert store_member_profile(db, 1, owner, at, 0, 5) is None
        assert store_member_profile(db, 1, other, at, 0, 5)["total"] == 1


def test_repeat_and_retention_use_complete_windows_and_distinct_days():
    from datetime import date
    from app.services.manager_member_insights import fixed_window

    first = date(2026, 10, 1)
    days = {1: {first, first + timedelta(days=30)}, 2: {first, first + timedelta(days=31)},
            3: {first + timedelta(days=32)}, 4: set()}
    assert fixed_window(days, first + timedelta(days=29), 1, 30) == {"eligible": 0, "returned": 0}
    assert fixed_window(days, first + timedelta(days=60), 1, 30) == {"eligible": 2, "returned": 1}
    assert fixed_window(days, first + timedelta(days=60), 31, 60) == {"eligible": 2, "returned": 1}
