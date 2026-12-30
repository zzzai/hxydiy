import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import cashier
import member_profile
import phonebook
import prepare_cards
import reviewed_contacts
from test_member_profile import sample_member
from webapp import create_app


class ReviewedContactsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        cashier.initialize(self.state)
        self.key = (self.state / "lookup.key").read_bytes()
        values = [("existing", "139****0000", "139****0000", "13900000000"),
                  ("unique", "139****0001", "13900000001", "13900000001"),
                  ("shared", "139****0002", "13900000002", ""),
                  ("shared", "139****0002", "13900000002", ""),
                  ("short", "4321", "4321", ""), ("missing", "", "", "")]
        self.rows, profiles = [], []
        for i, (status, raw, registered, verified) in enumerate(values):
            record = sample_member(f"00010{i}", f"测试{i}", raw)
            profiles.append(record)
            self.rows.append(dict(number=record["卡号"], store=record["门店"], opening=60000,
                                  registered=registered, verified=verified, status=status))
        path = self.state / "opening"
        path.touch()
        headers = list(profiles[0])
        with patch.object(prepare_cards, "sheets", return_value=[headers, *[list(p.values()) for p in profiles]]):
            opening = prepare_cards.prepare(path)
        cashier.import_batch(self.state, opening, primary=True)
        cashier.set_mode(self.state, "exclusive")
        with cashier.write(self.state) as db:
            member_profile.attach(db, self.key, {"sha256": opening["sha256"], "profiles": profiles})
            phonebook.bind(db, self.key, [{"number": self.rows[0]["number"], "phone": values[0][3]}], cashier.card_hash)
        self.digest = "b" * 64
        self.batch = dict(sha256=self.digest, opening_sha256=opening["sha256"], rows=self.rows)

    def sync(self, batch):
        with cashier.write(self.state) as db:
            return reviewed_contacts.sync(db, self.key, batch, self.digest)

    def test_mismatches_roll_back_every_change(self):
        for changes in (dict(sha256="c"*64), dict(opening_sha256="d"*64), dict(rows=self.rows[:-1]),
                        *[dict(rows=[*self.rows[:-1], {**self.rows[-1], **override}]) for override in
                          (dict(opening=1), dict(number=self.rows[0]["number"]), dict(store="另一门店"),
                           dict(verified="13900000002"), dict(registered="0000"))]):
            with self.assertRaises(ValueError):
                self.sync({**self.batch, **changes})
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM card_phone_reviews").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM card_phones").fetchone()[0], 1)

    def test_confirmed_shared_number_retires_payment_but_keeps_archived_number(self):
        self.sync(self.batch)
        changed = [{**row, "status": "shared", "verified": ""} if row["status"] == "unique" else row
                   for row in self.rows]
        self.sync({**self.batch, "rows": changed})
        self.sync({**self.batch, "rows": changed})
        with cashier.read(self.state) as db:
            card = db.execute("SELECT * FROM cards WHERE lookup=?", (cashier.card_hash(self.key,changed[1]["number"]),)).fetchone()
            self.assertFalse(cashier.card_view(db,card)["sms_ready"])
            self.assertTrue(db.execute("SELECT 1 FROM card_phones WHERE card_id=?", (card["id"],)).fetchone())
            self.assertEqual(len(phonebook.search(db,self.key,changed[1]["registered"],cashier.card_hash)["matches"]),1)
            self.assertEqual(cashier.balance(db,card["id"]),60000)

    def test_selected_registration_search_sms_and_replay(self):
        self.assertEqual(self.sync(self.batch), dict(cards_checked=6, reviews_added=5, bindings_added=1))
        self.assertEqual(self.sync(self.batch), dict(cards_checked=6, reviews_added=0, bindings_added=0))
        with cashier.read(self.state) as db:
            for row in self.rows:
                card = cashier.find_card(db, cashier.card_hash(self.key, row["number"]))
                detail = member_profile.detail(db, self.key, card, role="cashier")
                registered = row["registered"]
                if len(registered) == 11:
                    registered = registered[:3] + "****" + registered[-4:]
                self.assertEqual((detail["registered_phone"], detail["sms_ready"], detail["balance"]),
                                 (registered, bool(row["verified"]), 60000))
            for query, count in [("13900000001", 1), ("13900000002", 2), ("0002", 2), ("13999990002", 0)]:
                matches = phonebook.search(db, self.key, query, cashier.card_hash)["matches"]
                self.assertEqual(len(matches), count)
                self.assertNotIn("1390000000", str(matches))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit WHERE action='reviewed_contact_sync'").fetchone()[0], 1)
        with self.assertRaises(ValueError), cashier.write(self.state) as db:
            phonebook.bind(db, self.key, [dict(number=self.rows[2]["number"], phone=self.rows[2]["registered"])],
                           cashier.card_hash)
        cashier.add_staff(self.state, "cashier", "synthetic-credential", "cashier")
        messages = []
        origin = "https://store.test"
        client = create_app(self.state, origin, sms_sender=lambda *args: messages.append(args)).test_client()
        headers = {"Origin": origin}
        def post(endpoint, data):
            return client.post("/card/api/" + endpoint, json=data, base_url=origin, headers=headers)
        headers["X-Card-CSRF"] = post("login", dict(username="cashier", password="synthetic-credential")).json["csrf"]
        for row, status in [(self.rows[2], 409), (self.rows[1], 200)]:
            response = post("debit-code", dict(card=row["number"], key=str(uuid.uuid4()), before=60000,
                                               items=[dict(sku="spa70", qty=1, extra=1)]))
            self.assertEqual(response.status_code, status, response.json)
        self.assertEqual([phone for phone, code in messages], [self.rows[1]["registered"]])
