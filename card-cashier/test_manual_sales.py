import concurrent.futures
import csv
import io
import json
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import cashier
import manual_sales
import member_profile
import phonebook
from catalog import CATALOG
from test_member_profile import open_fixture
from webapp import create_app


def seed_legacy_sale(db, key, staff_id, body):
    card, uid, fingerprint, amount, lines = cashier.sale_details(db, key, staff_id, body)
    db.execute("INSERT INTO manual_sales(order_key,card_id,requester,created,fingerprint,lines,amount,"
               "before_amount,evidence_type,evidence_ref) VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(order_key) DO NOTHING",
               ("manual-"+uid,card["id"],staff_id,cashier.now(),fingerprint,json.dumps(lines,ensure_ascii=False),
                amount,body["before"],body["evidence_type"],body["evidence_ref"]))


class CashierHttpCase(unittest.TestCase):
    origin = "https://store.test"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        batch, self.key = open_fixture(self.state)
        with cashier.write(self.state) as db:
            member_profile.attach(db, self.key, batch)
        self.messages = []
        self.app = create_app(self.state, self.origin, sms_sender=lambda *args: self.messages.append(args))
        self.users = {}
        for name, role in (("till","cashier"),("boss","admin"),("other","cashier")):
            cashier.add_staff(self.state, name, "synthetic-credential", role)
            client = self.app.test_client()
            result = client.post("/card/api/login", base_url=self.origin, headers={"Origin":self.origin},
                                 json={"username":name,"password":"synthetic-credential"})
            self.users[name] = (client, result.json["csrf"])
        self.body = {"card":"000010002","key":str(uuid.uuid4()),"before":60000,"expected_total":37970,
                     "items":[{"sku":"feet","qty":1,"extra":0},{"sku":"basic70","qty":1,"extra":1}],
                     "evidence_type":"topup","evidence_ref":"Synthetic original slip 37","no_phone":True}

    def post(self, who, path, body):
        client, token = self.users[who]
        return client.post("/card/api/"+path, json=body, base_url=self.origin,
                           headers={"Origin":self.origin,"X-Card-CSRF":token})

    def get(self, who, path):
        return self.users[who][0].get("/card/api/"+path, base_url=self.origin)


class ManualSaleTests(CashierHttpCase):
    def request(self, **overrides):
        body = {**self.body, **overrides}
        with cashier.write(self.state) as db:
            seed_legacy_sale(db,self.key,db.execute("SELECT id FROM staff WHERE username='till'").fetchone()[0],body)
        res = self.post("till","manual-sales",body)
        self.assertEqual(res.status_code,200,res.json)
        return res.json["id"]

    def decide(self, request_id, action="approve", who="boss", **extra):
        return self.post(who,"manual-sales/decision",{"id":request_id,"decision":action,
                         "verified":True,"note":"Original receipt inspected",**extra})

    def test_application_eligibility_scope_and_single_posted_receipt(self):
        self.assertEqual(self.post("till","manual-sales",self.body).status_code,409)
        for override in ({"card":"000010001"},{"no_phone":False},{"evidence_type":"phone_tail"},
                         {"evidence_ref":""},{"expected_total":1},{"before":60001}):
            self.assertGreaterEqual(self.post("till","manual-sales",{**self.body,**override}).status_code,400)
        self.assertEqual(self.post("boss","manual-sales",self.body).status_code,403)
        req = self.request()
        self.assertEqual(self.request(),req)
        self.assertEqual(self.post("till","manual-sales",{**self.body,"evidence_ref":"Different slip"}).status_code,409)
        self.assertEqual(self.post("other","manual-sales",{**self.body,"key":str(uuid.uuid4())}).status_code,409)
        self.assertEqual(self.get("other","manual-sales").json["items"],[])
        self.assertEqual(self.get("till","history").json["items"],[])
        self.assertEqual(self.get("boss","receipts/1/print").status_code,404)
        self.assertEqual(self.decide(req,who="till").status_code,403)
        self.assertEqual(self.decide(req,"withdraw","other").status_code,404)
        self.assertEqual(self.decide(req,verified=False).status_code,400)
        self.assertEqual(self.decide(req,note="").status_code,400)
        first = self.decide(req)
        self.assertEqual(first.status_code,200,first.json)
        self.assertEqual(self.decide(req).json,first.json)
        self.assertEqual(self.messages,[])
        receipt_id = first.json["receipt_id"]
        for who in ("till","boss"):
            row = self.get(who,"history").json["items"][0]
            self.assertEqual((row["id"],row["manual_id"],row["staff"],row["approver"],row["amount"],row["after"]),
                             (receipt_id,req,"till","boss",37970,22030))
            page = self.get(who,f"receipts/{receipt_id}/print").get_data(as_text=True)
            for label in ("消费小票","人工核验","boss","379.70","220.30","修脚","加钟 1 次"):
                self.assertIn(label,page)
            self.assertNotIn("Synthetic original slip",page)
        self.assertEqual(self.get("other",f"receipts/{receipt_id}/print").status_code,404)
        self.assertEqual(self.app.test_client().get("/card/api/history/export",base_url=self.origin).status_code,401)
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM debits").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM card_phones").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sms_challenges").fetchone()[0],0)
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE manual_sales SET note='changed'")

    def test_reject_withdraw_and_changed_facts_never_charge(self):
        req = self.request()
        self.assertEqual(self.decide(req,"reject").json["status"],"rejected")
        req = self.request(key=str(uuid.uuid4()))
        self.assertEqual(self.decide(req,"withdraw","till").json["status"],"withdrawn")
        self.assertEqual(self.decide(req).status_code,409)
        req = self.request(key=str(uuid.uuid4()))
        with patch.dict(CATALOG["feet"],price=1):
            self.assertEqual(self.decide(req).json["status"],"stale")
        req = self.request(key=str(uuid.uuid4()))
        with patch("cashier.balance",return_value=59999):
            self.assertEqual(self.decide(req).json["status"],"stale")
        req = self.request(key=str(uuid.uuid4()))
        with cashier.write(self.state) as db:
            phonebook.bind(db,self.key,[{"number":"000010002","phone":"13911111234"}],cashier.card_hash)
        self.assertEqual(self.decide(req).json["status"],"stale")
        self.assertEqual(self.get("till","history").json["items"],[])
        self.assertEqual(self.get("boss","manual-sales?pending=1").json["items"],[])

    def test_record_and_application_links_respect_exact_ids_and_roles(self):
        req = self.request()
        self.assertEqual(self.get("till", "pending-counts").json, {"claims":0, "manual":1, "requests":0})
        self.assertEqual(self.get("boss", "pending-counts").json, {"claims":0, "manual":1, "requests":0})
        self.assertEqual(self.get("other", "pending-counts").json, {"claims":0, "manual":0, "requests":0})
        self.decide(req)
        self.assertEqual(self.get("boss", "pending-counts").json, {"claims":0, "manual":0, "requests":0})
        for who in ("till", "boss"):
            self.assertEqual(self.get(who, "history?recent=1").json["items"][0]["manual_id"], req)
            self.assertEqual(self.get(who, "history?q=0002").json["items"][0]["id"], 1)
            self.assertEqual(self.get(who, "history?id=0002").json["items"], [])
            self.assertNotIn("379.70", self.get(who, "history/print?id=0002").get_data(as_text=True))
            with self.get(who, "history/export?id=0002") as exported:
                self.assertNotIn("379.70", exported.get_data(as_text=True))
            self.assertEqual(self.get(who, f"manual-sales?id={req}").json["items"][0]["receipt_id"], 1)
        for path in ["history?recent=1", "history?id=1", f"manual-sales?id={req}"]:
            self.assertEqual(self.get("other", path).json["items"], [])
        self.assertEqual(self.get("till", "manual-sales?id=invalid").status_code, 400)

    def test_change_submission_replay_withdrawal_and_new_application(self):
        debit = self.decide(self.request()).json["receipt_id"]
        body = dict(debit_id=debit, items=[], reason="核对原单", base_revision=0, key=str(uuid.uuid4()))
        first = self.post("till", "requests", body).json
        self.assertEqual(self.get("boss", "pending-counts").json, {"claims":0, "manual":0, "requests":1})
        self.assertEqual(self.get("other", "pending-counts").json, {"claims":0, "manual":0, "requests":0})
        req = first["id"]
        self.assertEqual(self.post("till", "requests", body).json, first)
        self.assertEqual(self.post("till", "requests", {**body,"reason":"另一原因"}).status_code, 409)
        self.assertEqual(self.get("other", f"requests?id={req}").json["items"], [])
        self.assertEqual(self.post("other", "requests/withdraw", {"id":req}).status_code, 404)
        self.assertEqual(self.post("boss", "requests/withdraw", {"id":req}).status_code, 403)
        self.assertEqual(self.get("boss", f"requests?id={req}").json["items"][0]["sms_ready"], False)
        for _ in range(2):
            self.assertEqual(self.post("till", "requests/withdraw", {"id":req}).json["status"], "withdrawn")
        self.assertEqual(self.post("till", "requests", body).json, {"id":req,"status":"withdrawn"})
        self.assertEqual(self.get("till", f"requests?id={req}").json["items"][0]["status"], "withdrawn")
        self.assertEqual(self.get("boss", "requests?pending=1").json["items"], [])
        self.assertEqual(self.post("boss", "review", dict(id=req,decision="record",note="已核查")).status_code, 409)
        record = self.get("till", f"history?id={debit}").json["items"][0]
        self.assertEqual((record["last_request_id"],record["pending_request_id"],record["after"]), (req,None,22030))
        next_req = self.post("till", "requests", {**body, "key":str(uuid.uuid4())}).json["id"]
        self.assertNotEqual(next_req, req)
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit WHERE action='change_withdrawn'").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM debits").fetchone()[0],1)

    def test_withdraw_and_review_serialize_for_a_legacy_application(self):
        debit = self.decide(self.request()).json["receipt_id"]
        req = self.post("till", "requests", dict(debit_id=debit,items=[],reason="核查原单")).json["id"]
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            withdraw = pool.submit(self.post, "till", "requests/withdraw", {"id":req})
            review = pool.submit(self.post, "boss", "review", dict(id=req,decision="record",note="原单核查"))
            self.assertEqual(sorted([withdraw.result().status_code, review.result().status_code]), [200,409])
        result = self.get("boss", f"requests?id={req}").json["items"][0]
        self.assertIn(result["status"], {"withdrawn", "recorded"})
        self.assertEqual(self.get("till", "history").json["items"][0]["after"], 22030)

    def test_concurrent_approval_posts_once(self):
        req = self.request()
        actor = {"id":2,"role":"admin"}
        def approve(_):
            with cashier.write(self.state) as db:
                return manual_sales.decision(db,actor,{"id":req,"decision":"approve","verified":True,"note":"Checked receipt"})
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            first,second = pool.map(approve,range(2))
        self.assertEqual(first,second)
        with cashier.read(self.state) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM debits").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit WHERE action='manual_sale_approved'").fetchone()[0],1)

    def test_existing_sms_debit_survives_repeat_upgrade_and_can_be_printed(self):
        with patch("sms.secrets.randbelow",return_value=654321):
            body = {k:self.body[k] for k in ("before","items","key")}
            body["card"] = "000010001"
            challenge = self.post("till","debit-code",body).json["challenge"]
            receipt = self.post("till","debits",{**body,"verified":True,"code":"654321","challenge":challenge}).json
        with cashier.write(self.state) as db:
            db.execute("DROP TRIGGER debit_requires_member_proof")
            db.execute("DROP TABLE manual_sales")
            db.execute("""CREATE TRIGGER debit_requires_sms BEFORE INSERT ON debits BEGIN
                SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM sms_challenges WHERE debit_key=NEW.request_key
                AND status='used') THEN RAISE(ABORT,'SMS required') END; END""")
        cashier.initialize(self.state)
        cashier.initialize(self.state)
        with cashier.write(self.state) as db:
            card = db.execute("SELECT * FROM cards WHERE id=1").fetchone()
            self.assertEqual(cashier.balance(db,1),22030)
            with self.assertRaisesRegex(sqlite3.IntegrityError,"SMS"):
                cashier.record(db,card,1,str(uuid.uuid4()),"no-confirmation",100,[])
        page=self.get("till",f"receipts/{receipt['id']}/print").get_data(as_text=True)
        self.assertIn("短信验证",page)
        self.assertIn("379.70",page)

    def test_full_filtered_export_and_print_with_role_scope(self):
        with patch.dict(CATALOG["feet"],price=100):
            for i in range(33):
                req=self.request(key=str(uuid.uuid4()),items=[{"sku":"feet","qty":1,"extra":0}],
                                 before=60000-i*100,expected_total=100)
                self.assertEqual(self.decide(req).json["status"],"approved")
        self.assertEqual(len(self.get("till","history").json["items"]),30)
        self.assertEqual([r["id"] for r in self.get("till","history?recent=1").json["items"]], [33,32,31,30,29])
        for who,q,count in (("boss","",33),("till","0002",33),("till","11",1),("till","9999",0),("other","",0)):
            response=self.get(who,"history/export?q="+q)
            try:
                self.assertEqual(response.status_code,200)
                self.assertIn("attachment",response.headers["Content-Disposition"])
                rows=list(csv.DictReader(io.StringIO(response.get_data().decode("utf-8-sig"))))
            finally:
                response.close()
            self.assertEqual(len(rows),count)
            html=self.get(who,"history/print?q="+q).get_data(as_text=True)
            self.assertIn(f"共 {count} 笔",html)
            if rows:
                self.assertEqual(rows[0]["实际扣款（元）"],"1.00")
                self.assertEqual(rows[0]["卡尾号"],"尾号 0002")
                self.assertEqual(rows[0]["批准人"],"boss")
                self.assertNotIn("手机号",rows[0])
        self.assertEqual(self.get("boss","history/export?q=invalid").status_code,400)
