"""Reconcile a store ticket and its card postings in the same write transaction."""
import re
import unicodedata
from datetime import date

from catalog import RuleError


def clean(value, limit=40):
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise RuleError("请核对门店和结账单号")
    return unicodedata.normalize("NFKC", value.strip())


def number(value):
    return re.sub(r"\s+", "", clean(value, 80)).upper()


def valid_bill(bill):
    return bool(re.fullmatch(r"(?=.*[0-9])[A-Z0-9_-]{2,80}", bill))


def ticket(body, today, total):
    data = body.get("ticket", {})
    if not isinstance(data, dict) or set(data) - {"store", "day", "number", "total", "payment_store", "paid"}:
        raise RuleError("请重新核对票面信息")
    store = re.sub(r"\s+", "", clean(data.get("store", ""))).upper()
    bill = number(data.get("number", ""))
    day = data.get("day", today)
    if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) or day > today:
        raise RuleError("请核对小票营业日")
    try:
        date.fromisoformat(day)
    except ValueError:
        raise RuleError("请核对小票营业日") from None
    limit, paid = data.get("total", total), data.get("paid", 0)
    if type(limit) is not int or type(paid) is not int or not 0 < limit <= 10**12 or paid < 0:
        raise RuleError("请核对票面实收和已结金额")
    if bill and (not store or not valid_bill(bill)):
        raise RuleError("请填写服务门店和完整结账单号")
    if not bill and (limit != total or paid):
        raise RuleError("分扣请先填写结账单号")
    return dict(store=store, day=day, number=bill, total=limit,
                payment_store=clean(data.get("payment_store", "")), paid=paid)


def ticket_status(db, info):
    if not info["number"]:
        return None, 0
    rows = db.execute("""
        SELECT s.ticket_total, s.outside+d.amount+
          COALESCE((SELECT SUM(x.amount) FROM debits x WHERE x.root_id=d.id),0)-
          COALESCE((SELECT SUM(c.amount) FROM credits c WHERE c.debit_id=d.id),0)
        FROM sale_context s JOIN debits d ON d.id=s.debit_id
        WHERE s.store=? AND s.business_day=? AND s.bill=?
    """, (info["store"], info["day"], info["number"])).fetchall()
    legacy = db.execute("""
        SELECT COALESCE(NULLIF(m.bill_no,''),md.evidence_ref) FROM manual_debits md
        JOIN debits d ON d.request_key=md.order_key
        LEFT JOIN manual_debit_meta m ON m.order_key=md.order_key
        LEFT JOIN sale_context sc ON sc.debit_id=d.id
        WHERE sc.debit_id IS NULL AND substr(d.created,1,10)=?
    """, (info["day"],))
    if any(number(r[0]) == info["number"] for r in legacy if r[0] and len(r[0]) <= 80):
        raise RuleError("该日已有同号历史凭证，请先核对原单", 409)
    return (rows[0][0] if rows else None), sum(r[1] for r in rows)


def check(db, info, total):
    limit, paid = ticket_status(db, info)
    if limit is not None and limit != info["total"]:
        raise RuleError("这张票已登记，整票金额与原单不一致，请先查原单", 409)
    if paid != info["paid"] or paid + total > info["total"]:
        raise RuleError(f"这张票已结 {paid/100:.2f} 元，剩余 {(info['total']-paid)/100:.2f} 元，请核对后再结算", 409)


def save(db, debit_id, info, outside):
    db.execute("INSERT INTO sale_context VALUES(?,?,?,?,?,?,?)", (
        debit_id, info["store"], info["day"], info["number"], info["payment_store"], info["total"], outside))


def check_supplement(db, root, amount):
    info = db.execute("SELECT store,business_day AS day,bill AS number FROM sale_context WHERE debit_id=?", (root,)).fetchone()
    if info and info["number"]:
        limit, paid = ticket_status(db, info)
        if paid + amount > limit:
            raise RuleError("补扣将超过整票实收，请核对原票和分扣记录", 409)


def context(db, row):
    item = db.execute("SELECT * FROM sale_context WHERE debit_id=?", (row["root_id"] or row["id"],)).fetchone()
    return dict(item) if item else {}


def amounts(db, row):
    root = row["root_id"] or row["id"]
    allocated = db.execute("SELECT returned FROM posted_amounts WHERE id=?", (row["id"],)).fetchone()[0]
    extra = db.execute("SELECT COALESCE(sum(amount),0) FROM debits WHERE root_id=?", (root,)).fetchone()[0]
    last = db.execute("""
        SELECT c.amount,c.created,b.available FROM credits c LEFT JOIN refund_balances b ON b.credit_id=c.id
        WHERE c.debit_id=? ORDER BY c.id DESC LIMIT 1""", (root,)).fetchone()
    latest = db.execute("SELECT after_amount,created FROM debits WHERE id=? OR root_id=? ORDER BY id DESC LIMIT 1",
                        (root,root)).fetchone()
    after = latest[0]
    latest_change = db.execute(
        "SELECT extra_debit FROM requests WHERE debit_id=? AND status='approved' AND proposed_total!=previous_total "
        "ORDER BY id DESC LIMIT 1", (root,)).fetchone()
    if last and (not latest_change or latest_change[0] is None):
        after = last[2]
        if after is None:
            # Older credits did not carry a balance snapshot. Reverse subsequent movements.
            gift = db.execute("SELECT 1 FROM gift_tenders WHERE order_key=?", (row["request_key"],)).fetchone()
            source = "gift" if gift else "principal"
            current = db.execute("SELECT available FROM gift_balances WHERE card_id=?" if gift else
                                 "SELECT available FROM principal_balances WHERE id=?", (row["card_id"],)).fetchone()[0]
            after = current + db.execute("""
                SELECT COALESCE(sum(d.amount),0) FROM debits d LEFT JOIN gift_tenders t ON t.order_key=d.request_key
                WHERE d.card_id=? AND d.created>? AND (t.order_key IS NOT NULL)=?
            """, (row["card_id"], last[1], int(bool(gift)))).fetchone()[0] - db.execute(
                "SELECT COALESCE(sum(amount),0) FROM credits WHERE card_id=? AND created>? AND funding=?",
                (row["card_id"], last[1], source)).fetchone()[0]
    return dict(effective_amount=row["amount"]-allocated, returned=allocated,
                settled_after=after, supplements=extra)
