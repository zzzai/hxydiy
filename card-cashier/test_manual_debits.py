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
            "before": 60000, "funding": "principal",
            "ticket": {"store": "Synthetic", "number": "905824", "payment_store": "郑州2店"},
            "expected_total": 6998,
            "items": [{"sku": "custom-price", "qty": 1, "extra": 0,
                       "amount_fen": 6998, "description": "合成测试项目"}],
            "evidence_type": "signed_receipt",
            "evidence_ref": "905824",
            "reason": "顾客在店确认，店长签字小票已核验",
            "meta": {"bill_no": "905824", "hand_tag": "8079", "room": "810",
                     "technician": "888/803", "payment_label": "郑州2店",
                     "note": "二店直接结"},
            "verified": True,
        }

    def test_missing_receipt_reminder_is_scoped_and_never_blocks_checkout(self):
        def pending(who="till"):
            return self.get(who, "pending-counts?receipts=1").json["receipts"]
        def body(index):
            bill = str(910001 + index)
            return dict(self.debit, before=60000-6998*index, key=str(uuid.uuid4()), evidence_ref=bill,
                        ticket=dict(self.debit["ticket"], number=bill), meta=dict(self.debit["meta"], bill_no=bill))
        for i in range(4):
            sale = body(i)
            posted = self.post("till", "manual-debits", sale)
            self.assertEqual(posted.status_code, 200, posted.json)
        self.assertEqual(pending(), {"missing": 4, "threshold": 3})
        self.assertEqual(pending("other")["missing"], 0)
        self.assertEqual(pending("boss")["missing"], 0)
        self.assertEqual(self.post("till", "manual-debits", sale).json["id"], posted.json["id"])
        self.assertFalse(self.messages)
        self.assertEqual(len(self.get("till","history?receipt=pending").json["items"]), 4)
        with cashier.write(self.state) as db:
            db.execute("INSERT INTO receipt_scans(order_key,sha256,mime,created) VALUES(?,?,?,?)",
                       (sale["key"], "a"*64, "image/jpeg", cashier.now()))
        self.assertEqual(pending()["missing"], 3)
        self.assertEqual(len(self.get("till","history?receipt=unreviewed").json["items"]), 1)
        for index in (4, 5):
            confirmed = self.post("till","manual-debits",body(index))
            self.assertEqual(confirmed.status_code, 200, confirmed.json)
        self.assertEqual(pending()["missing"], 5)

    def test_cashier_can_post_one_audited_gift_debit_without_sms(self):
        response = self.post("till", "manual-debits", self.debit)
        self.assertEqual(response.status_code, 200, response.json)
        receipt = response.json
        self.assertEqual((receipt["amount"], receipt["before"], receipt["after"]), (6998, 60000, 53002))
        self.assertEqual(receipt["verification"], "收银员凭证核销")
        self.assertIsNone(receipt["gift"])
        self.assertEqual(receipt["funding_source"], "本卡主卡本金")
        self.assertEqual(receipt["manual"]["evidence_ref"], "905824")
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
            self.assertEqual(history[0]["manual_evidence_ref"], "905824")
            self.assertEqual(history[0]["manual_reason"], "顾客在店确认，店长签字小票已核验")
            self.assertEqual((summary["members"], summary["principal_debit"], summary["gift_debit"]), (1,6998,0))
            self.assertEqual((summary["remaining_principal"], summary["remaining_gift"]), (total_principal,total_gift))
        report = self.get("boss", "history?store=name:郑州2店").json
        self.assertEqual(report["payment_stores"], ["郑州2店"])
        self.assertEqual(report["consumption"]["totals"]["amount"], 6998)
        self.assertEqual(self.get("boss", "history?store=missing").json["consumption"]["rows"], [])
        found = self.get("till", "history?q=9999").json["items"]
        self.assertEqual((found[0]["id"], found[0]["verification"]), (receipt["id"], "收银员凭证核销"))
        by_bill = self.get("till", "history?q=905824").json["items"]
        self.assertEqual(by_bill[0]["id"], receipt["id"])

    def test_ticket_split_retry_and_cashier_scope(self):
        one = self.debit
        one["ticket"]["total"] = 13996
        post = lambda who, data: self.post(who, "manual-debits", data)
        result = post("till", one)
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(post("till", one).json["id"],result.json["id"])
        self.assertEqual(post("till", dict(one,reason="Changed reason")).status_code,409)
        self.assertEqual(self.get("other","history").json["items"],[])
        self.assertEqual(self.get("other","receipts/1/print").status_code,404)
        self.assertEqual(self.get("other","admin/handover").status_code,403)
        status = self.post("other","ticket-status",dict(ticket=one["ticket"])).json
        self.assertEqual(status,dict(paid=6998,total=13996,outside=0,receipts=[]))
        self.assertEqual(self.post("till","ticket-status",dict(ticket=one["ticket"])).json["receipts"],[result.json["id"]])
        two = dict(one, key=str(uuid.uuid4()),before=53002)
        self.assertEqual(post("other",two).status_code,409)
        two["ticket"] = dict(one["ticket"],paid=6998)
        self.assertEqual(post("other",two).status_code,200)
        again = dict(two,key=str(uuid.uuid4()),before=46004,ticket=dict(two["ticket"],paid=13996))
        self.assertEqual(post("till",again).status_code,409)
        self.assertEqual(post("till",dict(again,ticket=dict(again["ticket"],total=20994))).status_code,409)
        report = self.get("boss","admin/handover").json
        self.assertEqual(report["stores"][0]["payment"], "郑州2店")
        day = report["total"]
        self.assertEqual((day["sales"],day["count"],day["net"]),(1,2,13996))
        for fmt in ("csv","print"):
            report = self.get("boss","admin/handover?format="+fmt)
            self.addCleanup(report.close)
            self.assertIn("139.96",report.get_data(as_text=True))

    def test_stale_principal_cannot_spend_gift_or_override_before(self):
        stale = self.debit
        self.assertEqual(self.post("till","manual-debits",dict(stale,before=7000)).status_code,409)
        full = dict(stale, key=str(uuid.uuid4()),expected_total=60000,items=[dict(stale["items"][0],amount_fen=60000)])
        self.assertEqual(self.post("other","manual-debits",full).status_code,200)
        other = dict(stale,ticket=dict(stale["ticket"],number="TEST-2"),evidence_ref="TEST-2")
        self.assertEqual(self.post("till","manual-debits",other).status_code,409)
        gift = dict(other,funding="gift",before=7000,external_paid=0)
        self.assertEqual(self.post("till","manual-debits",gift).status_code,400)
        gift["manager_informed"] = True
        success = self.post("till","manual-debits",gift)
        self.assertEqual(success.status_code,200,success.json)
        self.assertEqual(success.json["after"],2)
        # A later gift purchase neither earns a clearance nor cancels the principal one.
        for who, expected in [("other", 1), ("till", 0), ("boss", 1)]:
            self.assertEqual(self.get(who, "history").json["summary"]["cleared_members"], expected)
        self.assertEqual(self.get("boss", "history?source=gift").json["summary"]["cleared_members"], 0)
        self.assertEqual(self.get("till","my-receipt/"+gift["key"]).json["receipt"]["id"], success.json["id"])

    def test_one_post_for_two_operators_on_different_cards(self):
        from concurrent.futures import ThreadPoolExecutor
        one = self.debit
        two = dict(one,key=str(uuid.uuid4()),card="000010001")
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda pair:self.post(pair[0],"manual-debits",pair[1]),
                                    [("till",one),("other",two)]))
        self.assertEqual(sorted(r.status_code for r in results),[200,409])

    def test_principal_remainder_selected_services_and_complimentary_product(self):
        services = [dict(sku="basic90",qty=3,named_qty=1,selected_qty=1,extra=0)]
        product = dict(sku="custom-price", qty=1,extra=0,amount_fen=0,description="fruit",
                       kind="product",units=2,waived_fen=3000)
        order = dict(self.debit,items=services+[product],expected_total=60000,external_paid=17970)
        self.assertEqual(self.post("till","manual-debits",dict(order,external_paid=1)).status_code,400)
        response = self.post("till","manual-debits",order)
        self.assertEqual(response.status_code,200,response.json)
        self.assertEqual((response.json["after"],response.json["external_paid"]),(0,17970))
        report = self.get("boss","history").json
        t = report["consumption"]["totals"]
        self.assertEqual((t["products"],t["queued"],t["named"],t["selected"],t["waived"],t["outside"]),(2,1,1,1,3000,17970))
        self.assertEqual((t["amount"],report["summary"]["amount"]),(77970,60000))
        self.assertEqual(report["summary"]["cleared_members"], 1)
        self.assertEqual(self.get("boss", "history?store=missing").json["summary"]["cleared_members"], 0)
        self.assertEqual(self.get("boss","admin/handover").json["total"]["outside"],17970)
        self.assertIn("179.70",self.get("till","receipts/1/print").get_data(as_text=True))

    def test_scan_and_review_are_independent_and_scoped(self):
        receipt = self.post("till","manual-debits",self.debit).json
        key = receipt["request_key"]
        with cashier.write(self.state) as db:
            db.execute("INSERT INTO receipt_scans VALUES(?,?,?,?)",(key,"b"*64,"image/jpeg",cashier.now()))
        record = self.get("boss","history").json["items"][0]
        self.assertFalse(record["reviewed"])
        self.assertEqual(len(self.get("boss","history?receipt=unreviewed").json["items"]),1)
        self.assertFalse(self.get("other","history?receipt=unreviewed").json["items"])
        self.assertEqual(self.get("till","admin/closing").status_code,403)
        closing = self.get("boss","admin/closing")
        self.addCleanup(closing.close)
        self.assertIn("530.02",closing.get_data(as_text=True))
        self.assertEqual(self.get("other","receipts/"+key+"/image").status_code,404)
        payload = dict(debit_id=receipt["id"],signature=record["check_token"])
        self.assertEqual(self.post("till","receipts/check",payload).status_code,403)
        self.assertEqual(self.post("boss","receipts/check",payload).status_code,200)
        self.assertFalse(self.get("boss","history?receipt=unreviewed").json["items"])
        self.assertTrue(self.get("till","history").json["items"][0]["reviewed"])
        with cashier.write(self.state) as db:
            db.execute("UPDATE receipt_scans SET sha256=?",("c"*64,))
        self.assertEqual(self.post("boss","receipts/check",payload).status_code,409)
        self.assertEqual(len(self.get("boss","history?receipt=unreviewed").json["items"]),1)
        self.assertFalse(self.get("boss","history").json["items"][0]["reviewed"])
