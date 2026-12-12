"""Print views and Excel-compatible exports of posted ledger entries."""
import csv
import io
import json
from tempfile import SpooledTemporaryFile

from flask import render_template, send_file

import cashier
from catalog import CUSTOM_SKU, RuleError, line_key


def search_filter(query, exact=False):
    if not query:
        return [], []
    if not query.isascii() or not query.isdigit() or len(query) > (19 if exact else 18):
        raise RuleError("请输入收银单号或卡号后四位")
    bill = "(EXISTS(SELECT 1 FROM manual_debit_meta mm WHERE mm.order_key=d.request_key AND mm.bill_no=?))"
    if len(query) == 4 and not exact:
        return ["(d.id=? OR c.tail=? OR c.phone_tail=? OR " + bill + ")"], [int(query), query, query, query]
    return ["(d.id=? OR " + bill + ")"], [int(query), query]


def scope(staff, conditions, args, exact=False):
    manual = "EXISTS(SELECT 1 FROM manual_debits md WHERE md.order_key=d.request_key)"
    if staff["role"] != "admin" and exact:
        conditions = [*conditions, "(d.staff_id=? OR EXISTS(SELECT 1 FROM receipt_assignments a WHERE a.debit_id=d.id AND a.cashier_id=?) "
                      "OR EXISTS(SELECT 1 FROM requests r WHERE (r.debit_id=d.id OR r.extra_debit=d.id) AND r.requester=?) "
                      "OR EXISTS(SELECT 1 FROM debits root WHERE root.id=d.root_id AND root.staff_id=?) OR " + manual + ")"]
        args = [*args, *([staff["id"]] * 4)]
    elif staff["role"] != "admin":
        conditions = [*conditions, "(d.staff_id=? OR " + manual + ")"]
        args = [*args, staff["id"]]
    return " AND ".join(conditions) or "1=1", args


def entries(db, staff, query, exact=False, *, conditions=(), extra_args=()):
    where, args = scope(staff, *search_filter(query, exact), exact=exact)
    if conditions:
        where = " AND ".join([where, *conditions])
        args = [*args, *extra_args]
    rows = db.execute("""SELECT d.id,d.root_id,d.created,COALESCE(os.username,s.username) AS username,c.tail,d.before_amount,d.amount,d.after_amount,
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
        entry["effective_amount"] = entry["amount"] - entry["refund_amount"]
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
    where, args = scope(staff, ["d.root_id IS NULL", "trim(mm.payment_label) != ''"], [])
    return [row[0] for row in db.execute(
        "SELECT DISTINCT trim(mm.payment_label) FROM debits d "
        "JOIN manual_debit_meta mm ON mm.order_key=d.request_key WHERE " + where + " ORDER BY 1", args)]


def consumption_lines(db, staff, conditions, args, exact=False, reviews=None):
    # Each original sale contributes its latest approved basket once, including zero-value corrections.
    where, args = scope(staff, [*conditions, "d.root_id IS NULL"], args, exact)
    orders = db.execute("""
        SELECT d.id, d.card_id, d.created, c.tail, mm.payment_label, mm.technician,
               COALESCE((SELECT r.proposed FROM requests r
                         WHERE r.debit_id=d.id AND r.status='approved' ORDER BY r.id DESC LIMIT 1),
                        d.lines) AS basket
        FROM debits d JOIN cards c ON c.id=d.card_id
        LEFT JOIN manual_debit_meta mm ON mm.order_key=d.request_key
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
            for index, line in enumerate(ticket["lines"]):
                yield order, {**line, "unrecorded": 0, "ids": ticket["ids"], "bill": ticket["bill"],
                              "source": ticket["source"], "note": ticket["note"],
                              "outside": ticket["outside"] if index == 0 else 0}
            continue
        for line in json.loads(order["basket"]):
            kind = service_type(line)
            service = kind == "service"
            named = line.get("named_qty")
            yield order, {
                "kind": kind,
                "name": (line.get("description") or "原单未填说明") if line["sku"] == CUSTOM_SKU else line["name"],
                "minutes": line["minutes"],
                "quantity": line.get("units", line["qty"]),
                "queued": line["qty"] - named if named is not None else 0,
                "named": named or 0,
                "unrecorded": line["qty"] if service and named is None else 0,
                "selected": 0, "waived": 0, "outside": 0,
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
    quantity_fields = {"service": "services", "product": "products", "unknown": "unclassified"}
    for order, item in consumption_lines(db, staff, conditions, args, exact, reviews):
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
    return {"totals": totals, "members": len(members), "orders": len(orders), "rows": rows}


def export_consumption(db, staff, conditions, args, exact=False, reviews=None):
    kinds = {"service": "服务项目", "product": "产品", "unknown": "未分类"}
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["原单号", "原单时间", "卡尾号", "付款门店", "技师", "类别", "项目或产品", "时长（分钟）",
                     "数量", "单位", "排钟（份）", "点钟（份）", "钟类未记录（份）", "加钟（次）",
                     "加钟金额（元）", "含加钟合计（元）", "选钟（份）", "餐券折免（元）", "扫码另付（元，整票仅列一次）",
                     "结账单号", "数据来源", "备注"])
    for order, line in consumption_lines(db, staff, conditions, args, exact, reviews):
        clocks = [line["queued"], line["named"], line["unrecorded"], line["extra"],
                  yuan(line["extra_amount"])] if line["kind"] == "service" else [""] * 5
        ids = "、".join(map(str, line.get("ids", [order["id"]])))
        writer.writerow([ids, order["created"], order["tail"], sheet_text(order["payment_label"]),
                         sheet_text(line.get("technician", order["technician"])), kinds[line["kind"]], sheet_text(line["name"]),
                         line["minutes"] or "", line["quantity"], {"service": "份", "product": "件", "unknown": "行"}[line["kind"]],
                         *clocks, yuan(line["amount"]), line["selected"] if line["kind"] == "service" else "",
                         yuan(line["waived"]), yuan(line["outside"]), sheet_text(line.get("bill")),
                         sheet_text(line.get("source", "原单")), sheet_text(line.get("note"))])
    return send_file(io.BytesIO(output.getvalue().encode("utf-8-sig")), mimetype="text/csv", as_attachment=True,
                     download_name="hetang-items-" + cashier.now()[:10] + ".csv", conditional=False, etag=False)


def summarize(db, staff, conditions=(), extra_args=()):
    where, args = scope(staff, list(conditions), list(extra_args))
    count, amount = db.execute(
        "SELECT COUNT(*),COALESCE(SUM(d.amount-(SELECT COALESCE(SUM(c.amount),0) FROM credits c WHERE c.debit_id=d.id)),0) FROM debits d JOIN cards c ON c.id=d.card_id WHERE " + where,
        args).fetchone()
    pending = db.execute(
        "SELECT COUNT(*) FROM debits d JOIN cards c ON c.id=d.card_id WHERE " + where +
        " AND NOT EXISTS(SELECT 1 FROM receipt_scans rs WHERE rs.order_key=d.request_key)", args).fetchone()[0]
    members, principal_debit, gift_debit = db.execute(
        "SELECT COUNT(DISTINCT d.card_id),"
        "COALESCE(SUM(CASE WHEN gt.order_key IS NULL THEN d.amount ELSE 0 END),0),"
        "COALESCE(SUM(CASE WHEN gt.order_key IS NOT NULL THEN d.amount ELSE 0 END),0)"
        " FROM debits d JOIN cards c ON c.id=d.card_id"
        " LEFT JOIN gift_tenders gt ON gt.order_key=d.request_key WHERE " + where,
        args).fetchone()
    remaining_principal = db.execute(
        "SELECT COALESCE(SUM(available),0) FROM principal_balances").fetchone()[0]
    remaining_gift = db.execute(
        "SELECT COALESCE(SUM(available),0) FROM gift_balances").fetchone()[0]
    return {"count": count, "amount": amount, "pending_receipts": pending,
            "members": members, "principal_debit": principal_debit, "gift_debit": gift_debit,
            "remaining_principal": remaining_principal, "remaining_gift": remaining_gift}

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
    queued = line["qty"] - named
    return "，".join(f"{label} {count} 份" for label, count in (("排钟", queued), ("点钟", named)) if count)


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


def export_csv(db, staff, query, exact=False, *, conditions=(), extra_args=()):
    rows = entries(db, staff, query, exact, conditions=conditions, extra_args=extra_args)
    file = SpooledTemporaryFile(max_size=1024 * 1024, mode="w+b")
    text = io.TextIOWrapper(file, encoding="utf-8-sig", newline="")
    try:
        writer = csv.writer(text)
        writer.writerow(["单号", "类型", "关联原单", "交易时间", "卡尾号", "经手收银员", "核验方式",
                         "批准人", "扣前余额（元）", "实际扣款（元）", "退款/冲正（元）", "扣后余额（元）", "本次项目变化", "更正申请人",
                         "更正后的完整项目（供核对）", "扣款来源", "另收金额（元）", "收银备注",
                         "结账单号", "手牌号", "房间", "技师", "付款门店", "核销说明", "小票状态"])
        for r in rows:
            writer.writerow([r["id"], "补扣" if r["root_id"] else "消费", r["root_id"] or "",
                             r["created"], "尾号 " + r["tail"], sheet_text(r["username"]),
                             r["verification"], sheet_text(r["approver"]),
                             yuan(r["before_amount"]), yuan(r["effective_amount"]), yuan(r["refund_amount"]), yuan(r["after_amount"]), sheet_text(r["changes"]),
                             sheet_text(r["requester"]), r["effective_summary"],
                             "本卡赠送金" if r["gift_note"] else "主卡本金",
                             yuan(r["external_paid"]) if r["gift_note"] else "", r["gift_note"] or "",
                             sheet_text(r["manual_bill_no"]), sheet_text(r["manual_hand_tag"]),
                             sheet_text(r["manual_room"]), sheet_text(r["manual_technician"]),
                             sheet_text(r["manual_payment_label"]), sheet_text(r["manual_reason"]),
                             "已核验" if r["has_receipt_image"] else "待补"])
        text.flush()
    except BaseException:
        text.close()
        raise
    text.detach()
    file.seek(0)
    return send_file(file, mimetype="text/csv", as_attachment=True,
                     download_name="hetang-debits-" + cashier.now()[:10] + ".csv", conditional=False, etag=False)


def print_ledger(db, staff, query, exact=False, *, conditions=(), extra_args=()):
    rows = list(entries(db, staff, query, exact, conditions=conditions, extra_args=extra_args))
    return render_template("ledger.html", rows=rows, query=query, yuan=yuan, lines=line_summary,
                           scope="全店" if staff["role"] == "admin" else "经手人 " + staff["username"],
                           total=sum(r["effective_amount"] for r in rows), generated=cashier.now())


def print_receipt(db, staff, receipt_id):
    if not 0 < receipt_id < 2**63:
        raise RuleError("收银单号无效", 404)
    where, args = scope(staff, ["d.id=?"], [receipt_id], exact=True)
    if not db.execute("SELECT 1 FROM debits d WHERE " + where, args).fetchone():
        raise RuleError("未找到可查看的收银单", 404)
    return render_template("receipt.html", r=cashier.receipt(db, receipt_id), yuan=yuan, line_label=line_label)
