"""One-time approval bound to the exact debit, checked inside the ledger transaction."""

import hashlib
import hmac
import json
import os
import re
import secrets
import time
import uuid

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


def send_code(phone, code):
    from alibabacloud_dysmsapi20170525.client import Client
    from alibabacloud_dysmsapi20170525.models import SendSmsRequest
    from alibabacloud_tea_openapi.models import Config
    from alibabacloud_tea_util.models import RuntimeOptions

    config = Config(access_key_id=os.environ["ALIYUN_SMS_ACCESS_KEY_ID"],
                    access_key_secret=os.environ["ALIYUN_SMS_ACCESS_KEY_SECRET"])
    config.endpoint = "dysmsapi.aliyuncs.com"
    message = SendSmsRequest(phone_numbers=phone, sign_name=os.environ["ALIYUN_SMS_SIGN_NAME"],
                             template_code=os.environ["ALIYUN_SMS_TEMPLATE_CODE"],
                             template_param=json.dumps({"code": code}))
    response = Client(config).send_sms_with_options(
        message, RuntimeOptions(read_timeout=5000, connect_timeout=4000, autoretry=False))
    if not response.body or response.body.code != "OK":
        raise RuntimeError("SMS provider did not accept the message")
