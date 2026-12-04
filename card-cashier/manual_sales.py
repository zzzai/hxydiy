"""Per-sale approval of original-store evidence when a verified phone is unavailable."""
import json

import cashier
from catalog import RuleError, calculate


EVIDENCE = {"enrollment", "topup", "named_card"}
LIST_QUERY = """SELECT m.id,m.created,m.decided,m.status,m.before_amount,m.amount,m.lines,m.evidence_type,
    m.evidence_ref,m.note,s.username AS cashier,a.username AS reviewer,c.holder,c.tail,c.lookup,d.id AS receipt_id
    FROM manual_sales m JOIN staff s ON s.id=m.requester JOIN cards c ON c.id=m.card_id
    LEFT JOIN staff a ON a.id=m.reviewer LEFT JOIN debits d ON d.request_key=m.order_key"""


def list_page(db, staff, before, pending, request_id=None):
    where, args = ["m.id<?"], [before]
    if staff["role"] != "admin":
        where.append("m.requester=?")
        args.append(staff["id"])
    if pending:
        where.append("m.status='pending'")
    if request_id is not None:
        where.append("m.id=?")
        args.append(request_id)
    rows = db.execute(LIST_QUERY + " WHERE " + " AND ".join(where) + " ORDER BY m.id DESC LIMIT 31", args).fetchall()
    items = []
    for row in rows[:30]:
        item = dict(row)
        item["selection"] = "ref:" + item.pop("lookup")
        item["items"] = json.loads(item.pop("lines"))
        items.append(item)
    return {"items": items, "more": len(rows) > 30}


def has_phone(db, card_id):
    return db.execute("SELECT 1 FROM card_phones WHERE card_id=?", (card_id,)).fetchone() is not None


def submit(db, key, staff, body):
    kind, ref = body["evidence_type"], body["evidence_ref"]
    if body["no_phone"] is not True or not isinstance(kind, str) or kind not in EVIDENCE:
        raise RuleError("请确认本卡无可用于短信验证的号码，并选择顾客已出示的原店凭证")
    if not isinstance(ref, str) or not 2 <= len(ref.strip()) <= 160:
        raise RuleError("请填写可核对的原店凭证编号或日期、金额等线索（2 至 160 字）")
    card, uid, fp, total, lines = cashier.sale_details(db, key, staff["id"], body)
    if type(body["expected_total"]) is not int or total != body["expected_total"]:
        raise RuleError("项目金额已变动，请刷新价目并重新核对", 409)
    order = "manual-" + uid
    previous = db.execute("SELECT * FROM manual_sales WHERE order_key=?", (order,)).fetchone()
    if previous:
        if (previous["requester"], previous["fingerprint"], previous["evidence_type"], previous["evidence_ref"]) != (
                staff["id"], fp, kind, ref.strip()):
            raise RuleError("本次申请内容已变化，请重新核对", 409)
        return {"id": previous["id"], "status": previous["status"]}
    cashier.check_sale(db, card, body["before"], total)
    if has_phone(db, card["id"]):
        raise RuleError("这张卡已绑定核实手机号，请使用短信验证", 409)
    if db.execute("SELECT 1 FROM manual_sales WHERE card_id=? AND status='pending'", (card["id"],)).fetchone():
        raise RuleError("这张卡已有待核验申请，请先到「人工核验」查看或联系管理员", 409)
    result = db.execute("""INSERT INTO manual_sales(order_key,card_id,requester,created,fingerprint,lines,
        amount,before_amount,evidence_type,evidence_ref) VALUES(?,?,?,?,?,?,?,?,?,?) RETURNING id""",
        (order, card["id"], staff["id"], cashier.now(), fp, json.dumps(lines, ensure_ascii=False),
         total, body["before"], kind, ref.strip())).fetchone()
    cashier.audit(db, staff["id"], "manual_sale_requested", result["id"])
    return {"id": result["id"], "status": "pending"}


def decision(db, staff, body):
    action = body["decision"]
    if action not in ("approve", "reject", "withdraw"):
        raise RuleError("请选择有效的处理方式")
    if staff["role"] != ("cashier" if action == "withdraw" else "admin"):
        raise RuleError("当前账号没有此权限", 403)
    sale = db.execute("SELECT * FROM manual_sales WHERE id=?", (body["id"],)).fetchone()
    if not sale or (action == "withdraw" and sale["requester"] != staff["id"]):
        raise RuleError("未找到可处理的申请", 404)
    target = {"approve": "approved", "reject": "rejected", "withdraw": "withdrawn"}[action]
    if sale["status"] != "pending":
        if sale["status"] == target and sale["reviewer"] == staff["id"]:
            return outcome(db, sale)
        raise RuleError("此申请已处理，请刷新查看结果", 409)
    note = "收银员撤回" if action == "withdraw" else cashier.reason_text(body.get("note"))
    if action == "approve":
        if staff["id"] == sale["requester"] or body.get("verified") is not True:
            raise RuleError("请核对持卡人、原店档案和凭证后批准")
        card = db.execute("SELECT * FROM cards WHERE id=?", (sale["card_id"],)).fetchone()
        lines = json.loads(sale["lines"])
        try:
            cashier.check_sale(db, card, sale["before_amount"], sale["amount"])
            if has_phone(db, card["id"]):
                raise RuleError("已补齐原留手机号，请改用短信验证")
            if not db.execute("SELECT 1 FROM staff WHERE id=? AND role='cashier' AND active=1",
                              (sale["requester"],)).fetchone():
                raise RuleError("原经手收银员已停用")
            items = [{k: line[k] for k in ("sku", "qty", "extra")} for line in lines]
            priced, total = calculate(items)
            if priced != lines or total != sale["amount"]:
                raise RuleError("项目或原价已变化，请按最新价目重新申请")
        except RuleError as exc:
            target, note = "stale", str(exc)
    db.execute("UPDATE manual_sales SET status=?,reviewer=?,decided=?,note=? WHERE id=?",
               (target, staff["id"], cashier.now(), note, sale["id"]))
    if target == "approved":
        cashier.record(db, card, sale["requester"], sale["order_key"], sale["fingerprint"], sale["amount"], lines)
    cashier.audit(db, staff["id"], "manual_sale_" + target, sale["id"])
    return outcome(db, db.execute("SELECT * FROM manual_sales WHERE id=?", (sale["id"],)).fetchone())


def outcome(db, sale):
    posted = db.execute("SELECT id FROM debits WHERE request_key=?", (sale["order_key"],)).fetchone()
    return {"id": sale["id"], "status": sale["status"], "note": sale["note"],
            "receipt_id": posted["id"] if posted else None}
