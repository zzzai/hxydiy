"""Print views and Excel-compatible exports of posted ledger entries."""
import csv
import io
import json
from tempfile import SpooledTemporaryFile

from flask import render_template, send_file

import cashier
import settlements
import receipt_reviews
from catalog import CUSTOM_SKU, RuleError, line_key


def search_filter(query, exact=False, reviews=None):
    conditions, args = _search(query, exact)
    if not exact and query and reviews:
        number = settlements.number(query)
        ids = [did for did, r in reviews.items() if any(
            bill and settlements.number(bill) == number for bill in r.get("bills", [r.get("bill")]))]
        if ids:
            return ["(" + conditions[0] + " OR d.id IN (" + ",".join("?" for _ in ids) + "))"], [*args, *ids]
    return conditions, args


def _search(query, exact=False):
    if not query:
        return [], []
    if not exact:
        bill = settlements.number(query)
        lookup = "EXISTS(SELECT 1 FROM sale_context sc WHERE sc.debit_id=d.id AND sc.bill=?)"
        if not bill.isascii() or not bill.isdigit() or len(bill) > 18:
            if not settlements.valid_bill(bill):
                raise RuleError("请输入有效结账单号、收银单号或卡尾号")
            return [lookup], [bill]
        query = bill
    if not query.isascii() or not query.isdigit() or len(query) > (19 if exact else 18):
        raise RuleError("请输入收银单号或卡号后四位")
    bill = "(EXISTS(SELECT 1 FROM manual_debit_meta mm WHERE mm.order_key=d.request_key AND mm.bill_no=?))"
    if not exact:
        bill = "(" + bill + " OR " + lookup + ")"
    if len(query) == 4 and not exact:
        return ["(d.id=? OR c.tail=? OR c.phone_tail=? OR " + bill + ")"], [int(query), query, query, query, query]
    if exact:
        if int(query) >= 2**63:
            raise RuleError("无效收银单号")
        return ["d.id=?"], [int(query)]
    return ["(d.id=? OR " + bill + ")"], [int(query), query, query]


def scope(staff, conditions, args, exact=False):
    if staff["role"] != "admin" and exact:
        conditions = [*conditions, "(d.staff_id=? OR EXISTS(SELECT 1 FROM receipt_assignments a WHERE a.debit_id=d.id AND a.cashier_id=?) "
                      "OR EXISTS(SELECT 1 FROM requests r WHERE (r.debit_id=d.id OR r.extra_debit=d.id) AND r.requester=?) "
                      "OR EXISTS(SELECT 1 FROM debits root WHERE root.id=d.root_id AND root.staff_id=?))"]
        args = [*args, *([staff["id"]] * 4)]
    elif staff["role"] != "admin":
        conditions = [*conditions, "d.staff_id=?"]
        args = [*args, staff["id"]]
    return " AND ".join(conditions) or "1=1", args


def entries(db, staff, query, exact=False, *, conditions=(), extra_args=(), reviews=None):
    where, args = scope(staff, *search_filter(query, exact, reviews), exact=exact)
    if conditions:
        where = " AND ".join([where, *conditions])
        args = [*args, *extra_args]
    rows = db.execute("""SELECT d.id,d.root_id,d.card_id,d.request_key,d.created,COALESCE(os.username,s.username) AS username,c.tail,d.before_amount,d.amount,d.after_amount,
        gt.external_paid,gt.note AS gift_note,d.lines,COALESCE(m.id,md.id) AS manual_id,
        COALESCE(v.username,a.username,mad.username) AS approver,u.username AS requester,
        md.evidence_ref AS manual_evidence_ref,md.reason AS manual_reason,
        mm.bill_no AS manual_bill_no,mm.hand_tag AS manual_hand_tag,mm.room AS manual_room,
        mm.technician AS manual_technician,mm.payment_label AS manual_payment_label,mm.note AS manual_note,
        CASE WHEN EXISTS(SELECT 1 FROM receipt_scans rs WHERE rs.order_key=d.request_key) THEN 1 ELSE 0 END AS has_receipt_image,
        (SELECT COALESCE(SUM(c.amount),0) FROM credits c WHERE c.debit_id=d.id) AS refund_amount,
        CASE WHEN d.root_id IS NULL THEN
            (SELECT last.proposed FROM requests last WHERE last.debit_id=d.id AND last.status='approved' ORDER BY last.id DESC LIMIT 1)
        END AS final_items,
        CASE WHEN r.id IS NOT NULL THEN COALESCE((SELECT prev.proposed FROM requests prev WHERE prev.debit_id=root.id
            AND prev.id<r.id AND prev.status='approved' ORDER BY prev.id DESC LIMIT 1),root.lines) END AS prior,
        CASE WHEN md.id IS NOT NULL AND mad.role='admin' THEN '管理员核验' WHEN md.id IS NOT NULL THEN '收银员凭证核销' WHEN m.id IS NOT NULL THEN '人工核验'
             WHEN p.order_key IS NOT NULL THEN '消费密码' ELSE '短信验证' END AS verification
        FROM debits d JOIN cards c ON c.id=d.card_id LEFT JOIN gift_tenders gt ON gt.order_key=d.request_key
        LEFT JOIN pin_authorizations p ON p.order_key=d.request_key
        JOIN staff s ON s.id=d.staff_id LEFT JOIN manual_sales m ON m.order_key=d.request_key
        LEFT JOIN manual_debits md ON md.order_key=d.request_key LEFT JOIN staff mad ON mad.id=md.admin_id
        LEFT JOIN manual_debit_meta mm ON mm.order_key=d.request_key
        LEFT JOIN staff a ON a.id=m.reviewer LEFT JOIN debits root ON root.id=d.root_id
        LEFT JOIN staff os ON os.id=root.staff_id LEFT JOIN requests r ON r.extra_debit=d.id
        LEFT JOIN staff v ON v.id=r.reviewer LEFT JOIN staff u ON u.id=r.requester WHERE """ + where + " ORDER BY d.id DESC", args)
    for row in rows:
        entry = dict(row)
        entry["items"] = json.loads(entry.pop("lines"))
        entry.update(settlements.amounts(db, row))
        info = settlements.context(db, row)
        entry["store"] = info.get("store", "")
        entry["day"] = info.get("business_day", row["created"][:10])
        entry["manual_payment_label"] = info.get("payment_store") or entry["manual_payment_label"]
        entry["manual_bill_no"] = info.get("bill") or entry["manual_bill_no"]
        entry["external_paid"] = 0 if row["root_id"] else info.get("outside", row["external_paid"] or 0)
        final = entry.pop("final_items")
        entry["effective_summary"] = line_summary(json.loads(final)) if final else line_summary(entry["items"]) if entry["root_id"] else ""
        prior = entry.pop("prior")
        if prior is not None:
            entry["changes"] = difference_summary(json.loads(prior), entry["items"])
        elif entry["root_id"]:
            entry["changes"] = "历史补扣，项目差额待核对"
        else:
            entry["changes"] = line_summary(entry["items"])
        yield entry


def payment_stores(db, staff):
    where, args = scope(staff, ["d.root_id IS NULL", "trim(coalesce(sc.payment_store,mm.payment_label)) != ''"], [])
    return [row[0] for row in db.execute(
        "SELECT DISTINCT trim(coalesce(sc.payment_store,mm.payment_label)) FROM debits d "
        "LEFT JOIN sale_context sc ON sc.debit_id=d.id LEFT JOIN manual_debit_meta mm ON mm.order_key=d.request_key WHERE " + where + " ORDER BY 1", args)]


def consumption_lines(db, staff, conditions, args, exact=False, reviews=None):
    # Each original sale contributes its latest approved basket once, including zero-value corrections.
    where, args = scope(staff, [*conditions, "d.root_id IS NULL"], args, exact)
    orders = db.execute("""
        SELECT d.id, d.card_id, d.created, c.tail, coalesce(sc.payment_store,mm.payment_label) AS payment_label, mm.technician,
               sc.store,sc.business_day,coalesce(sc.bill,mm.bill_no) AS bill,
               coalesce(sc.outside,gt.external_paid,0) AS outside,
               COALESCE((SELECT r.proposed FROM requests r
                         WHERE r.debit_id=d.id AND r.status='approved' ORDER BY r.id DESC LIMIT 1),
                        d.lines) AS basket
        FROM debits d JOIN cards c ON c.id=d.card_id
        LEFT JOIN manual_debit_meta mm ON mm.order_key=d.request_key
        LEFT JOIN sale_context sc ON sc.debit_id=d.id LEFT JOIN gift_tenders gt ON gt.order_key=d.request_key
        WHERE """ + where + " ORDER BY d.id DESC", args)
    reviews = reviews or {}
    # For a split payment count services once, and only if the whole ticket is in scope.
    grouped = {i for i, t in reviews.items() if len(t["ids"]) > 1}
    matched = set()
    if grouped:
        marks = ",".join("?" for _ in grouped)
        matched = {r[0] for r in db.execute(
            f"SELECT d.id FROM debits d JOIN cards c ON c.id=d.card_id WHERE d.id IN ({marks}) AND ({where})",
            [*grouped, *args])}
    for order in orders:
        ticket = reviews.get(order["id"])
        if ticket and (order["id"] not in grouped or matched.issuperset(ticket["ids"])):
            if order["id"] != ticket["ids"][0]:
                continue
            if ticket.get("payment") and not order["payment_label"]:
                order = dict(order, payment_label=ticket["payment"])
            for index, line in enumerate(ticket["lines"]):
                yield order, {**line, "unrecorded": 0, "ids": ticket["ids"], "bill": line.get("bill", ticket["bill"]),
                              "source": ticket["source"], "note": ticket["note"],
                              "outside": ticket["outside"] if index == 0 else 0}
            continue
        for index, line in enumerate(json.loads(order["basket"])):
            kind = service_type(line)
            service = kind == "service"
            named = line.get("named_qty")
            yield order, {
                "kind": kind,
                "name": (line.get("description") or "原单未填说明") if line["sku"] == CUSTOM_SKU else line["name"],
                "minutes": line["minutes"],
                "quantity": line.get("units", line["qty"]),
                "queued": line["qty"] - named - line.get("selected_qty", 0) if named is not None else 0,
                "named": named or 0,
                "unrecorded": line["qty"] if service and named is None else 0,
                "selected": line.get("selected_qty", 0), "waived": line.get("waived_fen", 0),
                "outside": order["outside"] if index == 0 else 0, "bill": order["bill"],
                "note": "仅筛中部分分单，按原扣款行列示" if ticket else "",
                "extra": line["extra"],
                "extra_amount": line["extra"] * line["extra_price"],
                "amount": line["subtotal"],
            }


def consumption_summary(db, staff, conditions, args, exact=False, reviews=None):
    groups = {}
    totals = dict(services=0, products=0, unclassified=0, queued=0, named=0, unrecorded=0,
                  extra=0, extra_amount=0, amount=0, selected=0, waived=0, outside=0)
    members, orders = set(), set()
    partial = False
    quantity_fields = {"service": "services", "product": "products", "unknown": "unclassified"}
    for order, item in consumption_lines(db, staff, conditions, args, exact, reviews):
        partial |= item.get("note") == "仅筛中部分分单，按原扣款行列示"
        key = (item["kind"], item["name"], item["minutes"])
        if key not in groups:
            groups[key] = dict(kind=key[0], name=key[1], minutes=key[2], members=set(), orders=set(),
                               quantity=0, queued=0, named=0, unrecorded=0, extra=0, extra_amount=0, amount=0,
                               selected=0, waived=0)
        group = groups[key]
        members.add(order["card_id"])
        orders.update(item.get("ids", [order["id"]]))
        totals["outside"] += item["outside"]
        group["members"].add(order["card_id"])
        group["orders"].add(order["id"])
        group["quantity"] += item["quantity"]
        totals[quantity_fields[item["kind"]]] += item["quantity"]
        for field in ("queued", "named", "selected", "unrecorded", "extra", "extra_amount", "amount", "waived"):
            group[field] += item[field]
            totals[field] += item[field]
    for group in groups.values():
        group["members"] = len(group["members"])
        group["orders"] = len(group["orders"])
    rows = sorted(groups.values(), key=lambda g: (-g["quantity"], -g["amount"], g["name"], g["minutes"] or 0))
    return {"totals": totals, "members": len(members), "orders": len(orders), "rows": rows, "partial": partial}


def export_consumption(db, staff, conditions, args, exact=False, reviews=None):
    kinds = {"service": "服务项目", "product": "产品", "unknown": "未分类"}
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["原单号", "原单时间", "卡尾号", "付款门店", "技师", "类别", "项目或产品", "时长（分钟）",
                     "数量", "单位", "排钟（份）", "点钟（份）", "钟类未记录（份）", "加钟（次）",
                     "加钟金额（元）", "含加钟合计（元）", "选钟（份）", "餐券折免（元）", "其他实付（元，整票仅列一次）",
                     "结账单号", "数据来源", "备注", "服务门店", "营业日"])
    for order, line in consumption_lines(db, staff, conditions, args, exact, reviews):
        clocks = [line["queued"], line["named"], line["unrecorded"], line["extra"],
                  yuan(line["extra_amount"])] if line["kind"] == "service" else [""] * 5
        ids = "、".join(map(str, line.get("ids", [order["id"]])))
        writer.writerow([ids, order["created"], order["tail"], sheet_text(order["payment_label"]),
                         sheet_text(line.get("technician", order["technician"])), kinds[line["kind"]], sheet_text(line["name"]),
                         line["minutes"] or "", line["quantity"], {"service": "份", "product": "件", "unknown": "行"}[line["kind"]],
                         *clocks, yuan(line["amount"]), line["selected"] if line["kind"] == "service" else "",
                         yuan(line["waived"]), yuan(line["outside"]), sheet_text(line.get("bill")),
                         sheet_text(line.get("source", "原单")), sheet_text(line.get("note")), sheet_text(order["store"]), order["business_day"] or order["created"][:10]])
    return send_file(io.BytesIO(output.getvalue().encode("utf-8-sig")), mimetype="text/csv", as_attachment=True,
                     download_name="hetang-items-" + cashier.now()[:10] + ".csv", conditional=False, etag=False)


def summarize(db, staff, conditions=(), extra_args=(), exact=False):
    where, args = scope(staff, list(conditions), list(extra_args), exact)
    row = db.execute("""
        SELECT COUNT(*) AS count,COALESCE(SUM(d.amount-p.returned),0) AS amount,
               COALESCE(SUM(p.returned),0) AS refunds,
               COUNT(DISTINCT CASE WHEN d.amount>p.returned THEN d.card_id END) AS members,
               -- Refunds can reopen a card. Attribute a current zero only to the latest principal debit.
               COUNT(DISTINCT CASE WHEN gt.order_key IS NULL AND c.opening>0
                   AND d.after_amount=0 AND d.amount>p.returned
                   AND (SELECT available FROM principal_balances WHERE id=d.card_id)=0
                   AND NOT EXISTS (
                       SELECT 1 FROM debits newer WHERE newer.card_id=d.card_id AND newer.id>d.id
                       AND NOT EXISTS (SELECT 1 FROM gift_tenders g WHERE g.order_key=newer.request_key)
                   ) THEN d.card_id END) AS cleared_members,
               COALESCE(SUM(CASE WHEN gt.order_key IS NULL THEN d.amount-p.returned ELSE 0 END),0) AS principal_debit,
               COALESCE(SUM(CASE WHEN gt.order_key IS NOT NULL THEN d.amount-p.returned ELSE 0 END),0) AS gift_debit,
               COUNT(CASE WHEN d.root_id IS NULL AND d.amount > p.returned AND rs.order_key IS NULL THEN 1 END) AS pending_receipts
        FROM debits d JOIN cards c ON c.id=d.card_id JOIN posted_amounts p ON p.id=d.id
        LEFT JOIN gift_tenders gt ON gt.order_key=d.request_key
        LEFT JOIN receipt_scans rs ON rs.order_key=d.request_key WHERE """ + where, args).fetchone()
    result = dict(row)
    # Both desk roles see store-wide totals, never unscoped transaction rows.
    if staff["role"] in ("admin", "cashier"):
        result["remaining_principal"] = db.execute("SELECT COALESCE(SUM(available),0) FROM principal_balances").fetchone()[0]
        result["remaining_gift"] = db.execute("SELECT COALESCE(SUM(available),0) FROM gift_balances").fetchone()[0]
    return result


def yuan(fen):
    return ("-" if fen < 0 else "") + f"{abs(fen) // 100}.{abs(fen) % 100:02d}"


def service_type(line):
    if line["sku"] != CUSTOM_SKU:
        return "service"
    return line.get("kind", "unknown")


def booking_label(line):
    if service_type(line) == "product":
        return f'产品 {line["units"]} 件'
    if service_type(line) == "unknown":
        return "未分类"
    if "named_qty" not in line:
        return "钟类未记录"
    named = line["named_qty"]
    selected = line.get("selected_qty", 0)
    queued = line["qty"] - named - selected
    return "，".join(f"{label} {count} 份" for label, count in (("排钟", queued), ("点钟", named), ("选钟", selected)) if count)


def line_label(line):
    if line["sku"] == CUSTOM_SKU:
        label = line.get("description") or "原单未填说明"
        price_label = "本行合计" if service_type(line) == "product" else "手输单价"
        return f'{line["name"]} · {label}（{price_label} {yuan(line["price"])} 元） · {booking_label(line)}'
    extra = f'，加钟 {line["extra"]} 次' if line["extra"] else ""
    return f'{line["name"]} {line["minutes"]}分钟 × {line["qty"]}{extra} · {booking_label(line)}'


def line_summary(lines):
    return " / ".join(f"{line_label(line)}（{yuan(line['subtotal'])}元）" for line in lines)


def difference_summary(previous, current):
    before, after = ({line_key(line): line for line in group} for group in (previous, current))
    changes = []
    for key in dict.fromkeys((*before, *after)):
        old, new = before.get(key, {}), after.get(key, {})
        line = new or old
        if old and new and booking_label(old) != booking_label(new):
            changes.append(f"{line.get('description') or line['name']} {booking_label(old)} → {booking_label(new)}")
        if line["sku"] == CUSTOM_SKU:
            original = old.get("subtotal", 0)
            updated = new.get("subtotal", 0)
            label = line.get("description") or "原单未填说明"
            suffix = "" if old and new else " · " + booking_label(line)
            renamed = old and new and old.get("description") != new.get("description")
            if renamed:
                label = f"{old.get('description') or '原单未填说明'} → {label}"
            if original != updated or renamed:
                changes.append(f"{line['name']} · {label} {yuan(original)} → {yuan(updated)} 元（差额 {yuan(updated - original)} 元）{suffix}")
            continue
        parts = []
        for field, label in (("qty", "份数"), ("extra", "加钟次数")):
            delta = new.get(field, 0) - old.get(field, 0)
            if delta:
                parts.append(f"{label} {delta:+d}")
        suffix = "" if old and new else " · " + booking_label(line)
        amount = new.get("subtotal", 0) - old.get("subtotal", 0)
        if parts or amount:
            changes.append(f"{line['name']} {line['minutes']}分钟 {'，'.join(parts)}（{yuan(amount)}元）{suffix}")
    return " / ".join(changes)


def sheet_text(value):
    value = value or ""
    return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r", "\n")) else value


def receipt_status(db, row, reviews):
    if row["root_id"]:
        return "随原单"
    if row["amount"] + row["supplements"] <= row["refund_amount"]:
        return "已全退"
    if not row["has_receipt_image"]:
        return "待补"
    token = receipt_reviews.check_token(db, row["id"])
    if receipt_reviews.complete(reviews.get(row["id"])) and reviews[row["id"]].get("automatic"):
        return "AI 已核对"
    return "票面已复核" if receipt_reviews.complete(reviews.get(row["id"])) or receipt_reviews.checked(db, row["id"], token) else "已上传待核对"


def export_csv(db, staff, query, exact=False, *, conditions=(), extra_args=(), reviews=None):
    rows = entries(db, staff, query, exact, conditions=conditions, extra_args=extra_args, reviews=reviews)
    file = SpooledTemporaryFile(max_size=1024 * 1024, mode="w+b")
    text = io.TextIOWrapper(file, encoding="utf-8-sig", newline="")
    try:
        writer = csv.writer(text)
        writer.writerow(["单号", "类型", "关联原单", "交易时间", "卡尾号", "经手收银员", "核验方式",
                         "批准人", "扣前余额（元）", "实际扣款（元）", "退款/冲正（元）", "扣后余额（元）", "本次项目变化", "更正申请人",
                         "更正后的完整项目（供核对）", "扣款来源", "另收金额（元）", "收银备注",
                         "结账单号", "手牌号", "房间", "技师", "付款门店", "核销说明", "小票状态", "服务门店", "营业日", "原单补扣合计（元）", "原单净扣（元）"])
        for r in rows:
            review = (reviews or {}).get(r["id"], {})
            if review:
                r["manual_bill_no"] = r["manual_bill_no"] or review.get("bill")
                r["manual_hand_tag"] = r["manual_hand_tag"] or review.get("hand_tag")
                r["manual_room"] = r["manual_room"] or review.get("room")
                r["manual_payment_label"] = r["manual_payment_label"] or review.get("payment")
                r["manual_technician"] = r["manual_technician"] or "/".join(dict.fromkeys(
                    line["technician"] for line in review["lines"] if line["technician"]))
            writer.writerow([r["id"], "补扣" if r["root_id"] else "消费", r["root_id"] or "",
                             r["created"], "尾号 " + r["tail"], sheet_text(r["username"]),
                             r["verification"], sheet_text(r["approver"]),
                             yuan(r["before_amount"]), yuan(r["effective_amount"]), yuan(r["returned"]), yuan(r["settled_after"] if not r["root_id"] else r["after_amount"]), sheet_text(r["changes"]),
                             sheet_text(r["requester"]), sheet_text(r["effective_summary"]),
                             "本卡赠送金" if r["gift_note"] else "主卡本金",
                             yuan(r["external_paid"]), r["gift_note"] or "",
                             sheet_text(r["manual_bill_no"]), sheet_text(r["manual_hand_tag"]),
                             sheet_text(r["manual_room"]), sheet_text(r["manual_technician"]),
                             sheet_text(r["manual_payment_label"]), sheet_text(r["manual_reason"]),
                             receipt_status(db, r, reviews or {}), sheet_text(r["store"]),r["day"],
                             yuan(r["supplements"]) if not r["root_id"] else "",
                             yuan(r["amount"]+r["supplements"]-r["refund_amount"]) if not r["root_id"] else ""])
        text.flush()
    except BaseException:
        text.close()
        raise
    text.detach()
    file.seek(0)
    return send_file(file, mimetype="text/csv", as_attachment=True,
                     download_name="hetang-debits-" + cashier.now()[:10] + ".csv", conditional=False, etag=False)


def print_ledger(db, staff, query, exact=False, *, conditions=(), extra_args=(), reviews=None):
    rows = list(entries(db, staff, query, exact, conditions=conditions, extra_args=extra_args, reviews=reviews))
    return render_template("ledger.html", rows=rows, query=query, yuan=yuan, lines=line_summary,
                           scope="全店" if staff["role"] == "admin" else "经手人 " + staff["username"],
                           total=sum(r["effective_amount"] for r in rows), generated=cashier.now())


def ticket_line(line):
    parts = [line["name"]]
    if line["minutes"]:
        parts.append(f'{line["minutes"]}分钟')
    if line["technician"]:
        parts.append("技师 " + line["technician"])
    if line["kind"] == "product":
        parts.append(str(line["quantity"]) + " 件")
    for key,label in (("queued","排钟"),("named","点钟"),("selected","选钟"),("extra","加钟")):
        if line[key]:
            parts.append(label + " " + str(line[key]) + (" 次" if key == "extra" else " 份"))
    if line["waived"]:
        parts.append("折免 ¥" + yuan(line["waived"]))
    return " · ".join(parts)


def print_receipt(db, staff, receipt_id, reviews=None):
    if not 0 < receipt_id < 2**63:
        raise RuleError("收银单号无效", 404)
    where, args = scope(staff, ["d.id=?"], [receipt_id], exact=True)
    if not db.execute("SELECT 1 FROM debits d WHERE " + where, args).fetchone():
        raise RuleError("未找到可查看的收银单", 404)
    r = cashier.receipt(db, receipt_id)
    review = (reviews or {}).get(receipt_id)
    if review and (review["ids"] != [receipt_id] or sum(x["amount"] for x in review["lines"]) != r["net"] + r["external_paid"]):
        review = None
    return render_template("receipt.html", r=r, yuan=yuan, line_label=line_label, review=review, ticket_line=ticket_line)


def handover(db, day, reviews):
    """Group actual postings and reversals by their local event dates, not the original sale date."""
    rows = {}
    tickets, returns = set(), []
    def bucket(store, payment):
        store, payment = store or "未登记", payment or "未登记"
        return rows.setdefault((store, payment), dict(store=store, payment=payment, sales=0, count=0,
            principal=0, gift=0, outside=0, waived=0, refunds=0, pending=0, tickets=set()))
    for d in db.execute("""
            SELECT d.id,d.root_id,d.amount,t.order_key IS NOT NULL AS gift,
                   coalesce(t.external_paid,sc.outside,0) AS outside,sc.bill,sc.business_day,sc.store,
                   rs.order_key IS NULL AND d.amount > (SELECT returned FROM posted_amounts WHERE id=d.id) AS pending,d.lines,coalesce(sc.payment_store,mm.payment_label) AS payment
            FROM debits d LEFT JOIN sale_context sc ON sc.debit_id=coalesce(d.root_id,d.id)
            JOIN debits original ON original.id=coalesce(d.root_id,d.id)
            LEFT JOIN manual_debit_meta mm ON mm.order_key=original.request_key
            LEFT JOIN gift_tenders t ON t.order_key=d.request_key
            LEFT JOIN receipt_scans rs ON rs.order_key=d.request_key
            WHERE substr(d.created,1,10)=?""", (day,)):
        review = reviews.get(d["root_id"] or d["id"])
        row = bucket(d["store"], d["payment"] or (review or {}).get("payment"))
        row["count"] += 1
        row["gift" if d["gift"] else "principal"] += d["amount"]
        if d["root_id"]:
            continue
        key = ("bill",d["business_day"],d["bill"]) if d["bill"] else ("order",d["id"])
        if review and not review.get("automatic"):
            key = ("review",*review["ids"])
        tickets.add((d["store"], key))
        row["tickets"].add(key)
        row["pending"] += d["pending"]
        if review:
            if d["id"] == review["ids"][0]:
                row["outside"] += review["outside"]
                row["waived"] += sum(line["waived"] for line in review["lines"])
        else:
            row["outside"] += d["outside"]
            row["waived"] += sum(line.get("waived_fen",0) for line in json.loads(d["lines"]))
    for c in db.execute("""SELECT sc.store,c.funding,c.amount,c.debit_id,c.created,
                            coalesce(sc.business_day,substr(d.created,1,10)) AS sale_day,
                            coalesce(sc.payment_store,mm.payment_label) AS payment
                            FROM credits c JOIN debits d ON d.id=c.debit_id
                            LEFT JOIN manual_debit_meta mm ON mm.order_key=d.request_key
                            LEFT JOIN sale_context sc ON sc.debit_id=c.debit_id
                            WHERE substr(c.created,1,10)=? ORDER BY c.id""", (day,)):
        row = bucket(c["store"], c["payment"] or reviews.get(c["debit_id"], {}).get("payment"))
        returns.append(dict(c))
        row[c["funding"]] -= c["amount"]
        row["refunds"] += c["amount"]
    for row in rows.values():
        row["sales"] = len(row.pop("tickets"))
        row["net"] = row["principal"] + row["gift"]
    names = ["sales","count","principal","gift","refunds","net","outside","waived","pending"]
    total = {k:sum(row[k] for row in rows.values()) for k in names}
    total["sales"] = len(tickets)
    return dict(day=day, stores=list(rows.values()), total=dict(total,store="合计",payment=""), returns=returns,
                changes=db.execute("SELECT COUNT(*) FROM requests WHERE status='pending'").fetchone()[0])


def handover_file(data, fmt):
    labels = ["服务门店","付款门店","结账单","扣款笔数","本金净扣","赠送金净扣","已退回","卡内净扣","另收","折免","待补票"]
    rows = [[r["store"],r["payment"],r["sales"],r["count"],
             *[yuan(r[k]) for k in ("principal","gift","refunds","net","outside","waived")],r["pending"]]
            for r in [*data["stores"], data["total"]]]
    if fmt == "print":
        return render_template("handover.html", data=data, labels=labels, rows=rows)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["入账日期", *labels])
    for row in rows:
        writer.writerow([data["day"],sheet_text(row[0]),sheet_text(row[1]),*row[2:]])
    writer.writerow(["当前待更正",data["changes"]])
    if data["returns"]:
        writer.writerow(["退回时间","原单号","原营业日","退回来源","退回金额"])
        for credit in data["returns"]:
            writer.writerow([credit["created"],credit["debit_id"],credit["sale_day"],
                             "赠送金" if credit["funding"] == "gift" else "本金",yuan(credit["amount"])])
    for warning in data.get("warnings", []):
        writer.writerow([warning])
    return send_file(io.BytesIO(output.getvalue().encode("utf-8-sig")), mimetype="text/csv", as_attachment=True,
                     download_name="handover-"+data["day"]+".csv",conditional=False,etag=False)


def closing_file(db):
    """Snapshot card balances and outstanding work without disclosing card numbers or phone numbers."""
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["台账卡ID","卡尾号","期初本金","本金净扣","剩余本金","期初赠送金","赠送金净扣","剩余赠送金",
                     "待补小票单号","待更正申请号","待认领申请号"])
    for row in db.execute("""
            SELECT c.id,c.tail,c.opening,p.available,coalesce(g.opening,0),coalesce(g.available,0),
                (SELECT group_concat(d.id,' / ') FROM debits d LEFT JOIN receipt_scans rs ON rs.order_key=d.request_key
                 WHERE d.card_id=c.id AND d.root_id IS NULL AND rs.order_key IS NULL
                   AND d.amount > (SELECT returned FROM posted_amounts WHERE id=d.id)),
                (SELECT group_concat(r.id,' / ') FROM requests r JOIN debits d ON d.id=r.debit_id
                 WHERE d.card_id=c.id AND r.status='pending'),
                (SELECT group_concat(m.id,' / ') FROM member_claims m WHERE m.card_id=c.id AND m.status='pending')
            FROM cards c JOIN principal_balances p ON c.id=p.id
            LEFT JOIN gift_balances g ON c.id=g.card_id ORDER BY c.id"""):
        key, tail, opening, principal, gift, balance, missing, changes, claims = row
        writer.writerow([key,"尾号 " + tail,yuan(opening),yuan(opening-principal),yuan(principal),
                         yuan(gift),yuan(gift-balance),yuan(balance),missing,changes,claims])
    return send_file(io.BytesIO(output.getvalue().encode("utf-8-sig")), mimetype="text/csv", as_attachment=True,
                     download_name="card-balances-"+cashier.now()[:10]+".csv",conditional=False,etag=False)
