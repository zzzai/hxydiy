"""Project verified photo fields onto posted sales without changing the ledger."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import unicodedata

import settlements
from catalog import CUSTOM_SKU, MAX_AMOUNT_FEN

DIRECTORY = "receipt-ai"
VERSION = 1
MODES = {"排": "queued", "点": "named", "选": "selected"}


class Difference(ValueError):
    pass


def text(value, size=60):
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFKC", value).strip()
    if len(value) > size or not value.isprintable() or re.search(r"\d{11}", value):
        return ""
    return value


def integer(value, limit=MAX_AMOUNT_FEN):
    return value if type(value) is int and 0 <= value <= limit else None


def extract(raw):
    """Keep the model away from the order data and whitelist typed evidence."""
    rows = raw.get("lines")
    document = text(raw.get("document"))
    local_id = raw.get("local_id")
    detail = dict(document=document if document in ("card", "store") else "unclear",
                  photo_issue=text(raw.get("photo_issue"), 12),
                  local_id=text(str(local_id or ""), 20), day=text(raw.get("day"), 10),
                  bill=text(raw.get("bill_no"), 80), room=text(raw.get("room"), 40),
                  hand_tag=text(raw.get("hand_tag"), 40), payment=text(raw.get("payment_label"), 40),
                  obscured=bool(raw.get("warnings")),
                  high=raw.get("confidence") == "high" and not raw.get("warnings"),
                  products_only=raw.get("confidence") in ("high","medium") and raw.get("warnings") == ["商品名"],
                  due=integer(raw.get("due_cents")), paid=integer(raw.get("total_cents")), lines=[])
    if not isinstance(rows, list) or not 1 <= len(rows) <= 80:
        return detail
    for row in rows:
        if not isinstance(row, dict):
            detail["lines"] = []
            break
        tech = text(str(row.get("tech") or ""), 20)
        detail["lines"].append(dict(
            name=text(row.get("name")), mode=text(row.get("mode")), qty=integer(row.get("qty"), 999),
            minutes=integer(row.get("minutes"), 999), tech=tech if re.fullmatch(r"[A-Za-z0-9-]{1,10}", tech) else "",
            due=integer(row.get("due")), paid=integer(row.get("paid"))))
    return detail


def retake_reason(data):
    """Only photo quality and missing receipt evidence can prompt a retake."""
    if data["document"] == "card":
        return "只拍到了消费小票，请补拍印有技师、钟类和实收的门店结账单。"
    reason = {
        "blur": "票面文字模糊，请等相机对焦后再拍。",
        "cropped": "票面没有拍全，请露出单号、所有项目和底部合计。",
        "glare": "票面有反光，请避开灯光直射，拍清被遮住的文字。",
        "multiple": "照片里有多张结账单，请单独拍摄本单。",
    }.get(data.get("photo_issue"))
    if reason:
        return reason
    if data["document"] != "store" or not data["lines"]:
        return "没有看清门店结账单的项目明细，请把整张票拍清楚。"
    if not data["bill"]:
        return "票头的结账单号看不清，请拍全票头。"
    if data["paid"] is None or data["due"] is None:
        return "票底合计看不清，请拍清应收和实收金额。"
    if any(not x["qty"] or x["paid"] is None or x["due"] is None or
           (not x["name"] and x["mode"] != "商品") for x in data["lines"]):
        return "有项目、数量或金额看不清，请拍清每一行明细。"
    if data.get("products_only") or any(not x["name"] for x in data["lines"]):
        return "部分商品名称看不清，请拍清商品明细。"
    if not data["high"] and (data.get("photo_issue") != "clear" or data.get("obscured")):
        return "票面有看不清的内容，请对焦后重新拍摄。"
    return ""


def path(state, key, digest):
    identifier = hashlib.sha256((key + ":" + digest).encode()).hexdigest()
    return Path(state) / DIRECTORY / (identifier + ".json")


def save(state, key, digest, revision, detail):
    dest = path(state, key, digest)
    dest.parent.mkdir(mode=0o700, exist_ok=True)
    data = dict(version=VERSION, sha256=digest, revision=revision, detail=detail)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=dest.parent, delete=False) as out:
        try:
            json.dump(data, out, ensure_ascii=False)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            out.close()
            os.unlink(out.name)
            raise
    try:
        os.replace(out.name, dest)
    finally:
        Path(out.name).unlink(missing_ok=True)


def normalized(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).upper()


def project(basket, data):
    """All paid lines must reconcile by identity, duration, units and amount in fen."""
    if data["document"] == "card":
        raise Difference("只有收银小票，缺少钟类和产品。请补拍门店结账单。")
    if data["document"] != "store" or not data["lines"]:
        raise Difference("没有读到完整的门店项目清单，请补拍结账单。")
    if not data["high"] and not data.get("products_only"):
        raise Difference("票面有模糊字段，请核对原图或补拍。")
    if not data["paid"] or data["paid"] != sum(x["subtotal"] for x in basket):
        raise Difference("票面实收与本单项目金额不符，请核对分扣或另收。")
    if any(not x["qty"] or (not x["name"] and (x["mode"] != "商品" or x["paid"] != 0))
           or x["due"] is None or x["paid"] is None
           or x["due"] < x["paid"] for x in data["lines"]):
        raise Difference("有项目名称、数量或金额看不清，请补拍。")
    if any(sum(x[k] for x in data["lines"]) != data[k] for k in ("due", "paid")):
        raise Difference("票面逐行金额与合计不一致，请核对折免和产品行。")
    result, extras = [], []
    for x in data["lines"]:
        if x["mode"] == "加":
            extras.append(x)
            continue
        product = x["mode"] == "商品"
        if not product and (x["mode"] not in MODES or x["due"] != x["paid"]):
            raise Difference("服务钟类或实收不明确，请核对原图。")
        line = dict(kind="product" if product else "service", name=x["name"] or "未辨认产品", minutes=None if product else x["minutes"],
                    quantity=x["qty"], technician=x["tech"], queued=0, named=0, selected=0,
                    amount=x["paid"], waived=x["due"]-x["paid"], extra=0, extra_amount=0)
        if not product:
            line[MODES[x["mode"]]] = line["quantity"]
        result.append(line)
    for x in extras:
        candidates = [line for line in result if line["kind"] == "service" and
                      normalized(line["name"]) == normalized(x["name"]) and line["technician"] == x["tech"]
                      and x["minutes"] in (None, 30, line["minutes"])]
        if len(candidates) != 1 or not x["paid"] or x["paid"] != x["due"]:
            raise Difference("加钟无法唯一对应到项目和技师，请核对原图。")
        line = candidates[0]
        line["extra"] += x["qty"]
        line["extra_amount"] += x["paid"]
        line["amount"] += x["paid"]
    remaining = list(result)
    for item in basket:
        custom = item["sku"] == CUSTOM_SKU
        name = item.get("description", "") if custom else item["name"]
        kind = item.get("kind") if custom else "service"
        found = [line for line in remaining if normalized(line["name"]) == normalized(name)
                 and (not kind or line["kind"] == kind) and (custom or line["minutes"] == item["minutes"])]
        if not found:
            raise Difference("项目名称、类别或时长与原单不符，请核对原图。")
        product = found[0]["kind"] == "product"
        if any(x["kind"] != found[0]["kind"] for x in found):
            raise Difference("同名服务与产品无法区分，请核对原图。")
        def total(key):
            return sum(line[key] for line in found)
        if (total("quantity") != item.get("units", item["qty"]) or total("amount") != item["subtotal"]
                or total("extra") != item["extra"] or total("extra_amount") != item["extra_price"] * item["extra"]):
            raise Difference("项目数量、单价或加钟与原单不符，请核对原图。")
        if "waived_fen" in item and total("waived") != item["waived_fen"]:
            raise Difference("折免金额与原单不符，请核对原图。")
        if "named_qty" in item and (total("named") != item["named_qty"] or total("selected") != item.get("selected_qty", 0)):
            raise Difference("已登记的钟类与票面不同，请核对原图。")
        for line in found:
            if not product and (line["amount"]-line["extra_amount"] != line["quantity"]*item["price"]
                                or line["extra_amount"] != line["extra"]*item["extra_price"]):
                raise Difference("票面项目单价与原单不符，请核对原图。")
            line["name"] = name
            remaining.remove(line)
    if any(x["kind"] != "product" or x["amount"] for x in remaining):
        raise Difference("门店小票有原单未匹配的收费项目，请核对原图。")
    return result


def evaluate(row, data):
    # Historical scans predate the photo-quality signal.
    reason = retake_reason(data) if "photo_issue" in data else ""
    if reason and not (data.get("products_only") and data.get("photo_issue") in ("", "clear")):
        raise Difference("请重拍门店结账单。" + reason)
    if data["document"] == "store":
        bill = settlements.number(data["bill"])
        if not settlements.valid_bill(bill) or (row["bill"] and bill != settlements.number(row["bill"])):
            raise Difference("结账单号不清楚或与本单不一致，请核对原图。")
        if data["local_id"] and data["local_id"] != str(row["id"]):
            raise Difference("照片中的收银单号与本单不符，请核对原图。")
        if row["day"] and data["day"] and row["day"] != data["day"]:
            raise Difference("营业日和票面日期不同，请核对原图。")
        if row["payment"] and data["payment"] and normalized(row["payment"]) != normalized(data["payment"]):
            raise Difference("付款门店与票面不符，请核对原图。")
    lines = project(json.loads(row["basket"]), data)
    partial = data.get("products_only", False) or any(x["name"] == "未辨认产品" for x in lines)
    return dict(ids=[row["id"]], bill=data["bill"], source="AI 识别", lines=lines, partial=partial,
                note="商品名称待核对，已按可辨数量和金额统计。" if partial else "",
                outside=row["outside"], automatic=True, payment=data["payment"], room=data["room"],
                day=data["day"], hand_tag=data["hand_tag"])


def candidates(db, where, args):
    return db.execute("""
        SELECT d.id,d.request_key,s.sha256,coalesce(r.id,0) AS revision,coalesce(r.proposed,d.lines) AS basket,
               coalesce(sc.outside,g.external_paid,0) AS outside,coalesce(nullif(sc.bill,''),m.bill_no) AS bill,
               coalesce(nullif(sc.payment_store,''),m.payment_label) AS payment,
               CASE WHEN sc.bill!='' THEN sc.business_day END AS day,
               EXISTS(SELECT 1 FROM receipt_scans other JOIN debits x ON x.request_key=other.order_key
                      WHERE other.sha256=s.sha256 AND x.id!=d.id AND x.root_id IS NULL) AS duplicate
        FROM debits d JOIN receipt_scans s ON s.order_key=d.request_key
        LEFT JOIN sale_context sc ON sc.debit_id=d.id
        LEFT JOIN manual_debit_meta m ON m.order_key=d.request_key
        LEFT JOIN gift_tenders g ON g.order_key=d.request_key
        LEFT JOIN requests r ON r.id=(SELECT MAX(v.id) FROM requests v WHERE v.debit_id=d.id AND v.status='approved')
        WHERE d.root_id IS NULL AND (""" + where + ")", args)


def include(db, state, where, args, reviews, issues=None):
    if not (Path(state) / DIRECTORY).is_dir():
        return
    for row in candidates(db, where, args):
        did = row["id"]
        if did in reviews:
            continue
        file = path(state, row["request_key"], row["sha256"])
        try:
            record = json.loads(file.read_text(encoding="utf8"))
            if record["version"] != VERSION or record["sha256"] != row["sha256"] or record["revision"] != row["revision"]:
                raise Difference("图片或项目已变更，请重新核对。")
            if row["duplicate"]:
                raise Difference("同一照片关联多笔扣款，请核对分扣记录。")
            reviews[did] = evaluate(row, record["detail"])
            if issues is not None and reviews[did]["partial"]:
                issues[did] = "项目及金额已匹配，部分产品名称待核对。"
        except Difference as exc:
            if issues is not None:
                issues[did] = str(exc)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            if issues is not None:
                issues[did] = "暂未取得有效识别结果，请重试或核对原图。"
