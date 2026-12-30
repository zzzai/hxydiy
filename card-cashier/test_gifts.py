import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import cashier
import gifts
import member_profile
import phonebook
import prepare_cards
from test_member_profile import sample_member
from webapp import create_app


def gift_fixture(state, *, old_profiles=False):
    cashier.initialize(state)
    values = [("0.00", "300.00", "300.00"), ("0.00", "15.00", "15.00"),
              ("8644.00", "6822.00", "15466.00"), ("0.00", "0.00", "0.00")]
    people = []
    for idx, (principal, promo, gross) in enumerate(values, 1):
        person = sample_member(f"00001000{idx}", f"合成会员{idx}", f"1390000100{idx}", principal)
        if idx == 3:
            person["手机号"] = "139****1003"
        person.update({"赠送金余额": promo, "总额": gross})
        people.append(person)
    independent = {**people[0], "卡号": "000090001", "卡名称": "赠卡"}
    source = state / "test-original"
    source.touch()
    columns = list(people[0])
    rows = [columns, *([row[k] for k in columns] for row in [*people, independent])]
    with patch.object(prepare_cards, "sheets", side_effect=lambda _: iter(rows)):
        cashier.import_batch(state, prepare_cards.prepare(source), primary=True)
        profiles = prepare_cards.prepare(source, profiles=True)
    key = (state / "lookup.key").read_bytes()
    with cashier.write(state) as db:
        if old_profiles:
            with patch("gifts.capture_opening"):
                member_profile.attach(db, key, profiles)
        else:
            member_profile.attach(db, key, profiles)
        phonebook.bind(db, key, [{"number": r["卡号"], "phone": r["手机号"]} for r in people if "*" not in r["手机号"]], cashier.card_hash)
    cashier.set_mode(state, "exclusive")
    return key


class GiftTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name)
        self.key = gift_fixture(self.state)
        self.messages = []
        app = create_app(self.state, "https://store.test", sms_sender=lambda phone, code: self.messages.append(code))
        self.clients = {}
        for actor, role in (("till", "cashier"), ("boss", "admin")):
            cashier.add_staff(self.state, actor, "synthetic-password", role)
            client = app.test_client()
            token = client.post("/card/api/login", json=dict(username=actor, password="synthetic-password"),
                                base_url="https://store.test", headers={"Origin": "https://store.test"}).json["csrf"]
            self.clients[actor] = (client, token)
        self.card = "ref:" + cashier.card_hash(self.key, "000010001")

    def post(self, path, body, actor="till"):
        client, token = self.clients[actor]
        return client.post("/card/api/"+path, json=body, base_url="https://store.test",
                           headers={"Origin": "https://store.test", "X-Card-CSRF": token})

    def order(self, before=30000, other=0, card=None):
        return dict(card=card or self.card, items=[dict(sku="basic70", qty=1, extra=0)], funding="gift",
                    manager_informed=True, external_paid=other, before=before, key=str(uuid.uuid4()))

    def checkout(self, body):
        sent = self.post("debit-code", body)
        self.assertEqual(sent.status_code, 200, sent.json)
        data = {**body, "verified": True, "challenge": sent.json["challenge"], "code": self.messages[-1]}
        result = self.post("debits", data)
        self.assertEqual(result.status_code, 200, result.json)
        return data, result.json

    def test_backfill_uses_only_same_card_profile_and_does_not_reopen_spent_funds(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            gift_fixture(state, old_profiles=True)
            with cashier.read(state) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM gift_openings").fetchone()[0], 0)
            for _ in range(2):
                cashier.initialize(state)
            with cashier.read(state) as db:
                self.assertEqual([r[0] for r in db.execute("SELECT opening FROM gift_openings ORDER BY card_id")],
                                 [30000, 1500, 682200, 0])
                self.assertEqual(db.execute("SELECT COUNT(*) FROM cards").fetchone()[0], 4)
        data, receipt = self.checkout(self.order())
        cashier.initialize(self.state)
        self.assertEqual(self.post("debits", data).json, receipt)
        with cashier.read(self.state) as db:
            self.assertEqual(gifts.source(db, {"id": 1})["available"], 10010)
            self.assertEqual(gifts.source(db, {"id": 2})["available"], 1500)
        with self.assertRaises(sqlite3.IntegrityError), cashier.write(self.state) as db:
            db.execute("UPDATE gift_openings SET opening=opening+1")

    def test_principal_must_be_used_first_and_other_cards_cannot_pay(self):
        card = "ref:" + cashier.card_hash(self.key,"000010003")
        view = self.post("member", {"card":card}).json
        self.assertEqual((view["balance"], view["gift_balance"], view["gift_checkout"]), (864400, 682200, False))
        order = self.order(before=682200, card=card)
        self.assertEqual(self.post("debit-code", order).status_code, 409)
        self.assertEqual(self.post("quote", dict(card=card, items=order["items"], funding="gift")).status_code, 409)
        self.assertEqual(self.post("quote", dict(card=self.card, items=order["items"], gift_id=2)).status_code, 400)
        self.assertEqual(self.messages, [])
        items = [dict(sku="custom-price", qty=1, extra=0, amount_fen=864400, description="合成本金消费")]
        principal = dict(card=card, items=items, before=864400, key=str(uuid.uuid4()))
        claim = dict(card=card, key=str(uuid.uuid4()), original_number="000010003", basis="named_card",
                     present=True, evidence="", method="pin", pin="846203", pin_confirm="846203")
        self.assertEqual(self.post("claims", claim).json["status"], "active")
        paid = self.post("debits", {**principal, "verified": True, "pin": claim["pin"]})
        self.assertEqual((paid.status_code, paid.json["after"]), (200, 0))
        view = self.post("member", {"card":card}).json
        self.assertEqual((view["balance"],view["gift_balance"],view["gift_checkout"]), (0,682200,True))
        signed = {**order, "verified": True, "pin": claim["pin"]}
        self.assertEqual(self.post("debits", {**signed, "pin":"111111"}).status_code, 422)
        receipt = self.post("debits", signed)
        self.assertEqual((receipt.json["verification"], receipt.json["after"]), ("消费密码", 662210))
        self.assertEqual(self.post("debits", signed).json, receipt.json)
        self.assertEqual(self.messages, [])
        empty = self.post("member",dict(card="ref:"+cashier.card_hash(self.key,"000010004"))).json
        self.assertFalse(empty["can_select_items"])

    def test_full_gift_checkout_replay_print_reports_and_correction(self):
        order = self.order()
        code_request = {k: v for k, v in order.items() if k != "manager_informed"}
        self.assertEqual(self.post("debit-code", code_request).status_code, 400)
        self.assertEqual(self.post("debit-code", {**order, "manager_informed": "true"}).status_code, 400)
        self.assertEqual(self.post("debit-code", order, "boss").status_code, 403)
        self.assertEqual(self.messages, [])
        data, receipt = self.checkout(order)
        self.assertEqual((receipt["before"], receipt["amount"], receipt["after"]), (30000,19990,10010))
        self.assertEqual((receipt["gift"]["note"], receipt["gift"]["external_paid"]), ("店长知悉",0))
        self.assertEqual(self.post("debits", data).json, receipt)
        self.assertEqual(self.post("debits", {**data,"manager_informed":False}).status_code,400)
        self.assertEqual(self.post("debit-code", {**order,"key":str(uuid.uuid4())}).status_code,409)
        card = self.post("member", {"card":self.card}).json
        self.assertEqual((card["balance"],card["spent"],card["gift_balance"]), (0,0,10010))
        pages = (f"receipts/{receipt['id']}/print","history/print","history/export")
        for target in pages:
            result = self.clients["till"][0].get("/card/api/"+target, base_url="https://store.test")
            self.addCleanup(result.close)
            for value in ("本卡赠送金","店长知悉","199.90","100.10","0001"):
                self.assertIn(value,result.get_data(as_text=True))
        correction = self.post("requests", dict(debit_id=receipt["id"],items=[dict(sku="basic70",qty=1,extra=1)],reason="核对加钟"))
        rid = correction.json["id"]
        with patch("sms.RESEND",0):
            self.assertEqual(self.post("review-code",{"id":rid},"boss").status_code,400)
            proof = self.post("review-code",dict(id=rid,manager_informed=True),"boss")
        self.assertEqual((proof.json["amount"],proof.json["before"]), (9990,10010))
        decision = dict(id=rid,decision="approve",note="核对加钟",manager_informed=True,challenge=proof.json["challenge"],code=self.messages[-1])
        self.assertEqual(self.post("review",decision,"boss").json["delta"],9990)
        with cashier.read(self.state) as db:
            self.assertEqual(cashier.balance(db,1),0)
            self.assertEqual(gifts.source(db, {"id":1})["available"],20)
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())

    def test_history_summary_splits_principal_and_gift_deductions(self):
        _, receipt = self.checkout(self.order(before=30000))
        history = self.clients["till"][0].get(
            "/card/api/history", base_url="https://store.test"
        ).json
        summary = history["summary"]
        with cashier.read(self.state) as db:
            total_principal = db.execute("SELECT SUM(available) FROM principal_balances").fetchone()[0]
            total_gift = db.execute("SELECT SUM(available) FROM gift_balances").fetchone()[0]
        self.assertEqual(summary["members"], 1)
        self.assertEqual(summary["cleared_members"], 0)
        self.assertEqual(summary["principal_debit"], 0)
        self.assertEqual(summary["gift_debit"], receipt["amount"])
        self.assertEqual((summary["remaining_principal"], summary["remaining_gift"]), (total_principal, total_gift))
        filtered = self.clients["till"][0].get(
            "/card/api/history?source=principal", base_url="https://store.test"
        ).json
        self.assertEqual(filtered["items"], [])
        self.assertEqual(filtered["summary"]["gift_debit"], 0)
        self.assertEqual(filtered["summary"]["remaining_principal"], total_principal)
        self.assertEqual(filtered["summary"]["remaining_gift"], total_gift)
        admin = self.clients["boss"][0].get("/card/api/history", base_url="https://store.test").json["summary"]
        self.assertEqual((admin["remaining_principal"], admin["remaining_gift"]), (total_principal, total_gift))

    def test_customer_proof_cannot_move_to_another_member_and_concurrent_retries_debit_once(self):
        import concurrent.futures
        order = {**self.order(), "items": [dict(sku="custom-price", qty=1, extra=0, amount_fen=1000, description="测试产品")]}
        proof = self.post("debit-code", order).json
        signed = {**order, "verified":True, "challenge":proof["challenge"], "code":self.messages[-1]}
        switched = {**signed, "card":"ref:"+cashier.card_hash(self.key,"000010002"), "before":1500}
        self.assertEqual(self.post("debits", switched).status_code,422)
        def retry(_):
            with cashier.write(self.state) as db:
                return cashier.debit(db,self.key,1,signed)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            receipts = list(pool.map(retry, range(2)))
        self.assertEqual(receipts[0],receipts[1])
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM debits").fetchone()[0],1)
            self.assertEqual([r[0] for r in db.execute("SELECT available FROM gift_balances ORDER BY card_id")],[29000,1500,682200,0])

    def test_gift_dispute_and_expiry_still_block_original_sale(self):
        with cashier.write(self.state) as db:
            db.execute("INSERT INTO member_claims(claim_key,card_id,requester,created,basis,evidence,method,status) "
                       "VALUES(?,1,1,?,'dispute','synthetic evidence','inquiry','pending')",(str(uuid.uuid4()),cashier.now()))
        order=self.order()
        self.assertEqual(self.post("debit-code",order).status_code,409)
        self.assertEqual(self.post("quote",dict(card=self.card,items=order["items"],funding="gift")).status_code,409)
        with cashier.read(self.state) as db:
            expired = {"id":1, "expiry":"2000-01-01"}
            with self.assertRaisesRegex(cashier.RuleError, "已到期"):
                cashier.check_sale(db, expired, 30000, 19990, gifts.source(db, expired))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM debits").fetchone()[0],0)
        self.assertEqual(self.messages,[])

    def test_split_and_restrictions(self):
        order = self.order(1500,18490,card="ref:"+cashier.card_hash(self.key, "000010002"))
        quote = self.post("quote",dict(card=order["card"], funding="gift", items=order["items"])).json
        self.assertEqual((quote["total"],quote["charge"],quote["external_paid"],quote["after"]), (19990,1500,18490,0))
        self.assertEqual(self.post("debit-code",{**order,"external_paid":0}).status_code,400)
        invalid = {**order, "funding": "another"}
        self.assertEqual(self.post("debit-code",invalid).status_code,400)
        self.assertEqual(self.messages,[])
        _, receipt = self.checkout(order)
        self.assertEqual((receipt["amount"],receipt["after"],receipt["gift"]["external_paid"]), (1500,0,18490))
        unchanged = self.post("requests",dict(debit_id=receipt["id"],items=order["items"],reason="核对原单"))
        self.assertEqual(unchanged.status_code,400)
        with self.assertRaises(sqlite3.IntegrityError), cashier.write(self.state) as db:
            db.execute("DELETE FROM gift_tenders")
