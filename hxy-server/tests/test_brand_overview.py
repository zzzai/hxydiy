import unittest
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.admin import create_staff_token, hash_password
from app.db.session import Base, get_db
from app.main import app
from app.models import Order, ServiceFeedback, Staff, Store, User, VisitFeedback


class BrandOverviewTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.SessionLocal = sessionmaker(bind=self.engine, expire_on_commit=False)
        Base.metadata.create_all(self.engine)
        now = datetime.now(timezone.utc)
        with self.SessionLocal() as db:
            store = Store(store_code="brand-store-a", name="品牌门店 A", address="A", status="open")
            preparing = Store(store_code="brand-store-b", name="品牌门店 B", address="B", status="preparing")
            admin = Staff(username="brand-admin", password_hash=hash_password("pass1234"), name="总部", role="admin", store_id=None)
            manager = Staff(username="brand-manager", password_hash=hash_password("pass1234"), name="店长", role="manager", store_id=None)
            user = User(openid="brand-customer", phone="13800000001")
            db.add_all([store, preparing, admin, manager, user])
            db.flush()
            manager.store_id = store.id
            db.add_all([
                Order(store_id=store.id, user_id=user.id, order_no="BRAND-1", order_type="service", status="paid", pay_status="paid", pay_amount_cents=9900, created_at=now),
                Order(store_id=store.id, user_id=user.id, order_no="BRAND-2", order_type="service", status="cancelled", pay_status="paid", pay_amount_cents=5000, created_at=now),
                ServiceFeedback(store_id=store.id, selection_session_id="brand-session", customer_id=user.id, rating=2, tags=[], created_at=now),
                ServiceFeedback(store_id=store.id, selection_session_id="brand-session-2", customer_id=user.id, rating=5, tags=[], created_at=now),
            ])
            db.commit()
            self.store_id = store.id
            self.user_id = user.id
            self.admin_headers = {"Authorization": f"Bearer {create_staff_token(admin.id, admin.role)}"}
            self.manager_headers = {"Authorization": f"Bearer {create_staff_token(manager.id, manager.role)}"}

        def override_get_db():
            with self.SessionLocal() as db:
                yield db

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        self.engine.dispose()

    def test_operating_review_is_hq_only_and_excludes_other_stores(self):
        url = "/api/v1/admin/v2/brand/operating-review"
        self.assertIn(self.client.get(url).status_code, (401, 403))
        self.assertEqual(self.client.get(url, headers=self.manager_headers).status_code, 403)
        response = self.client.get(url, headers=self.admin_headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "private, no-store")
        self.assertEqual(response.json()["stores"], [])

    def test_hq_overview_aggregates_all_stores(self):
        response = self.client.get("/api/v1/admin/v2/brand/overview", headers=self.admin_headers)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["scope"], "brand")
        self.assertEqual(body["summary"]["store_count"], 2)
        self.assertEqual(body["summary"]["open_store_count"], 1)
        self.assertEqual(body["summary"]["paid_order_count"], 1)
        self.assertEqual(body["summary"]["paid_amount_cents"], 9900)
        self.assertEqual(body["summary"]["review_count"], 2)
        self.assertEqual(body["summary"]["average_rating"], 3.5)
        self.assertEqual(body["summary"]["low_rating_count"], 1)
        self.assertEqual(len(body["stores"]), 2)

    def test_visit_feedback_counts_and_pending_work_follow_both_sources(self):
        with self.SessionLocal() as db:
            other_id = db.query(Store).filter(Store.id != self.store_id).one().id
            samples = []
            for index, (store_id, status) in enumerate([
                (self.store_id, "open"), (self.store_id, "resolved"),
                (self.store_id, "in_progress"), (other_id, "open"),
            ]):
                samples.append(VisitFeedback(
                    store_id=store_id, source="store", identity_hash=str(index) * 64,
                    idempotency_key_hash="a" * 64, request_fingerprint="b" * 64,
                    rating=2, follow_up_status=status, created_at=datetime(2025, 2, 1, 8, tzinfo=timezone.utc),
                ))
            db.add_all(samples)
            db.commit()
        dates = {"start_date": "2025-02-01", "end_date": "2025-02-01"}
        api = "/api/v1/admin"
        for pending in [1, 0]:
            brand = self.client.get(api + "/v2/brand/overview", params=dates, headers=self.admin_headers).json()
            self.assertEqual(brand["summary"]["review_count"], 4)
            self.assertEqual(brand["summary"]["low_rating_count"], 4)
            self.assertEqual(brand["summary"]["pending_low_rating_count"], pending + 1)
            row = next(item for item in brand["stores"] if item["store_id"] == self.store_id)
            self.assertEqual(row["pending_low_rating_count"], pending)
            self.assertEqual(row["low_rating_count"], 3)
            stats = self.client.get(api + "/operations-summary", params=dates, headers=self.manager_headers).json()
            self.assertEqual(stats["feedback"], {
                "average_rating": 2, "count": 3, "low_rating_count": 3, "pending_low_rating_count": pending,
            })
            work = self.client.get(api + "/v2/manager/workbench", headers=self.manager_headers).json()
            attention = next(item for item in work["attention"] if item["key"] == "low_review")
            listing = self.client.get(api + "/v2/feedback?follow_up_status=open&low_rating_only=true",
                                      headers=self.manager_headers).json()
            self.assertEqual(listing["total"], pending + 1)
            self.assertEqual(attention["count"], listing["total"])
            if pending:
                response = self.client.patch(
                    api + f"/v2/feedback/visit_feedback/{samples[0].id}",
                    headers=self.manager_headers, json={"follow_up_status": "resolved", "follow_up_note": "Done"},
                )
                self.assertEqual(response.status_code, 200, response.text)

    def test_shanghai_day_boundary_and_weighted_average_across_channels(self):
        with self.SessionLocal() as db:
            other = db.query(Store).filter(Store.id != self.store_id).one().id
            db.add_all([
                ServiceFeedback(store_id=self.store_id, selection_session_id="edge-review",
                                customer_id=self.user_id, rating=5, created_at=datetime(2025, 3, 1, 16, tzinfo=timezone.utc)),
                VisitFeedback(store_id=self.store_id, source="store", identity_hash="x" * 64,
                              idempotency_key_hash="x" * 64, request_fingerprint="x" * 64,
                              rating=5, created_at=datetime(2025, 3, 2, 12, tzinfo=timezone.utc)),
                VisitFeedback(store_id=other, source="store", identity_hash="y" * 64,
                              idempotency_key_hash="y" * 64, request_fingerprint="y" * 64,
                              rating=2, created_at=datetime(2025, 3, 2, 15, 59, tzinfo=timezone.utc)),
                VisitFeedback(store_id=other, source="store", identity_hash="z" * 64,
                              idempotency_key_hash="z" * 64, request_fingerprint="z" * 64,
                              rating=2, created_at=datetime(2025, 3, 2, 16, tzinfo=timezone.utc)),
            ])
            db.commit()
        response = self.client.get("/api/v1/admin/v2/brand/overview", headers=self.admin_headers,
                                   params={"start_date": "2025-03-02", "end_date": "2025-03-02"})
        stats = response.json()["summary"]
        self.assertEqual(stats["review_count"], 3)
        self.assertEqual(stats["average_rating"], 4)
        self.assertEqual(stats["pending_low_rating_count"], 1)

    def test_hq_overview_rejects_store_scoped_manager(self):
        response = self.client.get("/api/v1/admin/v2/brand/overview", headers=self.manager_headers)
        self.assertEqual(response.status_code, 403, response.text)

    def test_hq_overview_validates_date_range(self):
        response = self.client.get(
            "/api/v1/admin/v2/brand/overview",
            params={"start_date": "2026-10-22", "end_date": "2026-10-01"},
            headers=self.admin_headers,
        )
        self.assertEqual(response.status_code, 400, response.text)
