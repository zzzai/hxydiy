import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import cashier
import member_profile
import phonebook
import prepare_cards
from webapp import create_app


def sample_member(number, name, phone, amount="600.00"):
    return {"会员姓名": name, "性别": "", "手机号": phone, "生日": "02-15", "微信绑定": "否",
            "门店": "合成测试门店", "管理员工": "", "销售员工": "测试员工", "卡号": number,
            "卡名称": "尊享卡", "卡类型": "储值消费卡", "项目折扣": "8折", "总额": amount,
            "卡内余额": amount, "赠送金余额": "0.00", "总消费金额": "10.20", "总充值金额": "800.00",
            "开卡日期": "2023-01-03", "到期日期": "", "最后消费日期": "2025-05-06", "允许跨店消费": "否",
            "备注": "仅供合成测试"}


def open_fixture(state):
    cashier.initialize(state)
    rows = [sample_member("000010001", "甲方测试", "13900001234"), sample_member("000010002", "乙方测试", "139****1234")]
    rows[0].update({"总额": "670.00", "赠送金余额": "70.00"})
    excluded = {**rows[0], "卡号": "000010003", "卡名称": "尊享卡副卡"}
    path = state / "test-source"
    path.touch()
    headers = list(rows[0])
    source = [headers, *([r[k] for k in headers] for r in [*rows, excluded])]
    with patch.object(prepare_cards, "sheets", side_effect=lambda _: iter(source)):
        cashier.import_batch(state, prepare_cards.prepare(path), primary=True)
        batch = prepare_cards.prepare(path, profiles=True)
    cashier.set_mode(state, "exclusive")
    key = (state / "lookup.key").read_bytes()
    with cashier.write(state) as db:
        phonebook.bind(db, key, [{"number": rows[0]["卡号"], "phone": rows[0]["手机号"]}], cashier.card_hash)
    return batch, key


class MemberProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.batch, self.key = open_fixture(self.state)

    def attach(self, batch):
        with cashier.write(self.state) as db:
            return member_profile.attach(db, self.key, batch)

    def test_profile_batch_is_complete_bound_to_opening_atomic_and_immutable(self):
        rows = self.batch["profiles"]
        self.assertEqual((len(rows), len(rows[0])), (2, 22))
        for invalid in ({**self.batch, "sha256": "a"*64},
                        {"sha256": self.batch["sha256"], "profiles": rows[:1]},
                        *({**self.batch, "profiles": [rows[0], {**rows[1], **changes}]} for changes in
                          ({"卡号": rows[0]["卡号"]}, {"卡号": "000010003"}, {"卡名称": "副卡"},
                           {"总额": "600.01"}, {"卡内余额": "599.99"}))):
            with self.assertRaises(ValueError):
                self.attach(invalid)
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM card_profiles").fetchone()[0], 0)
        self.assertEqual(self.attach(self.batch), {"added": 2, "total": 2})
        self.assertEqual(self.attach(self.batch)["added"], 0)
        with self.assertRaises(ValueError):
            self.attach({**self.batch, "profiles": [rows[0], {**rows[1], "会员姓名": "不同测试人"}]})
        with cashier.read(self.state) as db:
            blob = db.execute("SELECT encrypted FROM card_profiles ORDER BY card_id").fetchone()[0]
            self.assertNotIn(rows[0]["会员姓名"].encode(), blob)
            with self.assertRaises(ValueError):
                member_profile.decode(member_profile.vault(self.key), blob, cashier.card_hash(self.key, rows[1]["卡号"]), self.key)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM card_profiles")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM card_phones").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT SUM(opening) FROM cards").fetchone()[0], 120000)

    def test_view_explains_unavailable_checkout_before_item_selection(self):
        self.attach(self.batch)
        with cashier.read(self.state) as db:
            original = cashier.find_card(db, cashier.card_hash(self.key, self.batch["profiles"][0]["卡号"]))
            def cashier_view(card):
                return member_profile.detail(db, self.key, card, role="cashier")
            self.assertFalse(cashier_view(original)["checkout_blocked"])
            self.assertTrue(cashier_view(original)["can_select_items"])
            with patch("cashier.balance", return_value=0):
                detail = cashier_view(original)
                self.assertTrue(detail["gift_checkout"])
                self.assertTrue(detail["can_select_items"])
                second = cashier.find_card(db, cashier.card_hash(self.key, self.batch["profiles"][1]["卡号"]))
                detail = cashier_view(second)
                self.assertIn("为零", detail["checkout_blocked"])
                self.assertFalse(detail["can_select_items"])
            expired = {**original, "expiry": "2000-01-01"}
            detail = cashier_view(expired)
            self.assertIn("到期", detail["checkout_blocked"])
            self.assertFalse(detail["can_select_items"])
        cashier.set_mode(self.state, "pending")
        with cashier.read(self.state) as db:
            detail = member_profile.detail(db, self.key, original, role="cashier")
            self.assertIn("尚未启用", detail["checkout_blocked"])
            self.assertFalse(detail["can_select_items"])

    def test_search_is_masked_and_each_role_can_read_only_the_selected_original(self):
        app = create_app(self.state, "https://store.test")
        def post(client, endpoint, data, token=""):
            return client.post("/card/api/" + endpoint, json=data, base_url="https://store.test",
                               headers={"Origin": "https://store.test", "X-Card-CSRF": token})
        self.assertEqual(post(app.test_client(), "member", {"card": "ref:" + "a"*64}).status_code, 401)
        for role in ("cashier", "admin"):
            cashier.add_staff(self.state, role, "synthetic-credential", role)
            client = app.test_client()
            token = post(client, "login", {"username": role, "password": "synthetic-credential"}).json["csrf"]
            matches = post(client, "search", {"query": "1234"}, token).json["matches"]
            self.assertEqual(len(matches), 2)
            self.assertNotIn("甲方测试", str(matches))
            self.assertNotIn("balance", str(matches))
            card = {"card": matches[0]["selection"]}
            self.assertEqual(post(client, "member", card).status_code, 403)
            self.assertEqual(post(client, "member", {"card": "000010001"}, token).status_code, 400)
            if role == "cashier":
                missing = post(client, "member", card, token).json
                self.assertEqual(missing["groups"], [])
                self.assertTrue(missing["checkout_blocked"])
                self.assertFalse(missing["can_select_items"])
                quote = {"card": card["card"], "items": [{"sku":"feet","qty":1,"extra":0}]}
                self.assertEqual(post(client, "quote", quote, token).status_code, 409)
                self.attach(self.batch)
            for original, match in zip(self.batch["profiles"], matches):
                res = post(client, "member", {"card": match["selection"]}, token)
                self.assertEqual(res.status_code, 200)
                self.assertIn("no-store", res.headers["Cache-Control"])
                detail = res.json
                fields = {k: v for group in detail["groups"] for k, v in group["fields"]}
                expected = original.copy()
                if role == "cashier":
                    expected["手机号"] = "139****1234"
                    self.assertNotIn("13900001234", str(detail))
                self.assertEqual(fields, expected)
                self.assertEqual((detail["opening"], detail["balance"], detail["spent"], detail["debit_count"]),
                                 (60000, 60000, 0, 0))
                self.assertEqual(bool(detail["checkout_blocked"]), original["手机号"].startswith("139*"))
                self.assertEqual(detail["can_select_items"], role == "cashier")
                self.assertEqual(detail["sms_ready"], "*" not in original["手机号"])
                if role == "admin":
                    quote = {"card": match["selection"], "items": [{"sku": "feet", "qty": 1, "extra": 0}]}
                    self.assertEqual(post(client, "quote", quote, token).status_code, 403)
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sms_challenges").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM debits").fetchone()[0], 0)

    def test_unbound_member_can_preview_items_without_sending_sms_or_spending(self):
        self.attach(self.batch)
        cashier.add_staff(self.state, "cashier", "synthetic-credential", "cashier")
        messages = []
        origin = "https://store.test"
        client = create_app(self.state, origin, sms_sender=lambda *args: messages.append(args)).test_client()
        headers = {"Origin": origin}
        def post(endpoint, body):
            return client.post("/card/api/" + endpoint, base_url=origin, headers=headers, json=body)
        headers["X-Card-CSRF"] = post("login", {"username": "cashier", "password": "synthetic-credential"}).json["csrf"]
        card = post("search", {"query": "000010002"}).json["matches"][0]["selection"]
        items = [{"sku": "basic70", "qty": 1, "extra": 1}, {"sku": "feet", "qty": 1, "extra": 0}]
        sale = {"card": card, "items": items}
        quote = post("quote", sale)
        self.assertEqual(quote.status_code, 200)
        self.assertEqual((quote.json["total"], quote.json["before"], quote.json["after"]), (37970, 60000, 22030))
        sale.update(key=str(uuid.uuid4()), before=60000)
        self.assertEqual(post("debit-code", sale).status_code, 409)
        self.assertEqual(post("debits", {**sale, "verified": True}).status_code, 422)
        self.assertEqual(messages, [])
        detail = post("member", {"card": card}).json
        self.assertEqual((detail["balance"], detail["debit_count"]), (60000, 0))
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sms_challenges").fetchone()[0], 0)
