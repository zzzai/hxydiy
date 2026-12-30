"""A single-store debit-only ledger for transferred primary cards."""

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from werkzeug.security import generate_password_hash

import gifts
import phonebook
import sms
import settlements
from catalog import RuleError, calculate, line_key

LOCAL = timezone(timedelta(hours=8))
BASE = Path(__file__).resolve().parent


def now():
    return datetime.now(LOCAL).isoformat(timespec="seconds")


@contextmanager
def read(state):
    db = sqlite3.connect(Path(state) / "ledger.sqlite3", timeout=8, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        yield db
    finally:
        db.close()


@contextmanager
def write(state):
    with read(state) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise


def initialize(state):
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    key_path = state / "lookup.key"
    if not key_path.exists():
        if (state / "ledger.sqlite3").exists():
            raise RuntimeError("Restore lookup.key alongside the ledger")
        with os.fdopen(os.open(key_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as key:
            key.write(secrets.token_bytes(32))
    with read(state) as db:
        db.executescript((BASE / "schema.sql").read_text(encoding="utf-8"))
    with write(state) as db:
        gifts.backfill(db, key_path.read_bytes())


def audit(db, actor, action, ref):
    db.execute("INSERT INTO audit(at,actor,action,ref) VALUES(?,?,?,?)",
               (now(), str(actor), action, str(ref)))


def add_staff(state, username, password, role):
    if not re.fullmatch(r"[a-zA-Z0-9._-]{2,32}", username) or role not in ("cashier", "admin") or len(password) < 12:
        raise ValueError("Invalid account parameters")
    with write(state) as db:
        db.execute("INSERT INTO staff(username,password,role) VALUES(?,?,?)",
                   (username, generate_password_hash(password), role))
        audit(db, "operator", "account_created", username)


def set_mode(state, mode):
    if mode not in {"pending", "exclusive"}:
        raise ValueError("Unknown ledger mode")
    with write(state) as db:
        if mode == "exclusive" and not db.execute("SELECT 1 FROM imports").fetchone():
            raise ValueError("Import a reconciled opening first")
        db.execute("UPDATE settings SET value=? WHERE name='mode'", (mode,))
        audit(db, "operator", "ledger_mode", mode)


def card_hash(key, number):
    if not isinstance(number, str) or not re.fullmatch(r"[0-9]{4,32}", number):
        raise RuleError("请输入完整原卡号，保留开头的零")
    return hmac.new(key, number.encode("ascii"), hashlib.sha256).hexdigest()


def import_batch(state, batch, primary):
    if primary is not True or not re.fullmatch("[0-9a-f]{64}", batch["sha256"]):
        raise ValueError("Confirmed primary-card source required")
    rows = batch["cards"]
    if not rows or len(rows) + batch["excluded"] != batch["source_rows"]:
        raise ValueError("Unreconciled source counts")
    key = (Path(state) / "lookup.key").read_bytes()
    values = []
    for row in rows:
        if row["name"] != "尊享卡" or row["type"] != "储值消费卡":
            raise ValueError("Only approved primary stored-value cards are eligible")
        amount = row["opening"]
        if type(amount) is not int or not 0 <= amount <= 10**12:
            raise ValueError("Invalid opening amount")
        expiry = row["expiry"]
        if expiry:
            date.fromisoformat(expiry)
        number = row["number"]
        values.append((card_hash(key, number), number[-4:], row["holder"], row["phone"][-4:],
                       expiry, amount, row["name"], row["type"], 1))
    if len({r[0] for r in values}) != len(rows):
        raise ValueError("Duplicate source card")
    with write(state) as db:
        previous = db.execute("SELECT * FROM imports").fetchone()
        if previous:
            if previous["digest"] != batch["sha256"]:
                raise ValueError("A different opening batch already exists")
            return {"inserted": 0, "accepted": previous["accepted"]}
        db.executemany("INSERT INTO cards(lookup,tail,holder,phone_tail,expiry,opening,tier,card_type,is_primary) "
                       "VALUES(?,?,?,?,?,?,?,?,?)", values)
        total = sum(row[5] for row in values)
        db.execute("INSERT INTO imports VALUES(1,?,?,?,?,?,?)",
                   (batch["sha256"], now(), batch["source_rows"], len(rows), batch["excluded"], total))
        audit(db, "operator", "opening_import", batch["sha256"])
        return {"inserted": len(rows), "accepted": len(rows), "opening_sum": total}


def balance(db, card_id):
    return db.execute("SELECT available FROM principal_balances WHERE id=?", (card_id,)).fetchone()[0]


def find_card(db, lookup):
    card = db.execute("SELECT * FROM cards WHERE lookup=?", (lookup,)).fetchone()
    if not card:
        raise RuleError("未找到可在本店使用的尊享主卡，请核对原卡号", 404)
    return card


def card_view(db, card):
    contact = db.execute("SELECT tail FROM payment_phones WHERE card_id=?", (card["id"],)).fetchone()
    credential = db.execute("SELECT id,method FROM member_claims WHERE card_id=? AND status='active'", (card["id"],)).fetchone()
    return {"ref": card["id"], "tail": card["tail"], "holder": card["holder"], "sms_ready": bool(contact),
            "pin_ready": bool(credential and credential["method"] == "pin"), "credential_revision": credential["id"] if credential else 0,
            "phone_tail": contact[0] if contact else card["phone_tail"],
            "expiry": card["expiry"], "balance": balance(db, card["id"])}


def can_spend(db, card):
    if db.execute("SELECT value FROM settings WHERE name='mode'").fetchone()[0] != "exclusive":
        raise RuleError("本店尚未启用扣款", 409)
    if card["expiry"] and card["expiry"] < datetime.now(LOCAL).date().isoformat():
        raise RuleError("这张卡已到期，请联系管理员", 409)
    if not db.execute("SELECT 1 FROM card_profiles WHERE card_id=?", (card["id"],)).fetchone():
        raise RuleError("原卡资料尚未导入，请联系管理员核对。", 409)


# posted_amounts assigns refunds to supplements first. A fully returned root has no net sale.
RECEIPT_REMINDER_THRESHOLD = 3
OPEN_SALE = "d.root_id IS NULL AND d.amount > (SELECT returned FROM posted_amounts WHERE id=d.id)"
MISSING_RECEIPT = OPEN_SALE + " AND NOT EXISTS (SELECT 1 FROM receipt_scans s WHERE s.order_key=d.request_key)"


def receipt_backlog(db, actor):
    count = db.execute("SELECT COUNT(*) FROM debits d WHERE d.staff_id=? AND " + MISSING_RECEIPT, (actor,)).fetchone()[0]
    return {"missing": count, "threshold": RECEIPT_REMINDER_THRESHOLD}


def record(db, card, actor, key, fingerprint, amount, lines, parent=None, *, gift=None, external_paid=0):
    before = gift["available"] if gift else balance(db, card["id"])
    if amount <= 0 or amount > before:
        raise RuleError("可用余额不足，整单未扣款", 409)
    if gift:
        gifts.post_tender(db, key, card, external_paid)
    row = db.execute("INSERT INTO debits(card_id,staff_id,root_id,request_key,fingerprint,amount,before_amount,"
                     "after_amount,lines,created) VALUES(?,?,?,?,?,?,?,?,?,?) RETURNING id",
                     (card["id"], actor, parent, key, fingerprint, amount, before, before-amount,
                      json.dumps(lines, ensure_ascii=False), now())).fetchone()
    audit(db, actor, "debit" if parent is None else "approved_additional_debit", row["id"])
    return row["id"]


def refund(db, actor, request, amount):
    original = db.execute("SELECT d.card_id,d.request_key FROM debits d WHERE d.id=?", (request["debit_id"],)).fetchone()
    if not original:
        raise RuleError("原收银单不存在", 404)
    tender = gifts.tender(db, original["request_key"])
    funding = "gift" if tender else "principal"
    if amount <= 0:
        raise RuleError("退款金额无效")
    if amount > db.execute(
        "SELECT SUM(d.amount-p.returned) FROM debits d JOIN posted_amounts p ON p.id=d.id WHERE d.id=? OR d.root_id=?",
        (request["debit_id"], request["debit_id"])).fetchone()[0]:
        raise RuleError("退回金额超过本单卡内净扣，请单独核对现场另收款，不能退入卡内", 409)
    row = db.execute("INSERT INTO credits(card_id,debit_id,request_id,staff_id,amount,funding,created) "
                     "VALUES(?,?,?,?,?,?,?) RETURNING id",
                     (original["card_id"], request["debit_id"], request["id"], actor, amount, funding, now())).fetchone()
    available = balance(db, original["card_id"])
    if tender:
        available = gifts.source(db, {"id": original["card_id"]})["available"]
    db.execute("INSERT INTO refund_balances VALUES(?,?)", (row["id"], available))
    audit(db, actor, "change_refunded", json.dumps([request["id"], amount, funding], ensure_ascii=False))
    return row["id"], funding


def receipt(db, debit_id):
    r = db.execute("SELECT d.*,s.username,c.tail,COALESCE(m.id,md.id) AS manual_id,"
                   "COALESCE(v.username,a.username,mad.username) AS approver,p.claim_id AS pin_claim,"
                   "md.id AS manual_debit_id,mad.role AS manual_role,md.evidence_type AS manual_evidence_type,"
                   "md.evidence_ref AS manual_evidence_ref,md.reason AS manual_reason,"
                   "mm.bill_no AS manual_bill_no,mm.hand_tag AS manual_hand_tag,mm.room AS manual_room,"
                   "mm.technician AS manual_technician,mm.payment_label AS manual_payment_label,"
                   "mm.note AS manual_meta_note,"
                   "mad.username AS manual_operator,os.username AS original_staff,u.username AS change_requester,"
                   "(SELECT COALESCE(SUM(c.amount),0) FROM credits c WHERE c.debit_id=d.id) AS refund_amount,"
                   "(SELECT c.funding FROM credits c WHERE c.debit_id=d.id ORDER BY c.id DESC LIMIT 1) AS refund_funding "
                   "FROM debits d JOIN staff s ON d.staff_id=s.id JOIN cards c ON d.card_id=c.id "
                   "LEFT JOIN pin_authorizations p ON p.order_key=d.request_key "
                   "LEFT JOIN manual_sales m ON m.order_key=d.request_key LEFT JOIN staff a ON a.id=m.reviewer "
                   "LEFT JOIN manual_debits md ON md.order_key=d.request_key LEFT JOIN staff mad ON mad.id=md.admin_id "
                   "LEFT JOIN manual_debit_meta mm ON mm.order_key=d.request_key "
                   "LEFT JOIN requests q ON q.extra_debit=d.id LEFT JOIN staff v ON v.id=q.reviewer "
                   "LEFT JOIN staff u ON u.id=q.requester LEFT JOIN debits root ON root.id=d.root_id "
                   "LEFT JOIN staff os ON os.id=root.staff_id WHERE d.id=?", (debit_id,)).fetchone()
    items = json.loads(r["lines"])
    approved = None if r["root_id"] else db.execute(
        "SELECT id,proposed FROM requests WHERE debit_id=? AND status='approved' ORDER BY id DESC LIMIT 1", (r["id"],)
    ).fetchone()
    latest = None if r["root_id"] else db.execute(
        "SELECT id,status FROM requests WHERE debit_id=? ORDER BY id DESC LIMIT 1", (r["id"],)).fetchone()
    funding = gifts.tender(db, r["request_key"])
    image = db.execute("SELECT 1 FROM receipt_scans WHERE order_key=?", (r["request_key"],)).fetchone()
    context = settlements.context(db, r)
    totals = settlements.amounts(db, r)
    changes = []
    if not r["root_id"] and (totals["supplements"] or r["refund_amount"]):
        changes = [dict(change) for change in db.execute("""
            SELECT coalesce(x.created,c.created) AS at,x.id AS supplement,coalesce(x.amount,-c.amount) AS delta
            FROM requests q LEFT JOIN debits x ON x.id=q.extra_debit LEFT JOIN credits c ON c.request_id=q.id
            WHERE q.debit_id=? AND q.status='approved' AND (x.id IS NOT NULL OR c.id IS NOT NULL)
            ORDER BY q.id""", (r["id"],))]
    return {**totals, "changes": changes, "ticket": context, "net": r["amount"] if r["root_id"] else
            r["amount"] + totals["supplements"] - r["refund_amount"],
            "external_paid": 0 if r["root_id"] else context.get("outside", funding["external_paid"] if funding else 0),
            "gift": dict(funding) if funding else None, "id": r["id"], "parent": r["root_id"], "staff": r["username"], "tail": r["tail"],
            "request_key": r["request_key"], "has_receipt_image": bool(image),
            "receipt_image_url": ("/card/api/receipts/" + r["request_key"] + "/image") if image else None,
            "original_staff": r["original_staff"], "change_requester": r["change_requester"],
            "at": r["created"], "amount": r["amount"], "refund_amount": r["refund_amount"],
            "refund_funding": r["refund_funding"],
            "before": r["before_amount"], "after": r["after_amount"], "items": items,
            "manual_id": r["manual_id"], "approver": r["approver"],
            "verification": (("管理员核验" if r["manual_role"] == "admin" else "收银员凭证核销")
                             if r["manual_debit_id"] else "人工核验" if r["manual_id"]
                             else "消费密码" if r["pin_claim"] else "短信验证"),
            "funding_source": "本卡赠送金" if funding else "本卡主卡本金",
            "manual_source": "receipt" if r["manual_debit_id"] else "legacy" if r["manual_id"] else None,
            "manual": ({"operator": r["manual_operator"], "role": r["manual_role"],
                        "evidence_type": r["manual_evidence_type"], "evidence_ref": r["manual_evidence_ref"],
                        "reason": r["manual_reason"]} if r["manual_debit_id"] else None),
            "manual_evidence_type": r["manual_evidence_type"],
            "manual_evidence_ref": r["manual_evidence_ref"],
            "manual_reason": r["manual_reason"],
            "manual_operator": r["manual_operator"],
            "manual_bill_no": r["manual_bill_no"], "manual_hand_tag": r["manual_hand_tag"],
            "manual_room": r["manual_room"], "manual_technician": r["manual_technician"],
            "manual_payment_label": r["manual_payment_label"], "manual_meta_note": r["manual_meta_note"],
            "manual_meta": ({"bill_no": r["manual_bill_no"], "hand_tag": r["manual_hand_tag"],
                             "room": r["manual_room"], "technician": r["manual_technician"],
                             "payment_label": r["manual_payment_label"], "note": r["manual_meta_note"]}
                            if r["manual_debit_id"] else None),
            "effective_items": json.loads(approved["proposed"]) if approved else items,
            "revision": approved["id"] if approved else 0, "last_request_id": latest["id"] if latest else None,
            "pending_request_id": latest["id"] if latest and latest["status"] == "pending" else None}


def order_result(db, actor, key):
    sale = db.execute("SELECT id FROM debits WHERE request_key=? AND staff_id=?", (key, actor)).fetchone()
    closed = db.execute("SELECT 1 FROM closed_orders WHERE staff_id=? AND request_key=?", (actor, key)).fetchone()
    return {"receipt": receipt(db, sale[0]) if sale else None, "closed": bool(closed)}


def close_order(db, actor, key):
    result = order_result(db, actor, key)
    if not result["receipt"] and not result["closed"]:
        db.execute("INSERT INTO closed_orders VALUES(?,?,?)", (actor, key, now()))
        db.execute("UPDATE sms_challenges SET status='replaced',proof='' WHERE staff_id=? AND debit_key=? "
                   "AND status IN ('sending','sent')", (actor, key))
        audit(db, actor, "unposted_order_closed", key)
        result["closed"] = True
    return result


def order_key(body):
    try:
        return str(uuid.UUID(body["key"]))
    except (KeyError, ValueError, TypeError, AttributeError):
        raise RuleError("缺少有效的收银单标识") from None


def sale_details(db, key_bytes, actor, body, *, previous_lines=()):
    lookup = phonebook.selector(key_bytes, body.get("card"), card_hash)
    if type(body.get("before")) is not int:
        raise RuleError("请先核对本人主卡和扣款预览")
    key = order_key(body)
    if db.execute("SELECT 1 FROM receipt_owners WHERE order_key=? AND staff_id<>?", (key, actor)).fetchone():
        raise RuleError("小票与本次收银员不匹配，请重新开单", 409)
    lines, total = calculate(body.get("items"), previous_lines=previous_lines)
    if total <= 0:
        raise RuleError("零元产品需随消费单登记")
    signed = [lookup, actor, body["before"], sorted(lines, key=line_key)]
    if "ticket" in body:
        info = settlements.ticket(body, now()[:10], total)
        signed.append(info)
    if body.get("funding") == "principal":
        if "manager_informed" in body or body["before"] <= 0 or total <= body["before"]:
            raise RuleError("请核对本次本金和补差金额")
        total, other = gifts.allocation(total, body["before"])
        if type(body.get("external_paid")) is not int or body["external_paid"] != other:
            raise RuleError("请核实并收齐本单差额")
        signed.append(["principal", other])
    elif "funding" in body:
        if body["funding"] != "gift" or body["before"] <= 0:
            raise RuleError("请核对本卡赠送金及可用余额")
        if body.get("manager_informed") is not True:
            raise RuleError("请先告知店长并勾选「店长知悉」")
        total, other = gifts.allocation(total, body["before"])
        if type(body.get("external_paid")) is not int or body["external_paid"] != other:
            raise RuleError("请核实并收齐本单差额")
        signed.append(["gift", gifts.NOTE, other])
    elif "manager_informed" in body or "external_paid" in body:
        raise RuleError("请先选择使用本卡赠送金")
    fp = hashlib.sha256(json.dumps(signed, sort_keys=True).encode()).hexdigest()
    card = find_card(db, lookup)
    if db.execute("SELECT 1 FROM closed_orders WHERE staff_id=? AND request_key=?", (actor, key)).fetchone():
        raise RuleError("这笔未入账单已结束，请重新查卡开单", 409, code="ORDER_CLOSED")
    return card, key, fp, total, lines


def check_sale(db, card, before, total, gift=None):
    can_spend(db, card)
    check_dispute(db, card)
    if gift:
        gifts.check(db, card, gift)
    available = gift["available"] if gift else balance(db, card["id"])
    if available != before:
        raise RuleError(f"余额已变动，当前{'赠送金' if gift else '主卡本金'} {available/100:.2f} 元，请刷新资料后重新确认", 409)
    if total > before:
        raise RuleError("可用余额不足，整单未扣款", 409)


def check_dispute(db, card):
    if db.execute("SELECT 1 FROM member_claims WHERE card_id=? AND basis IN ('dispute','phone_issue') AND status='pending' "
                  "UNION ALL SELECT 1 FROM credential_recoveries WHERE card_id=? AND completed_claim IS NULL",
                  (card["id"],card["id"])).fetchone():
        raise RuleError("本卡归属有争议，已暂停扣款，待管理员处理。", 409)


def sale_code(db, key_bytes, actor, body):
    card, key, fp, total, lines = sale_details(db, key_bytes, actor, body)
    if db.execute("SELECT 1 FROM debits WHERE request_key=?", (key,)).fetchone():
        raise RuleError("此单已扣款，请查看扣款记录", 409)
    gift = gifts.source(db, card) if body.get("funding") == "gift" else None
    check_sale(db, card, body["before"], total, gift)
    full = sum(line["subtotal"] for line in lines)
    info = settlements.ticket(body, now()[:10], full)
    settlements.check(db, info, full)
    return (*sms.reserve(db, key_bytes, actor, card, key, fp, total), body["before"])


def debit(db, key_bytes, actor, body):
    from member_claims import authorize_payment
    if body.get("verified") is not True:
        raise RuleError("请先核对本人主卡和扣款预览")
    existing = db.execute("SELECT id,staff_id,fingerprint,lines FROM debits WHERE request_key=?", (order_key(body),)).fetchone()
    previous = json.loads(existing["lines"]) if existing and existing["staff_id"] == actor else ()
    card, key, fp, total, lines = sale_details(db, key_bytes, actor, body, previous_lines=previous)
    if existing:
        if not hmac.compare_digest(existing["fingerprint"], fp):
            raise RuleError("此收银单已用于其他扣款", 409)
        return receipt(db, existing["id"])
    gift = gifts.source(db, card) if body.get("funding") == "gift" else None
    check_sale(db, card, body["before"], total, gift)
    full = sum(line["subtotal"] for line in lines)
    info = settlements.ticket(body, now()[:10], full)
    settlements.check(db, info, full)
    authorize_payment(db, key_bytes, actor, card, key, fp, total, body)
    outside = body.get("external_paid", 0)
    did = record(db, card, actor, key, fp, total, lines, gift=gift, external_paid=outside)
    settlements.save(db, did, info, outside)
    return receipt(db, did)


def reason_text(value):
    if not isinstance(value, str) or not 2 <= len(value.strip()) <= 240:
        raise RuleError("请填写 2 至 240 字说明")
    return value.strip()


def assign_receipt(db, actor, body):
    did, assignee, expected = body["debit_id"], body["cashier_id"], body["expected"]
    if type(assignee) is not int or type(expected) is not int or not 0 < assignee < 2**63:
        raise RuleError("请选择在职收银员")
    reason = reason_text(body["reason"])
    root = db.execute("SELECT staff_id FROM debits WHERE id=? AND root_id IS NULL", (did,)).fetchone()
    if not root or root[0] == assignee or not db.execute(
        "SELECT 1 FROM staff WHERE id=? AND active=1 AND role='cashier'", (assignee,)
    ).fetchone():
        raise RuleError("请选择原单和另一位在职收银员")
    if db.execute("SELECT 1 FROM requests WHERE debit_id=? AND status='pending'", (did,)).fetchone():
        raise RuleError("原单有待审更正，请先完成审核", 409)
    prev = db.execute("SELECT cashier_id,assigned_by,reason FROM receipt_assignments WHERE debit_id=?", (did,)).fetchone()
    if prev and tuple(prev) == (assignee, actor, reason):
        return {"assigned": True}
    if (prev[0] if prev else 0) != expected:
        raise RuleError("本单接手人已变更，请刷新原单", 409)
    db.execute("INSERT INTO receipt_assignments VALUES(?,?,?,?,?) ON CONFLICT(debit_id) DO UPDATE SET "
               "cashier_id=excluded.cashier_id,assigned_by=excluded.assigned_by,assigned_at=excluded.assigned_at,reason=excluded.reason",
               (did,assignee,actor,now(),reason))
    audit(db, actor, "receipt_assigned", json.dumps([did, assignee, reason], ensure_ascii=False))
    return {"assigned": True}


def request_change(db, actor, body):
    reason = reason_text(body.get("reason"))
    original = db.execute("SELECT d.* FROM debits d WHERE d.id=? AND d.root_id IS NULL AND "
                          "(d.staff_id=? OR EXISTS(SELECT 1 FROM receipt_assignments a WHERE a.debit_id=d.id AND a.cashier_id=?) "
                          "OR EXISTS(SELECT 1 FROM change_submissions x JOIN requests r ON r.id=x.request_id "
                          "WHERE x.client_key=? AND r.debit_id=d.id AND r.requester=?))",
                          (body.get("debit_id"), actor, actor, body.get("key") if isinstance(body.get("key"), str) else None, actor)).fetchone()
    if not original:
        raise RuleError("只能申请更正本人经手的原始收银单", 404)
    revision = body.get("base_revision", 0)
    if type(revision) is not int or not 0 <= revision < 2**63:
        raise RuleError("原单版本无效，请重新打开扣款记录")
    client_key = body.get("key")
    saved = None
    if client_key is not None:
        if not isinstance(client_key, str) or not re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", client_key):
            raise RuleError("申请标识无效，请重新打开原单")
        saved = db.execute("SELECT r.*,s.base_revision,s.withdrawn_at FROM change_submissions s "
                           "JOIN requests r ON r.id=s.request_id WHERE s.client_key=?", (client_key,)).fetchone()
    current = receipt(db, original["id"])
    previous_lines = json.loads(saved["proposed"]) if saved else current["effective_items"]
    items = body.get("items")
    lines, total = ([], 0) if items == [] else calculate(items, previous_lines=previous_lines)
    ordered = sorted(lines, key=line_key)
    if saved:
        if (saved["requester"] != actor or saved["debit_id"] != original["id"] or saved["reason"] != reason
                or saved["base_revision"] != revision or sorted(previous_lines, key=line_key) != ordered):
            raise RuleError("本次申请内容已变化，请核对原单的申请记录", 409)
        return {"id": saved["id"], "status": "withdrawn" if saved["withdrawn_at"] else saved["status"]}
    if original["staff_id"] != actor and not db.execute(
        "SELECT 1 FROM receipt_assignments WHERE debit_id=? AND cashier_id=?", (original["id"], actor)
    ).fetchone():
        raise RuleError("本单未指派给当前收银员", 404)
    previous = original["amount"] + db.execute(
        "SELECT COALESCE(SUM(amount),0) FROM debits WHERE root_id=?", (original["id"],)
    ).fetchone()[0] - db.execute(
        "SELECT COALESCE(SUM(amount),0) FROM credits WHERE debit_id=?", (original["id"],)
    ).fetchone()[0]
    previous += current["external_paid"]
    if current["pending_request_id"]:
        raise RuleError("此单已有待处理申请", 409)
    if current["revision"] != revision:
        raise RuleError("该单已经更正，请返回扣款记录核对最新项目后再申请", 409)
    if ordered == sorted(current["effective_items"], key=line_key):
        raise RuleError("项目与当前记录相同，请先调整项目、份数、加钟、金额或说明")
    row = db.execute("INSERT INTO requests(debit_id,requester,reason,proposed,proposed_total,previous_total,created) "
                     "VALUES(?,?,?,?,?,?,?) RETURNING id",
                     (original["id"], actor, reason, json.dumps(lines, ensure_ascii=False), total, previous, now())).fetchone()
    db.execute("DELETE FROM receipt_assignments WHERE debit_id=?", (original["id"],))
    audit(db, actor, "change_requested", row["id"])
    if client_key:
        db.execute("INSERT INTO change_submissions(request_id,client_key,base_revision) VALUES(?,?,?)",
                   (row["id"], client_key, revision))
    return {"id": row["id"], "status": "pending"}


def withdraw_change(db, actor, request_id):
    row = db.execute("SELECT r.status,s.withdrawn_at FROM requests r LEFT JOIN change_submissions s "
                     "ON s.request_id=r.id WHERE r.id=? AND r.requester=?", (request_id, actor)).fetchone()
    if not row:
        raise RuleError("未找到本人的更正申请", 404)
    if not row["withdrawn_at"]:
        if row["status"] != "pending":
            raise RuleError("申请已处理，请查看处理结果", 409)
        at = now()
        db.execute("UPDATE requests SET status='recorded',reviewer=?,decided=?,note=? WHERE id=?",
                   (actor, at, "收银员撤回", request_id))
        db.execute("INSERT INTO change_submissions(request_id,withdrawn_at) VALUES(?,?) "
                   "ON CONFLICT(request_id) DO UPDATE SET withdrawn_at=excluded.withdrawn_at", (request_id, at))
        audit(db, actor, "change_withdrawn", request_id)
    return {"id": request_id, "status": "withdrawn"}


def pending_change(db, request_id):
    request = db.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
    if not request or request["status"] != "pending":
        raise RuleError("申请不存在或已处理", 409)
    return request


def supplement_details(db, change, body):
    delta = change["proposed_total"] - change["previous_total"]
    card = db.execute("SELECT c.* FROM cards c JOIN debits d ON d.card_id=c.id WHERE d.id=?",
                      (change["debit_id"],)).fetchone()
    can_spend(db, card)
    prior = db.execute("SELECT request_key FROM debits WHERE id=?", (change["debit_id"],)).fetchone()
    funding = gifts.tender(db, prior[0])
    gift = gifts.source(db, card) if funding else None
    if gift:
        gifts.check(db, card, gift)
        if body.get("manager_informed") is not True:
            raise RuleError("赠送金补扣需勾选「店长知悉」")
    before = gift["available"] if gift else balance(db, card["id"])
    check_dispute(db, card)
    if not 0 < delta <= before:
        raise RuleError("本次无需补扣或可扣余额不足", 409)
    settlements.check_supplement(db, change["debit_id"], delta)
    order = f'review-{change["id"]}'
    details = [order, card["id"], before, delta, change["proposed"]]
    if gift:
        details.extend(["gift", gifts.NOTE])
    fp = hashlib.sha256(json.dumps(details).encode()).hexdigest()
    return card, order, fp, delta, before, gift


def review_code(db, key_bytes, actor, body):
    card, order, fp, delta, before, _ = supplement_details(db, pending_change(db, body["id"]), body)
    return (*sms.reserve(db, key_bytes, actor, card, order, fp, delta), before)


def review(db, key_bytes, actor, body):
    from member_claims import authorize_payment
    note = reason_text(body.get("note"))
    request = pending_change(db, body.get("id"))
    action = body.get("decision")
    if actor == request["requester"]:
        raise RuleError("请由另一位管理员审核本次更正", 403)
    if action not in ("approve", "reject", "record"):
        raise RuleError("处理方式无效")
    delta = request["proposed_total"] - request["previous_total"]
    extra_id = None
    refund_id = None
    if action == "approve":
        if delta < 0:
            refund_id, funding = refund(db, actor, request, -delta)
        elif delta > 0:
            card, order, fp, _, _, gift = supplement_details(db, request, body)
            authorize_payment(db, key_bytes, actor, card, order, fp, delta, body)
            extra_id = record(db, card, actor, order, fp, delta,
                              json.loads(request["proposed"]), request["debit_id"], gift=gift)
    status = {"approve": "approved", "reject": "rejected", "record": "recorded"}[action]
    db.execute("UPDATE requests SET reviewer=?,decided=?,note=?,status=?,extra_debit=? WHERE id=?",
               (actor, now(), note, status, extra_id, request["id"]))
    audit(db, actor, "change_" + status, request["id"])
    return {"status": status, "delta": delta if (extra_id or refund_id) else 0}
