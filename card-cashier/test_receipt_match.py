import io
import json
import unittest
import uuid
from unittest.mock import patch

import cashier
import catalog
import receipt_match as match
from test_manual_sales import CashierHttpCase


def line(name, mode, value=0, minutes=None, qty=1, tech="101", discount=0):
    return dict(name=name, mode=mode, minutes=minutes, due=value+discount, paid=value, qty=qty, tech=tech)


def photo(lines, **fields):
    return match.extract(dict(dict(document="store", bill_no="000123", room="R1", payment_label="付款店",
                                   hand_tag="A1", confidence="high", warnings=[], lines=lines,
                                   due_cents=sum(x["due"] for x in lines), total_cents=sum(x["paid"] for x in lines)), **fields))


class PhotoTests(unittest.TestCase):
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
        with patch("receipt_storage.upload") as storage, patch("receipt_scan.scan", return_value={"detail":detail}):
            res = client.post("/card/api/receipts/scan",base_url=self.origin,
                              data=dict(key=order,receipt=(io.BytesIO(image),"ticket.png")),
                              headers={"Origin":self.origin,"X-Card-CSRF":csrf})
            if res.status_code!=200:
                storage.assert_not_called()
            return res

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
        record=self.get("boss","history?receipt=unreviewed").json["items"][0]
        self.assertIn("项目",record["receipt_issue"])
        self.assertNotIn("receipt_review",record)
        response=self.upload("till",key,detail,b"\x89PNG\r\n\x1a\nright")
        self.assertTrue(response.json["matched"])
        with cashier.read(self.state) as db:
            self.assertEqual(tuple(db.execute("select count(*),sum(amount) from debits").fetchone()),(1,7990))
            self.assertNotIn("named_qty",json.loads(db.execute("select lines from debits").fetchone()[0])[0])
            self.assertEqual(db.execute("select count(*) from receipt_checks").fetchone()[0],0)
