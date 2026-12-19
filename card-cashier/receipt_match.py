"""Project verified photo fields onto posted sales without changing the ledger."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from datetime import date
from collections import defaultdict
import unicodedata

import settlements
from catalog import CATALOG, CUSTOM_SKU, MAX_AMOUNT_FEN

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
        if row.get("minutes") is not None and integer(row["minutes"], 999) is None:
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
    if data.get("conflict"):
        return "同框小票的信息有冲突，请核对票号、日期和明细，或单独上传本单。"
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
    if not data["bill"] and not data.get("bills"):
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


def bundle(raw):
    """Separate evidence before considering the posted basket. Never sum two copies."""
    tickets = raw.get("tickets")
    conflict = dict(extract({}), conflict=True)
    if not isinstance(tickets, list) or not 1 <= len(tickets) <= 2:
        return conflict
    if raw.get("warnings") or raw.get("photo_issue") not in (None, "clear"):
        return conflict
    if any(not isinstance(t, dict) or "tickets" in t for t in tickets):
        return conflict
    parts = [extract(t) for t in tickets]
    ids = {str(t["local_id"]).strip() for t in [raw, *tickets] if t.get("local_id")}
    if len(ids) > 1 or any(not re.fullmatch(r"[0-9]{1,10}", i) for i in ids):
        return conflict
    if any(t["document"] == "unclear" for t in parts):
        return conflict
    stores = [t for t in parts if t["document"] == "store"]
    if not stores:
        return extract({"document": "card"})
    one = dict(stores[0], local_id=next(iter(ids), ""))
    if len(stores) == 1:
        return one
    two = stores[1]
    for ticket in stores:
        if retake_reason(ticket):
            return dict(extract({}), photo_issue=ticket["photo_issue"] or "multiple")
        if (not ticket["high"] or ticket["photo_issue"] != "clear"
                or not settlements.valid_bill(settlements.number(ticket["bill"]))
                or any(sum(line[k] for line in ticket["lines"]) != ticket[k] for k in ("due", "paid"))):
            return conflict
    if one["day"] != two["day"] or normalized(one["payment"]) != normalized(two["payment"]):
        return conflict
    if settlements.number(one["bill"]) == settlements.number(two["bill"]):
        def signature(ticket):
            return sorted(json.dumps(row, sort_keys=True) for row in ticket["lines"])
        if (signature(one) != signature(two) or any(one[k] != two[k] for k in ("room", "hand_tag"))):
            return conflict
        return one
    try:
        date.fromisoformat(one["day"])
    except ValueError:
        return conflict
    # Keep each ticket's number attached to its lines, including free products.
    return dict(one, bill="", bills=[t["bill"] for t in stores],
                room=one["room"] if one["room"] == two["room"] else "",
                hand_tag=one["hand_tag"] if one["hand_tag"] == two["hand_tag"] else "",
                due=one["due"] + two["due"], paid=one["paid"] + two["paid"],
                lines=[dict(line, bill=t["bill"]) for t in stores for line in t["lines"]])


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


def service_spec(line, basket):
    """Only resolve catalog spellings supported by one explicit posted price and SKU."""
    if line["mode"] not in (*MODES, "加"):
        return line
    label = normalized(line["name"])
    if any(x["sku"] == CUSTOM_SKU and normalized(x.get("description", "")) == label for x in basket):
        return line
    options = []
    extra = line["mode"] == "加"
    for sku, spec in CATALOG.items():
        if sku == CUSTOM_SKU:
            continue
        name, minutes = normalized(spec["name"]), spec["minutes"]
        if label != name and not re.fullmatch(re.escape(name) + str(minutes) + r"(?:分钟|分)?", label):
            continue
        if line["minutes"] not in ((None, 30, minutes) if extra else (None, minutes)):
            continue
        unit = spec["extra_price" if extra else "price"]
        if unit and line["paid"] == unit * line["qty"] == line["due"]:
            options.append(spec)
    if len(options) != 1:
        return line
    spec = options[0]
    if not any(all(x[k] == spec[k] for k in ("sku", "price", "name", "minutes", "extra_price")) for x in basket):
        return line
    return dict(line, name=spec["name"], minutes=line["minutes"] if extra else spec["minutes"])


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
    for raw_line in data["lines"]:
        x = service_spec(raw_line, basket)
        if x["mode"] == "加":
            extras.append(x)
            continue
        product = x["mode"] == "商品"
        if not product and (x["mode"] not in MODES or x["due"] != x["paid"]):
            raise Difference("服务钟类或实收不明确，请核对原图。")
        line = dict(kind="product" if product else "service", name=x["name"] or "未辨认产品", minutes=None if product else x["minutes"],
                    quantity=x["qty"], technician=x["tech"], queued=0, named=0, selected=0,
                    amount=x["paid"], waived=x["due"]-x["paid"], extra=0, extra_amount=0)
        if x.get("bill"):
            line["bill"] = x["bill"]
        if not product:
            line[MODES[x["mode"]]] = line["quantity"]
        result.append(line)
    for x in extras:
        candidates = [line for line in result if line["kind"] == "service" and
                      line.get("bill") == x.get("bill") and x["tech"] and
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
    if data["document"] != "store":
        raise Difference("请上传包含逐行明细的门店结账单。")
    bills = [settlements.number(v) for v in data.get("bills", [data["bill"]])]
    if not all(settlements.valid_bill(bill) for bill in bills):
        raise Difference("结账单号不清楚，请核对原图。")
    if row["bill"] and bills != [settlements.number(row["bill"])]:
        raise Difference("结账单号与本单不一致，请核对原图。")
    if len(bills) > 1 and not row["day"] and data["day"] != dict(row).get("posted_day"):
        raise Difference("两张门店结账单的日期与收银日不符，请核对原图。")
    if data["local_id"] and data["local_id"] != str(row["id"]):
        raise Difference("照片中的收银单号与本单不符，请核对原图。")
    if row["day"] and data["day"] and row["day"] != data["day"]:
        raise Difference("营业日和票面日期不同，请核对原图。")
    if row["payment"] and data["payment"] and normalized(row["payment"]) != normalized(data["payment"]):
        raise Difference("付款门店与票面不符，请核对原图。")
    lines = project(json.loads(row["basket"]), data)
    partial = data.get("products_only", False) or any(x["name"] == "未辨认产品" for x in lines)
    return dict(ids=[row["id"]], bill=" / ".join(bills), bills=bills, source="AI 识别", lines=lines, partial=partial,
                note="商品名称待核对，已按可辨数量和金额统计。" if partial else "",
                outside=row["outside"], automatic=True, payment=data["payment"], room=data["room"],
                day=data["day"], hand_tag=data["hand_tag"])


def candidates(db, where, args):
    return db.execute("""
        SELECT d.id,d.request_key,d.card_id,sc.store,sc.ticket_total,substr(d.created,1,10) AS posted_day,
               s.sha256,coalesce(r.id,0) AS revision,coalesce(r.proposed,d.lines) AS basket,
               coalesce(sc.outside,g.external_paid,0) AS outside,coalesce(nullif(sc.bill,''),m.bill_no) AS bill,
               coalesce(nullif(sc.payment_store,''),m.payment_label) AS payment,
               CASE WHEN sc.bill!='' THEN sc.business_day END AS day,
               (SELECT COUNT(*) FROM receipt_scans other JOIN debits x ON x.request_key=other.order_key
                      WHERE other.sha256=s.sha256 AND x.root_id IS NULL) AS copies
        FROM debits d JOIN receipt_scans s ON s.order_key=d.request_key
        LEFT JOIN sale_context sc ON sc.debit_id=d.id
        LEFT JOIN manual_debit_meta m ON m.order_key=d.request_key
        LEFT JOIN gift_tenders g ON g.order_key=d.request_key
        LEFT JOIN requests r ON r.id=(SELECT MAX(v.id) FROM requests v WHERE v.debit_id=d.id AND v.status='approved')
        WHERE d.root_id IS NULL AND (""" + where + ")", args)


def read_detail(state, row):
    file = path(state, row["request_key"], row["sha256"])
    record = json.loads(file.read_text(encoding="utf8"))
    if (record["version"], record["sha256"], record["revision"]) != (VERSION, row["sha256"], row["revision"]):
        raise Difference("图片或项目已变更，请重新核对。")
    return record["detail"]


def evaluate_group(rows, details):
    if len(rows) != rows[0]["copies"]:
        raise Difference("同一照片关联多笔扣款，请核对分扣记录。")
    if len(rows) == 1:
        return evaluate(rows[0], details[0])
    # Only combine one fully visible, explicitly registered, same-card split ticket.
    context = ("card_id", "store", "day", "bill", "payment", "ticket_total")
    if (not all(rows[0][key] for key in ("store", "day", "bill", "ticket_total"))
            or len({tuple(r[k] for k in context) for r in rows}) != 1
            or any(d != details[0] for d in details) or details[0]["local_id"]
            or details[0]["paid"] != rows[0]["ticket_total"]):
        raise Difference("同图分扣的会员卡、整票或明细无法核实，请核对分扣记录。")
    merged = {}
    for row in rows:
        basket = json.loads(row["basket"])
        if not basket:
            raise Difference("分扣原单已退回，请重新核对。")
        for item in basket:
            if item["sku"] == CUSTOM_SKU:
                raise Difference("同图分扣含自定义行，请核对分扣记录。")
            key = item["sku"]
            if key not in merged:
                merged[key] = item
                continue
            group = merged[key]
            if (any(group[k] != item[k] for k in ("price", "extra_price", "minutes", "name"))
                    or ("named_qty" in group) != ("named_qty" in item)):
                raise Difference("分扣项目规格或钟类记录不一致，请核对原图。")
            for k in ("qty", "subtotal", "extra", "named_qty", "selected_qty"):
                if k in item:
                    group[k] = group.get(k, 0) + item[k]
    combined = dict(rows[0], basket=json.dumps(list(merged.values())), outside=sum(r["outside"] for r in rows))
    ticket = evaluate(combined, details[0])
    ticket["ids"] = sorted(r["id"] for r in rows)
    return ticket


def include(db, state, where, args, reviews, issues=None):
    if not (Path(state) / DIRECTORY).is_dir():
        return
    groups = defaultdict(list)
    for row in candidates(db, where, args):
        if row["id"] not in reviews:
            groups[row["sha256"]].append(row)
    for rows in groups.values():
        try:
            ticket = evaluate_group(rows, [read_detail(state, row) for row in rows])
            reviews.update((did, ticket) for did in ticket["ids"])
            if ticket["partial"] and issues is not None:
                issues.update((did, "项目及金额已匹配，部分产品名称待核对。") for did in ticket["ids"])
        except Difference as exc:
            if issues is not None:
                issues.update((row["id"], str(exc)) for row in rows)
        except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError):
            if issues is not None:
                issues.update((row["id"], "暂未取得有效识别结果，请重试或核对原图。") for row in rows)
