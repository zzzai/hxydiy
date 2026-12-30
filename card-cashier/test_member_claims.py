import concurrent.futures
import csv
import io
import sqlite3
import uuid
from unittest.mock import patch

import cashier
import test_manual_sales


class ClaimTests(test_manual_sales.CashierHttpCase):
    def form(self, **changes):
        return dict(
            {
                "card": "000010002",
                "key": str(uuid.uuid4()),
                "method": "pin",
                "basis": "named_card",
                "evidence": "",
                "present": True,
                "original_number": "000010002",
                "pin": "846203",
                "pin_confirm": "846203",
            },
            **changes,
        )

    def sale(self, **changes):
        return dict(
            {
                "card": "000010002",
                "key": str(uuid.uuid4()),
                "items": [dict(sku="feet", qty=1, extra=0)],
                "before": 60000,
                "verified": True,
            },
            **changes,
        )

    def test_direct_pin_is_free_reusable_and_receipted_per_sale(self):
        form = self.form()
        self.assertEqual(self.post("till", "claims", form).json, {"id": 1, "status": "active"})
        self.assertEqual(self.post("till", "claims", form).json, {"id": 1, "status": "active"})
        self.assertEqual(self.post("other", "claims", self.form()).status_code, 409)
        self.assertEqual(self.post("boss", "claims", self.form()).status_code, 403)
        self.assertEqual(self.post("till", "claims", self.form(card="000010001")).status_code, 409)
        self.assertEqual(self.get("other", "claims").json["items"], [])
        visible = self.get("boss", "claims").get_data(as_text=True)
        self.assertNotIn(form["pin"], visible)
        self.assertNotIn("pin_hash", visible)
        self.assertEqual(self.get("boss", "history").json["items"], [])
        sale = self.sale(pin=form["pin"])
        self.assertEqual(self.post("till", "debits", {**sale, "pin": "000000"}).status_code, 422)
        receipt = self.post("till", "debits", sale).json
        self.assertEqual(
            (receipt["amount"], receipt["after"], receipt["verification"]), (7990, 52010, "消费密码")
        )
        self.assertEqual(self.post("till", "debits", sale).json["id"], receipt["id"])
        self.assertEqual(self.post("till", "debits", self.sale(before=52010)).status_code, 422)
        self.assertEqual(
            self.post("till", "debits", self.sale(before=52010, pin=form["pin"])).json["after"], 44020
        )
        with self.get("boss", "history/export") as report:
            rows = list(csv.DictReader(io.StringIO(report.get_data().decode("utf-8-sig"))))
            self.assertEqual([r["核验方式"] for r in rows], ["消费密码"] * 2)
        self.assertIn("消费密码", self.get("till", "receipts/1/print").get_data(as_text=True))
        self.assertEqual(self.messages, [])
        with cashier.write(self.state) as db:
            card = db.execute("SELECT * FROM cards WHERE tail='0002'").fetchone()
            self.assertNotIn(form["pin"], db.execute("SELECT pin_hash FROM member_claims").fetchone()[0])
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM pin_authorizations")
            with self.assertRaises(sqlite3.IntegrityError):
                cashier.record(db, card, 1, str(uuid.uuid4()), "unconfirmed", 1, [])

    def test_source_conflict_and_independent_followup(self):
        self.assertEqual(self.post("till", "claims", self.form(original_number="0002")).status_code, 422)
        self.assertEqual(
            self.post(
                "till", "claims", self.form(basis="records", original_date="2023-01-03", original_total="0")
            ).status_code,
            422,
        )
        self.assertEqual(self.post("till", "claims", self.form(pin_confirm="111111")).status_code, 400)
        first = self.post(
            "till", "claims", self.form(basis="exception", evidence="No original date available")
        ).json
        second = self.post(
            "other", "claims", self.form(basis="records", original_date="2025-05-06", original_total="800")
        ).json
        self.assertEqual([first["status"], second["status"]], ["pending", "pending"])
        self.assertEqual(self.post("till", "debits", self.sale(pin="846203")).status_code, 422)
        review = dict(
            id=first["id"], decision="approve", note="Customer and retained original record matched"
        )
        self.assertEqual(self.post("till", "claims/decision", review).status_code, 403)
        self.assertEqual(self.post("boss", "claims/decision", review).status_code, 409)
        self.assertEqual(
            self.post("till", "claims/decision", dict(id=second["id"], decision="withdraw")).status_code,
            404,
        )
        self.assertEqual(
            self.post("boss", "claims/decision", {**review, "id": second["id"], "decision": "reject"}).json[
                "status"
            ],
            "rejected",
        )
        self.assertEqual(self.post("boss", "claims/decision", review).json["status"], "active")
        self.assertEqual(self.post("boss", "claims/decision", review).json["status"], "active")
        self.assertEqual(self.get("boss", "history").json["items"], [])

    def test_enrollment_sms_is_separate_from_consumption_and_preserves_opening(self):
        form = self.form(
            method="sms",
            phone="13955556666",
            basis="records",
            original_date="2023-01-03",
            original_total="800.00",
        )
        del form["pin"], form["pin_confirm"]
        self.assertEqual(self.post("till", "claim-code", {**form, "phone": "13900001234"}).status_code, 409)
        with patch("sms.secrets.randbelow", return_value=682347):
            challenge = self.post("till", "claim-code", form).json["challenge"]
        self.assertEqual(self.messages, [("13955556666", "682347")])
        selection = self.post("till","search",{"query":form["card"]}).json["matches"][0]["selection"]
        rows = self.post("boss","sms-history",{"card":selection}).json["items"]
        self.assertEqual((rows[0]["purpose"],rows[0]["amount"]),("claim",None))
        self.assertNotIn("13955556666",str(rows))
        self.assertNotIn("682347",str(rows))
        self.assertEqual(
            self.post("till", "claims", {**form, "challenge": challenge, "code": "000000"}).status_code, 422
        )
        self.assertEqual(
            self.post(
                "till", "claims", {**form, "phone": "13955556667", "challenge": challenge, "code": "682347"}
            ).status_code,
            422,
        )
        self.assertEqual(
            self.post("till", "claims", {**form, "challenge": challenge, "code": "682347"}).json["status"],
            "active",
        )
        with cashier.read(self.state) as db:
            card = db.execute("SELECT * FROM cards WHERE tail='0002'").fetchone()
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM card_phones WHERE card_id=?", (card["id"],)).fetchone()[0],
                0,
            )
            self.assertEqual(cashier.balance(db, card["id"]), 60000)
        selected = self.post("till", "search", dict(query="13955556666")).json["matches"][0]["selection"]
        member = self.post("till", "member", dict(card=selected)).json
        self.assertEqual(
            (member["sms_ready"], member["pin_ready"], member["phone_tail"]), (True, False, "6666")
        )
        self.assertEqual(member["registered_phone"], "139****1234")
        for suffix in ("1234", "6666"):
            self.assertIn(
                selected,
                [
                    row["selection"]
                    for row in self.post("till", "search", dict(query=suffix)).json["matches"]
                ],
            )
        sale = self.sale()
        self.assertEqual(
            self.post("till", "debits", {**sale, "challenge": challenge, "code": "682347"}).status_code, 422
        )
        with patch("sms.secrets.randbelow", return_value=174629):
            sent = self.post("till", "debit-code", {k: v for k, v in sale.items() if k != "verified"}).json
        self.assertEqual(
            self.post("till", "debit-code", {k: v for k, v in sale.items() if k != "verified"}).status_code,
            429,
        )
        self.assertEqual(
            self.post("till", "debits", {**sale, "challenge": sent["challenge"], "code": "174629"}).json[
                "after"
            ],
            52010,
        )

    def test_dispute_holds_balance_and_review_can_revoke_only_its_exact_local_claim(self):
        form = self.form()
        active = self.post("till", "claims", form).json
        dispute = self.post(
            "other",
            "claims",
            self.form(method="inquiry", basis="dispute", evidence="Two people presented different records"),
        ).json
        self.assertEqual(dispute["status"], "pending")
        self.assertEqual(self.post("till", "debits", self.sale(pin=form["pin"])).status_code, 409)
        decision = dict(
            id=dispute["id"],
            decision="revoke",
            note="Original attribution verified incorrect",
            active_id=9876,
        )
        self.assertEqual(self.post("boss", "claims/decision", decision).status_code, 409)
        self.assertEqual(
            self.post("boss", "claims/decision", {**decision, "active_id": active["id"]}).json["status"],
            "resolved",
        )
        self.assertEqual(self.post("boss", "claims/decision", decision).status_code, 409)
        self.assertEqual(self.post("till", "debits", self.sale(pin=form["pin"])).status_code, 422)
        self.assertEqual(self.get("boss", "claims").json["items"][1]["status"], "retired")
        self.assertEqual(self.get("boss", "history").json["items"], [])

    def test_withdrawn_inquiry_unlocks_original_card_without_changing_its_sms_binding(self):
        form = self.form(
            card="000010001", method="inquiry", basis="dispute", evidence="Ownership requires review"
        )
        claim = self.post("till", "claims", form).json
        self.assertEqual(self.get("boss", "pending-counts").json["claims"], 1)
        order = self.sale(card="000010001")
        del order["verified"]
        self.assertEqual(self.post("other", "debit-code", order).status_code, 409)
        self.assertEqual(
            self.post("other", "claims/decision", {"id": claim["id"], "decision": "withdraw"}).status_code,
            404,
        )
        result = self.post("till", "claims/decision", {"id": claim["id"], "decision": "withdraw"})
        self.assertEqual(result.json["status"], "withdrawn")
        self.assertEqual(self.get("boss", "pending-counts").json["claims"], 0)
        self.assertEqual(self.post("other", "debit-code", order).json["phone_tail"], "1234")
        self.assertEqual(self.get("boss", "history").json["items"], [])

    def test_pin_lock_is_shared_between_cashiers_and_positive_correction_requires_customer(self):
        self.post("till", "claims", self.form())
        for i in range(5):
            self.assertEqual(
                self.post("other" if i % 2 else "till", "debits", self.sale(pin="111111")).status_code, 422
            )
        self.assertEqual(self.post("till", "debits", self.sale(pin="846203")).status_code, 429)
        self.assertEqual(self.get("boss", "history").json["items"], [])
        with cashier.write(self.state) as db:
            db.execute("UPDATE login_limits SET until_time=0 WHERE bucket LIKE 'member-pin:%'")
        did = self.post("till", "debits", self.sale(pin="846203")).json["id"]
        rid = self.post(
            "till",
            "requests",
            dict(debit_id=did, items=[dict(sku="feet", qty=2, extra=0)], reason="Additional service"),
        ).json["id"]
        review = dict(id=rid, decision="approve", note="Customer confirmed the difference")
        self.assertEqual(self.post("boss", "review", review).status_code, 422)
        self.assertEqual(self.post("boss", "review", {**review, "pin": "846203"}).json["delta"], 7990)
        self.assertEqual(self.get("boss", "history").json["items"][0]["verification"], "消费密码")

    def test_concurrent_first_claims_and_debits(self):
        def claim(name):
            return self.post(name, "claims", self.form()).status_code

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(claim, ["till", "other"])), [200, 409])

        def pay(name):
            return self.post(name, "debits", self.sale(pin="846203")).status_code

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(pay, ["till", "other"])), [200, 409])
        self.assertEqual(len(self.get("boss", "history").json["items"]), 1)
