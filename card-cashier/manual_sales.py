"""History and withdrawal of retired per-sale review requests."""
import json

import cashier
from catalog import RuleError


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


def submit(db, key, staff, body):
    kind, ref = body["evidence_type"], body["evidence_ref"]
    if body["no_phone"] is not True or not isinstance(kind, str) or kind not in EVIDENCE:
        raise RuleError("请确认本卡无可用于短信验证的号码，并选择顾客已出示的原店凭证")
    if not isinstance(ref, str) or not 2 <= len(ref.strip()) <= 160:
        raise RuleError("请填写可核对的原店凭证编号或日期、金额等线索（2 至 160 字）")
    _, uid, fp, total, _ = cashier.sale_details(db, key, staff["id"], body)
    if type(body["expected_total"]) is not int or total != body["expected_total"]:
        raise RuleError("项目金额已变动，请刷新价目并重新核对", 409)
    order = "manual-" + uid
    previous = db.execute("SELECT * FROM manual_sales WHERE order_key=?", (order,)).fetchone()
    if previous:
        if (previous["requester"], previous["fingerprint"], previous["evidence_type"], previous["evidence_ref"]) != (
                staff["id"], fp, kind, ref.strip()):
            raise RuleError("本次申请内容已变化，请重新核对", 409)
        return {"id": previous["id"], "status": previous["status"]}
    raise RuleError("已取消逐单送审。请刷新页面，在收银台按当前方式结账。此单尚未扣款。", 409)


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
    if action != "withdraw":
        raise RuleError("已取消逐单送审。此历史申请未扣款，请由原收银员撤回后重新结账。", 409)
    db.execute("UPDATE manual_sales SET status='withdrawn',reviewer=?,decided=?,note='收银员撤回' WHERE id=?",
               (staff["id"], cashier.now(), sale["id"]))
    cashier.audit(db, staff["id"], "manual_sale_withdrawn", sale["id"])
    return outcome(db, db.execute("SELECT * FROM manual_sales WHERE id=?", (sale["id"],)).fetchone())


def outcome(db, sale):
    posted = db.execute("SELECT id FROM debits WHERE request_key=?", (sale["order_key"],)).fetchone()
    return {"id": sale["id"], "status": sale["status"], "note": sale["note"],
            "receipt_id": posted["id"] if posted else None}
