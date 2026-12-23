"""One-time approval bound to the exact debit, checked inside the ledger transaction."""

import hashlib
import hmac
import json
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone

from cryptography.fernet import InvalidToken

from catalog import RuleError
from phonebook import cipher

TTL = 300
RESEND = 60
MAX_ATTEMPTS = 5


class WrongCode(RuleError):
    """Only failed verification attempt counters should commit with this response."""


def proof(key, challenge, value):
    return hmac.new(key, ("sms:" + challenge + ":" + value).encode("ascii"), hashlib.sha256).hexdigest()


def reserve(db, key, actor, card, order, fingerprint, amount):
    contact = db.execute("SELECT * FROM payment_phones WHERE card_id=?", (card["id"],)).fetchone()
    if not contact:
        raise RuleError("这张卡尚未核实原留手机号，请补齐后再发送验证码", 409)
    return reserve_for_contact(db, key, actor, card, order, fingerprint, amount,
                               contact["phone_hash"], cipher(key).decrypt(contact["encrypted"]).decode("ascii"))


def reserve_for_contact(db, key, actor, card, order, fingerprint, amount, phone_hash, phone):
    now = int(time.time())
    _archive_expiring(db, key, now)
    db.execute("DELETE FROM sms_dispatches WHERE challenge IN (SELECT id FROM sms_challenges WHERE created<?)", (now - 86400,))
    db.execute("DELETE FROM sms_challenges WHERE created<? AND status!='used'", (now - 86400,))
    count, last = db.execute(
        "SELECT COUNT(*), MAX(CASE WHEN (debit_key LIKE 'claim-%')=? THEN created END) "
        "FROM sms_challenges WHERE phone_hash=? AND created>?",
        (order.startswith("claim-"), phone_hash, now - 3600),
    ).fetchone()
    if (last is not None and now-last < RESEND) or count >= 5:
        raise RuleError("短信发送过于频繁，请稍后再试", 429)
    if db.execute("SELECT count(*) FROM sms_challenges WHERE staff_id=? AND created>?",
                  (actor, now-600)).fetchone()[0] >= 30:
        raise RuleError("当前账号短信发送过于频繁，请稍后再试", 429)
    challenge = uuid.uuid4().hex
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.execute("UPDATE sms_challenges SET status='replaced',proof='' WHERE debit_key=? AND status IN ('sending','sent')",
               (order,))
    db.execute("INSERT INTO sms_challenges(id,staff_id,card_id,phone_hash,debit_key,fingerprint,amount,proof,created,status) "
               "VALUES(?,?,?,?,?,?,?,?,?,'sending')",
               (challenge, actor, card["id"], phone_hash, order, fingerprint, amount, proof(key, challenge, code), now))
    return challenge, phone, code


def consume(db, key, actor, card, order, fingerprint, body):
    cid, code = body.get("challenge"), body.get("code")
    if not isinstance(cid, str) or not isinstance(code, str) or not re.fullmatch("[0-9]{6}", code):
        raise RuleError("请先获取并填写本笔消费的六位短信验证码", 422)
    row = db.execute("SELECT * FROM sms_challenges WHERE id=? AND card_id=? AND staff_id=? AND debit_key=? "
                     "AND fingerprint=? AND status='sent'", (cid, card["id"], actor, order, fingerprint)).fetchone()
    if not row or row["created"] + TTL <= int(time.time()) or row["attempts"] >= MAX_ATTEMPTS:
        raise RuleError("验证码已失效或不属于本笔消费，请重新获取", 422, code="SMS_UNUSABLE")
    if not hmac.compare_digest(row["proof"], proof(key, cid, code)):
        db.execute("UPDATE sms_challenges SET attempts=attempts+1 WHERE id=?", (cid,))
        if row["attempts"] + 1 >= MAX_ATTEMPTS:
            raise WrongCode("验证码已锁定，请重新获取", 422, code="SMS_UNUSABLE")
        raise WrongCode("短信验证码有误，请核对后重新输入", 422)
    db.execute("UPDATE sms_challenges SET status='used',proof='' WHERE id=?", (cid,))


def provider():
    from alibabacloud_dysmsapi20170525.client import Client
    from alibabacloud_tea_openapi.models import Config
    from alibabacloud_tea_util.models import RuntimeOptions

    config = Config(access_key_id=os.environ["ALIYUN_SMS_ACCESS_KEY_ID"],
                    access_key_secret=os.environ["ALIYUN_SMS_ACCESS_KEY_SECRET"])
    config.endpoint = "dysmsapi.aliyuncs.com"
    return Client(config), RuntimeOptions(read_timeout=5000, connect_timeout=4000, autoretry=False)


def send_code(phone, code):
    from alibabacloud_dysmsapi20170525.models import SendSmsRequest

    client, options = provider()
    message = SendSmsRequest(phone_numbers=phone, sign_name=os.environ["ALIYUN_SMS_SIGN_NAME"],
                             template_code=os.environ["ALIYUN_SMS_TEMPLATE_CODE"],
                             template_param=json.dumps({"code": code}))
    response = client.send_sms_with_options(message, options)
    if not response.body or response.body.code != "OK":
        raise RuntimeError("SMS provider did not accept the message")
    return response.body.biz_id


def query_delivery(phone, business_id, created):
    from alibabacloud_dysmsapi20170525.models import QuerySendDetailsRequest

    client, options = provider()
    day = datetime.fromtimestamp(created, timezone(timedelta(hours=8))).strftime("%Y%m%d")
    query = QuerySendDetailsRequest(phone_number=phone, biz_id=business_id, send_date=day, page_size=1, current_page=1)
    result = client.query_send_details_with_options(query, options).body
    if not result or result.code != "OK":
        raise RuntimeError("SMS delivery report unavailable")
    details = result.sms_send_detail_dtos
    rows = details.sms_send_detail_dto if details else []
    return {2: "failed", 3: "delivered"}.get(rows[0].send_status, "waiting") if rows else "waiting"


_MESSAGES = """
    SELECT s.id, s.staff_id, s.card_id, s.created, s.status, s.debit_key, s.fingerprint, s.amount, s.attempts,
           p.delivery, p.phone, coalesce(c.tail, m.tail) AS tail, u.username, x.tail AS card_tail, x.holder
    FROM sms_challenges s JOIN staff u ON u.id=s.staff_id JOIN cards x ON x.id=s.card_id
    LEFT JOIN sms_dispatches p ON p.challenge=s.id
    LEFT JOIN card_phones c ON c.card_id=s.card_id AND c.phone_hash=s.phone_hash
    LEFT JOIN member_claims m ON m.id=(SELECT max(id) FROM member_claims
        WHERE card_id=s.card_id AND phone_hash=s.phone_hash AND method='sms')
"""


def _reference(challenge):
    # A history reference cannot be submitted as a checkout challenge.
    return hashlib.sha256(("history:" + challenge).encode()).hexdigest()


def _order_tag(row):
    # Keep an exact join across cleanup without storing order credentials in the archive.
    fields = [row[k] for k in ("card_id", "staff_id", "debit_key", "fingerprint", "amount")]
    return hashlib.sha256(json.dumps(fields).encode()).hexdigest()


def _summary(row, key, now):
    order = row["debit_key"]
    purpose = "claim" if order.startswith("claim-") else "review" if order.startswith("review-") else "debit"
    status = row["status"]
    delivery = row["delivery"]
    age = now - row["created"]
    if not delivery:
        if status == "sending" and age < 60:
            delivery = "sending"
        elif status in ("sent", "used"):
            delivery = "accepted" if age < 86400 else "unavailable"
        else:
            delivery = "unconfirmed"
    if delivery == "waiting" and age > 86400:
        delivery = "unavailable"
    if status == "sent":
        verification = "locked" if row["attempts"] >= MAX_ATTEMPTS else "expired" if age >= TTL else "unused"
    else:
        verification = {"used": "used", "replaced": "replaced"}.get(status, "inactive")
    tail = row["tail"]
    if not tail and row["phone"]:
        try:
            tail = cipher(key).decrypt(row["phone"]).decode("ascii")[-4:]
        except (InvalidToken, ValueError, TypeError):
            tail = None
    return dict(created=row["created"], purpose=purpose, phone_tail=tail if re.fullmatch(r"[0-9]{4}", tail or "") else "",
                amount=row["amount"] if purpose != "claim" else None, delivery=delivery, verification=verification)


def _archive_expiring(db, key, now):
    # Keep only the display summary when the normal credential purge removes the source.
    import cashier

    rows = db.execute(_MESSAGES + " WHERE s.created<? AND (s.status!='used' OR p.challenge IS NOT NULL) "
                      "ORDER BY s.created,s.rowid", (now - 86400,))
    for row in rows:
        event = dict(card=row["card_id"], record=_reference(row["id"]), **_summary(row, key, now))
        if event["purpose"] != "claim":
            event["order_tag"] = _order_tag(row)
        cashier.audit(db, row["staff_id"], "sms_summary", json.dumps(event, separators=(",", ":")))


def _entries(db, key, card, staff, orders=None):
    """Merge current and archived messages within the operator's read scope."""
    now = int(time.time())
    args = []
    saved_scope = "a.action='sms_summary'"
    live_scope = "1=1"
    if card is not None:
        saved_scope += " AND x.id=?"
        live_scope += " AND s.card_id=?"
        args.append(card["id"])
    if staff["role"] != "admin":
        saved_scope += " AND u.id=?"
        live_scope += " AND s.staff_id=?"
        args.append(staff["id"])
    entries = {}

    def add(ref, row, item, tag):
        item["operator"] = row["username"]
        if orders is not None:
            if tag not in orders:
                return
            item["debit_id"] = orders[tag]
        elif card is None:
            item.update(card_tail=row["card_tail"], holder=row["holder"])
        entries[ref] = item

    saved = db.execute(
        "SELECT a.ref,u.username,x.tail AS card_tail,x.holder FROM audit a "
        "JOIN staff u ON a.actor=CAST(u.id AS TEXT) "
        "JOIN cards x ON x.id=CASE WHEN a.action='sms_summary' THEN json_extract(a.ref,'$.card') END "
        "WHERE " + saved_scope + " ORDER BY a.id DESC", args)
    for row in saved:
        data = json.loads(row["ref"])
        item = {name: data[name] for name in ("created", "purpose", "phone_tail", "amount", "delivery", "verification")}
        add(data["record"], row, item, data.get("order_tag"))
    if orders is not None:
        marks = ",".join("?" for _ in orders)
        live_scope += f" AND s.debit_key IN (SELECT request_key FROM debits WHERE id IN ({marks}))"
        args.extend(orders.values())
    rows = db.execute(_MESSAGES + " WHERE " + live_scope + " ORDER BY s.created DESC,s.rowid DESC", args)
    for row in rows:
        ref = _reference(row["id"])
        # Used challenges stay in the ledger even after their delivery report is removed.
        if ref in entries:
            continue
        tag = _order_tag(row) if orders is not None else None
        if orders is not None and tag not in orders:
            continue
        item = _summary(row, key, now)
        if item["delivery"] == "waiting":
            item["record"] = ref
        add(ref, row, item, tag)
    return entries


def history(db, key, card, staff):
    items = _entries(db, key, card, staff).values()
    return {"items": sorted(items, key=lambda x: x["created"], reverse=True)}


def attach_to_debits(db, key, staff, items):
    """Only attach texts bound to this exact posted debit and its original operator."""
    if not items:
        return
    by_id = {item["id"]: item for item in items}
    for item in items:
        item["sms_records"] = []
    marks = ",".join("?" for _ in items)
    rows = db.execute("SELECT id,staff_id,card_id,request_key AS debit_key,fingerprint,amount "
                      f"FROM debits WHERE id IN ({marks})", list(by_id))
    orders = {_order_tag(row): row["id"] for row in rows if staff["role"] == "admin" or row["staff_id"] == staff["id"]}
    if not orders:
        return
    messages = _entries(db, key, None, staff, orders)
    for message in sorted(messages.values(), key=lambda x: (x["verification"] == "used", x["created"]), reverse=True):
        by_id[message.pop("debit_id")]["sms_records"].append(message)


LOG_LIMIT = 20
LOCAL = timezone(timedelta(hours=8))


def log_page(db, key, staff, filters):
    tail, day, delivery, before = (filters.get(k, "") for k in ("tail", "day", "delivery", "before"))
    if not all(isinstance(v, str) for v in (tail, day, delivery, before)):
        raise RuleError("短信查询条件无效")
    if tail and not re.fullmatch(r"[0-9]{4}", tail):
        raise RuleError("请输入手机或卡号后四位")
    if day:
        try:
            if datetime.strptime(day, "%Y-%m-%d").strftime("%Y-%m-%d") != day:
                raise ValueError
        except ValueError:
            raise RuleError("请选择有效的发送日期") from None
    if delivery not in ("", "sending", "accepted", "waiting", "delivered", "failed", "unconfirmed", "unavailable"):
        raise RuleError("发送状态无效")
    if before and not re.fullmatch(r"[0-9]{20}-[a-f0-9]{64}", before):
        raise RuleError("分页位置无效")
    matches = []
    for ref, item in _entries(db, key, None, staff).items():
        if tail and tail not in (item["phone_tail"], item["card_tail"]):
            continue
        if day and datetime.fromtimestamp(item["created"], LOCAL).date().isoformat() != day:
            continue
        if delivery and item["delivery"] != delivery:
            continue
        # Keep page boundaries stable across same-second sends and credential cleanup.
        cursor = f'{item["created"]:020d}-{ref}'
        matches.append((cursor, item))
    page = sorted((row for row in matches if not before or row[0] < before), reverse=True)
    next_cursor = page[LOG_LIMIT-1][0] if len(page) > LOG_LIMIT else None
    return dict(items=[item for _, item in page[:LOG_LIMIT]], before=next_cursor, count=len(matches))


def delivery_status(state, key, card, staff, lookup, record=None):
    import cashier

    now = int(time.time())
    scope, args = ("", []) if staff["role"] == "admin" else (" AND s.staff_id=?", [staff["id"]])
    if card is not None:
        scope += " AND s.card_id=?"
        args.append(card["id"])
    elif not isinstance(record, str) or not re.fullmatch("[0-9a-f]{64}", record):
        raise RuleError("请选择一条短信记录")
    with cashier.write(state) as db:
        rows = db.execute(
            "SELECT s.id,s.created,s.status,p.business_id,p.phone,p.delivery,p.checked FROM sms_challenges s "
            "LEFT JOIN sms_dispatches p ON p.challenge=s.id WHERE s.created>=?" + scope +
            " ORDER BY s.created DESC,s.rowid DESC", [now-86400, *args]
        )
        row = next((r for r in rows if record is None or _reference(r["id"]) == record), None)
        rows.close()
        if not row:
            return {"delivery": "none"}
        if not row["business_id"]:
            return {"delivery": "unconfirmed" if row["status"] == "failed" else "unknown", "created": row["created"]}
        result = {"delivery": row["delivery"], "created": row["created"]}
        if row["delivery"] != "waiting" or now-row["checked"] < 15:
            return result
        db.execute("UPDATE sms_dispatches SET checked=? WHERE challenge=?", (now, row["id"]))
    try:
        status = lookup(cipher(key).decrypt(row["phone"]).decode("ascii"), row["business_id"], row["created"])
    except Exception:
        return {**result, "delivery": "unknown"}
    if status in ("delivered", "failed"):
        with cashier.write(state) as db:
            db.execute("UPDATE sms_dispatches SET delivery=? WHERE challenge=? AND delivery='waiting'", (status, row["id"]))
        result["delivery"] = status
    return result
