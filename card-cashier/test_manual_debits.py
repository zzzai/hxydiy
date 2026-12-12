import uuid

import cashier
from test_manual_sales import CashierHttpCase


class ManualGiftDebitTests(CashierHttpCase):
    def setUp(self):
        super().setUp()
        with cashier.write(self.state) as db:
            lookup = cashier.card_hash(self.key, "000099999")
            card_id = db.execute(
                "INSERT INTO cards(lookup,tail,holder,phone_tail,expiry,opening,tier,card_type,is_primary) "
                "VALUES(?,?,?,?,?,?,?,?,?) RETURNING id",
                (lookup, "9999", "有本金测试", "9999", "", 60000, "尊享卡", "储值消费卡", 1),
            ).fetchone()[0]
            db.execute("INSERT INTO card_profiles(card_id,encrypted) VALUES(?,?)", (card_id, b"synthetic"))
            db.execute("INSERT INTO gift_openings(card_id,opening) VALUES(?,?)", (card_id, 7000))
        self.debit = {
            "card": "ref:" + lookup,
            "key": str(uuid.uuid4()),
            "before": 7000,
            "expected_total": 6998,
            "items": [{"sku": "custom-price", "qty": 1, "extra": 0,
                       "amount_fen": 6998, "description": "合成测试项目"}],
            "evidence_type": "signed_receipt",
            "evidence_ref": "合成测试店长签字小票 699.80",
            "reason": "顾客在店确认，店长签字小票已核验",
            "meta": {"bill_no": "905824", "hand_tag": "8079", "room": "810",
                     "technician": "888/803", "payment_label": "郑州2店",
                     "note": "二店直接结"},
            "verified": True,
        }

    def test_cashier_can_post_one_audited_gift_debit_without_sms(self):
        response = self.post("till", "manual-debits", self.debit)
        self.assertEqual(response.status_code, 200, response.json)
        receipt = response.json
        self.assertEqual((receipt["amount"], receipt["before"], receipt["after"]), (6998, 60000, 53002))
        self.assertEqual(receipt["verification"], "收银员凭证核销")
        self.assertIsNone(receipt["gift"])
        self.assertEqual(receipt["funding_source"], "本卡主卡本金")
        self.assertEqual(receipt["manual"]["evidence_ref"], "合成测试店长签字小票 699.80")
        self.assertEqual(receipt["manual"]["operator"], "till")
        self.assertEqual(receipt["manual_meta"]["bill_no"], "905824")
        self.assertEqual(receipt["manual_meta"]["room"], "810")
        self.assertEqual(self.messages, [])
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM debits").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM manual_debits").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT available FROM gift_balances WHERE card_id=(SELECT id FROM cards WHERE tail='9999')").fetchone()[0], 7000)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit WHERE action='manual_gift_debit'").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT available FROM principal_balances WHERE id=(SELECT id FROM cards WHERE tail='9999')").fetchone()[0], 53002)
        again = self.post("till", "manual-debits", self.debit)
        self.assertEqual((again.status_code, again.json["id"]), (200, receipt["id"]))
        self.assertEqual(self.post("till", "manual-debits", {**self.debit, "key": str(uuid.uuid4()),
                                                              "evidence_ref": ""}).status_code, 400)
        with cashier.read(self.state) as db:
            total_principal = db.execute("SELECT SUM(available) FROM principal_balances").fetchone()[0]
            total_gift = db.execute("SELECT SUM(available) FROM gift_balances").fetchone()[0]
        for who in ("till", "boss"):
            history_data = self.get(who, "history").json
            history = history_data["items"]
            summary = history_data["summary"]
            self.assertEqual(history[0]["verification"], "收银员凭证核销")
            self.assertEqual(history[0]["manual_evidence_ref"], "合成测试店长签字小票 699.80")
            self.assertEqual(history[0]["manual_reason"], "顾客在店确认，店长签字小票已核验")
            self.assertEqual(
                (summary["members"], summary["principal_debit"], summary["gift_debit"],
                 summary["remaining_principal"], summary["remaining_gift"]),
                (1, 6998, 0, total_principal, total_gift),
            )
        report = self.get("boss", "history?store=name:郑州2店").json
        self.assertEqual(report["payment_stores"], ["郑州2店"])
        self.assertEqual(report["consumption"]["totals"]["amount"], 6998)
        self.assertEqual(self.get("boss", "history?store=missing").json["consumption"]["rows"], [])
        found = self.get("till", "history?q=9999").json["items"]
        self.assertEqual((found[0]["id"], found[0]["verification"]), (receipt["id"], "收银员凭证核销"))
        by_bill = self.get("till", "history?q=905824").json["items"]
        self.assertEqual(by_bill[0]["id"], receipt["id"])
