import concurrent.futures
import tempfile
import unittest
import uuid
from pathlib import Path

import cashier
from catalog import calculate
from webapp import create_app


class CashierTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name)
        cashier.initialize(self.state)
        self.raw = "00990000001"
        self.batch = {"sha256": "a" * 64, "source_rows": 2, "excluded": 1, "cards": [
            {"number": self.raw, "holder": "张*", "phone": "", "expiry": "", "opening": 60000,
             "name": "尊享卡", "type": "储值消费卡"}
        ]}
        cashier.import_batch(self.state, self.batch, primary=True)
        cashier.set_mode(self.state, "exclusive")
        cashier.add_staff(self.state, "till", "strong-test-password-1", "cashier")
        cashier.add_staff(self.state, "manager", "strong-test-password-2", "admin")
        app = create_app(self.state, "https://store.test")
        self.client = app.test_client()
        self.manager = app.test_client()
        self.ct = self.login(self.client, "till", "strong-test-password-1")
        self.mt = self.login(self.manager, "manager", "strong-test-password-2")
        self.lines = [{"sku": "basic70", "qty": 1, "extra": 1},
                      {"sku": "feet", "qty": 1, "extra": 0}]

    def login(self, client, name, password):
        res = self.post(client, "login", {"username": name, "password": password})
        self.assertEqual(res.status_code, 200, res.json)
        return res.json["csrf"]

    @staticmethod
    def post(client, path, body, csrf="", origin="https://store.test"):
        return client.post("/card/api/" + path, json=body, base_url="https://store.test",
                           headers={"Origin": origin, "X-Card-CSRF": csrf})

    def charge_body(self):
        return {"card": self.raw, "items": self.lines, "before": 60000,
                "key": str(uuid.uuid4()), "verified": True}

    def test_every_poster_price_and_no_client_price_override(self):
        rows = [
            ("basic70", 19990, 9990), ("basic90", 25990, 9990),
            ("advanced70", 25990, 12990), ("advanced90", 29990, 12990),
            ("star", 36990, 14990), ("model", 49990, 19990), ("crew", 79990, 23990),
            ("star-ear", 11990, 0), ("model-ear", 15990, 0), ("tea", 23990, 0),
            ("face", 25990, 0), ("feet", 7990, 0),
        ]
        for sku, price, extra in rows:
            with self.subTest(sku=sku):
                self.assertEqual(calculate([{"sku": sku, "qty": 2, "extra": int(extra > 0)}])[1],
                                 price * 2 + extra)
        for line in [dict(sku="feet", qty=-1, extra=0), dict(sku="feet", qty=1, extra=1),
                     dict(sku="feet", qty=1, extra=0, price=1), dict(sku="bad", qty=1, extra=0)]:
            response = self.post(self.client, "quote", {"card": self.raw, "items": [line]}, self.ct)
            self.assertEqual(response.status_code, 400)

    def test_charge_idempotent_and_cannot_overdraw_or_reset_on_import(self):
        payload = self.charge_body()
        quoted = self.post(self.client, "quote", {"card": self.raw, "items": self.lines}, self.ct)
        self.assertEqual(quoted.json["total"], 37970)
        first = self.post(self.client, "debits", payload, self.ct)
        self.assertEqual(first.status_code, 200, first.json)
        self.assertEqual(first.json["after"], 22030)
        self.assertEqual(self.post(self.client, "debits", payload, self.ct).json["id"], first.json["id"])
        changed = {**payload, "items": [{"sku": "feet", "qty": 1, "extra": 0}]}
        self.assertEqual(self.post(self.client, "debits", changed, self.ct).status_code, 409)
        self.assertEqual(cashier.import_batch(self.state, self.batch, primary=True)["inserted"], 0)
        more = {**payload, "key": str(uuid.uuid4()), "before": 22030}
        self.assertEqual(self.post(self.client, "debits", more, self.ct).status_code, 409)
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM debits").fetchone()[0], 1)

    def test_two_concurrent_cashiers_only_spend_once(self):
        import threading
        barrier = threading.Barrier(2)
        cashier.add_staff(self.state, "till-two", "another-test-password", "cashier")
        def checkout(index):
            client = create_app(self.state, "https://store.test").test_client()
            login = [("till", "strong-test-password-1"), ("till-two", "another-test-password")][index]
            token = self.login(client, *login)
            barrier.wait(timeout=5)
            return self.post(client, "debits", self.charge_body(), token).status_code
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(checkout, [0, 1])), [200, 409])

    def test_corrections_append_only_and_never_credit(self):
        receipt = self.post(self.client, "debits", self.charge_body(), self.ct).json
        payload = {"debit_id": receipt["id"], "reason": "核对后补录修脚", "items": [
            self.lines[0], {**self.lines[1], "qty": 2}]}
        request = self.post(self.client, "requests", payload, self.ct)
        self.assertEqual(request.status_code, 200, request.json)
        decision = {"id": request.json["id"], "decision": "approve", "note": "已核对收银单"}
        self.assertEqual(self.post(self.client, "review", decision, self.ct).status_code, 403)
        result = self.post(self.manager, "review", decision, self.mt)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json["delta"], 7990)
        self.assertIn(self.post(self.manager, "review", decision, self.mt).status_code, (200, 409))
        lower = self.post(self.client, "requests", {**payload, "items": self.lines}, self.ct).json
        self.assertEqual(self.post(self.manager, "review", {**decision, "id": lower["id"]}, self.mt).status_code, 409)
        recorded = self.post(self.manager, "review", {**decision, "id": lower["id"], "decision": "record"}, self.mt)
        self.assertEqual(recorded.json, {"status": "recorded", "delta": 0})
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT sum(amount) FROM debits").fetchone()[0], 45960)

    def test_access_unknown_cards_and_unconfirmed_source(self):
        payload = self.charge_body()
        anon = create_app(self.state, "https://store.test").test_client()
        self.assertEqual(self.post(anon, "lookup", {"card": self.raw}).status_code, 401)
        self.assertEqual(self.post(self.client, "debits", payload, self.ct, "https://elsewhere.test").status_code, 403)
        self.assertEqual(self.post(self.client, "debits", payload, "").status_code, 403)
        self.assertEqual(self.post(self.manager, "debits", payload, self.mt).status_code, 403)
        self.assertEqual(self.post(self.client, "debits", {**payload, "card": "00990000002"}, self.ct).status_code, 404)
        self.assertEqual(self.post(self.client, "debits", {**payload, "verified": False}, self.ct).status_code, 400)
        cashier.set_mode(self.state, "pending")
        self.assertEqual(self.post(self.client, "debits", payload, self.ct).status_code, 409)

    def test_import_fails_closed_for_secondaries_and_changed_openings(self):
        for name in ("赠卡", "CBD 店股东卡副卡", "尊享卡副卡", "富桥卡", ""):
            batch = {**self.batch, "sha256": "b" * 64, "cards": [{**self.batch["cards"][0], "name": name}]}
            with self.assertRaises(ValueError):
                cashier.import_batch(self.state, batch, primary=True)
        with self.assertRaises(ValueError):
            cashier.import_batch(self.state, {**self.batch, "sha256": "d" * 64}, primary=True)

    def test_change_password_invalidates_sessions_and_sql_ledger_is_immutable(self):
        import sqlite3
        self.post(self.client, "debits", self.charge_body(), self.ct)
        with cashier.write(self.state) as db:
            for statement in ("UPDATE cards SET opening=opening+1", "DELETE FROM debits", "UPDATE debits SET amount=1"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(statement)
        result = self.post(self.client, "password", {"current": "strong-test-password-1",
                                                    "new": "replacement-test-password"}, self.ct)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(self.post(self.client, "lookup", {"card": self.raw}, self.ct).status_code, 401)
        self.login(self.client, "till", "replacement-test-password")
