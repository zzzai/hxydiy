import concurrent.futures
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import cashier
import member_profile
import phonebook
import receipt_reviews
from test_member_profile import sample_member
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
            {"number": self.raw, "holder": "张*", "phone": "1234", "expiry": "", "opening": 60000,
             "name": "尊享卡", "type": "储值消费卡"}
        ]}
        cashier.import_batch(self.state, self.batch, primary=True)
        self.phone = "13900001234"
        self.key = (self.state / "lookup.key").read_bytes()
        with cashier.write(self.state) as db:
            phonebook.bind(db, self.key, [{"number": self.raw, "phone": self.phone}], cashier.card_hash)
            member_profile.attach(db, self.key, {"sha256": self.batch["sha256"],
                                  "profiles": [sample_member(self.raw, "张测试", self.phone)]})
        cashier.set_mode(self.state, "exclusive")
        cashier.add_staff(self.state, "till", "strong-test-password-1", "cashier")
        cashier.add_staff(self.state, "manager", "strong-test-password-2", "admin")
        self.messages = []
        self.sender = lambda phone, code: self.messages.append((phone, code))
        app = create_app(self.state, "https://store.test", sms_sender=self.sender)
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

    def authorized(self, body=None, client=None, token=None):
        body = body or self.charge_body()
        request = {k: body[k] for k in ("card", "items", "before", "key")}
        response = self.post(client or self.client, "debit-code", request, token or self.ct)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.messages[-1][0], self.phone)
        return {**body, "challenge": response.json["challenge"], "code": self.messages[-1][1]}

    def test_sms_partial_principal_keeps_full_price_and_other_payment(self):
        body = dict(self.charge_body(), items=[dict(sku="crew", qty=1, extra=0)], funding="principal",
                    external_paid=19990, ticket=dict(store="Store A", payment_store="Store B", number="Test-001"))
        del body["verified"]
        challenge = self.post(self.client, "debit-code", body, self.ct)
        self.assertEqual(challenge.status_code, 200, challenge.json)
        proof = dict(body, verified=True, code=self.messages[-1][1], challenge=challenge.json["challenge"])
        paid = self.post(self.client, "debits", proof, self.ct)
        self.assertEqual(paid.status_code, 200, paid.json)
        self.assertEqual((paid.json["amount"], paid.json["external_paid"], paid.json["after"]), (60000, 19990, 0))
        found = self.client.get("/card/api/history?q=test-001", base_url="https://store.test").json
        self.assertEqual([r["id"] for r in found["items"]], [paid.json["id"]])
        self.assertEqual(found["summary"]["cleared_members"], 1)

    def test_history_counts_current_clearance_only_in_the_last_principal_sale_scope(self):
        def count(query=""):
            response = self.manager.get("/card/api/history" + query, base_url="https://store.test")
            self.assertEqual(response.status_code, 200, response.json)
            return response.json["summary"]["cleared_members"]

        def line(amount):
            return dict(sku="custom-price", qty=1, extra=0, amount_fen=amount, description="测试服务")

        def charge(amount):
            body = dict(self.charge_body(), items=[line(amount)], before=amount)
            with patch("sms.RESEND", 0):
                signed = self.authorized(body)
            response = self.post(self.client, "debits", signed, self.ct)
            self.assertEqual(response.status_code, 200, response.json)
            return response.json["id"]

        self.assertEqual(count(), 0)
        first = charge(60000)
        self.assertEqual(count(), 1)
        self.assertEqual(count("?source=gift"), 0)
        self.assertEqual(count("?source=principal&range=today"), 1)
        self.assertEqual(count("?staff=manager"), 0)
        request = self.post(self.client, "requests", dict(debit_id=first, items=[line(50000)],
                                                       reason="测试退回差额"), self.ct)
        self.assertEqual(request.status_code, 200, request.json)
        self.assertEqual(count(), 1)
        result = self.post(self.manager, "review", dict(id=request.json["id"], decision="approve",
                                                       note="测试退回"), self.mt)
        self.assertEqual(result.json["delta"], -10000)
        self.assertEqual(count(), 0)
        last = charge(10000)
        self.assertEqual(count(), 1)
        self.assertEqual(count(f"?id={first}"), 0)
        self.assertEqual(count(f"?id={last}"), 1)
        self.assertEqual(count(f"?before={last}"), 1)

    def test_report_only_ticket_keeps_original_payment_and_invalidates_on_revision(self):
        paid = self.post(self.client, "debits", self.authorized(), self.ct).json
        ids = [paid["id"]]
        with cashier.read(self.state) as db:
            signature = receipt_reviews.signature(receipt_reviews.originals(db, ids)[ids[0]])
        item = dict(kind="service", name="测试服务", minutes=70, quantity=1, queued=0, named=0, selected=1,
                    extra=1, extra_amount=9990, amount=39970, waived=0, technician="112")
        product = dict(kind="product", name="果盘", minutes=None, quantity=2, queued=0, named=0, selected=0,
                       extra=0, extra_amount=0, amount=0, waived=1800, technician="")
        ticket = dict(ids=ids, signatures=[signature], source="测试原票", note="分开实收", bill="001234",
                      outside=2000, lines=[item, product])
        file = self.state / receipt_reviews.FILENAME
        file.write_text(json.dumps([ticket]), encoding="utf-8")

        def history():
            return self.client.get("/card/api/history", base_url="https://store.test").json

        result = history()
        self.assertEqual(result["items"][0]["effective_items"], paid["items"])
        self.assertEqual(result["items"][0]["receipt_review"]["bill"], "001234")
        self.assertNotIn("signatures", result["items"][0]["receipt_review"])
        self.assertEqual(result["summary"]["amount"], 37970)
        values = result["consumption"]["totals"]
        self.assertEqual((values["amount"], values["outside"], values["selected"], values["waived"],
                          values["products"], values["extra"]), (39970, 2000, 1, 1800, 2, 1))
        exported = self.client.get("/card/api/history/items/export", base_url="https://store.test")
        self.addCleanup(exported.close)
        csv = exported.get_data(as_text=True)
        self.assertIn("产品,果盘,,2,件", csv)
        self.assertIn("112,服务项目,测试服务", csv)
        self.assertIn("18.00,0.00,001234,测试原票", csv)
        self.assertEqual(csv.count(",20.00,001234"), 1)
        cashier.add_staff(self.state, "another", "strong-test-password-3", "cashier")
        other = create_app(self.state, "https://store.test").test_client()
        self.login(other, "another", "strong-test-password-3")
        hidden = other.get("/card/api/history", base_url="https://store.test").json
        self.assertFalse(hidden["items"] or hidden["consumption"]["rows"])
        file.write_text(json.dumps([{**ticket, "outside": 0}]), encoding="utf-8")
        with self.assertLogs("receipt_reviews", level="ERROR"):
            self.assertEqual(history()["consumption"]["totals"]["amount"], 37970)
        file.write_text(json.dumps([ticket]), encoding="utf-8")
        change = dict(debit_id=ids[0], reason="核对钟类", items=[{**item, "named_qty": 0} for item in self.lines])
        rid = self.post(self.client, "requests", change, self.ct).json["id"]
        self.assertEqual(history()["consumption"]["totals"]["selected"], 1)
        self.post(self.manager, "review", dict(id=rid, decision="approve", note="已核对"), self.mt)
        revised = history()
        self.assertNotIn("receipt_review", revised["items"][0])
        self.assertEqual(revised["consumption"]["totals"]["queued"], 2)
        with cashier.read(self.state) as db:
            self.assertEqual(cashier.balance(db, 1), 22030)

    def test_split_receipt_is_counted_once_and_only_in_full_scope(self):
        ids = []
        for before in (60000, 52010):
            body = {**self.charge_body(), "before": before, "items": [self.lines[1]]}
            paid = self.post(self.client, "debits", self.authorized(body), self.ct).json
            ids.append(paid["id"])
            with cashier.write(self.state) as db:
                db.execute("UPDATE sms_challenges SET created=created-65")
                db.execute("INSERT INTO receipt_scans VALUES(?,?,?,?)", (body["key"], "a" * 64, "image/jpeg", cashier.now()))
        with cashier.read(self.state) as db:
            rows = receipt_reviews.originals(db, ids)
        signatures = [receipt_reviews.signature(rows[i]) for i in ids]
        line = dict(kind="service", name="修脚", minutes=30, quantity=2, queued=2, named=0, selected=0,
                    extra=0, extra_amount=0, amount=15980, waived=0, technician="9")
        ticket = dict(ids=ids, signatures=signatures, source="门店结账单", note="同票", bill="012345", outside=0, lines=[line])
        (self.state / receipt_reviews.FILENAME).write_text(json.dumps([ticket]), encoding="utf-8")

        def report(query=""):
            return self.manager.get("/card/api/history" + query, base_url="https://store.test").json["consumption"]

        full = report()
        self.assertEqual((full["orders"], full["rows"][0]["orders"], full["totals"]["queued"]), (2, 1, 2))
        self.assertEqual(full["totals"]["amount"], 15980)
        single = report("?id=" + str(ids[1]))["totals"]
        self.assertEqual((single["amount"], single["queued"], single["unrecorded"]), (7990, 0, 1))
        with cashier.write(self.state) as db:
            db.execute("UPDATE receipt_scans SET sha256=? WHERE order_key=?", ("b" * 64, body["key"]))
        self.assertEqual(report()["totals"]["unrecorded"], 2)

    def test_service_mix_products_and_unclassified_lines_use_posted_prices(self):
        service = dict(sku="basic70", qty=2, extra=1, named_qty=1)
        product = dict(sku="custom-price", qty=1, extra=0, line_id=str(uuid.uuid4()), kind="product",
                       amount_fen=1234, description="足浴包", units=3)
        legacy = dict(sku="custom-price", qty=1, extra=0, amount_fen=105, description="=1+2")
        second = {**product, "line_id": str(uuid.uuid4()), "units": 1}
        items = [service, product, legacy, second]
        for invalid in [{**service, "named_qty": n} for n in (-1, True, 3, "1")] + [
                {**product, "named_qty": 0}, {**product, "units": 0}, {**product, "units": True},
                {**service, "kind": "product"}, {**legacy, "units": 2}, {**legacy, "kind": "bad"}]:
            res = self.post(self.client, "quote", {"card": self.raw, "items": [invalid]}, self.ct)
            self.assertEqual(res.status_code, 400, invalid)
        payload = self.authorized({**self.charge_body(), "items": items})
        changed = {**payload, "items": [{**service, "named_qty": 0}, *items[1:]]}
        self.assertEqual(self.post(self.client, "debits", changed, self.ct).status_code, 422)
        paid = self.post(self.client, "debits", payload, self.ct).json
        self.assertEqual(paid["amount"], 52543)
        self.assertEqual(self.post(self.client, "debits", changed, self.ct).status_code, 409)
        def report(query=""):
            return self.manager.get("/card/api/history" + query, base_url="https://store.test").json["consumption"]
        data = report("?source=principal&store=missing")
        self.assertEqual((data["members"], data["orders"]), (1, 1))
        self.assertEqual(data["totals"], dict(services=2, products=4, unclassified=1, queued=1, named=1,
                                               unrecorded=0, extra=1, extra_amount=9990, amount=52543,
                                               selected=0, waived=0, outside=0))
        self.assertEqual(report("?source=gift")["rows"], [])
        self.assertEqual(report("?staff=other")["rows"], [])
        goods = next(r for r in data["rows"] if r["kind"] == "product")
        self.assertEqual((goods["members"], goods["orders"], goods["quantity"], goods["amount"]), (1, 1, 4, 2468))
        response = self.client.get("/card/api/history/items/export", base_url="https://store.test")
        self.addCleanup(response.close)
        content = response.get_data(as_text=True)
        self.assertIn("'=1+2", content)
        self.assertIn("产品,足浴包,,3,件", content)
        self.assertIn("初级专业,70,2,份,1,1,0,1,99.90,499.70", content)
        self.assertNotIn(self.phone, content)
        correction = dict(debit_id=paid["id"], reason="按小票更正钟类和件数",
                          items=[{**service, "named_qty": 0}, {**product, "units": 2}, legacy, second])
        rid = self.post(self.client, "requests", correction, self.ct).json["id"]
        self.assertEqual(report()["totals"]["named"], 1)
        decision = dict(id=rid, decision="approve", note="核对无误")
        reviewed = self.post(self.manager, "review", decision, self.mt)
        self.assertEqual(reviewed.status_code, 200, reviewed.json)
        updated = report()["totals"]
        self.assertEqual((updated["queued"], updated["named"], updated["products"], updated["amount"]),
                         (2, 0, 3, 52543))

    def test_every_poster_price_and_no_client_price_override(self):
        rows = [
            ("basic70", 19990, 9990), ("basic90", 25990, 9990),
            ("advanced70", 25990, 12990), ("advanced90", 29990, 12990),
            ("star70", 28990, 14990), ("star", 36990, 14990),
            ("spa70", 37990, 19990), ("model", 49990, 19990), ("crew", 79990, 23990),
            ("star-ear", 11990, 0), ("model-ear", 15990, 0), ("tea", 23990, 0),
            ("face", 25990, 0), ("feet", 7990, 0),
        ]
        menu = self.client.get("/card/api/catalog", base_url="https://store.test").json["items"]
        fixed = [item for item in menu if item["group"] != "custom"]
        self.assertEqual([(item["sku"], item["price"], item["extra_price"]) for item in fixed], rows)
        self.assertEqual([item["group"] for item in fixed], ["main"] * 9 + ["small"] * 5)
        custom, = [item for item in menu if item["group"] == "custom"]
        self.assertEqual((custom["sku"], custom["price"], custom["minutes"]), ("custom-price", None, None))
        for sku, price, extra in rows:
            with self.subTest(sku=sku):
                self.assertEqual(calculate([{"sku": sku, "qty": 2, "extra": int(extra > 0)}])[1],
                                 price * 2 + extra)
        for line in [dict(sku="feet", qty=-1, extra=0), dict(sku="feet", qty=1, extra=1),
                     dict(sku="feet", qty=1, extra=0, price=1), dict(sku="bad", qty=1, extra=0)]:
            response = self.post(self.client, "quote", {"card": self.raw, "items": [line]}, self.ct)
            self.assertEqual(response.status_code, 400)

    def test_custom_amount_contract_and_insufficient_balance(self):
        custom = dict(sku="custom-price", qty=1, extra=0, amount_fen=1, description="艾草足浴包 1 盒")
        def quote(items):
            return self.post(self.client, "quote", {"card": self.raw, "items": items}, self.ct)
        self.assertEqual(quote([custom]).json["total"], 1)
        for description in (None, False, 42, "", "　 ", "分成\n两行", "字段\t分隔", "名" * 61):
            with self.subTest(description=description):
                self.assertEqual(quote([{**custom, "description": description}]).status_code, 400)
        self.assertEqual(quote([{k: v for k, v in custom.items() if k != "description"}]).status_code, 400)
        self.assertEqual(quote([{**custom, "description": "名" * 60}]).status_code, 200)
        for amount in (0, -1, "12.30", None, 1.5, True, 10**12 + 1):
            with self.subTest(amount=amount):
                self.assertEqual(quote([{**custom, "amount_fen": amount}]).status_code, 400)
        for items in ([custom, custom], [{**custom, "qty": 2}], [{**custom, "extra": 1}],
                      [{**custom, "sku": "feet"}], [{**custom, "price": 1}], [dict(sku="custom-price", qty=1, extra=0)]):
            with self.subTest(items=items):
                self.assertEqual(quote(items).status_code, 400)
        all_fixed = [dict(sku=item["sku"], qty=1, extra=0) for item in
                     self.client.get("/card/api/catalog", base_url="https://store.test").json["items"] if item["group"] != "custom"]
        self.assertEqual(len(quote(all_fixed + [custom]).json["items"]), 15)
        first = {**custom, "line_id": str(uuid.uuid4())}
        second = {**custom, "line_id": str(uuid.uuid4())}
        self.assertEqual(quote([first, second]).json["total"], 2)
        self.assertEqual(len(quote(all_fixed + [first, second]).json["items"]), 16)
        for invalid_id in (None, False, "", "feet", "custom-price", [], "0" * 36):
            self.assertEqual(quote([{**custom, "line_id": invalid_id}]).status_code, 400)
        self.assertEqual(quote([first, {**first, "amount_fen": 50}]).status_code, 400)
        self.assertEqual(quote([{**all_fixed[0], "line_id": first["line_id"]}]).status_code, 400)
        too_much = [{**first, "amount_fen": 60000}, second]
        self.assertFalse(quote(too_much).json["sufficient"])
        request = dict(card=self.raw, items=too_much, before=60000, key=str(uuid.uuid4()))
        self.assertEqual(self.post(self.client, "debit-code", request, self.ct).status_code, 409)
        with cashier.read(self.state) as db:
            self.assertEqual(cashier.balance(db, 1), 60000)
            self.assertEqual(db.execute("SELECT count(*) FROM debits").fetchone()[0], 0)
        self.assertFalse(self.messages)

    def test_custom_amount_charge_is_confirmed_once_and_printed_as_entered(self):
        custom = dict(sku="custom-price", qty=1, extra=0, amount_fen=1234, description="  艾草足浴包 1 盒  ")
        feet = dict(sku="feet", qty=1, extra=0)
        items = [custom, feet]
        quote = self.post(self.client, "quote", {"card": self.raw, "items": items}, self.ct).json
        self.assertEqual((quote["total"], quote["after"]), (9224, 50776))
        sale = self.authorized({**self.charge_body(), "items": items})
        altered = {**sale, "items": [{**custom, "amount_fen": 9224}]}
        self.assertEqual(self.post(self.client, "debits", altered, self.ct).status_code, 422)
        renamed = {**sale, "items": [{**custom, "description": "精油 1 瓶"}, feet]}
        self.assertEqual(self.post(self.client, "debits", renamed, self.ct).status_code, 422)
        paid = self.post(self.client, "debits", sale, self.ct).json
        self.assertEqual((paid["amount"], paid["after"], paid["items"]), (9224, 50776, quote["items"]))
        self.assertEqual(paid["items"][0]["description"], "艾草足浴包 1 盒")
        self.assertEqual(self.post(self.client, "debits", renamed, self.ct).status_code, 409)
        self.assertEqual(self.post(self.client, "debits", sale, self.ct).json, paid)
        self.assertEqual(self.post(self.client, "debits", altered, self.ct).status_code, 409)
        for path in (f"receipts/{paid['id']}/print", "history/print", "history/export"):
            response = self.client.get("/card/api/" + path, base_url="https://store.test")
            self.addCleanup(response.close)
            text = response.get_data(as_text=True)
            for expected in ("自定义金额项目", "艾草足浴包 1 盒", "12.34", "修脚", "79.90", "92.24", "507.76"):
                self.assertIn(expected, text)
            self.assertNotIn("None分钟", text)

    def test_custom_amount_correction_records_only_an_approved_positive_difference(self):
        def items(amount, description="足浴包"):
            return [dict(sku="custom-price", qty=1, extra=0, amount_fen=amount, description=description)]
        sale = self.authorized({**self.charge_body(), "items": items(1234)})
        receipt = self.post(self.client, "debits", sale, self.ct).json
        change = dict(debit_id=receipt["id"], items=items(1284, "草本足浴包"), reason="核对现场项目金额")
        rid = self.post(self.client, "requests", change, self.ct).json["id"]
        decision = dict(id=rid, decision="approve", note="顾客核对新增金额")
        self.assertEqual(self.post(self.client, "review", decision, self.ct).status_code, 403)
        self.assertEqual(self.post(self.manager, "review", decision, self.mt).status_code, 422)
        with patch("sms.RESEND", 0):
            proof = self.post(self.manager, "review-code", {"id": rid}, self.mt).json
        self.assertEqual(proof["amount"], 50)
        result = self.post(self.manager, "review", {**decision, "challenge": proof["challenge"],
                           "code": self.messages[-1][1]}, self.mt)
        self.assertEqual(result.json, {"status": "approved", "delta": 50})
        for path in ("history/print", "history/export"):
            response = self.manager.get("/card/api/" + path, base_url="https://store.test")
            self.addCleanup(response.close)
            self.assertIn("足浴包 → 草本足浴包 12.34 → 12.84 元（差额 0.50 元）", response.get_data(as_text=True))
        lower = self.post(self.client, "requests", {**change, "base_revision": rid, "items": items(1)}, self.ct).json["id"]
        refunded = self.post(self.manager, "review", {**decision, "id": lower}, self.mt)
        self.assertEqual(refunded.status_code, 200, refunded.json)
        self.assertEqual(refunded.json["delta"], -1283)
        with cashier.read(self.state) as db:
            self.assertEqual(cashier.balance(db, 1), 59999)
            self.assertEqual([r[0] for r in db.execute("SELECT amount FROM debits ORDER BY id")], [1234, 50])
            self.assertEqual(db.execute("SELECT sum(amount) FROM credits").fetchone()[0], 1283)

    def test_separate_custom_lines_survive_payment_retry_correction_print_and_export(self):
        a = dict(sku="custom-price", qty=1, extra=0, line_id=str(uuid.uuid4()),
                 amount_fen=1234, description="足浴包")
        b = {**a, "line_id": str(uuid.uuid4()), "amount_fen": 2550, "description": "肩颈护理"}
        feet = dict(sku="feet", qty=1, extra=0)
        sale = self.authorized({**self.charge_body(), "items": [a, b, feet]})
        switched = [{**a, "amount_fen": 2550}, {**b, "amount_fen": 1234}, feet]
        self.assertEqual(self.post(self.client, "debits", {**sale, "items": switched}, self.ct).status_code, 422)
        paid = self.post(self.client, "debits", sale, self.ct).json
        self.assertEqual((paid["amount"], paid["after"]), (11774, 48226))
        self.assertEqual([(r["line_id"], r["description"], r["subtotal"]) for r in paid["items"] if "line_id" in r],
                         [(a["line_id"], "足浴包", 1234), (b["line_id"], "肩颈护理", 2550)])
        self.assertEqual(self.post(self.client, "debits", {**sale, "items": [feet, b, a]}, self.ct).json, paid)
        self.assertEqual(self.post(self.client, "debits", {**sale, "items": switched}, self.ct).status_code, 409)
        for path in (f"receipts/{paid['id']}/print", "history/print", "history/export"):
            response = self.client.get("/card/api/" + path, base_url="https://store.test")
            self.addCleanup(response.close)
            for value in ("足浴包", "12.34", "肩颈护理", "25.50", "修脚", "79.90", "117.74"):
                self.assertIn(value, response.get_data(as_text=True))

        request = dict(debit_id=paid["id"], key=str(uuid.uuid4()), reason="按现场小票核对三项")
        self.assertEqual(self.post(self.client, "requests", {**request, "items": [b, feet, a]}, self.ct).status_code, 400)
        updated = {**b, "description": "肩颈护理加时", "amount_fen": 3000}
        added = {**a, "line_id": str(uuid.uuid4()), "description": "热敷", "amount_fen": 1100}
        change = {**request, "items": [updated, added, feet]}
        rid = self.post(self.client, "requests", change, self.ct).json["id"]
        self.assertEqual(self.post(self.client, "requests", {**change, "items": [added, feet, updated]}, self.ct).json["id"], rid)
        self.assertEqual(self.post(self.client, "requests", {**change, "items": [a, updated, feet]}, self.ct).status_code, 409)
        with patch("sms.RESEND", 0):
            proof = self.post(self.manager, "review-code", {"id": rid}, self.mt).json
        self.assertEqual(proof["amount"], 316)
        review = dict(id=rid, decision="approve", note="逐项核对", challenge=proof["challenge"], code=self.messages[-1][1])
        self.assertEqual(self.post(self.manager, "review", review, self.mt).json, {"status": "approved", "delta": 316})
        for path in ("history/print", "history/export"):
            result = self.manager.get("/card/api/" + path, base_url="https://store.test")
            self.addCleanup(result.close)
            for delta in ("足浴包 12.34 → 0.00", "肩颈护理 → 肩颈护理加时 25.50 → 30.00", "热敷 0.00 → 11.00"):
                self.assertIn(delta, result.get_data(as_text=True))
        with cashier.read(self.state) as db:
            self.assertEqual(cashier.balance(db, 1), 47910)
            self.assertEqual([r[0] for r in db.execute("SELECT amount FROM debits ORDER BY id")], [11774, 316])

    def test_old_custom_receipt_remains_replayable_and_a_description_can_be_corrected_without_a_debit(self):
        old = dict(sku="custom-price", qty=1, extra=0, amount_fen=1234)
        body = {**self.charge_body(), "items": [old]}

        def previous_version(items, **kwargs):
            return calculate(items, previous_lines=[dict(sku="custom-price", price=1234)])

        with patch.object(cashier, "calculate", previous_version):
            sale = self.authorized(body)
            receipt = self.post(self.client, "debits", sale, self.ct).json
        self.assertNotIn("description", receipt["items"][0])
        self.assertEqual(self.post(self.client, "debits", sale, self.ct).json, receipt)
        printer = self.client.get(f"/card/api/receipts/{receipt['id']}/print", base_url="https://store.test")
        self.assertIn("原单未填说明", printer.get_data(as_text=True))
        changed = dict(debit_id=receipt["id"], reason="按原单补充项目说明", items=[{**old, "amount_fen": 1235}])
        self.assertEqual(self.post(self.client, "requests", changed, self.ct).status_code, 400)
        additional = {**old, "line_id": str(uuid.uuid4())}
        self.assertEqual(self.post(self.client, "requests", {**changed, "items": [old, additional]}, self.ct).status_code, 400)
        mixed, total = calculate([old, {**additional, "description": "新项目"}], previous_lines=receipt["items"])
        self.assertEqual((len(mixed), total), (2, 2468))
        changed["items"] = [{**old, "description": "养护精油 1 瓶"}]
        rid = self.post(self.client, "requests", changed, self.ct).json["id"]
        review = self.post(self.manager, "review", dict(id=rid, decision="approve", note="已核对纸单"), self.mt)
        self.assertEqual(review.json, {"status": "approved", "delta": 0})
        history = self.client.get("/card/api/history", base_url="https://store.test").json["items"][0]
        self.assertNotIn("description", history["items"][0])
        self.assertEqual(history["effective_items"][0]["description"], "养护精油 1 瓶")
        with cashier.read(self.state) as db:
            self.assertEqual(cashier.balance(db, 1), 58766)
            self.assertEqual(db.execute("SELECT count(*) FROM debits").fetchone()[0], 1)

    def test_spa_extension_prices_the_same_from_quote_through_receipt(self):
        items = [{"sku": "spa70", "qty": 1, "extra": 1}]
        quote = self.post(self.client, "quote", {"card": self.raw, "items": items}, self.ct).json
        self.assertEqual((quote["total"], quote["after"]), (57980, 2020))
        body = self.authorized({**self.charge_body(), "items": items})
        receipt = self.post(self.client, "debits", body, self.ct).json
        self.assertEqual((receipt["amount"], receipt["after"]), (57980, 2020))
        self.assertEqual(receipt["items"][0]["extra_price"], 19990)

    def test_charge_idempotent_and_cannot_overdraw_or_reset_on_import(self):
        payload = self.charge_body()
        quoted = self.post(self.client, "quote", {"card": self.raw, "items": self.lines}, self.ct)
        self.assertEqual(quoted.json["total"], 37970)
        payload = self.authorized(payload)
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
        second = create_app(self.state, "https://store.test", sms_sender=self.sender).test_client()
        token2 = self.login(second, "till-two", "another-test-password")
        with patch("sms.RESEND", 0):
            sales = [(self.client, self.ct, self.authorized()),
                     (second, token2, self.authorized(client=second, token=token2))]
        def checkout(index):
            client, token, body = sales[index]
            barrier.wait(timeout=5)
            return self.post(client, "debits", body, token).status_code
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(checkout, [0, 1])), [200, 409])

    def test_corrections_append_only_and_refund_difference(self):
        receipt = self.post(self.client, "debits", self.authorized(), self.ct).json
        payload = {"debit_id": receipt["id"], "reason": "核对后补录修脚", "items": [
            self.lines[0], {**self.lines[1], "qty": 2}]}
        request = self.post(self.client, "requests", payload, self.ct)
        self.assertEqual(request.status_code, 200, request.json)
        decision = {"id": request.json["id"], "decision": "approve", "note": "已核对收银单"}
        self.assertEqual(self.post(self.client, "review", decision, self.ct).status_code, 403)
        self.assertEqual(self.post(self.manager, "review", decision, self.mt).status_code, 422)
        with patch("sms.RESEND", 0):
            sent = self.post(self.manager, "review-code", {"id": decision["id"]}, self.mt)
        self.assertEqual(sent.status_code, 200, sent.json)
        decision.update(challenge=sent.json["challenge"], code=self.messages[-1][1])
        result = self.post(self.manager, "review", decision, self.mt)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json["delta"], 7990)
        def totals():
            return self.manager.get("/card/api/history", base_url="https://store.test").json["consumption"]["totals"]
        self.assertEqual((totals()["services"], totals()["unrecorded"], totals()["extra"]), (3, 3, 1))
        self.assertIn(self.post(self.manager, "review", decision, self.mt).status_code, (200, 409))
        lower = self.post(self.client, "requests", {**payload, "base_revision": decision["id"], "items": self.lines}, self.ct).json
        refunded = self.post(self.manager, "review", {**decision, "id": lower["id"]}, self.mt)
        self.assertEqual(refunded.status_code, 200, refunded.json)
        self.assertEqual(refunded.json, {"status": "approved", "delta": -7990})
        self.assertEqual((totals()["services"], totals()["amount"]), (2, 37970))
        summary = self.manager.get("/card/api/history", base_url="https://store.test").json["summary"]
        self.assertEqual((summary["principal_debit"],summary["refunds"],summary["amount"]),(37970,7990,37970))
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT sum(amount) FROM debits").fetchone()[0], 45960)
            self.assertEqual(db.execute("SELECT sum(amount) FROM credits").fetchone()[0], 7990)
            self.assertEqual(db.execute("SELECT available FROM principal_balances WHERE id=1").fetchone()[0], 22030)
        cancel = self.post(self.client,"requests",dict(payload,items=[],base_revision=lower["id"]),self.ct)
        self.assertEqual(cancel.status_code,200,cancel.json)
        approved = self.post(self.manager,"review",dict(decision,id=cancel.json["id"]),self.mt)
        self.assertEqual(approved.json["delta"],-37970)
        history = self.manager.get("/card/api/history",base_url="https://store.test").json
        self.assertEqual(history["summary"]["amount"],0)
        self.assertEqual(history["summary"]["principal_debit"],0)
        self.assertEqual(summary["pending_receipts"], 1)
        self.assertEqual(history["summary"]["pending_receipts"], 0)
        for path in ("history?receipt=pending", "history?receipt=unreviewed"):
            self.assertEqual(self.client.get("/card/api/"+path, base_url="https://store.test").json["items"], [])
        self.assertEqual([r["effective_amount"] for r in history["items"]],[0,0])
        self.assertEqual([[m["purpose"] for m in r["sms_records"]] for r in history["items"]], [["review"],["debit"]])
        self.assertEqual([r["sms_records"][0]["amount"] for r in history["items"]],[7990,37970])
        printed = self.manager.get("/card/api/receipts/1/print",base_url="https://store.test").get_data(as_text=True)
        self.assertIn("¥0.00",printed)
        self.assertIn("更正后余额</dt><dd>¥600.00",printed)
        self.assertNotIn("¥-79.90",printed)
        self.assertEqual([r["delta"] for r in history["items"][-1]["changes"]],[7990,-7990,-37970])
        second = self.manager.get("/card/api/receipts/2/print",base_url="https://store.test").get_data(as_text=True)
        self.assertIn("补扣净额</dt><dd>¥0.00",second)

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

    def test_search_masks_candidates_and_binds_only_existing_source_numbers(self):
        self.assertEqual(self.post(self.client, "search", {"query": self.raw}, self.ct).status_code, 200)
        for query in (self.raw, self.phone, self.phone[-4:]):
            data = self.post(self.client, "search", {"query": query}, self.ct).json
            match, = data["matches"]
            self.assertNotIn(self.phone, str(data))
            self.assertNotIn(self.raw, str(data))
            selected = self.post(self.client, "lookup", {"card": match["selection"]}, self.ct).json
            self.assertTrue(selected["sms_ready"])
            self.assertEqual(selected["balance"], 60000)
        with cashier.write(self.state) as db:
            db.execute("INSERT INTO cards VALUES(2,?,'4444','王＊','1234','',9900,'尊享卡','储值消费卡',1)",
                       (cashier.card_hash(self.key, '00004444'),))
            stored = db.execute("SELECT encrypted FROM card_phones").fetchone()[0]
            self.assertNotIn(self.phone.encode(), stored)
            with self.assertRaises(ValueError):
                phonebook.bind(db, self.key, [{"number": self.raw, "phone": "13800001234"}], cashier.card_hash)
        self.assertEqual(len(self.post(self.client, "search", {"query": "1234"}, self.ct).json["matches"]), 2)
        partial = self.post(self.client, "search", {"query": "13800001234"}, self.ct).json
        self.assertTrue(partial["suffix_only"])
        self.assertEqual([c["tail"] for c in partial["matches"]], ["4444"])
        req = dict(card="00004444", before=9900, items=[dict(sku="feet",qty=1,extra=0)], key=str(uuid.uuid4()))
        self.assertEqual(self.post(self.client, "debit-code", req, self.ct).status_code, 409)
        self.assertEqual(self.post(self.client, "debit-code", {**req,"phone":self.phone}, self.ct).status_code, 400)
        self.assertFalse(self.messages)

    def test_sms_is_bound_to_order_and_persists_attempts_on_rejection(self):
        body = self.charge_body()
        self.assertEqual(self.post(self.client, "debits", body, self.ct).status_code, 422)
        valid = self.authorized(body)
        wrong = "999999" if valid["code"] != "999999" else "000000"
        for altered in [{"key": str(uuid.uuid4())}, {"items": [{"sku":"feet","qty":1,"extra":0}]}]:
            self.assertEqual(self.post(self.client, "debits", {**valid, **altered}, self.ct).status_code, 422)
        for _ in range(5):
            self.assertEqual(self.post(self.client, "debits", {**valid, "code":wrong}, self.ct).status_code, 422)
        self.assertEqual(self.post(self.client, "debits", valid, self.ct).status_code, 422)
        req = {k:body[k] for k in ("card","items","before","key")}
        self.assertEqual(self.post(self.client,"debit-code",req,self.ct).status_code, 429)
        with cashier.write(self.state) as db:
            self.assertEqual(db.execute("SELECT attempts FROM sms_challenges").fetchone()[0], 5)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM debits").fetchone()[0], 0)
            db.execute("UPDATE sms_challenges SET created=created-65")
        refreshed = self.authorized(body)
        self.assertEqual(self.post(self.client, "debits", valid, self.ct).status_code, 422)
        with cashier.write(self.state) as db:
            db.execute("UPDATE sms_challenges SET created=created-301")
        self.assertEqual(self.post(self.client, "debits", refreshed, self.ct).status_code, 422)

    def test_provider_failure_produces_no_usable_approval(self):
        def unavailable(phone, code):
            raise RuntimeError("synthetic provider timeout")
        offline = create_app(self.state, "https://store.test", sms_sender=unavailable).test_client()
        token = self.login(offline, "till", "strong-test-password-1")
        body = self.charge_body()
        req = {k:body[k] for k in ("card","items","before","key")}
        self.assertEqual(self.post(offline, "debit-code", req, token).status_code, 503)
        with cashier.read(self.state) as db:
            self.assertEqual(tuple(db.execute("SELECT status,proof FROM sms_challenges").fetchone()), ("failed",""))
        self.assertEqual(self.post(offline, "debits", body, token).status_code, 422)

    def test_successful_shifts_leave_only_actual_failed_logins_in_the_peer_bucket(self):
        from webapp import digest
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT failures FROM login_limits WHERE bucket=?",
                                        (digest("127.0.0.1"),)).fetchone()[0], 0)
        self.assertEqual(self.post(self.client, "login", {"username":"till", "password":"typo"}).status_code, 401)
        self.login(self.client, "till", "strong-test-password-1")
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT failures FROM login_limits WHERE bucket=?",
                                        (digest("127.0.0.1"),)).fetchone()[0], 1)

    def test_an_uncertain_order_closes_or_returns_its_one_posted_receipt(self):
        def close(sale):
            return self.post(self.client, "my-receipt/" + sale["key"] + "/close", {}, self.ct)
        first = self.authorized()
        self.assertEqual(close(first).json, {"closed": True, "receipt": None})
        self.assertTrue(close(first).json["closed"])
        self.assertEqual(self.post(self.client, "debits", first, self.ct).json["code"], "ORDER_CLOSED")
        request = {k:first[k] for k in ("card","items","before","key")}
        self.assertEqual(self.post(self.client, "debit-code", request, self.ct).json["code"], "ORDER_CLOSED")
        with patch("sms.RESEND", 0):
            second = self.authorized()
        receipt = self.post(self.client, "debits", second, self.ct).json
        self.assertEqual(close(second).json, {"closed": False, "receipt": receipt})
        self.assertFalse(self.manager.get("/card/api/my-receipt/" + first["key"],
                                          base_url="https://store.test").json["closed"])
        with cashier.read(self.state) as db:
            self.assertEqual((db.execute("SELECT COUNT(*) FROM debits").fetchone()[0], cashier.balance(db, 1)), (1, 22030))

    def test_close_and_charge_race_has_one_terminal_outcome(self):
        import threading
        other = create_app(self.state, "https://store.test").test_client()
        token = self.login(other, "till", "strong-test-password-1")
        sale = self.authorized()
        barrier = threading.Barrier(2)
        path = "my-receipt/" + sale["key"]
        def close():
            barrier.wait(timeout=5)
            return self.post(other, path + "/close", {}, token).json
        def pay():
            barrier.wait(timeout=5)
            return self.post(self.client, "debits", sale, self.ct)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            close_job, pay_job = pool.submit(close), pool.submit(pay)
            outcome, payment = close_job.result(), pay_job.result()
        self.assertEqual(outcome, other.get("/card/api/"+path, base_url="https://store.test").json)
        self.assertEqual(payment.status_code, 409 if outcome["closed"] else 200)
        with cashier.read(self.state) as db:
            self.assertEqual(cashier.balance(db, 1), 60000 if outcome["closed"] else 22030)

    def test_same_value_replacement_stale_revision_and_whole_order_inquiry(self):
        def item(sku):
            return [{"sku":sku,"qty":1,"extra":0}]
        sale = self.authorized({**self.charge_body(), "items":item("basic90")})
        receipt = self.post(self.client, "debits", sale, self.ct).json
        def change(items, revision=0):
            return self.post(self.client, "requests", {"debit_id":receipt["id"], "items":items,
                             "base_revision":revision, "reason":"合成项目核对"}, self.ct)
        def decide(rid, decision):
            return self.post(self.manager, "review", {"id":rid,"decision":decision,"note":"合成审核记录"}, self.mt)
        self.assertEqual(change(item("basic90")).status_code, 400)
        rid = change(item("advanced70")).json["id"]
        history = self.client.get("/card/api/history", base_url="https://store.test").json["items"]
        self.assertEqual(history[0]["pending_request_id"], rid)
        self.assertEqual(decide(rid, "approve").json, {"status":"approved","delta":0})
        self.assertEqual(change([], 0).status_code, 409)
        correction = change([], rid).json["id"]
        approved = decide(correction, "approve")
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.json["status"], "approved")
        self.assertLess(approved.json["delta"], 0)
        history = self.manager.get("/card/api/history", base_url="https://store.test").json
        self.assertEqual(history["consumption"]["rows"], [])
        latest = self.client.get("/card/api/requests", base_url="https://store.test").json["items"][0]
        self.assertEqual((latest["previous_items"][0]["sku"],latest["reviewer_name"],latest["proposed"]),
                         ("advanced70","manager",[]))
        filtered = self.manager.get("/card/api/requests", query_string={"id":rid}, base_url="https://store.test")
        self.assertEqual([row["id"] for row in filtered.json["items"]], [rid])
        with cashier.read(self.state) as db:
            self.assertEqual(cashier.balance(db, 1), 34010 - approved.json["delta"])

    def test_database_rejects_legacy_writer_without_sms_proof(self):
        import sqlite3
        with self.assertRaisesRegex(sqlite3.IntegrityError, "SMS"):
            with cashier.write(self.state) as db:
                card = db.execute("SELECT * FROM cards").fetchone()
                cashier.record(db, card, 1, str(uuid.uuid4()), "legacy", 7990, [])

    def test_history_matches_order_or_card_tail_with_cashier_isolation(self):
        order = self.authorized()
        receipt = self.post(self.client, "debits", order, self.ct).json
        recovery_url = "/card/api/my-receipt/" + order["key"]
        self.assertEqual(self.client.get(recovery_url, base_url="https://store.test").json["receipt"]["id"], receipt["id"])
        url = "/card/api/history"
        def history(client, query):
            return client.get(url, query_string={"q": query}, base_url="https://store.test")
        for query in (str(receipt["id"]), self.raw[-4:]):
            self.assertEqual([r["id"] for r in history(self.client, query).json["items"]], [receipt["id"]])
            self.assertEqual(len(history(self.manager, query).json["items"]), 1)
        self.assertEqual(history(self.client, "no-such-receipt").status_code, 400)
        cashier.add_staff(self.state, "other-cashier", "another-test-password", "cashier")
        other = create_app(self.state, "https://store.test").test_client()
        self.login(other, "other-cashier", "another-test-password")
        hidden = history(other, self.raw[-4:]).json
        self.assertEqual(hidden["items"], [])
        self.assertEqual(hidden["consumption"]["rows"], [])
        exported = other.get("/card/api/history/items/export", base_url="https://store.test")
        self.addCleanup(exported.close)
        self.assertEqual(len(exported.get_data(as_text=True).splitlines()), 1)
        self.assertIsNone(other.get(recovery_url, base_url="https://store.test").json["receipt"])
        missing = "/card/api/my-receipt/" + str(uuid.uuid4())
        self.assertIsNone(self.client.get(missing, base_url="https://store.test").json["receipt"])

    def test_selected_card_history_paginates_and_preserves_receipt_permissions(self):
        selection = self.post(self.client, "search", {"query": self.raw}, self.ct).json["matches"][0]["selection"]
        for _ in range(6):
            with cashier.write(self.state) as db:
                db.execute("UPDATE sms_challenges SET created=created-3601")
                current = cashier.balance(db, 1)
            sale = {**self.charge_body(), "before": current, "items": [{"sku":"feet","qty":1,"extra":0}]}
            self.assertEqual(self.post(self.client, "debits", self.authorized(sale), self.ct).status_code, 200)
        counts = self.client.get("/card/api/pending-counts?receipts=1", base_url="https://store.test").json
        self.assertEqual(counts["receipts"], {"missing": 6, "threshold": 3})
        data = {"card": selection}
        first = self.post(self.client, "member", data, self.ct).json
        self.assertEqual(first["balance"], 60000 - 6*7990)
        self.assertEqual(first["spent"], 6*7990)
        self.assertEqual([r["id"] for r in first["history"]["items"]], [6,5,4,3,2])
        self.assertTrue(first["history"]["more"])
        page = {**data, "before": 2}
        for client, token in ((self.client, self.ct), (self.manager, self.mt)):
            last = self.post(client, "member/history", page, token).json
            self.assertEqual([r["id"] for r in last["items"]], [1])
            self.assertFalse(last["more"])
        cashier.add_staff(self.state, "other-till", "another-test-password", "cashier")
        other = create_app(self.state, "https://store.test").test_client()
        token = self.login(other, "other-till", "another-test-password")
        view = self.post(other, "member", data, token).json
        self.assertEqual((view["debit_count"], view["history"]["items"]), (6, []))
        self.assertEqual(self.post(other, "member/history", page, token).json["items"], [])

    def test_import_fails_closed_for_secondaries_and_changed_openings(self):
        for name in ("赠卡", "CBD 店股东卡副卡", "尊享卡副卡", "富桥卡", ""):
            batch = {**self.batch, "sha256": "b" * 64, "cards": [{**self.batch["cards"][0], "name": name}]}
            with self.assertRaises(ValueError):
                cashier.import_batch(self.state, batch, primary=True)
        with self.assertRaises(ValueError):
            cashier.import_batch(self.state, {**self.batch, "sha256": "d" * 64}, primary=True)

    def test_change_password_invalidates_sessions_and_sql_ledger_is_immutable(self):
        import sqlite3
        self.assertEqual(self.post(self.client, "debits", self.authorized(), self.ct).status_code, 200)
        with cashier.write(self.state) as db:
            for statement in ("UPDATE cards SET opening=opening+1", "DELETE FROM debits", "UPDATE debits SET amount=1"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(statement)
        result = self.post(self.client, "password", {"current": "strong-test-password-1",
                                                    "new": "replacement-test-password"}, self.ct)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(self.post(self.client, "lookup", {"card": self.raw}, self.ct).status_code, 401)
        self.login(self.client, "till", "replacement-test-password")
