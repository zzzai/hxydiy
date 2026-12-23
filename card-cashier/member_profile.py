"""Immutable original member records, linked to the approved opening by exact card number."""
import base64
import hmac
import json

from cryptography.fernet import Fernet

import cashier
import gifts
import phonebook
from catalog import RuleError

GROUPS = {
    "持卡人资料": ("会员姓名", "性别", "手机号", "生日", "微信绑定"),
    "原卡资料": ("卡号", "卡名称", "卡类型", "项目折扣", "开卡日期", "到期日期", "允许跨店消费"),
    "原店账目（元）": ("总额", "卡内余额", "赠送金余额", "总消费金额", "总充值金额", "最后消费日期"),
    "原店归属与备注": ("门店", "管理员工", "销售员工", "备注"),
}
FIELDS = frozenset(field for group in GROUPS.values() for field in group)


def vault(key):
    return Fernet(base64.urlsafe_b64encode(hmac.digest(key, b"hetang-original-profile-v1", "sha256")))


def decode(cipher, encrypted, lookup, key):
    fields = json.loads(cipher.decrypt(encrypted))
    if cashier.card_hash(key, fields["卡号"]) != lookup:
        raise ValueError("Stored member record does not belong to the selected card")
    return fields


def attach(db, key, batch):
    from prepare_cards import cents

    opening = db.execute("SELECT digest,accepted FROM imports").fetchone()
    rows = batch["profiles"]
    if not opening or batch["sha256"] != opening["digest"] or len(rows) != opening["accepted"]:
        raise ValueError("Member records must match the entire approved opening workbook")
    cipher, seen, added = vault(key), set(), 0
    for fields in rows:
        if (not isinstance(fields, dict) or fields.keys() != FIELDS
                or not all(isinstance(value, str) for value in fields.values())):
            raise ValueError("Incomplete member record")
        lookup = cashier.card_hash(key, fields["卡号"])
        card = db.execute("SELECT * FROM cards WHERE lookup=?", (lookup,)).fetchone()
        if (lookup in seen or not card or fields["卡名称"] != card["tier"] or fields["卡类型"] != card["card_type"]
                or cents(fields["卡内余额"]) != card["opening"]
                or cents(fields["总额"]) != card["opening"] + cents(fields["赠送金余额"])):
            raise ValueError("Member record disagrees with the original card or opening amounts")
        seen.add(lookup)
        existing = db.execute("SELECT encrypted FROM card_profiles WHERE card_id=?", (card["id"],)).fetchone()
        if existing:
            if decode(cipher, existing[0], lookup, key) != fields:
                raise ValueError("An existing original member record differs")
        else:
            data = json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode()
            db.execute("INSERT INTO card_profiles VALUES(?,?)", (card["id"], cipher.encrypt(data)))
            added += 1
        gifts.capture_opening(db, card["id"], fields)
    if added:
        cashier.audit(db, "operator", "original_profile_import", f"{opening['digest']}:{added}")
    return {"added": added, "total": len(seen)}


def detail(db, key, card, *, role):
    profile = db.execute("SELECT encrypted FROM card_profiles WHERE card_id=?", (card["id"],)).fetchone()
    fields = decode(vault(key), profile[0], card["lookup"], key) if profile else None
    review = db.execute("SELECT status,encrypted FROM card_phone_reviews WHERE card_id=?", (card["id"],)).fetchone()
    registered = fields["手机号"] if fields else ""
    if review and review["encrypted"]:
        registered = phonebook.cipher(key).decrypt(review["encrypted"]).decode("ascii")
    view = cashier.card_view(db, card)
    count, gift_spent = db.execute("SELECT COUNT(*),COALESCE(SUM(CASE WHEN t.order_key IS NOT NULL THEN d.amount END),0) "
                                  "FROM debits d LEFT JOIN gift_tenders t ON t.order_key=d.request_key WHERE d.card_id=?",
                                  (card["id"],)).fetchone()
    if role == "cashier" and fields:
        if len(registered) == 11:
            registered = registered[:3] + "****" + registered[-4:]
        fields["手机号"] = registered
    view.update(opening=card["opening"], spent=card["opening"] - view["balance"], debit_count=count, gift_spent=gift_spent,
                name=fields["会员姓名"] if fields else "",
                registered_phone=registered, phone_review=review["status"] if review else None,
                groups=[{"title": title, "fields": [[label, fields[label]] for label in labels]}
                        for title, labels in GROUPS.items()] if fields else [])
    try:
        cashier.can_spend(db, card)
        cashier.check_dispute(db, card)
    except RuleError as exc:
        reason = str(exc)
    else:
        reason = ""
    promo = gifts.source(db, card) if profile else None
    view["gift_balance"] = promo["available"] if promo else None
    if promo:
        view["gift_spent"] = promo["opening"] - promo["available"]
    view["gift_checkout"] = role == "cashier" and not reason and view["balance"] == 0 and bool(promo and promo["available"] > 0)
    if not reason and view["balance"] == 0 and not (promo and promo["available"] > 0):
        reason = "本店可扣余额为零。"
    view["can_select_items"] = role == "cashier" and not reason
    if not reason and not (view["sms_ready"] or view["pin_ready"]):
        reason = "首次消费前请认领本卡，可验证本人手机号或设置消费密码。"
    view["checkout_blocked"] = reason
    return view
