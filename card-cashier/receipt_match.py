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


PHOTO_ISSUES = {"clear", "blur", "cropped", "glare", "multiple"}
TAG_SPLIT = re.compile(r"[+、,，/\s]+")


def ordered_tags(value):
    if isinstance(value, list):
        parts = [piece for item in value for piece in TAG_SPLIT.split(str(item or ""))]
    else:
        parts = TAG_SPLIT.split(str(value or ""))
    result = []
    for part in parts:
        token = text(str(part or ""), 20)
        if token and token not in result:
            result.append(token)
    return result


def tag_key(value):
    return sorted(set(ordered_tags(value)))


def clean_hand(value):
    cleaned = (value or "").rstrip(" ，,").strip()
    return re.sub(r"\s*[+]\s*", "、", cleaned)


def yuan(cents):
    return f"{cents / 100:.2f} 元" if type(cents) is int else "未读清"


def extract(raw):
    """Keep the model away from the order data and whitelist typed evidence."""
    rows = raw.get("lines")
    document = text(raw.get("document"))
    local_id = raw.get("local_id")
    issue = text(raw.get("photo_issue"), 12)
    detail = dict(document=document if document in ("card", "store") else "unclear",
                  photo_issue=issue if issue in PHOTO_ISSUES or not issue else "clear",
                  local_id=text(str(local_id or ""), 20), day=text(raw.get("day"), 10),
                  bill=text(raw.get("bill_no"), 80), room=text(raw.get("room"), 40),
                  hand_tag=clean_hand(text(raw.get("hand_tag"), 40)), payment=text(raw.get("payment_label"), 40),
                  obscured=bool(raw.get("warnings")),
                  high=raw.get("confidence") in ("high", "medium") and not raw.get("warnings"),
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
        tech = tech if re.fullmatch(r"[A-Za-z0-9-]{1,10}", tech) else ""
        minutes = integer(row.get("minutes"), 999)
        mode = text(row.get("mode"))
        if mode in ("未知", "") and minutes is None and not tech:
            mode = "商品"
        detail["lines"].append(dict(
            name=text(row.get("name")), mode=mode, qty=integer(row.get("qty"), 999),
            minutes=minutes, tech=tech,
            due=integer(row.get("due")), paid=integer(row.get("paid"))))
    return detail


def _paper(raw, base=None):
    base = base or extract(raw)
    if base["document"] == "card":
        raw_id = str(raw.get("local_id") or "").strip()
        tail = str(raw.get("tail") or "").strip()
        return dict(kind="card", local_id=raw_id if re.fullmatch(r"[0-9]{1,10}", raw_id) else "",
                    bill=base["bill"], tail=tail if re.fullmatch(r"[0-9]{4}", tail) else "",
                    card_paid=integer(raw.get("card_paid_cents")), hand_tag=clean_hand(base["hand_tag"]),
                    room=base["room"], day=base["day"], payment_label=base["payment"],
                    technicians=ordered_tags(text(raw.get("technician"), 80)), preview=False,
                    tenders=[], due=None, paid=None, lines=[], high=base["high"], photo_issue=base["photo_issue"])
    if base["document"] == "store":
        raw_bill = text(raw.get("bill_no"), 80) or (text(raw.get("bill"), 80) if "bill_no" not in raw else "")
        preview = bool(raw.get("preview")) or settlements.number(raw_bill) == "0"
        lines = [dict(name=x["name"], mode=x["mode"], qty=x["qty"], minutes=x["minutes"],
                      tech=x["tech"], due=x["due"], paid=x["paid"]) for x in base["lines"]]
        techs = []
        for x in lines:
            if x["mode"] in (*MODES, "加") and x["tech"] and x["tech"] not in techs:
                techs.append(x["tech"])
        tenders = []
        if isinstance(raw.get("payments"), list):
            for t in raw["payments"][:20]:
                if isinstance(t, dict) and text(t.get("label"), 30):
                    tenders.append(dict(label=text(t.get("label"), 30), amount=integer(t.get("amount_cents"))))
        return dict(kind="store", bill="" if preview else base["bill"], local_id="", tail="", card_paid=None,
                    preview=preview, hand_tag=clean_hand(base["hand_tag"]), room=base["room"], day=base["day"],
                    payment_label=base["payment"], technicians=techs or ordered_tags(text(raw.get("technician"), 80)),
                    tenders=tenders, due=base["due"], paid=base["paid"], lines=lines, high=base["high"],
                    products_only=base["products_only"], obscured=base["obscured"], photo_issue=base["photo_issue"])
    return None


def _paper_view(p):
    return dict(document=p["kind"], photo_issue=p.get("photo_issue", ""), bill_no=p.get("bill", ""),
                local_id=p.get("local_id", ""), day=p.get("day", ""), room=p.get("room", ""),
                hand_tag=p.get("hand_tag", ""), payment_label=p.get("payment_label", ""),
                due_cents=p.get("due"), total_cents=p.get("paid"), confidence="high" if p.get("high") else "medium",
                warnings=["商品名"] if p.get("products_only") else ([] if p.get("high") else ["明细"]), lines=p.get("lines", []))


def papers_of(data):
    """Return separated paper evidence; tolerate legacy cached details without papers."""
    if isinstance(data.get("papers"), list) and data["papers"]:
        return data["papers"]
    papers = []
    if data.get("document") == "store":
        bills = data.get("bills") if isinstance(data.get("bills"), list) and len(data["bills"]) > 1 else [data.get("bill", "")]
        for bill in bills:
            lines = [dict(name=x.get("name"), mode=x.get("mode"), qty=x.get("qty"), minutes=x.get("minutes"),
                          tech=x.get("tech", ""), due=x.get("due"), paid=x.get("paid"))
                     for x in data.get("lines", []) if not data.get("bills") or settlements.number(x.get("bill", "")) == settlements.number(bill)]
            techs = []
            for x in lines:
                if x["tech"] and x["tech"] not in techs:
                    techs.append(x["tech"])
            papers.append(dict(kind="store", bill=bill or "", local_id="", tail="", card_paid=None, preview=False,
                               hand_tag=clean_hand(data.get("hand_tag", "")), room=data.get("room", ""),
                               day=data.get("day", ""), payment_label=data.get("payment", ""), technicians=techs,
                               tenders=[], due=sum(x["due"] for x in lines) if all(type(x["due"]) is int for x in lines) else data.get("due"),
                               paid=sum(x["paid"] for x in lines) if all(type(x["paid"]) is int for x in lines) else data.get("paid"),
                               lines=lines, high=data.get("high", True), photo_issue=data.get("photo_issue", "")))
    elif data.get("document") == "card":
        papers.append(dict(kind="card", local_id=data.get("local_id", ""), bill=data.get("bill", ""), tail=data.get("card_tail", ""),
                           card_paid=data.get("card_paid"), hand_tag=clean_hand(data.get("hand_tag", "")),
                           room=data.get("room", ""), day=data.get("day", ""), payment_label=data.get("payment", ""),
                           technicians=[], preview=False, tenders=[], due=None, paid=None, lines=[]))
    return papers


def _conflict(papers=()):
    return dict(extract({}), conflict=True, papers=list(papers), preview=False)


def parse_payload(raw):
    """Parse separated per-paper JSON (and legacy bundles) into cached detail evidence."""
    if not isinstance(raw, dict):
        return _conflict()
    if "tickets" not in raw:
        detail = extract(raw)
        paper = _paper(raw, detail)
        detail["papers"] = [paper] if paper else []
        detail["preview"] = bool(paper and paper.get("preview"))
        detail["technicians"] = paper["technicians"] if paper and paper["kind"] == "store" else []
        detail["tenders"] = paper["tenders"] if paper and paper["kind"] == "store" else []
        if paper and paper["kind"] == "card":
            detail["card_tail"], detail["card_paid"] = paper["tail"], paper["card_paid"]
        return detail
    tickets = raw.get("tickets")
    if not isinstance(tickets, list) or not 1 <= len(tickets) <= 4:
        return _conflict()
    if any(not isinstance(t, dict) or "tickets" in t or t.get("document") not in ("store", "card", "other") for t in tickets):
        return _conflict()

    top_issue = text(raw.get("photo_issue"), 12)
    top_issue = top_issue if top_issue in PHOTO_ISSUES else ""
    entries = []
    for t in tickets:
        if t["document"] == "other":
            continue
        effective = dict(t)
        if not effective.get("photo_issue"):
            effective["photo_issue"] = top_issue or ("clear" if t["document"] == "store" else "")
        if effective.get("confidence") is None and raw.get("confidence") is not None:
            effective["confidence"] = raw["confidence"]
        if effective.get("warnings") is None and raw.get("warnings") is not None:
            effective["warnings"] = raw["warnings"]
        base = extract(effective)
        paper = _paper(effective, base)
        if paper:
            entries.append((t, base, paper))
    papers = [p for _, _, p in entries]
    if top_issue in ("blur", "cropped", "glare", "multiple"):
        bad = extract({"photo_issue": top_issue, "photo_issue_keep": top_issue})
        bad.update(document="store", photo_issue=top_issue, lines=[], papers=papers, preview=False)
        return bad

    cards = [p for p in papers if p["kind"] == "card"]
    stores = [p for p in papers if p["kind"] == "store"]
    formal = [e for e in entries if e[2]["kind"] == "store" and not e[2]["preview"]]
    previews = [p for p in stores if p["preview"]]
    ids = {c["local_id"] for c in cards if c["local_id"]}
    if raw.get("local_id"):
        ids.add(str(raw["local_id"]).strip())
    card_local_id = next(iter(ids)) if len(ids) == 1 else ""
    card_label = next((c["payment_label"] for c in cards if c["payment_label"]), "")
    card_tail = next((c["tail"] for c in cards if c["tail"]), "")
    card_paid = next((c["card_paid"] for c in cards if c["card_paid"] is not None), None)
    card_bills = {settlements.number(c["bill"]) for c in cards if c["bill"]}
    formal_bills = {settlements.number(p["bill"]) for p in [e[2] for e in formal] if p["bill"]}

    if (len(ids) > 1 or any(not re.fullmatch(r"[0-9]{1,10}", i) for i in ids) or len(card_bills) > 1
            or (card_bills and formal_bills and not card_bills.issubset(formal_bills))):
        return _conflict(papers)
    extra = dict(papers=papers, card_tail=card_tail, card_paid=card_paid,
                 preview=not formal and bool(previews))
    if not formal:
        if previews:
            p0 = previews[0]
            base0 = next(e[1] for e in entries if e[2] is p0)
            return dict(base0, **extra, bill="", local_id=card_local_id, payment=card_label,
                        technicians=p0["technicians"], tenders=p0["tenders"])
        detail = dict(extract({"document": "card" if cards else "unclear"}), **extra, local_id=card_local_id, payment=card_label)
        if top_issue and top_issue != "clear":
            detail["photo_issue"] = top_issue
        return detail

    formal_stores = [e[1] for e in formal]
    p_first = formal[0][2]
    common_extra = dict(extra, preview=False, tenders=p_first["tenders"],
                        technicians=p_first["technicians"],
                        payment=card_label or formal_stores[0]["payment"])
    if len(formal_stores) == 1:
        detail = dict(formal_stores[0], local_id=card_local_id, **common_extra)
        if top_issue and top_issue != "clear":
            detail["photo_issue"] = top_issue
        if raw.get("warnings") and raw["warnings"] != ["商品名"]:
            detail["obscured"], detail["high"] = True, False
        return detail

    # Two formal store bills: keep strict legacy verification before merging.
    if len(formal_stores) > 2:
        return _conflict(papers)
    two = [e[1] for e in formal]
    for idx, ticket in enumerate(two):
        paper = formal[idx][2]
        merged_ticket = dict(ticket, bill=paper["bill"], lines=paper["lines"], due=paper["due"], paid=paper["paid"])
        if retake_reason(merged_ticket):
            issue = paper.get("photo_issue") or "multiple"
            return dict(extract({}), photo_issue=issue if issue in PHOTO_ISSUES else "multiple", papers=papers, preview=False)
        if (not paper["high"] or paper.get("photo_issue") != "clear"
                or not settlements.valid_bill(settlements.number(paper["bill"]))
                or any(sum(line[k] for line in paper["lines"]) != paper[k] for k in ("due", "paid"))):
            return _conflict(papers)
    one, other = two[0], two[1]
    p_second = formal[1][2]
    if (one["day"] != other["day"] or normalized(one["payment"]) != normalized(other["payment"])
            or (raw.get("warnings") and raw["warnings"] != ["商品名"])):
        return _conflict(papers)
    if settlements.number(p_first["bill"]) == settlements.number(p_second["bill"]):
        def signature(lines):
            return sorted(json.dumps(row, sort_keys=True) for row in lines)
        if (signature(p_first["lines"]) != signature(p_second["lines"])
                or p_first["room"] != p_second["room"] or p_first["hand_tag"] != p_second["hand_tag"]):
            return _conflict(papers)
        one_papers = [p_first, *cards] if cards else [p_first]
        return dict(formal_stores[0], **dict(common_extra, papers=one_papers, bill=p_first["bill"],
                                             local_id=card_local_id, payment=card_label or formal_stores[0]["payment"]))
    try:
        date.fromisoformat(one["day"])
    except ValueError:
        return _conflict(papers)
    two_bills = [p_first["bill"], p_second["bill"]]
    techs = list(p_first["technicians"])
    for t in p_second["technicians"]:
        if t not in techs:
            techs.append(t)
    return dict(formal_stores[0], bill="", bills=two_bills, local_id=card_local_id,
                room=p_first["room"] if p_first["room"] == p_second["room"] else "",
                hand_tag=p_first["hand_tag"] if p_first["hand_tag"] == p_second["hand_tag"] else "",
                due=formal_stores[0]["due"] + formal_stores[1]["due"],
                paid=formal_stores[0]["paid"] + formal_stores[1]["paid"],
                payment=card_label or one["payment"], papers=papers, card_tail=card_tail, card_paid=card_paid,
                preview=False, tenders=[*p_first["tenders"], *p_second["tenders"]], technicians=techs,
                lines=[dict(line, bill=p["bill"]) for p, t in ((p_first, two[0]), (p_second, two[1]))
                       for line in t["lines"]])


def bundle(raw):
    """Separate evidence before considering the posted basket. Never sum two copies."""
    if not isinstance(raw, dict):
        return _conflict()
    return parse_payload(raw)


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
    if data.get("preview"):
        return "这张照片是预览单，没有正式结账单号，请补拍正式门店结账单。"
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
        st = dest.stat() if dest.exists() else None
        if st is not None and hasattr(os, "chown"):
            try:
                os.chown(out.name, st.st_uid, st.st_gid)
            except PermissionError:
                pass
        os.chmod(out.name, 0o600)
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


def posted_net(row):
    r = dict(row)
    if type(r.get("amount")) is int:
        return r["amount"] + (r.get("supplements") or 0) - (r.get("refund_amount") or 0)


def check_payments(row, data):
    """Check recorded funding independently of item matching. Never infer a missing payment."""
    r = dict(row)
    net = posted_net(r)
    if net is None or r.get("copies", 1) != 1:
        return
    outside = r.get("outside") or 0
    card_paid = data.get("card_paid")
    if card_paid is not None and card_paid != net:
        raise Difference(f"卡扣金额不一致。消费小票 {yuan(card_paid)}，收银净扣 {yuan(net)}，请核对补扣或退款。")
    paid = data.get("paid")
    # Compare a single scan to the entered outside amount. Discounts are not payments.
    parts = [t for t in data.get("tenders", []) if "折免" not in t["label"]]
    scans = [t for t in parts if "扫码" in t["label"] or t["label"] == "手码支付"]
    if (len(parts) == 2 and len(scans) == 1 and all(type(t.get("amount")) is int for t in parts)
            and sum(t["amount"] for t in parts) == paid and scans[0]["amount"] != outside):
        raise Difference(f"另收金额不一致。小票扫码 {yuan(scans[0]['amount'])}，收银登记另收 {yuan(outside)}，请核对分扣或漏登。")
    if paid is not None and paid != net + outside:
        raise Difference(f"实收金额不一致。小票 {yuan(paid)}，收银净扣 {yuan(net)}、另收 {yuan(outside)}，请核对分扣或另收。")


def project_custom_extra(row, basket, data):
    """Try an exact, one-to-one reclassification on a copy, then run all ordinary checks."""
    r = dict(row)
    if (not data["high"] or data.get("conflict") or r.get("copies", 1) != 1
            or len(data.get("bills", [data["bill"]])) != 1
            or r.get("ticket_total") not in (None, data["paid"]) or posted_net(r) is None):
        return None
    custom = [b for b in basket if b["sku"] == CUSTOM_SKU and normalized(b.get("description", "")) == "加钟"]
    if not custom or any(b.get("kind") != "service" or "named_qty" in b or b["qty"] != 1 or b["extra"]
                         or b["price"] != b["subtotal"] for b in custom):
        return None
    services = [b for b in basket if b["sku"] != CUSTOM_SKU and b["extra_price"]
                and all(b["extra_price"] == c["price"] for c in custom)]
    if len(services) != 1:
        return None
    service = services[0]
    if service["sku"] not in CATALOG or not all(service[k] == CATALOG[service["sku"]][k] for k in ("price", "name", "minutes", "extra_price")):
        return None
    for raw in data["lines"]:
        if raw["mode"] != "加":
            continue
        x = service_spec(raw, basket)
        if normalized(x["name"]) == normalized(service["name"]) and x["paid"] != x["qty"] * service["extra_price"]:
            return None
    count = service["extra"] + len(custom)
    if count > 99 or any(normalized(x["name"]) == "加钟" for x in data["lines"]):
        return None
    merged = dict(service, extra=count, subtotal=service["subtotal"] + sum(b["subtotal"] for b in custom))
    revised = [merged if b is service else b for b in basket if b not in custom]
    lines = project(revised, data)
    notice = (f"录入差异 · {service['name']} {service['minutes']} 分钟：小票加钟 {count} 次，"
              f"收银录入 {service['extra']} 次加钟和 {len(custom)} 条自定义「加钟」。已按小票统计，原单未改。")
    return lines, notice


def item_description(name, kind, minutes):
    label = "产品" if kind == "product" else "服务" if kind == "service" else "项目"
    return f"{label}「{name}」" + (f" {minutes} 分钟" if minutes else "")


def item_mismatch(item, name, kind, remaining):
    recorded = item_description(name, kind, item.get("minutes"))
    same = [x for x in remaining if normalized(x["name"]) == normalized(name)]
    candidates = same or [x for x in remaining if x["amount"] == item["subtotal"]]
    if len(candidates) == 1:
        x = candidates[0]
        ticket = item_description(x["name"], x["kind"], x["minutes"])
        return f"项目不一致。小票识别为{ticket}，收银录入{recorded}，请核对原图和原单。"
    return f"项目未匹配。收银录入{recorded}，小票未找到相同名称、类别和规格，请核对原图。"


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
            raise Difference(item_mismatch(item, name, kind, remaining))
        product = found[0]["kind"] == "product"
        if any(x["kind"] != found[0]["kind"] for x in found):
            raise Difference("同名服务与产品无法区分，请核对原图。")
        def total(key):
            return sum(line[key] for line in found)
        unit = "件" if product else "份"
        checks = [
            ("数量", "quantity", item.get("units", item["qty"]), unit),
            ("加钟", "extra", item["extra"], "次"),
            ("加钟金额", "extra_amount", item["extra_price"] * item["extra"], ""),
            ("项目实收", "amount", item["subtotal"], ""),
        ]
        if "waived_fen" in item:
            checks.append(("折免", "waived", item["waived_fen"], ""))
        if "named_qty" in item:
            checks.extend([("点钟", "named", item["named_qty"], "份"),
                           ("选钟", "selected", item.get("selected_qty", 0), "份")])
        for title, field, recorded, suffix in checks:
            actual = total(field)
            if actual != recorded:
                a, b = (f"{actual} {suffix}", f"{recorded} {suffix}") if suffix else (yuan(actual), yuan(recorded))
                raise Difference(f"项目「{name}」{title}不一致。小票 {a}，收银录入 {b}，请核对原图。")
        for line in found:
            if not product and (line["amount"]-line["extra_amount"] != line["quantity"]*item["price"]
                                or line["extra_amount"] != line["extra"]*item["extra_price"]):
                raise Difference("票面项目单价与原单不符，请核对原图。")
            line["name"] = name
            remaining.remove(line)
    if any(x["kind"] != "product" or x["amount"] for x in remaining):
        missing = next(x for x in remaining if x["kind"] != "product" or x["amount"])
        raise Difference(f"小票项目「{missing['name']}」实收 {yuan(missing['amount'])}，收银未匹配，请核对是否漏录。")
    return result


def evaluate(row, data):
    # Historical scans predate the photo-quality signal.
    reason = retake_reason(data) if "photo_issue" in data else ""
    if reason and not (data.get("products_only") and data.get("photo_issue") in ("", "clear")):
        raise Difference("请重拍门店结账单。" + reason)
    if data.get("preview"):
        raise Difference("票面是预览单，请补拍正式门店结账单。")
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
        # Legacy caches sometimes copied the store bill number into local_id.
        if not (data["local_id"] in bills and len(data["local_id"]) >= 5):
            raise Difference("照片中的收银单号与本单不符，请核对原图。")
    row_tail = dict(row).get("row_tail") or dict(row).get("card_tail") or ""
    if data.get("card_tail") and row_tail and data["card_tail"] != row_tail:
        raise Difference("消费小票上的卡尾号与本单不符，请核对原图。")
    if row["day"] and data["day"] and row["day"] != data["day"]:
        raise Difference("营业日和票面日期不同，请核对原图。")
    if row["payment"] and data["payment"] and normalized(row["payment"]) != normalized(data["payment"]):
        raise Difference("付款门店与票面不符，请核对原图。")
    check_payments(row, data)
    basket = json.loads(row["basket"])
    entry_notice = ""
    try:
        lines = project(basket, data)
    except Difference:
        alternative = project_custom_extra(row, basket, data)
        if not alternative:
            raise
        lines, entry_notice = alternative
    partial = data.get("products_only", False) or any(x["name"] == "未辨认产品" for x in lines)
    return dict(ids=[row["id"]], bill=" / ".join(bills), bills=bills, source="AI 识别", lines=lines, partial=partial, entry_notice=entry_notice,
                note="商品名称待核对，已按可辨数量和金额统计。" if partial else "",
                outside=row["outside"], automatic=True, payment=data["payment"], room=data["room"],
                day=data["day"], hand_tag=data["hand_tag"])


def candidates(db, where, args):
    return db.execute("""
        SELECT d.id,d.request_key,d.card_id,sc.store,sc.ticket_total,substr(d.created,1,10) AS posted_day,
               d.amount AS amount, c.tail AS row_tail, sc.business_day AS business_day,
               m.hand_tag AS m_hand, m.room AS m_room, m.technician AS m_tech, m.payment_label AS m_pay,
               (SELECT COALESCE(SUM(x.amount),0) FROM debits x WHERE x.root_id=d.id) AS supplements,
               (SELECT COALESCE(SUM(cr.amount),0) FROM credits cr WHERE cr.debit_id=d.id) AS refund_amount,
               s.sha256,coalesce(r.id,0) AS revision,coalesce(r.proposed,d.lines) AS basket,
               coalesce(sc.outside,g.external_paid,0) AS outside,coalesce(nullif(sc.bill,''),m.bill_no) AS bill,
               coalesce(nullif(sc.payment_store,''),m.payment_label) AS payment,
               CASE WHEN sc.bill!='' THEN sc.business_day END AS day,
               (SELECT COUNT(*) FROM receipt_scans other JOIN debits x ON x.request_key=other.order_key
                      WHERE other.sha256=s.sha256 AND x.root_id IS NULL) AS copies
        FROM debits d JOIN receipt_scans s ON s.order_key=d.request_key
        JOIN cards c ON c.id=d.card_id
        LEFT JOIN sale_context sc ON sc.debit_id=d.id
        LEFT JOIN manual_debit_meta m ON m.order_key=d.request_key
        LEFT JOIN gift_tenders g ON g.order_key=d.request_key
        LEFT JOIN requests r ON r.id=(SELECT MAX(v.id) FROM requests v WHERE v.debit_id=d.id AND v.status='approved')
        WHERE d.root_id IS NULL AND (""" + where + ")", args)


def read_cached(state, row):
    file = path(state, row["request_key"], row["sha256"])
    record = json.loads(file.read_text(encoding="utf8"))
    detail = record.get("detail")
    if record.get("sha256") != row["sha256"] or not isinstance(detail, dict):
        raise Difference("图片或项目已变更，请重新核对。")
    current = (record.get("version") == VERSION and record.get("revision") == row["revision"])
    return detail, current


def read_detail(state, row):
    detail, current = read_cached(state, row)
    if not current:
        raise Difference("图片或项目已变更，请重新核对。")
    return detail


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


def _join_unique(values):
    result = []
    for v in values:
        if v and v not in result:
            result.append(v)
    return result


def build_insight(row, detail, current=True, matched=False, issue="", review=None):
    """Read-only per-paper transcription and field comparison; never changes basket or ledger."""
    r = dict(row)
    raw_papers = papers_of(detail)
    papers = []
    for p in raw_papers:
        if p.get("kind") == "card":
            techs = p.get("technicians") or []
            papers.append(dict(
                kind="card", title="尊享卡消费小票" + (f" {p.get('local_id')}" if p.get("local_id") else ""),
                local_id=p.get("local_id") or "", bill=p.get("bill") or "", tail=p.get("tail") or "",
                card_paid=p.get("card_paid"), payment_label=p.get("payment_label") or "",
                room=p.get("room") or "", hand_tag=clean_hand(p.get("hand_tag") or ""), day=p.get("day") or "",
                technicians=techs, technician_text="/".join(techs), lines=[], preview=False, tenders=[]))
        elif p.get("kind") == "store":
            lines = []
            for x in p.get("lines") or []:
                mode = x.get("mode") or ""
                lines.append(dict(name=x.get("name") or "未辨认产品", minutes=x.get("minutes"), mode=mode,
                                  tech=x.get("tech") or "", qty=x.get("qty"), due=x.get("due"), paid=x.get("paid")))
            line_paid_sum = (sum(x["paid"] for x in lines)
                             if lines and all(type(x["paid"]) is int for x in lines) else None)
            line_due_sum = (sum(x["due"] for x in lines)
                            if lines and all(type(x["due"]) is int for x in lines) else None)
            paid = p.get("paid")
            discrepancy = bool(lines) and (paid is None or (line_paid_sum is not None and paid != line_paid_sum))
            total_note = ""
            if lines and discrepancy:
                total_note = ("票底合计数字未读清，下方合计按逐行实收汇总展示。" if paid is None else
                              f"票底合计 {yuan(paid)} 与逐行实收汇总 {yuan(line_paid_sum)} 不一致，已按逐行实收展示，请核对原图。")
            techs = list(p.get("technicians") or [])
            if not techs:
                for x in lines:
                    if x["tech"] and x["mode"] in (*MODES, "加") and x["tech"] not in techs:
                        techs.append(x["tech"])
            if p.get("preview"):
                title = "门店预览单（无正式结账单号）"
            else:
                title = f"门店结账单 {p['bill']}" if p.get("bill") else "门店结账单（票号未读清）"
            papers.append(dict(
                kind="store", title=title, bill=p.get("bill") or "", preview=bool(p.get("preview")),
                day=p.get("day") or "", room=p.get("room") or "", hand_tag=clean_hand(p.get("hand_tag") or ""),
                technicians=techs, technician_text="/".join(techs), tenders=p.get("tenders") or [],
                due=p.get("due") if p.get("due") is not None else line_due_sum, paid=paid,
                line_paid_sum=line_paid_sum, total_discrepancy=discrepancy, total_note=total_note, lines=lines))

    store_papers = [p for p in papers if p["kind"] == "store"]
    formal_papers = [p for p in store_papers if not p["preview"]]
    card_papers = [p for p in papers if p["kind"] == "card"]
    fields = []

    def add_field(label, ticket_text, recorded_text, ok, note="", ticket_only=False, record_only=False):
        if ticket_only:
            status = "ticket_only"
        elif record_only:
            status = "record_only"
        else:
            status = "match" if ok else "diff"
        fields.append(dict(label=label, ticket=ticket_text, recorded=recorded_text, status=status, note=note))

    rec_bill = r.get("bill") or ""
    formal_bills = _join_unique(p["bill"] for p in formal_papers if p["bill"])
    has_preview = any(p["preview"] for p in store_papers)
    if formal_bills:
        rec_bill_num = settlements.number(rec_bill) if rec_bill else ""
        ok = bool(rec_bill_num) and rec_bill_num in [settlements.number(b) for b in formal_bills]
        note = "照片含多张结账单，本单号对应其中一张，各张明细已分开抄录。" if ok and len(formal_bills) > 1 else (
            "当前记录填写的结账单号不在票面结账单中。" if rec_bill and not ok else "")
        add_field("结账单号", " / ".join(formal_bills), rec_bill or "（原记录未填）", ok, note=note,
                  ticket_only=not rec_bill)
    elif has_preview:
        add_field("结账单号", "预览单（无正式结账单号）", rec_bill or "（原记录未填）", not rec_bill,
                  note="预览单不能作为正式结账凭证，请补拍正式门店结账单。" if not rec_bill else "照片是预览单，原记录已有正式结账单号。",
                  ticket_only=not rec_bill)
    elif rec_bill:
        add_field("结账单号", "（票面未读到）", rec_bill, False, record_only=True)

    c_ids = _join_unique(p["local_id"] for p in card_papers if p["local_id"])
    if c_ids:
        ok = str(r.get("id")) in c_ids
        add_field("收银单号", " / ".join(c_ids), str(r.get("id")), ok,
                  note="消费小票的收银单号与本单编号不同，请确认是否关联了别单照片。" if not ok else "",
                  ticket_only=False)

    tails = _join_unique(p["tail"] for p in card_papers if p["tail"])
    if tails:
        rec_tail = r.get("row_tail") or ""
        add_field("卡尾号", " / ".join(tails), rec_tail or "（未读到卡号）", rec_tail in tails, ticket_only=not rec_tail)

    def cross_paper_field(label, s_values, c_values, recorded, note_conflict, note_diff):
        rec_clean = recorded or ""
        if not s_values and not c_values:
            if rec_clean:
                add_field(label, "（票面未读到）", rec_clean, False, record_only=True)
            return
        if s_values and c_values and tag_key(s_values) != tag_key(c_values):
            t_text = f"结账单 {'/'.join(s_values)} ｜ 消费小票 {'/'.join(c_values)}"
            add_field(label, t_text, rec_clean or "（原记录未填）", False, note=note_conflict)
            return
        chosen = s_values or c_values
        t_text = " / ".join(chosen)
        ok = bool(rec_clean) and tag_key(chosen) == tag_key(rec_clean)
        add_field(label, t_text, rec_clean or "（原记录未填）", ok, note="" if ok or not rec_clean else note_diff,
                  ticket_only=not rec_clean)

    cross_paper_field("手牌", _join_unique(p["hand_tag"] for p in store_papers if p["hand_tag"]),
                      _join_unique(p["hand_tag"] for p in card_papers if p["hand_tag"]),
                      clean_hand(r.get("m_hand") or ""), "结账单与消费小票的手牌号不同，请核对原图。",
                      "票面手牌与原记录填写的手牌不一致。")
    cross_paper_field("房间", _join_unique(p["room"] for p in store_papers if p["room"]),
                      _join_unique(p["room"] for p in card_papers if p["room"]),
                      r.get("m_room") or "", "结账单与消费小票上的房间不同，请核对实际服务房间。",
                      "票面房间与原记录填写的房间不一致。")

    s_techs = []
    for p in (formal_papers or store_papers):
        for t in p["technicians"]:
            if t not in s_techs:
                s_techs.append(t)
    c_techs = next((p["technicians"] for p in card_papers if p["technicians"]), [])
    rec_tech = r.get("m_tech") or ""
    if s_techs or c_techs:
        if s_techs and c_techs and tag_key(s_techs) != tag_key(c_techs):
            t_text = f"结账单 {'/'.join(s_techs)} ｜ 消费小票 {'/'.join(c_techs)}"
            add_field("技师", t_text, "/".join(ordered_tags(rec_tech)) or "（原记录未填）", False,
                      note="结账单与消费小票技师不一致，技师统计以门店结账单逐行为准。")
        else:
            chosen = s_techs or c_techs
            ok = bool(rec_tech) and tag_key(chosen) == tag_key(rec_tech)
            add_field("技师", "/".join(chosen), "/".join(ordered_tags(rec_tech)) or "（原记录未填）", ok,
                      ticket_only=not rec_tech)
    elif rec_tech:
        add_field("技师", "（票面未读到技师）", "/".join(ordered_tags(rec_tech)), False, record_only=True)

    c_pay = next((p["payment_label"] for p in card_papers if p["payment_label"]), "")
    rec_pay = r.get("payment") or r.get("m_pay") or ""
    if c_pay or rec_pay:
        add_field("付款门店", c_pay or "（票面未载付款门店）", rec_pay or "（原记录未填）",
                  bool(c_pay and rec_pay and normalized(c_pay) == normalized(rec_pay)),
                  ticket_only=bool(c_pay and not rec_pay), record_only=bool(rec_pay and not c_pay))

    t_day = next((p["day"] for p in formal_papers if p["day"]), "") or next(
        (p["day"] for p in card_papers if p["day"]), "") or next((p["day"] for p in store_papers if p["day"]), "")
    rec_day = r.get("business_day") or r.get("day") or r.get("posted_day") or ""
    if t_day:
        preview_date = has_preview and not formal_papers and not any(p["day"] == t_day for p in card_papers)
        add_field("消费日期", t_day, rec_day or "（未填营业日）", t_day == rec_day, ticket_only=not rec_day,
                  note="预览单取打印日期，非正式结账营业日。" if preview_date else "")

    card_paid = next((p["card_paid"] for p in card_papers if type(p.get("card_paid")) is int), None)
    net = posted_net(r)
    if card_paid is not None:
        add_field("消费小票卡扣", yuan(card_paid), yuan(net) if net is not None else "（未读到净扣）",
                  net is not None and card_paid == net,
                  note="" if net is None or card_paid == net else "小票实际扣款与本单当前净扣（含补扣、退款）不一致，请核对。")

    notes = []
    if has_preview:
        notes.append("照片包含门店预览单，预览单不作为正式结账依据；已分开抄录票面项目，补拍正式结账单后可重新自动核对。")
    if not current:
        notes.append("原单在识别后发生过更正或退回，以下按当时识别结果分列展示，不替换当前统计。")
    shared = r.get("copies", 1) > 1
    # A validated historical review records payments beyond the original basket.
    # An automatic review instead repeats the outside amount already entered at checkout.
    reviewed_extra = 0
    if current and matched and not shared and review and not review.get("automatic") and review["ids"] == [r["id"]]:
        reviewed_extra = review["outside"]
    funding_issue = ""
    if shared:
        notes.append("同图关联多笔扣款，请按整票核对。")
    elif current and formal_papers and not detail.get("conflict"):
        try:
            check_payments(dict(r, outside=(r.get("outside") or 0) + reviewed_extra), detail)
        except Difference as exc:
            funding_issue = str(exc)
    if matched:
        notes.append("票面项目、钟类、技师、数量与折免已核对通过并自动填入核对统计，各张纸原始内容如下。")
    else:
        if detail.get("conflict"):
            notes.append("同框票据字段存在冲突，已分列展示各张纸内容，暂不并入核对统计。")
        elif not formal_papers and not has_preview:
            notes.append("照片未提供可核对的正式门店结账单明细（可能只有消费小票），已把识别到的票面内容单独列出。")
        notes.append("以上为票面逐项抄录与原记录比对，未改动扣款金额、余额或手工复核结论。")

    return dict(source="AI 识别", auto_matched=bool(matched), current=bool(current), note=" ".join(notes),
                papers=papers, fields=fields, shared=shared, conflict=bool(detail.get("conflict")),
                funding_issue=funding_issue, reviewed_extra=reviewed_extra)


def load_insights(db, state, where, args, reviews, insights, issues=None):
    """Attach per-paper evidence to records even when auto reconciliation is incomplete."""
    if not (Path(state) / DIRECTORY).is_dir():
        return
    for row in candidates(db, where, args):
        try:
            detail, current = read_cached(state, row)
        except (OSError, ValueError, KeyError, Difference):
            continue
        review = reviews.get(row["id"])
        try:
            insights[row["id"]] = build_insight(
                row, detail, current=current, matched=bool(review and not review.get("partial")),
                issue=(issues or {}).get(row["id"], ""), review=review)
        except Exception:
            continue
