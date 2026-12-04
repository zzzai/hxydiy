"""First-visit ownership checks and customer-confirmed payments for transferred cards."""

import hashlib
import hmac
import json
import re
import time
import uuid
from decimal import Decimal, InvalidOperation
from datetime import date

from werkzeug.security import check_password_hash, generate_password_hash

import cashier
import member_profile
import phonebook
import sms
from catalog import RuleError


def claim_key(value):
    if isinstance(value, str):
        try:
            return uuid.UUID(value).hex
        except ValueError:
            pass
    raise RuleError("请重新打开这张卡的认领表单")


def pin_secret(key, card_id, pin):
    return hmac.digest(key, f"member-pin:{card_id}:{pin}".encode("ascii"), "sha256").hex()


def check_phone(db, key, card_id, value):
    phone = phonebook.mobile(value)
    if not phone:
        raise RuleError("请填写顾客本人能接收验证码的完整手机号")
    index = phonebook.phone_index(key, phone)
    if not phonebook.independent(db, card_id, index):
        raise RuleError("这个号码不能单独核实这张卡，请使用本人独立号码或选择消费密码", 409)
    return phone, index


def source_matches(db, key, card, body):
    if body["basis"] == "named_card":
        number = body.get("original_number")
        return (
            isinstance(number, str)
            and re.fullmatch(r"[0-9]{5,32}", number)
            and hmac.compare_digest(cashier.card_hash(key, number), card["lookup"])
        )
    snapshot = db.execute("SELECT encrypted FROM card_profiles WHERE card_id=?", (card["id"],)).fetchone()
    fields = member_profile.decode(member_profile.vault(key), snapshot[0], card["lookup"], key)
    day, amount = body.get("original_date"), body.get("original_total")
    if not isinstance(day, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
        return False
    if not isinstance(amount, str) or not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,2})?", amount):
        return False
    dates = set()
    for name in ("开卡日期", "最后消费日期"):
        parts = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:$|[ T])", fields[name].strip())
        if parts:
            try:
                dates.add(date(*map(int, parts.groups())).isoformat())
            except ValueError:
                pass
    try:
        total = Decimal(fields["总充值金额"].replace(",", ""))
        return day in dates and total.is_finite() and total > 0 and total == Decimal(amount)
    except InvalidOperation:
        return False


def open_recovery(db, card_id):
    return db.execute(
        "SELECT k.case_id,k.cashier_id AS requester,k.old_phone_hash FROM credential_recoveries k "
        "WHERE k.card_id=? AND k.completed_claim IS NULL", (card_id,)
    ).fetchone()


def expire_codes(db, card_id):
    db.execute("UPDATE sms_challenges SET status='replaced',proof='' WHERE card_id=? AND status IN ('sending','sent')",
               (card_id,))


def prepare(db, key, actor, body):
    if body["present"] is not True or body["method"] not in ("sms", "pin", "inquiry"):
        raise RuleError("请确认已与到店顾客核对资料并选择办理方式")
    basis, evidence = body["basis"], body["evidence"]
    if basis not in ("named_card", "records", "exception", "dispute", "phone_issue", "replacement") or not isinstance(evidence, str):
        raise RuleError("请选择核对依据")
    evidence = evidence.strip()
    if len(evidence) > 160 or (basis in ("exception", "dispute", "phone_issue") and len(evidence) < 2):
        raise RuleError("请简要登记待核对的原因或可跟进的线索（最多 160 字）")
    if body["method"] == "inquiry" and basis not in ("exception", "dispute", "phone_issue"):
        raise RuleError("请选择待核对或归属争议")
    card = cashier.find_card(db, phonebook.selector(key, body["card"], cashier.card_hash))
    uid = claim_key(body["key"])
    saved = db.execute("SELECT * FROM member_claims WHERE claim_key=?", (uid,)).fetchone()
    phone = index = None
    if body["method"] == "sms":
        phone = phonebook.mobile(body.get("phone"))
        if not phone:
            raise RuleError("请输入本人的完整手机号")
        index = phonebook.phone_index(key, phone)
    if saved:
        if (
            saved["card_id"],
            saved["requester"],
            saved["method"],
            saved["basis"],
            saved["phone_hash"],
            saved["evidence"],
        ) != (card["id"], actor, body["method"], basis, index, evidence):
            raise RuleError("本次认领资料已变动，请查看原申请或重新办理", 409)
        return card, uid, saved, None, None
    recovery = open_recovery(db, card["id"])
    if basis == "replacement":
        if (not recovery or type(body.get("case_id")) is not int or
                (recovery["case_id"], recovery["requester"]) != (body["case_id"], actor)):
            raise RuleError("请由本次受理人打开已获批的换绑单办理", 409)
        if index and index == recovery["old_phone_hash"]:
            raise RuleError("请使用独立的新手机号，或由顾客设置消费密码", 409)
    elif recovery:
        raise RuleError("本卡已有管理员核准的换绑单，请按原受理单完成办理", 409)
    if basis == "phone_issue":
        if not db.execute(
            "SELECT 1 FROM member_claims WHERE card_id=? AND status='active' AND method='sms' UNION ALL "
            "SELECT 1 FROM card_phones WHERE card_id=? AND NOT EXISTS(SELECT 1 FROM credential_recoveries WHERE card_id=?)",
            (card["id"], card["id"], card["id"])
        ).fetchone():
            raise RuleError("本卡尚无可更换的付款号码，请按当前认领方式办理", 409)
        if body["method"] != "inquiry" or db.execute(
            "SELECT 1 FROM member_claims WHERE card_id=? AND basis='phone_issue' AND status='pending'", (card["id"],)
        ).fetchone():
            raise RuleError("请查看已有的号码核对单", 409)
    if body["method"] != "inquiry":
        if db.execute("SELECT 1 FROM member_claims WHERE card_id=? AND basis IN ('phone_issue','dispute') "
                      "AND status='pending'", (card["id"],)).fetchone():
            raise RuleError("本卡正在核对归属或号码，请先由管理员处理", 409)
        cashier.can_spend(db, card)
        if db.execute(
            "SELECT 1 FROM payment_phones WHERE card_id=? UNION ALL "
            "SELECT 1 FROM member_claims WHERE card_id=? AND status='active'",
            (card["id"], card["id"]),
        ).fetchone():
            raise RuleError("这张卡已有消费凭据，归属存疑请登记跟进", 409)
        if phone:
            check_phone(db, key, card["id"], phone)
        if basis not in ("exception", "dispute", "replacement") and not source_matches(db, key, card, body):
            raise RuleError("与新店已导入的资料未能匹配，可改选「资料不足，交管理员核对」", 422)
    return card, uid, None, phone, index


def enrollment_fingerprint(card, actor, uid, body, index):
    data = [card["id"], actor, uid, index, body["basis"], body["evidence"].strip()]
    if body["basis"] == "replacement":
        data.append(body["case_id"])
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def enrollment_code(db, key, actor, body):
    if body["method"] != "sms":
        raise RuleError("只有绑定手机号需要短信验证码")
    card, uid, saved, phone, index = prepare(db, key, actor, body)
    if saved:
        raise RuleError("该认领已提交，请查看办理结果", 409)
    return sms.reserve_for_contact(
        db,
        key,
        actor,
        card,
        "claim-" + uid,
        enrollment_fingerprint(card, actor, uid, body, index),
        0,
        index,
        phone,
    )


def submit(db, key, staff, body):
    actor = staff["id"]
    card, uid, saved, phone, index = prepare(db, key, actor, body)
    if saved:
        return {"id": saved["id"], "status": saved["status"]}
    hashed = encrypted = None
    method, basis = body["method"], body["basis"]
    if method == "sms":
        sms.consume(
            db,
            key,
            actor,
            card,
            "claim-" + uid,
            enrollment_fingerprint(card, actor, uid, body, index),
            body,
        )
        encrypted = phonebook.cipher(key).encrypt(phone.encode("ascii"))
    elif method == "pin":
        pin = body.get("pin")
        if not isinstance(pin, str) or not re.fullmatch(r"[0-9]{6}", pin) or pin != body.get("pin_confirm"):
            raise RuleError("请顾客本人输入两次相同的六位消费密码")
        hashed = generate_password_hash(pin_secret(key, card["id"], pin))
    competing = db.execute(
        "SELECT 1 FROM member_claims WHERE card_id=? AND status='pending'", (card["id"],)
    ).fetchone()
    if basis == "replacement" and competing:
        raise RuleError("本卡另有待审申请，须先处理归属后再换绑", 409)
    status = "pending" if basis in ("exception", "dispute", "phone_issue") or competing else "active"
    now = cashier.now()
    cid = db.execute(
        "INSERT INTO member_claims(claim_key,card_id,requester,created,basis,evidence,method,phone_hash,"
        "tail,encrypted,pin_hash,status,decided) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id",
        (
            uid,
            card["id"],
            actor,
            now,
            basis,
            body["evidence"].strip(),
            method,
            index,
            phone[-4:] if phone else None,
            encrypted,
            hashed,
            status,
            now if status == "active" else None,
        ),
    ).fetchone()[0]
    if basis == "phone_issue":
        expire_codes(db, card["id"])
    if basis == "replacement":
        db.execute("UPDATE credential_recoveries SET completed_claim=? WHERE case_id=? AND completed_claim IS NULL",
                   (cid, body["case_id"]))
        expire_codes(db, card["id"])
    cashier.audit(db, actor, "member_claim_" + status, cid)
    return {"id": cid, "status": status}


def decide(db, key, staff, body):
    if type(body["id"]) is not int or not 0 < body["id"] < 2**63:
        raise RuleError("请从认领记录选择有效的申请")
    item = db.execute("SELECT * FROM member_claims WHERE id=?", (body["id"],)).fetchone()
    action = body["decision"]
    if not item or (staff["role"] != "admin" and item["requester"] != staff["id"]):
        raise RuleError("未找到可查看的认领申请", 404)
    if item["basis"] == "phone_issue" and action not in ("recover", "reject"):
        raise RuleError("号码核对单须由管理员核准换绑，或确认原凭据仍属本人后驳回", 409)
    if action == "recover" and item["basis"] != "phone_issue":
        raise RuleError("请选择本卡的号码核对单", 409)
    if action == "withdraw" and staff["id"] == item["requester"]:
        status, note = "withdrawn", "经手人撤回"
    elif (
        staff["role"] == "admin"
        and action in ("approve", "reject", "resolve", "revoke", "recover")
        and item["requester"] != staff["id"]
    ):
        status = {"approve": "active", "reject": "rejected", "resolve": "resolved", "revoke": "resolved", "recover": "resolved"}[
            action
        ]
        note = cashier.reason_text(body.get("note"))
        if (action == "approve" and item["method"] == "inquiry") or (
            action == "resolve" and item["method"] != "inquiry"
        ):
            raise RuleError("请按本次申请的办理方式处理")
        if action == "revoke" and (item["basis"] != "dispute" or item["method"] != "inquiry"):
            raise RuleError("只能通过归属争议复核撤销本店认领")
    else:
        raise RuleError("只有经手人可撤回，只有管理员可审核他人申请", 403)
    if item["status"] != "pending":
        revoked = db.execute(
            "SELECT claim_id FROM claim_revocations WHERE dispute_id=?", (item["id"],)
        ).fetchone()
        if action == "recover" and db.execute("SELECT 1 FROM credential_recoveries WHERE case_id=?", (item["id"],)).fetchone():
            if item["reviewer"] == staff["id"] and item["note"] == note:
                return {"id": item["id"], "status": item["status"]}
            raise RuleError("该换绑单已经审核，请刷新查看结果", 409)
        same_action = revoked and action == "revoke" and revoked[0] == body.get("active_id")
        if not revoked:
            same_action = action != "revoke"
        if (item["status"], item["reviewer"], item["note"]) == (status, staff["id"], note) and same_action:
            return {"id": item["id"], "status": status}
        raise RuleError("该申请已经处理，请刷新查看结果", 409)
    if action == "recover":
        if db.execute("SELECT 1 FROM member_claims WHERE card_id=? AND id!=? AND status='pending'",
                      (item["card_id"], item["id"])).fetchone():
            raise RuleError("本卡另有待审申请，请先核对并处理", 409)
        active = db.execute("SELECT id FROM member_claims WHERE card_id=? AND status='active'", (item["card_id"],)).fetchone()
        if (active[0] if active else None) != body.get("active_id"):
            raise RuleError("原消费凭据已变化，请刷新后核对", 409)
        proof_kind = body.get("proof_kind")
        if proof_kind not in ("named_card", "records"):
            raise RuleError("请独立核对并选择顾客出示的归属凭据")
        recipient = body.get("cashier_id", item["requester"])
        if type(recipient) is not int or not 0 < recipient < 2**63 or not db.execute(
            "SELECT 1 FROM staff WHERE id=? AND role='cashier' AND active=1", (recipient,)
        ).fetchone():
            raise RuleError("请选择当班受理收银员")
        old_phone = db.execute("SELECT phone_hash FROM payment_phones WHERE card_id=?", (item["card_id"],)).fetchone()
        db.execute("INSERT INTO credential_recoveries(case_id,card_id,cashier_id,proof_kind,old_phone_hash) VALUES(?,?,?,?,?)",
                   (item["id"], item["card_id"], recipient, proof_kind, old_phone[0] if old_phone else None))
        expire_codes(db, item["card_id"])
        cashier.audit(db, staff["id"], "credential_recovery_approved", item["id"])
    if action == "revoke" or (action == "recover" and active):
        target = body.get("active_id")
        if (
            type(target) is not int
            or not 0 < target < 2**63
            or not db.execute(
                "SELECT 1 FROM member_claims WHERE id=? AND card_id=? AND status='active'",
                (target, item["card_id"]),
            ).fetchone()
        ):
            raise RuleError("本卡认领状态已变化，请刷新后重新核对", 409)
        db.execute(
            "INSERT INTO claim_revocations VALUES(?,?,?,?)",
            (target, item["id"], staff["id"], cashier.now()),
        )
        db.execute("UPDATE member_claims SET status='retired' WHERE id=?", (target,))
        db.execute(
            "UPDATE sms_challenges SET status='replaced',proof='' WHERE card_id=? AND status IN ('sent','sending')",
            (item["card_id"],),
        )
        cashier.audit(db, staff["id"], "member_claim_retired", target)
    if status == "active":
        card = db.execute("SELECT * FROM cards WHERE id=?", (item["card_id"],)).fetchone()
        cashier.can_spend(db, card)
        if open_recovery(db, card["id"]):
            raise RuleError("请先完成已核准的换绑单", 409)
        if db.execute(
            "SELECT 1 FROM member_claims WHERE card_id=? AND id!=? AND status IN ('active','pending') "
            "UNION ALL SELECT 1 FROM payment_phones WHERE card_id=?",
            (card["id"], item["id"], card["id"]),
        ).fetchone():
            raise RuleError("这张卡已有消费凭据或其他待核对申请，请先处理同卡争议", 409)
        if item["method"] == "sms":
            check_phone(
                db, key, card["id"], phonebook.cipher(key).decrypt(item["encrypted"]).decode("ascii")
            )
    db.execute(
        "UPDATE member_claims SET status=?,reviewer=?,decided=?,note=? WHERE id=?",
        (status, staff["id"], cashier.now(), note, item["id"]),
    )
    cashier.audit(db, staff["id"], "member_claim_" + status, item["id"])
    return {"id": item["id"], "status": status}


def transfer_recovery(db, staff, body):
    recipient, expected = body["cashier_id"], body["expected"]
    if type(recipient) is not int or not 0 < recipient < 2**63 or type(expected) is not int:
        raise RuleError("请选择当班收银员")
    reason = cashier.reason_text(body["reason"])
    case = db.execute("SELECT cashier_id FROM credential_recoveries WHERE case_id=? AND completed_claim IS NULL",
                      (body["id"],)).fetchone()
    if not case or not db.execute("SELECT 1 FROM staff WHERE active=1 AND role='cashier' AND id=?", (recipient,)).fetchone():
        raise RuleError("本单已办结或接手人不在职", 409)
    if case[0] == recipient:
        return {"assigned": True}
    if case[0] != expected:
        raise RuleError("受理人已变化，请刷新后重新指派", 409)
    db.execute("UPDATE credential_recoveries SET cashier_id=? WHERE case_id=?", (recipient, body["id"]))
    card_id = db.execute("SELECT card_id FROM credential_recoveries WHERE case_id=?", (body["id"],)).fetchone()[0]
    expire_codes(db, card_id)
    cashier.audit(db, staff["id"], "recovery_reassigned", json.dumps([body["id"], recipient, reason], ensure_ascii=False))
    return {"assigned": True}


def list_page(db, staff, before, pending):
    conditions, args = ["c.id<?"], [before]
    if staff["role"] != "admin":
        conditions.append("(c.requester=? OR EXISTS(SELECT 1 FROM credential_recoveries rk WHERE rk.case_id=c.id AND rk.cashier_id=?))")
        args.extend([staff["id"],staff["id"]])
    if pending:
        conditions.append("c.status='pending'")
    rows = db.execute(
        "SELECT c.id,c.method,c.status,c.basis,c.evidence,c.tail AS phone_tail,c.created,c.decided,c.note,"
        "(SELECT id FROM member_claims b WHERE b.card_id=c.card_id AND b.status='active') AS active_id,"
        "(SELECT claim_id FROM claim_revocations WHERE dispute_id=c.id) AS revoked_id,"
        "(SELECT cashier_id FROM credential_recoveries WHERE case_id=c.id AND completed_claim IS NULL) AS recovery_cashier,"
        "(SELECT case_id FROM credential_recoveries WHERE case_id=c.id AND completed_claim IS NULL) AS needs_replacement,"
        "s.username AS cashier,a.username AS reviewer,k.holder,k.tail,'ref:'||k.lookup AS selection "
        "FROM member_claims c JOIN cards k ON k.id=c.card_id JOIN staff s ON s.id=c.requester "
        "LEFT JOIN staff a ON a.id=c.reviewer WHERE "
        + " AND ".join(conditions)
        + " ORDER BY c.id DESC LIMIT 31",
        args,
    ).fetchall()
    return {"items": [dict(r) for r in rows[:30]], "more": len(rows) > 30}


def authorize_payment(db, key, actor, card, order, fingerprint, amount, body):
    claim = db.execute(
        "SELECT id,pin_hash FROM member_claims WHERE card_id=? AND status='active' AND method='pin'",
        (card["id"],),
    ).fetchone()
    if not claim:
        if not db.execute(
            "SELECT 1 FROM sms_challenges s JOIN payment_phones p ON p.card_id=s.card_id "
            "AND p.phone_hash=s.phone_hash WHERE s.id=? AND s.card_id=?",
            (body.get("challenge") if isinstance(body.get("challenge"), str) else None, card["id"]),
        ).fetchone():
            raise RuleError("请先获取并填写本笔消费的六位短信验证码", 422, code="SMS_UNUSABLE")
        return sms.consume(db, key, actor, card, order, fingerprint, body)
    pin = body.get("pin")
    if not isinstance(pin, str) or not re.fullmatch(r"[0-9]{6}", pin):
        raise RuleError("请顾客本人输入六位消费密码", 422)
    bucket, now = "member-pin:" + str(card["id"]), int(time.time())
    last = db.execute("SELECT failures,until_time FROM login_limits WHERE bucket=?", (bucket,)).fetchone()
    attempts = last["failures"] if last and last["until_time"] > now else 0
    if attempts >= 5:
        raise RuleError("消费密码已锁定，请 15 分钟后再试", 429)
    if not check_password_hash(claim["pin_hash"], pin_secret(key, card["id"], pin)):
        db.execute(
            "INSERT INTO login_limits VALUES(?,?,?) ON CONFLICT(bucket) DO UPDATE SET "
            "failures=excluded.failures,until_time=excluded.until_time",
            (bucket, attempts + 1, now + 900),
        )
        raise sms.WrongCode(
            "密码错误次数已达上限，请 15 分钟后再试" if attempts == 4 else "消费密码不正确，请顾客重新输入",
            422,
        )
    db.execute("DELETE FROM login_limits WHERE bucket=?", (bucket,))
    db.execute(
        "INSERT INTO pin_authorizations VALUES(?,?,?,?,?)", (order, claim["id"], actor, fingerprint, amount)
    )
