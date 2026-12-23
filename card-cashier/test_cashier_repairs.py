import csv
import io
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import cashier
import member_claims
import phonebook
from test_manual_sales import CashierHttpCase
from webapp import create_app


class RepairTests(CashierHttpCase):
    card = "000010001"

    def form(self, basis, method, **extra):
        return dict(
            card=self.card,
            key=str(uuid.uuid4()),
            basis=basis,
            method=method,
            present=True,
            evidence="Holder presented original card" if basis == "phone_issue" else "",
            **extra,
        )

    def report_issue(self):
        response = self.post("till", "claims", self.form("phone_issue", "inquiry"))
        self.assertEqual(response.status_code, 200, response.json)
        return response.json["id"]

    def approve(self, cid, **extra):
        return self.post(
            "boss",
            "claims/decision",
            dict(
                id=cid, decision="recover", note="Original receipt checked", proof_kind="records", **extra
            ),
        )

    def sale(self, **extra):
        return dict(
            card=self.card,
            key=str(uuid.uuid4()),
            before=60000,
            items=[dict(sku="feet", qty=1, extra=0)],
            **extra,
        )

    def selected(self, who="till"):
        return self.post(who, "search", {"query": self.card}).json["matches"][0]["selection"]

    def test_old_number_recovery_revokes_codes_keeps_balance_and_requires_independent_approval(self):
        original = self.sale()
        sent = self.post("till", "debit-code", original).json
        code = self.messages[-1][1]
        case = self.report_issue()
        self.assertEqual(
            self.post("till", "claims/decision", dict(id=case, decision="withdraw")).status_code, 409
        )
        self.assertEqual(self.post("till", "debit-code", original).status_code, 409)
        self.assertEqual(
            self.post(
                "boss", "claims/decision", dict(id=case, decision="resolve", note="Checked")
            ).status_code,
            409,
        )
        self.assertEqual(
            self.post(
                "boss", "claims/decision", dict(id=case, decision="recover", note="Checked")
            ).status_code,
            400,
        )
        self.assertEqual(self.approve(case).json["status"], "resolved")
        self.assertEqual(self.approve(case).json["status"], "resolved")
        replacement = self.form("replacement", "pin", case_id=case, pin="246810", pin_confirm="246810")
        self.assertEqual(self.post("other", "claims", replacement).status_code, 409)
        self.assertEqual(
            self.post(
                "other", "claims", self.form("named_card", "pin", original_number=self.card)
            ).status_code,
            409,
        )
        active = self.post("till", "claims", replacement).json
        self.assertEqual(active["status"], "active")
        self.assertEqual(self.post("till", "claims", replacement).json, active)
        self.assertEqual(
            self.post(
                "till",
                "debits",
                {**original, "challenge": sent["challenge"], "code": code, "verified": True},
            ).status_code,
            422,
        )
        self.assertEqual(self.get("boss", "history").json["items"], [])
        order = self.sale(pin="246810", verified=True)
        self.assertEqual(self.post("till", "debits", order).json["after"], 52010)
        self.assertEqual(self.post("till", "debits", order).json["id"], 1)
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM card_phones").fetchone()[0], 1)
            self.assertEqual(
                db.execute("SELECT status FROM sms_challenges WHERE id=?", (sent["challenge"],)).fetchone()[
                    0
                ],
                "replaced",
            )

    def test_hand_over_approved_recovery_then_validate_new_phone_and_fresh_sale_code(self):
        case = self.report_issue()
        self.assertEqual(self.approve(case).status_code, 200)
        with cashier.read(self.state) as db:
            ids = dict(db.execute("SELECT username,id FROM staff"))
        self.assertEqual(
            self.post(
                "boss",
                "claims/transfer",
                dict(id=case, cashier_id=ids["other"], expected=ids["till"], reason="Shift changed"),
            ).status_code,
            200,
        )
        form = self.form("replacement", "sms", phone="13955556666", case_id=case)
        self.assertEqual(self.post("till", "claim-code", form).status_code, 409)
        self.assertEqual(
            self.post("other", "claim-code", {**form, "phone": "13900001234"}).status_code, 409
        )
        sent = self.post("other", "claim-code", form).json
        self.assertEqual(
            self.post(
                "other", "claims", {**form, "challenge": sent["challenge"], "code": self.messages[-1][1]}
            ).json["status"],
            "active",
        )
        order = self.sale()
        self.assertEqual(
            self.post(
                "other",
                "debits",
                {**order, "verified": True, "challenge": sent["challenge"], "code": self.messages[-1][1]},
            ).status_code,
            422,
        )
        sent = self.post("other", "debit-code", order).json
        self.assertEqual(self.messages[-1][0], form["phone"])
        self.assertEqual(
            self.post(
                "other",
                "debits",
                {**order, "verified": True, "challenge": sent["challenge"], "code": self.messages[-1][1]},
            ).json["after"],
            52010,
        )
        case = self.report_issue()
        latest = self.get("boss", "claims").json["items"][0]
        self.assertEqual(self.approve(case, active_id=latest["active_id"]).status_code, 200)
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM payment_phones").fetchone()[0], 0)

    def test_duplicate_contact_and_shared_number_are_search_only(self):
        with self.assertRaises(ValueError), cashier.write(self.state) as db:
            phonebook.bind(
                db, self.key, [{"number": "000010002", "phone": "13900001234"}], cashier.card_hash
            )
        with cashier.write(self.state) as db:
            card = db.execute("SELECT id FROM cards WHERE tail='0002'").fetchone()[0]
            index = phonebook.phone_index(self.key, "13900001234")
            db.execute(
                "INSERT INTO card_phone_reviews VALUES(?,'shared',?,?)",
                (card, index, phonebook.cipher(self.key).encrypt(b"13900001234")),
            )
            self.assertEqual(
                len(phonebook.search(db, self.key, "13900001234", cashier.card_hash)["matches"]), 2
            )
            self.assertEqual(db.execute("SELECT count(*) FROM payment_phones").fetchone()[0], 0)
            with self.assertRaises(ValueError):
                member_claims.check_phone(db, self.key, card, "13900001234")
        self.assertEqual(self.post("till", "debit-code", self.sale()).status_code, 409)

    def test_sms_history_is_card_and_sender_scoped_without_payment_secrets(self):
        card = self.selected()
        other_card = self.post("till", "search", {"query":"000010002"}).json["matches"][0]["selection"]
        body = {"card":card}
        self.assertEqual(self.post("till", "sms-history", {"card":self.card}).status_code, 400)
        self.assertEqual(self.post("other", "sms-history", {**body,"staff_id":1}).status_code, 400)
        order = self.sale()
        sent = self.post("till", "debit-code", order).json
        sms = self.post("till", "sms-history", body).json["items"][0]
        self.assertEqual(set(sms), {"created","operator","purpose","amount","phone_tail","verification","delivery"})
        self.assertEqual((sms["purpose"],sms["phone_tail"],sms["amount"],sms["verification"],sms["delivery"]),
                         ("debit","1234",7990,"unused","accepted"))
        self.assertEqual(self.post("other","sms-history",body).json["items"], [])
        self.assertEqual(self.post("boss","sms-history",{"card":other_card}).json["items"], [])
        self.assertEqual(self.post("till","debits",dict(order, verified=True,
                         challenge=sent["challenge"], code=self.messages[-1][1])).status_code, 200)
        with cashier.write(self.state) as db:
            db.execute("UPDATE sms_challenges SET created=created-90000")
        self.assertEqual(self.post("other", "debit-code", dict(self.sale(),before=52010)).status_code, 200)
        records = self.post("boss", "sms-history", body).json["items"]
        self.assertEqual([x["operator"] for x in records], ["other","till"])
        self.assertEqual((records[1]["verification"],records[1]["delivery"]),("used","unavailable"))
        self.assertNotIn(sent["challenge"], str(records))
        self.assertNotIn(self.messages[0][0], str(records))
        self.assertEqual(len(self.messages),2)
        self.assertEqual(len(self.get("boss","history").json["items"]),1)

    def test_debit_sms_is_bound_to_one_order_through_resends_and_archive(self):
        order = self.sale()
        with patch("sms.RESEND",0):
            # Same member, same value, different order.
            self.assertEqual(self.post("till","debit-code",self.sale()).status_code,200)
            # Reusing a draft key with different items does not link that old quote.
            changed = dict(order,items=[dict(sku="basic70",qty=1,extra=0)])
            self.assertEqual(self.post("till","debit-code",changed).status_code,200)
            self.assertEqual(self.post("till","debit-code",order).status_code,200)
            sent = self.post("till","debit-code",order).json
        posted = self.post("till","debits",dict(order,verified=True,challenge=sent["challenge"],code=self.messages[-1][1]))
        self.assertEqual(posted.status_code,200,posted.json)
        def records(who):
            return self.get(who,"history").json["items"][0]["sms_records"]
        for who in ("till","boss"):
            items = records(who)
            self.assertEqual([item["verification"] for item in items], ["used","replaced"])
            self.assertTrue(all(item["amount"] == 7990 and item["phone_tail"] == "1234" for item in items))
            self.assertNotIn(sent["challenge"],str(items))
            self.assertNotIn("order_tag",str(items))
        with cashier.write(self.state) as db:
            db.execute("UPDATE sms_challenges SET created=created-90000")
        self.assertEqual(self.post("till","debit-code",dict(self.sale(),before=52010)).status_code,200)
        self.assertEqual([item["verification"] for item in records("till")],["used","replaced"])
        self.assertEqual(self.get("other","history").json["items"],[])

    def test_sms_log_pagination_and_filters(self):
        with cashier.write(self.state) as db:
            for i in range(23):
                db.execute("""INSERT INTO sms_challenges
                    (id,staff_id,card_id,phone_hash,debit_key,fingerprint,amount,proof,created,status)
                    SELECT ?,u.id,c.id,p.phone_hash,?,'private-fp',?,'secret-proof',1700000000,'failed'
                    FROM staff u,cards c JOIN card_phones p ON p.card_id=c.id
                    WHERE u.username=? AND c.tail='0001'""",
                    (f"seq-{i}",str(i),100+i,"other" if i==22 else "till"))
        for invalid in ({"tail":"12"},{"tail":"13900001234"},{"day":"2026-02-31"},{"day":[]},
                        {"before":1},{"delivery":"invalid"},{"staff_id":2}):
            self.assertEqual(self.post("till","sms-log",invalid).status_code,400)
        self.assertEqual(self.post("boss","sms-log",{}).json["count"],23)
        self.assertEqual(self.post("other","sms-log",{}).json["count"],1)
        self.assertEqual(self.post("till","sms-log",{"tail":"0002"}).json["count"],0)
        self.assertEqual(self.post("till","sms-log",{"day":"2023-11-14"}).json["count"],0)
        self.assertEqual(self.post("till","sms-log",{"delivery":"delivered"}).json["count"],0)
        first = self.post("till","sms-log",{"day":"2023-11-15","tail":"1234","delivery":"unconfirmed"}).json
        self.assertEqual((len(first["items"]),first["count"]),(20,22))
        self.assertTrue(all(row["card_tail"]=="0001" and row["operator"]=="till" for row in first["items"]))
        for sensitive in ("secret-proof","private-fp","seq-","phone_hash","challenge",self.card,"13900001234"):
            self.assertNotIn(sensitive, str(first["items"]))
        self.assertEqual(self.get("till","history").json["items"], [])
        self.assertEqual(self.messages,[])
        # A new send archives the previous rows while the cashier is paging through results.
        self.assertEqual(self.post("till","debit-code",self.sale()).status_code,200)
        second = self.post("till","sms-log",{"before":first["before"],"tail":"0001"}).json
        self.assertIsNone(second["before"])
        self.assertEqual(sorted(row["amount"] for row in first["items"]+second["items"]),list(range(100,122)))

    def test_sms_summaries_survive_cleanup_but_credentials_do_not(self):
        body = {"card":self.selected()}
        with cashier.write(self.state) as db:
            for i, (status, delivery) in enumerate([("used","delivered"),("replaced","failed"),("sent","waiting"),
                                                     ("failed",None)]):
                db.execute("""INSERT INTO sms_challenges
                    (id,staff_id,card_id,phone_hash,debit_key,fingerprint,amount,proof,created,status)
                    SELECT ?,u.id,c.id,p.phone_hash,?,'private-fp',7990,'secret-proof',?,?
                    FROM staff u,cards c JOIN card_phones p ON p.card_id=c.id
                    WHERE u.username='till' AND c.tail='0001'""",
                    (f"test-id-{i}", "review-42" if i == 2 else str(i), 1700000000+i, status))
                if delivery:
                    db.execute("INSERT INTO sms_dispatches(challenge,business_id,phone,delivery) VALUES(?,?,?,?)",
                               (f"test-id-{i}","private-id",b"private-phone",delivery))
        self.assertEqual(self.post("till", "debit-code", self.sale()).status_code, 200)
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM sms_dispatches").fetchone()[0],0)
            self.assertEqual(db.execute("SELECT count(*) FROM sms_challenges").fetchone()[0],2)
            archived = db.execute("SELECT ref FROM audit WHERE action='sms_summary'").fetchall()
            self.assertEqual(len(archived),4)
            for field in ("private","secret","test-id","phone_hash","review-42"):
                self.assertNotIn(field, str([row[0] for row in archived]))
        saved = self.post("boss", "sms-history", body).json["items"]
        self.assertEqual(len(saved),5)
        self.assertEqual(self.post("till","sms-log",{}).json["count"],5)
        self.assertEqual(self.post("other","sms-log",{}).json["count"],0)
        self.assertEqual(self.post("boss","sms-log",{"delivery":"failed"}).json["count"],1)
        self.assertEqual([x["delivery"] for x in saved[1:]],["unconfirmed","unavailable","failed","delivered"])
        self.assertEqual([x["verification"] for x in saved[1:]],["inactive","expired","replaced","used"])
        self.assertEqual(saved[2]["purpose"],"review")
        self.assertEqual(self.post("till", "sms-history", body).json["items"],saved)
        self.assertEqual(self.post("other", "sms-history", body).json["items"],[])

    def test_delivery_status_is_scoped_cached_and_independent_of_payment(self):
        calls = []

        def lookup(*args):
            calls.append(args)
            return "delivered"

        app = create_app(
            self.state, self.origin, sms_sender=lambda *_: "synthetic-business-id", sms_lookup=lookup
        )
        for who, (client, token) in list(self.users.items()):
            replacement = app.test_client()
            auth = replacement.post(
                "/card/api/login",
                base_url=self.origin,
                headers={"Origin": self.origin},
                json={"username": who, "password": "synthetic-credential"},
            )
            self.users[who] = (replacement, auth.json["csrf"])
        card = self.selected()
        self.assertEqual(self.post("till", "debit-code", self.sale()).status_code, 200)
        self.assertEqual(self.post("other", "sms-status", {"card": card}).json["delivery"], "none")
        for who in ("boss", "till"):
            self.assertEqual(self.post(who, "sms-status", {"card": card}).json["delivery"], "delivered")
        self.assertEqual(len(calls), 1)
        with cashier.write(self.state) as db:
            db.execute("UPDATE sms_challenges SET created=created-65")
        self.assertEqual(self.post("till", "debit-code", self.sale()).status_code,200)
        data = self.post("till", "sms-history", {"card": card}).json["items"]
        self.assertEqual([x["delivery"] for x in data],["waiting","delivered"])
        self.assertNotIn("synthetic-business-id",str(data))
        self.assertEqual(len(calls),1)
        target = {"card":card,"record":data[0]["record"]}
        self.assertEqual(self.post("other", "sms-status", target).json["delivery"],"none")
        self.assertEqual(self.post("till", "sms-status", dict(target,record="")).status_code,400)
        self.assertEqual(len(calls),1)
        pending = self.post("till","sms-log",{"delivery":"waiting"}).json["items"]
        self.assertEqual(len(pending),1)
        scoped = {"record":pending[0]["record"]}
        self.assertEqual(self.post("other","sms-log/status",scoped).json["delivery"],"none")
        for invalid in ({}, {"record":None}, {"record":""}, {"record":123}):
            self.assertEqual(self.post("till","sms-log/status",invalid).status_code,400)
        self.assertEqual(len(calls),1)
        self.assertEqual(self.post("boss","sms-log/status",scoped).json["delivery"],"delivered")
        self.assertEqual(self.post("boss", "sms-status", target).json["delivery"],"delivered")
        self.assertEqual(len(calls),2)
        with cashier.write(self.state) as db:
            db.execute("UPDATE card_phones SET phone_hash='new-binding',tail='9999'")
        records = self.post("boss", "sms-history", {"card": card}).json["items"]
        self.assertEqual([item["phone_tail"] for item in records], ["1234","1234"])
        self.assertEqual(self.get("boss", "history").json["items"], [])

    def test_cashier_left_assignment_is_scoped_consumed_and_reports_only_delta(self):
        order = self.sale()
        sent = self.post("till", "debit-code", order).json
        ticket = self.post(
            "till",
            "debits",
            {**order, "verified": True, "challenge": sent["challenge"], "code": self.messages[-1][1]},
        ).json["id"]
        with cashier.write(self.state) as db:
            db.execute("UPDATE staff SET active=0 WHERE username='till'")
        other = self.get("boss", "cashiers").json["items"][0]["id"]
        assign = dict(debit_id=ticket, cashier_id=other, expected=0, reason="Original cashier left")
        self.assertEqual(self.get("other", f"history?id={ticket}").json["items"], [])
        self.assertEqual(self.post("other", "assign", assign).status_code, 403)
        self.assertEqual(self.post("boss", "assign", assign).status_code, 200)
        self.assertEqual(self.post("boss", "assign", assign).status_code, 200)
        self.assertEqual(self.get("other", "requests").json["assigned"][0]["debit_id"], ticket)
        assigned = self.get("other", f"history?id={ticket}").json["items"][0]
        self.assertTrue(assigned["can_request_change"])
        self.assertEqual(assigned["sms_records"],[])
        self.assertEqual(len(self.get("boss", f"history?id={ticket}").json["items"][0]["sms_records"]),1)
        self.assertEqual(self.get("other", "history").json["items"], [])
        req = dict(
            debit_id=ticket,
            items=[dict(sku="feet", qty=2, extra=0)],
            reason="Second service performed",
            key=str(uuid.uuid4()),
        )
        first = self.post("other", "requests", req).json
        self.assertEqual(first, self.post("other", "requests", req).json)
        self.assertEqual(self.get("other", "requests").json["assigned"], [])
        review = dict(id=first["id"], decision="approve", note="Both services confirmed")
        self.assertEqual(self.post("boss", "review", review).status_code, 422)
        with patch("sms.RESEND", 0):
            sent = self.post("boss", "review-code", {"id": first["id"]}).json
        self.assertEqual(
            self.post(
                "boss", "review", {**review, "challenge": sent["challenge"], "code": self.messages[-1][1]}
            ).json["delta"],
            7990,
        )
        with self.get("boss", "history/export") as exported:
            rows = list(csv.DictReader(io.StringIO(exported.data.decode("utf-8-sig"))))
        self.assertEqual([r["实际扣款（元）"] for r in rows], ["79.90", "79.90"])
        self.assertIn("份数 +1", rows[0]["本次项目变化"])
        self.assertIn("× 2", rows[0]["更正后的完整项目（供核对）"])
        self.assertEqual(
            (rows[0]["经手收银员"], rows[0]["更正申请人"], rows[0]["批准人"]), ("till", "other", "boss")
        )
        self.assertEqual(self.get("other", "receipts/2/print").status_code, 200)
        self.assertEqual(self.get("other", "history").json["items"], [])

    def test_delta_preserves_removed_projects_and_overtime_direction(self):
        from catalog import calculate
        from ledger_reports import difference_summary

        previous, old_amount = calculate(
            [dict(sku="basic70", qty=1, extra=2), dict(sku="feet", qty=1, extra=0)]
        )
        current, new_amount = calculate(
            [dict(sku="basic70", qty=1, extra=1), dict(sku="face", qty=1, extra=0)]
        )
        self.assertEqual(new_amount - old_amount, 8010)
        result = difference_summary(previous, current)
        for expected in ("加钟次数 -1（-99.90元）", "份数 -1（-79.90元）", "份数 +1（259.90元）"):
            self.assertIn(expected, result)

    def test_concurrent_recovery_completion_creates_one_credential_no_debit(self):
        case = self.report_issue()
        self.assertEqual(self.approve(case).status_code, 200)
        barrier = threading.Barrier(2)

        def complete(_):
            form = self.form("replacement", "pin", case_id=case, pin="246810", pin_confirm="246810")
            barrier.wait()
            with cashier.write(self.state) as db:
                staff = db.execute("SELECT * FROM staff WHERE username='till'").fetchone()
                try:
                    return member_claims.submit(db, self.key, staff, form)["status"]
                except cashier.RuleError as err:
                    return err.status

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(complete, range(2)), ["active", 409])
        self.assertEqual(self.get("boss", "history").json["items"], [])
