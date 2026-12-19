import io
import json
import unittest
import uuid
from unittest.mock import patch

import cashier
import catalog
import receipt_scan
import reconcile_receipts
import receipt_reviews
import ledger_reports
import receipt_match as match
from test_manual_sales import CashierHttpCase


def line(name, mode, value=0, minutes=None, qty=1, tech="101", discount=0):
    return dict(name=name, mode=mode, minutes=minutes, due=value+discount, paid=value, qty=qty, tech=tech)


def photo(lines, /, **fields):
    return match.extract(dict(dict(document="store", bill_no="000123", room="R1", payment_label="付款店",
                                   hand_tag="A1", confidence="high", warnings=[], lines=lines,
                                   due_cents=sum(x["due"] for x in lines), total_cents=sum(x["paid"] for x in lines)), **fields))


def ticket(items, **values):
    return dict(dict(document="store", bill_no="000123", payment_label="付款店", photo_issue="clear",
                     day="2026-12-03", confidence="high", warnings=[], lines=items,
                     due_cents=sum(x["due"] for x in items), total_cents=sum(x["paid"] for x in items)), **values)


def order(items, **values):
    basket, total = catalog.calculate(items)
    return dict(dict(id=7, bill="", day=None, payment="", posted_day="2026-12-03", outside=0,
                     store="A", card_id=1, copies=1, ticket_total=total, basket=json.dumps(basket)), **values)


class FlexibleReceiptTests(unittest.TestCase):
    def test_only_resolve_supported_specs_and_never_change_order(self):
        row = order([dict(sku="model", qty=2, extra=0), dict(sku="star-ear", qty=2, extra=0)])
        items = [line("明星采耳", "排", 11990), line("明星采耳", "点", 11990),
                 line("模特ＳＰＡ９０", "排", 49990, 90), line("模特 SPA 90分钟", "选", 49990),
                 line("水果拼盘", "商品", tech="")]
        data = photo(items, local_id="7")
        result = match.evaluate(row, data)
        self.assertEqual([x["minutes"] for x in result["lines"]], [30,30,90,90,None])
        self.assertEqual(sum(x["amount"] for x in result["lines"]), 123960)
        self.assertEqual([sum(x[k] for x in result["lines"]) for k in ("queued","named","selected")], [2,1,1])
        self.assertIsNone(data["lines"][0]["minutes"])
        for bad in (dict(minutes=70), dict(minutes=True), dict(name="错误名称"), dict(qty=2), dict(paid=1)):
            with self.assertRaises(match.Difference):
                match.evaluate(row, photo([dict(items[0], **bad), *items[1:]]))
        same_price = order([dict(sku="advanced70", qty=1, extra=0)])
        with self.assertRaises(match.Difference):
            match.evaluate(same_price, photo([line("初级专业", "排", 25990, 90)]))
        with patch.dict(catalog.CATALOG, {"other": dict(catalog.CATALOG["star-ear"], sku="other", minutes=20)}):
            with self.assertRaises(match.Difference):
                match.evaluate(row, data)

    def test_card_slip_and_two_copies_do_not_duplicate_items(self):
        store = ticket([line("修脚", "点", 7990, 30), line("茶", "商品")])
        card = dict(document="card", local_id="7", lines=[line("修脚", "点", 7990, 30)])
        row = order([dict(sku="feet", qty=1, extra=0)])
        for parts in ([card, store], [store, card], [store, dict(store, lines=store["lines"][::-1])]):
            result = match.evaluate(row, match.bundle({"tickets":parts}))
            self.assertEqual(len(result["lines"]), 2)
            self.assertEqual(result["bill"], "000123")
        for part in (dict(card, local_id="9"), ticket([line("修脚","排",7990,30)]), dict(store, room="other"),
                     dict(store, total_cents=1), dict(store, photo_issue="blur"), dict(store, day="2026-12-04")):
            with self.assertRaises(match.Difference):
                match.evaluate(row, match.bundle({"tickets":[store, part]}))

    def test_distinct_tickets_match_by_line_and_keep_extras_on_the_right_ticket(self):
        a = ticket([line("初级专业", "排", 19990, 70),line("初级专业","加",9990,30)])
        b = ticket([line("初级专业","点",19990,70)],bill_no="000124")
        row = order([dict(sku="basic70",qty=2,extra=1)])
        with patch("receipt_scan.urllib.request.urlopen") as request:
            response = request.return_value.__enter__.return_value
            response.read.return_value = json.dumps({"choices":[{"message":{"content":json.dumps(
                {"tickets":[a,b]})}}]}).encode()
            result = receipt_scan.scan(bytes.fromhex("ffd8ff00"), "test")
        self.assertEqual(result["bill_no"], "")
        self.assertEqual(result["total_cents"], 49970)
        review = match.evaluate(row, result["detail"])
        self.assertEqual([(x["bill"],x["extra"]) for x in review["lines"]],[("000123",1),("000124",0)])
        self.assertIn(7, ledger_reports.search_filter("000124", reviews={7:review})[1])
        for bad in (dict(b,payment_label="other"), dict(b,day="2026-12-04"),dict(b,total_cents=1),
                    ticket([line("高级国医","点",19990,70)],bill_no="000124")):
            with self.assertRaises(match.Difference):
                match.evaluate(row, match.bundle({"tickets":[a,bad]}))
        with self.assertRaises(match.Difference):
            match.evaluate(dict(row,bill="000123"),result["detail"])

    def test_partial_cache_allows_only_the_missing_product_label_to_change(self):
        row = order([dict(sku="feet", qty=1, extra=0)])
        items = [line("修脚","排",7990,30),line("","商品",tech="")]
        old = match.evaluate(row, photo(items,warnings=["商品名"]))
        corrected = [items[0],dict(items[1],name="水果拼盘")]
        self.assertTrue(reconcile_receipts.compatible(old,match.evaluate(row,photo(corrected))))
        for field in (dict(mode="点"),dict(tech="99")):
            other = match.evaluate(row,photo([dict(items[0], **field), corrected[1]]))
            self.assertFalse(reconcile_receipts.compatible(old,other))

    def test_split_requires_same_card_complete_scope_and_ticket(self):
        row = order([dict(sku="feet", qty=1, extra=0)], copies=2, day="2026-12-03",
                    bill="000123", ticket_total=15980)
        other = dict(row,id=8)
        d = match.extract(ticket([line("修脚","点",7990,30),line("修脚","排",7990,30)]))
        result = match.evaluate_group([other,row], [d,d])
        self.assertEqual(result["ids"], [7,8])
        self.assertEqual(sum(x["amount"] for x in result["lines"]), 15980)
        for diff in (dict(card_id=2),dict(store="B"),dict(day="2026-01-01"),dict(bill="B2"),dict(ticket_total=1)):
            with self.assertRaises(match.Difference):
                match.evaluate_group([row,dict(other,**diff)], [d,d])
        with self.assertRaises(match.Difference):
            match.evaluate_group([row], [d])


class PhotoTests(unittest.TestCase):
    def test_retake_only_for_unusable_photos(self):
        items = [line("修脚", "点", 7990, 30)]
        for fields, word in [
                (dict(photo_issue="blur"), "模糊"), (dict(photo_issue="glare"), "反光"),
                (dict(photo_issue="multiple"), "多张"), (dict(photo_issue="cropped"), "拍全"),
                (dict(document="card"), "消费小票"), (dict(bill_no=""), "票头"),
                (dict(lines=[]), "明细"), (dict(total_cents=None), "合计"),
                (dict(lines=[dict(items[0], qty=None)]), "数量"),
                (dict(warnings=["商品名"]), "商品名称"), (dict(warnings=["技师"]), "对焦")]:
            with self.subTest(fields=fields):
                self.assertIn(word, match.retake_reason(photo(items, **fields)))
        self.assertFalse(match.retake_reason(photo(items, photo_issue="clear", total_cents=1)))
        self.assertFalse(match.retake_reason(photo(items)))
        with self.assertRaisesRegex(match.Difference, "模糊"):
            match.evaluate({}, photo(items, photo_issue="blur", warnings=["商品名"]))

    def test_provider_failure_is_not_a_bad_photo(self):
        with patch("receipt_scan.urllib.request.urlopen") as request:
            response = request.return_value.__enter__.return_value
            response.read.return_value = b"invalid json"
            with self.assertRaises(catalog.RuleError) as error:
                receipt_scan.scan(bytes.fromhex("ffd8ff00"), "synthetic-key")
            self.assertEqual(error.exception.status, 503)
            response.read.return_value = json.dumps({"choices":[{"message":{"content":json.dumps(
                dict(document="unclear", photo_issue="glare", lines=[], confidence="low"))}}]}).encode()
            result = receipt_scan.scan(bytes.fromhex("ffd8ff00"), "synthetic-key")
            self.assertIn("反光", match.retake_reason(result["detail"]))

    def test_clocks_products_and_charges_must_agree(self):
        basket, _ = catalog.calculate([dict(sku="advanced70",qty=2,extra=1)])
        items = [line("高级国医","排",25990,70),line("高级国医","选",25990,70,tech="102"),
                 line("高级国医","加",12990,30,tech="102"),line("果盘","商品",qty=2,tech="",discount=3000)]
        found = match.project(basket, photo(items))
        self.assertEqual((found[0]["queued"],found[1]["selected"],found[1]["extra"]),(1,1,1))
        self.assertEqual((found[2]["quantity"],found[2]["waived"]),(2,3000))
        for changed in (dict(name="初级专业"),dict(minutes=90),dict(qty=2),dict(mode="未知")):
            with self.assertRaises(match.Difference):
                match.project(basket,photo([dict(items[0], **changed), *items[1:]]))
        for data in (photo(items,document="card"),photo(items,confidence="low"),photo(items,total_cents=1),
                     photo(items,due_cents=1),photo(items,warnings=["单号"]),photo(items+[line("茶","商品",qty=True)])):
            with self.assertRaises(match.Difference):
                match.project(basket,data)
        with self.assertRaises(match.Difference):
            match.project([dict(basket[0], named_qty=2)],photo(items))

    def test_custom_no_minutes_never_infers_duration(self):
        basket, _ = catalog.calculate([dict(sku="custom-price", qty=1,extra=0,description="合成服务",kind="service",amount_fen=5900)])
        items = [line("合成服务","点",5900),line("","商品",qty=2,tech="",discount=3000)]
        row = dict(id=1,basket=json.dumps(basket),bill="",payment="",day=None,outside=1000)
        result = match.evaluate(row, photo(items,confidence="medium",warnings=["商品名"]))
        self.assertTrue(result["partial"])
        self.assertEqual(result["lines"][0]["named"],1)
        self.assertIsNone(result["lines"][0]["minutes"])
        self.assertEqual(result["lines"][1]["name"],"未辨认产品")
        self.assertEqual(result["outside"],1000)
        for wrong in (dict(bill="0123"),dict(local_id="2"),dict(payment_label="other")):
            data = photo(items)
            if "bill" in wrong:
                data.update(wrong)
                current = dict(row,bill="9999")
            else:
                data.update(local_id=wrong.get("local_id",""))
                current = dict(row,payment="not-on-ticket") if "payment_label" in wrong else row
            with self.assertRaises(match.Difference):
                match.evaluate(current,data)


class UploadTests(CashierHttpCase):
    def upload(self, user, order, detail, image=b"\x89PNG\r\n\x1a\ntest"):
        client, csrf = self.users[user]
        with patch("receipt_storage.upload") as storage, patch("receipt_scan.scan") as scan:
            if isinstance(detail, Exception):
                scan.side_effect = detail
            else:
                scan.return_value = {"detail":detail, "bill_no":"000123", "total_cents":7990}
            res = client.post("/card/api/receipts/scan",base_url=self.origin,
                              data=dict(key=order,receipt=(io.BytesIO(image),"ticket.png")),
                              headers={"Origin":self.origin,"X-Card-CSRF":csrf})
            if res.status_code!=200 or res.json.get("retained"):
                storage.assert_not_called()
            return res

    def test_first_blurred_photo_and_unavailable_service(self):
        key = str(uuid.uuid4())
        res = self.upload("till", key, photo([], photo_issue="blur"))
        self.assertEqual(res.status_code, 200)
        self.assertIn("模糊", res.json["retake_reason"])
        self.assertNotIn("total_cents", res.json)
        self.assertNotIn("bill_no", res.json)
        self.assertIn("image_url", res.json)
        unavailable = catalog.RuleError("Unavailable", 503)
        for target in (key, str(uuid.uuid4())):
            res = self.upload("till", target, unavailable)
            self.assertTrue(res.json["unavailable"])
            self.assertNotIn("retake_reason", res.json)
            self.assertEqual(res.json.get("retained", False), target == key)
        self.assertEqual(self.get("boss","history").json["items"], [])

    def test_upload_before_post_and_after_post_uses_one_safe_projection(self):
        key=str(uuid.uuid4())
        body=dict(key=key,card="000010002",items=[dict(sku="feet",qty=1,extra=0)],before=60000,
                  funding="principal",expected_total=7990,verified=True,reason="Synthetic slip",
                  ticket=dict(store="Test store",number="000123"),evidence_type="signed_receipt",evidence_ref="000123")
        lines=[line("修脚","点",7990,30),line("果盘","商品",qty=2,tech="")]
        detail=photo(lines)
        self.assertEqual(self.upload("till",key,detail).status_code,200)
        self.assertEqual(self.get("boss","history").json["items"],[])
        self.assertEqual(self.upload("other",key,detail).status_code,404)
        debit=self.post("till","manual-debits",body)
        self.assertEqual(debit.status_code,200,debit.json)
        self.assertEqual(self.get("other","history").json["items"],[])
        report=self.get("boss","history").json
        item=report["items"][0]
        self.assertTrue(item["reviewed"])
        blurred = photo(lines, photo_issue="cropped")
        res = self.upload("till",key,blurred,bytes.fromhex("ffd8ff01"))
        self.assertTrue(res.json["retained"])
        self.assertIn("拍全", res.json["retake_reason"])
        self.assertEqual(self.get("boss","history").json["items"][0]["receipt_review"],item["receipt_review"])
        self.assertEqual(item["receipt_review"]["room"],"R1")
        printed=self.get("till","receipts/1/print").get_data(as_text=True)
        self.assertIn("点钟 1 份",printed)
        self.assertIn("果盘",printed)
        self.assertNotIn("钟类未记录",printed)
        self.assertEqual(report["consumption"]["totals"]["named"],1)
        self.assertEqual(report["consumption"]["totals"]["products"],2)
        self.assertEqual(self.get("boss","history?receipt=unreviewed").json["items"],[])
        self.assertEqual(self.get("boss","history?store=name:付款店").json["summary"]["count"],1)
        self.assertEqual(self.get("boss","history?store=missing").json["summary"]["count"],0)
        self.assertEqual(self.get("boss","admin/handover").json["stores"][0]["payment"],"付款店")
        for url in ("history/export","history/items/export"):
            res=self.get("till",url)
            self.addCleanup(res.close)
            self.assertIn("付款店",res.get_data(as_text=True))
        self.assertEqual(self.upload("other",key,detail).status_code,404)
        response=self.upload("till",key,photo([line("洗脸","点",7990,30)]),b"\x89PNG\r\n\x1a\nnew")
        self.assertFalse(response.json["matched"])
        self.assertNotIn("retake_reason",response.json)
        record=self.get("boss","history?receipt=unreviewed").json["items"][0]
        self.assertIn("项目",record["receipt_issue"])
        self.assertNotIn("receipt_review",record)
        response=self.upload("till",key,detail,b"\x89PNG\r\n\x1a\nright")
        self.assertTrue(response.json["matched"])
        with cashier.read(self.state) as db:
            self.assertEqual(tuple(db.execute("select count(*),sum(amount) from debits").fetchone()),(1,7990))
            self.assertNotIn("named_qty",json.loads(db.execute("select lines from debits").fetchone()[0])[0])
            self.assertEqual(db.execute("select count(*) from receipt_checks").fetchone()[0],0)

    def test_recheck_reads_only_current_photo_and_preserves_stronger_result(self):
        key = str(uuid.uuid4())
        body = dict(key=key, card="000010002", items=[dict(sku="feet",qty=1,extra=0)], before=60000,
                    funding="principal", expected_total=7990, verified=True, reason="Synthetic slip",
                    ticket=dict(store="Test store",number="000123"), evidence_type="signed_receipt", evidence_ref="000123")
        self.upload("till", key, photo([], photo_issue="blur"))
        self.assertEqual(self.post("till", "manual-debits", body).status_code, 200)
        detail = photo([line("修脚", "排", 7990)])
        with patch("reconcile_receipts.image",return_value=b"sample") as source, patch(
                "receipt_scan.scan",return_value={"detail":detail}) as scan:
            self.assertEqual(reconcile_receipts.run(self.state,refresh=True)["improved"], 1)
            self.assertEqual(source.call_args.args[1]["request_key"],key)
            self.assertFalse(self.get("boss","history").json["items"][0]["reviewed"])
            self.assertEqual(reconcile_receipts.run(self.state,apply=True,refresh=True)["improved"], 1)
            self.assertEqual(reconcile_receipts.run(self.state,apply=True,refresh=True)["matched"], 1)
            self.assertEqual(scan.call_count,2)
        self.assertTrue(self.get("boss","history").json["items"][0]["reviewed"])
        with cashier.read(self.state) as db:
            self.assertEqual(tuple(db.execute("SELECT count(*),sum(amount) FROM debits").fetchone()), (1,7990))
            self.assertIsNotNone(receipt_reviews.check_token(db,1))
