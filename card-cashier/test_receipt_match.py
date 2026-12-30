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


class ReceiptEntryTests(unittest.TestCase):
    def setUp(self):
        self.base = dict(sku="model", qty=2, extra=4)
        self.extra = dict(sku="custom-price", qty=1, extra=0, description="加钟", kind="service", amount_fen=19990)
        self.row = order([self.base, self.extra], amount=197600, outside=2330)
        self.lines = [line("模特SPA", "排", 49990, 90), line("模特SPA", "排", 49990, 90, tech="102"),
                      line("模特SPA", "加", 99950, 90, qty=5, tech="102"), line("大麦茶", "商品", tech="")]
        self.data = match.parse_payload(ticket(self.lines, payments=[
            dict(label="手码支付", amount_cents=2330), dict(label="郑州2店", amount_cents=197600)]))

    def test_custom_extra_is_reported_and_only_normalized_for_statistics(self):
        before = json.dumps([self.row, self.data])
        review = match.evaluate_group([self.row], [self.data])
        self.assertIn("小票加钟 5 次", review["entry_notice"])
        self.assertIn("4 次加钟和 1 条自定义", review["entry_notice"])
        self.assertEqual(sum(x["queued"] for x in review["lines"]), 2)
        self.assertEqual(sum(x["extra"] for x in review["lines"]), 5)
        self.assertEqual(sum(x["amount"] for x in review["lines"]), 199930)
        self.assertEqual([x["name"] for x in review["lines"] if x["kind"] == "product"], ["大麦茶"])
        self.assertEqual(json.dumps([self.row, self.data]), before)

    def test_only_use_validated_historical_outside_once(self):
        review = dict(ids=[self.row["id"]], outside=2330)
        row = dict(self.row, outside=0)
        historical = match.build_insight(row, self.data, matched=True, review=review)
        self.assertEqual(historical["reviewed_extra"], 2330)
        self.assertFalse(historical["funding_issue"])
        for changes in (dict(current=False), dict(matched=False), dict(review=dict(review, ids=[7, 8]))):
            options = dict(dict(matched=True, review=review), **changes)
            self.assertEqual(match.build_insight(row, self.data, **options)["reviewed_extra"], 0)
        automatic = match.build_insight(self.row, self.data, matched=True, review=dict(review, automatic=True))
        self.assertEqual(automatic["reviewed_extra"], 0)
        self.assertFalse(automatic["funding_issue"])

    def test_reclassification_needs_unique_catalog_and_ticket_evidence(self):
        for bad in (dict(description="加项"), dict(kind="product", units=1)):
            with self.subTest(bad=bad), self.assertRaises(match.Difference):
                match.evaluate(order([self.base, dict(self.extra, **bad)], amount=197600, outside=2330), self.data)
        for bad in (dict(tech="999"), dict(qty=4), dict(name="SPA")):
            with self.subTest(bad=bad), self.assertRaises(match.Difference):
                match.evaluate(self.row, photo([*self.lines[:2], dict(self.lines[2], **bad)]))
        for bad in (dict(copies=2), dict(ticket_total=199931), dict(amount=None)):
            with self.subTest(bad=bad), self.assertRaises(match.Difference):
                match.evaluate(dict(self.row, **bad), self.data)
        for bad in (dict(high=False), dict(preview=True), dict(card_paid=197599)):
            with self.subTest(bad=bad), self.assertRaises(match.Difference):
                match.evaluate(self.row, dict(self.data, **bad))
        other = dict(sku="spa70", qty=1, extra=0)
        with self.assertRaises(match.Difference):
            match.evaluate(order([self.base, self.extra, other], amount=237920),
                           photo([*self.lines, line("SPA", "排", 37990, 70)]))

    def test_different_payment_split_and_unrecorded_scan_stay_pending(self):
        wrong = dict(self.row, outside=2331, amount=197599)
        with self.assertRaisesRegex(match.Difference, "小票扫码 23.30 元，收银登记另收 23.31 元"):
            match.evaluate(wrong, self.data)
        self.assertIn("另收金额不一致", match.build_insight(wrong, self.data)["funding_issue"])
        self.assertFalse(match.build_insight(self.row, self.data)["funding_issue"])
        data = match.parse_payload(ticket([line("高级国医", "排", 24000, 90, discount=5990)], payments=[
            dict(label="对公POS机扫码", amount_cents=5800), dict(label="郑州2店", amount_cents=18200),
            dict(label="折免", amount_cents=5990), dict(label="餐券折免", amount_cents=7000)]))
        with self.assertRaisesRegex(match.Difference, "小票扫码 58.00 元，收银登记另收 0.00 元"):
            match.evaluate(order([dict(self.extra, description="国医", amount_fen=18200)], amount=18200), data)

    def test_detail_mismatch_shows_both_values_even_if_total_matches(self):
        row = order([dict(sku="star-ear", qty=1, extra=0)], amount=11990)
        with self.assertRaisesRegex(match.Difference, "明星采耳.*119 分钟.*收银录入.*明星采耳.*30 分钟"):
            match.evaluate(row, photo([line("明星采耳", "排", 11990, 119)]))
        with self.assertRaisesRegex(match.Difference, "数量.*小票 2 份，收银录入 1 份"):
            match.evaluate(row, photo([line("明星采耳", "排", 11990, 30, qty=2)]))
        basket = json.loads(row["basket"])
        basket[0].update(named_qty=1, selected_qty=0)
        with self.assertRaisesRegex(match.Difference, "点钟.*小票 0 份，收银录入 1 份"):
            match.evaluate(dict(row, basket=json.dumps(basket)), photo([line("明星采耳", "排", 11990, 30)]))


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


class SeparatedPapersTests(unittest.TestCase):
    def pair_raw(self):
        store = dict(document="store", preview=False, bill_no="944042", local_id="", tail="", card_paid_cents=None,
                     hand_tag="6009,", room="备用10", day="2026-12-21", payment_label="",
                     payments=[dict(label="郑州2店", amount_cents=51980)], technician="616/686",
                     due_cents=51980, total_cents=51980,
                     lines=[dict(name="高级国医", minutes=70, tech="616", mode="排", qty=1, due=25990, paid=25990),
                            dict(name="高级国医", minutes=70, tech="686", mode="排", qty=1, due=25990, paid=25990),
                            dict(name="菊花茶", minutes=None, tech="", mode="未知", qty=2, due=0, paid=0)],
                     confidence="high", warnings=[], photo_issue="clear")
        card = dict(document="card", local_id="35", bill_no="944042", tail="8499", card_paid_cents=51980,
                    payment_label="青春里", hand_tag="6009", room="808", technician="616+686",
                    day="2026-12-21", preview=False, lines=[], payments=[], due_cents=None, total_cents=None)
        return store, card

    def test_store_and_card_bridge_fields_and_insight(self):
        store_raw, card_raw = self.pair_raw()
        raw = {"tickets": [store_raw, card_raw], "photo_issue": "clear", "confidence": "high", "warnings": []}
        with patch("receipt_scan.urllib.request.urlopen") as request:
            response = request.return_value.__enter__.return_value
            response.read.return_value = json.dumps({"choices": [{"message": {"content": json.dumps(raw)}}]}).encode()
            scan = receipt_scan.scan(bytes.fromhex("ffd8ff00"), "test")
        detail = scan["detail"]
        self.assertEqual(scan["bill_no"], "944042")
        self.assertEqual(scan["hand_tag"], "6009")
        self.assertEqual(scan["payment_label"], "青春里")
        self.assertEqual(scan["technician"], "616/686")
        self.assertEqual(detail["local_id"], "35")
        self.assertEqual(detail["bill"], "944042")
        self.assertEqual(detail["room"], "备用10")
        self.assertEqual(detail["payment"], "青春里")
        self.assertEqual(len(detail["papers"]), 2)
        kinds = sorted(p["kind"] for p in detail["papers"])
        self.assertEqual(kinds, ["card", "store"])
        card_paper = next(p for p in detail["papers"] if p["kind"] == "card")
        store_paper = next(p for p in detail["papers"] if p["kind"] == "store")
        self.assertEqual(card_paper["lines"], [])
        self.assertEqual(card_paper["technicians"], ["616", "686"])
        self.assertEqual(store_paper["lines"][2]["mode"], "商品")
        self.assertEqual(store_paper["tenders"], [dict(label="郑州2店", amount=51980)])

        basket, total = catalog.calculate([dict(sku="advanced70", qty=2, extra=0)])
        self.assertEqual(total, 51980)
        row = dict(id=35, bill="944042", day="2026-12-21", business_day="2026-12-21", payment="青春里",
                   posted_day="2026-12-21", outside=0, ticket_total=total, basket=json.dumps(basket),
                   amount=total, supplements=0, refund_amount=0, row_tail="8499", m_hand="6009",
                   m_room="808", m_tech="616+686")
        review = match.evaluate(row, detail)
        self.assertEqual(review["bill"], "944042")
        self.assertEqual(len(review["lines"]), 3)
        self.assertEqual(receipt_reviews.complete(review), True)

        insight = match.build_insight(row, detail, matched=True)
        self.assertTrue(insight["auto_matched"])
        by_label = {f["label"]: f for f in insight["fields"]}
        for label in ("结账单号", "收银单号", "卡尾号", "手牌", "技师", "付款门店", "消费日期", "消费小票卡扣"):
            self.assertEqual(by_label[label]["status"], "match", (label, by_label[label]))
        self.assertEqual(by_label["房间"]["status"], "diff")
        self.assertIn("备用10", by_label["房间"]["ticket"])
        self.assertIn("808", by_label["房间"]["ticket"])
        self.assertIn("房间", by_label["房间"]["note"])
        self.assertEqual(by_label["技师"]["ticket"], "616/686")

    def test_legacy_local_id_leak_card_tail_and_multi_tender_totals(self):
        items = [line("修脚", "点", 7990, 30)]
        row = order([dict(sku="feet", qty=1, extra=0)], bill="000123", day="2026-12-03")
        legacy = photo(items, local_id="000123")
        self.assertEqual(match.evaluate(row, legacy)["bill"], "000123")
        with self.assertRaises(match.Difference):
            match.evaluate(dict(row, row_tail="1111"), dict(photo(items), card_tail="2222"))

        store = dict(document="store", preview=False, bill_no="944550", hand_tag="8027、333", room="803",
                     day="2026-12-22", payment_label="", payments=[dict(label="扫码支付", amount_cents=15590),
                     dict(label="郑州2店", amount_cents=34400)], due_cents=269530, total_cents=269530,
                     lines=[dict(name="足疗一", minutes=60, tech="208", mode="点", qty=1, due=100000, paid=100000),
                            dict(name="足疗二", minutes=90, tech="688", mode="排", qty=1, due=108930, paid=108930)],
                     confidence="high", warnings=[], photo_issue="clear")
        card = dict(document="card", local_id="36", bill_no="944550", tail="8499", card_paid_cents=64200,
                    payment_label="青春里", hand_tag="8027+333", room="803", technician="", day="2026-12-22")
        detail = match.parse_payload({"tickets": [store, card], "photo_issue": "clear", "warnings": []})
        self.assertEqual(detail["payment"], "青春里")
        store_only = match.parse_payload({"tickets": [store], "photo_issue": "clear", "warnings": []})
        self.assertEqual(store_only["payment"], "")
        with self.assertRaises(match.Difference):
            match.project([], store_only)
        insight = match.build_insight(dict(id=36, amount=64200, supplements=0, refund_amount=0, row_tail="8499",
                                           basket="[]", outside=0), detail, matched=False, issue="项目名称不符")
        sp = next(p for p in insight["papers"] if p["kind"] == "store")
        self.assertTrue(sp["total_discrepancy"])
        self.assertEqual(sp["line_paid_sum"], 208930)
        self.assertIn("2089.30", sp["total_note"])
        self.assertEqual(len(sp["tenders"]), 2)
        cp = next(p for p in insight["papers"] if p["kind"] == "card")
        self.assertEqual(cp["local_id"], "36")
        self.assertEqual(cp["lines"], [])
        self.assertEqual({f["label"]: f["status"] for f in insight["fields"]}["消费小票卡扣"], "match")

    def test_preview_and_card_only_never_invent_store_lines(self):
        store = dict(document="store", preview=True, bill_no="0", hand_tag="8012", room="601", day="2026-12-21",
                     lines=[dict(name="初级专业", minutes=70, tech="616", mode="选", qty=1, due=19990, paid=19990)],
                     due_cents=19990, total_cents=19990, confidence="high", warnings=[])
        detail = match.parse_payload({"tickets": [store], "photo_issue": "clear", "warnings": []})
        self.assertTrue(detail["preview"])
        self.assertIn("预览单", match.retake_reason(detail))
        self.assertIn("正式门店结账单", match.retake_reason(detail))
        with self.assertRaises(match.Difference):
            match.evaluate(order([dict(sku="basic70", qty=1, extra=0)], day="2026-12-21"), detail)
        insight = match.build_insight(dict(id=26, amount=19990, basket="[]"), detail, matched=False)
        self.assertIn("预览单", insight["note"])
        self.assertEqual(insight["papers"][0]["lines"][0]["name"], "初级专业")

        card = dict(document="card", local_id="40", bill_no="", tail="6914", card_paid_cents=11990,
                    payment_label="青春里", day="2026-12-21")
        card_detail = match.parse_payload({"tickets": [card], "photo_issue": "clear"})
        self.assertEqual(card_detail["document"], "card")
        self.assertIn("消费小票", match.retake_reason(card_detail))
        c_insight = match.build_insight(dict(id=40, amount=11990, basket="[]"), card_detail)
        self.assertEqual(len(c_insight["papers"]), 1)
        self.assertEqual(c_insight["papers"][0]["lines"], [])
        self.assertIn("消费小票", c_insight["note"])

    def test_tag_list_split_and_medium_confidence_high_flag(self):
        self.assertEqual(match.ordered_tags(["8027、333"]), ["8027", "333"])
        self.assertEqual(match.tag_key(["8027、333"]), match.tag_key("333+8027"))
        detail = match.extract({"document": "store", "bill_no": "944042", "hand_tag": "6009,",
                                "confidence": "medium", "warnings": [], "photo_issue": "clear"})
        self.assertTrue(detail["high"])
        self.assertEqual(detail["hand_tag"], "6009")
        flagged = match.extract({"document": "store", "bill_no": "944042", "hand_tag": "6009",
                                 "confidence": "medium", "warnings": ["合计"], "photo_issue": "clear"})
        self.assertFalse(flagged["high"])

    def test_tickets_inherit_top_level_confidence_and_warnings(self):
        store = {"document": "store", "bill_no": "944042", "hand_tag": "6009", "room": "备用10",
                 "day": "2026-12-21", "due_cents": 73980, "total_cents": 73980, "preview": False,
                 "payments": [{"label": "郑州2店", "amount_cents": 73980}],
                 "lines": [{"name": "明星足疗", "minutes": 90, "tech": "616", "mode": "排", "qty": 1,
                            "due": 36990, "paid": 36990}]}
        card = {"document": "card", "local_id": "35", "bill_no": "944042", "tail": "8499",
                "card_paid_cents": 73980, "payment_label": "青春里", "room": "808", "day": "2026-12-21"}
        clear = match.parse_payload({"tickets": [store, card], "photo_issue": "clear",
                                     "confidence": "high", "warnings": []})
        self.assertTrue(clear["high"])
        self.assertFalse(clear["obscured"])
        self.assertEqual(clear["retake_reason"] if "retake_reason" in clear else match.retake_reason(clear), "")
        uncertain = match.parse_payload({"tickets": [store, card], "photo_issue": "clear",
                                         "confidence": "medium", "warnings": ["合计"]})
        self.assertFalse(uncertain["high"])
        self.assertTrue(uncertain["obscured"])


class InsightHttpTests(CashierHttpCase):
    def upload(self, user, order, detail, image=b"\x89PNG\r\n\x1a\ntest"):
        client, csrf = self.users[user]
        with patch("receipt_storage.upload"), patch("receipt_scan.scan") as scan:
            scan.return_value = {"detail": detail, "bill_no": "000123", "total_cents": 7990}
            return client.post("/card/api/receipts/scan", base_url=self.origin,
                               data=dict(key=order, receipt=(io.BytesIO(image), "ticket.png")),
                               headers={"Origin": self.origin, "X-Card-CSRF": csrf})

    def body_for(self, key, items, expected):
        return dict(key=key, card="000010002", items=items, before=60000,
                    funding="principal", expected_total=expected, verified=True, reason="Synthetic slip",
                    ticket=dict(store="Test store", number="000123"), evidence_type="signed_receipt", evidence_ref="000123")

    def test_history_shows_separated_insight_without_polluting_stats(self):
        key = str(uuid.uuid4())
        self.assertEqual(self.post("till", "manual-debits", self.body_for(key, [dict(sku="feet", qty=1, extra=0)], 7990)).status_code, 200)
        first = self.get("boss", "history").json["items"][0]
        biz_day = first["ticket"]["business_day"]
        store_raw = dict(document="store", preview=False, bill_no="000123", hand_tag="6009,", room="801",
                         day=biz_day, payment_label="",
                         payments=[dict(label="郑州2店", amount_cents=7990)],
                         due_cents=7990, total_cents=7990,
                         lines=[dict(name="修脚", minutes=30, tech="616", mode="点", qty=1, due=7990, paid=7990),
                                dict(name="菊花茶", minutes=None, tech="", mode="商品", qty=2, due=0, paid=0)],
                         confidence="high", warnings=[])
        card_raw = dict(document="card", local_id=str(first["id"]), bill_no="000123", tail=first["tail"],
                        card_paid_cents=7990, payment_label="青春里", hand_tag="6009", room="801",
                        technician="", day=biz_day)
        detail = match.parse_payload({"tickets": [store_raw, card_raw], "photo_issue": "clear", "warnings": []})
        res = self.upload("till", key, detail, b"\x89PNG\r\n\x1a\ninsight-one")
        self.assertTrue(res.json["matched"], res.json)
        item = self.get("boss", "history").json["items"][0]
        self.assertTrue(item["reviewed"])
        self.assertIn("receipt_insight", item)
        self.assertEqual(sorted(p["kind"] for p in item["receipt_insight"]["papers"]), ["card", "store"])
        self.assertEqual(item["receipt_review"]["room"], "801")

        key2 = str(uuid.uuid4())
        body2 = self.body_for(key2, [dict(sku="feet", qty=1, extra=0)], 7990)
        body2["before"] = first["after"]
        body2["ticket"] = dict(store="Test store", number="000124")
        body2["evidence_ref"] = "000124"
        self.assertEqual(self.post("till", "manual-debits", body2).status_code, 200)
        second = next(x for x in self.get("boss", "history").json["items"] if x["id"] != item["id"])
        store2 = dict(store_raw, bill_no="000124",
                      lines=[dict(name="票面另一项目", minutes=60, tech="999", mode="选", qty=1, due=7990, paid=7990)])
        card2 = dict(card_raw, local_id=str(second["id"]), bill_no="000124")
        detail2 = match.parse_payload({"tickets": [store2, card2], "photo_issue": "clear", "warnings": []})
        res2 = self.upload("till", key2, detail2, b"\x89PNG\r\n\x1a\ninsight-two")
        self.assertFalse(res2.json["matched"])
        report = self.get("boss", "history").json
        record2 = next(x for x in report["items"] if x["id"] == second["id"])
        self.assertNotIn("receipt_review", record2)
        self.assertIn("receipt_insight", record2)
        self.assertEqual(record2["receipt_insight"]["papers"][0]["lines"][0]["name"], "票面另一项目")
        self.assertIn("项目", record2["receipt_issue"])
        printed = self.get("till", f"receipts/{second['id']}/print").get_data(as_text=True)
        self.assertNotIn("票面另一项目", printed)

        # Stale cache after an approved correction still renders read-only per-paper insight.
        with cashier.read(self.state) as db:
            sha, = db.execute("SELECT sha256 FROM receipt_scans WHERE order_key=?", (key,)).fetchone()
        cache_file = match.path(self.state, key, sha)
        cached = json.loads(cache_file.read_text(encoding="utf8"))
        cached["revision"] += 99
        cache_file.write_text(json.dumps(cached, ensure_ascii=False), encoding="utf8")
        stale_item = next(x for x in self.get("boss", "history").json["items"] if x["id"] == item["id"])
        self.assertIn("receipt_insight", stale_item)
        self.assertFalse(stale_item["receipt_insight"]["current"])
        self.assertIn("更正或退回", stale_item["receipt_insight"]["note"])
        with cashier.read(self.state) as db:
            self.assertEqual(tuple(db.execute("SELECT count(*),sum(amount) FROM debits WHERE root_id IS NULL").fetchone()), (2, 15980))

