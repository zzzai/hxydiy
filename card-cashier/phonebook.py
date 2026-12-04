"""Verified phone bindings for existing cards. Full numbers never leave the server."""

import base64
import hashlib
import hmac
import re

from cryptography.fernet import Fernet

from catalog import RuleError


def mobile(value):
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"(?:(?:\+86|0086|86))?(1[3-9][0-9]{9})", value.strip().replace(" ", "").replace("-", ""))
    return match.group(1) if match else None


def phone_index(key, phone):
    return hmac.new(key, b"phone-index:" + phone.encode("ascii"), hashlib.sha256).hexdigest()


def cipher(key):
    derived = hmac.digest(key, b"hetang-card-phone-encryption-v1", "sha256")
    return Fernet(base64.urlsafe_b64encode(derived))


def independent(db, card_id, index):
    return not db.execute(
        "SELECT 1 FROM card_phones WHERE phone_hash=? AND card_id!=? UNION ALL "
        "SELECT 1 FROM member_claims WHERE status='active' AND phone_hash=? AND card_id!=? UNION ALL "
        "SELECT 1 FROM card_phone_reviews WHERE phone_hash=? AND (status='shared' OR card_id!=?)",
        (index, card_id, index, card_id, index, card_id),
    ).fetchone()


def bind(db, key, contacts, lookup_hash):
    added = 0
    vault = cipher(key)
    for item in contacts:
        phone = mobile(item.get("phone"))
        if not phone:
            raise ValueError("Invalid full mobile in the verified contact source")
        card = db.execute("SELECT id,phone_tail FROM cards WHERE lookup=?",
                          (lookup_hash(key, item.get("number")),)).fetchone()
        if not card or (card["phone_tail"] and card["phone_tail"] != phone[-4:]):
            raise ValueError("Verified source disagrees with the opening card or its phone suffix")
        index = phone_index(key, phone)
        if not independent(db, card["id"], index):
            raise ValueError("Verified source conflicts with another member's claimed payment phone")
        if db.execute("SELECT 1 FROM card_phone_reviews WHERE (status='shared' AND (card_id=? OR phone_hash=?)) "
                      "OR (status='unique' AND phone_hash=? AND card_id!=?)",
                      (card["id"], index, index, card["id"])).fetchone():
            raise ValueError("SMS binding conflicts with reviewed registered contacts")
        saved = db.execute("SELECT phone_hash FROM card_phones WHERE card_id=?", (card["id"],)).fetchone()
        if saved:
            if not hmac.compare_digest(saved[0], index):
                raise ValueError("A different mobile is already bound; existing binding was kept")
            continue
        db.execute("INSERT INTO card_phones(card_id,phone_hash,tail,encrypted) VALUES(?,?,?,?)",
                   (card["id"], index, phone[-4:], vault.encrypt(phone.encode("ascii"))))
        added += 1
    return added


def selector(key, value, lookup_hash):
    if isinstance(value, str) and re.fullmatch(r"ref:[0-9a-f]{64}", value):
        return value[4:]
    return lookup_hash(key, value)


def search(db, key, value, lookup_hash):
    if not isinstance(value, str) or len(value) > 32:
        raise RuleError("请输入完整卡号、完整手机号或手机后四位")
    value = value.strip()
    phone = mobile(value)
    clauses, params = [], []
    if re.fullmatch(r"[0-9]{4,32}", value):
        clauses.append("c.lookup=?")
        params.append(lookup_hash(key, value))
    if phone:
        index = phone_index(key, phone)
        clauses.extend(["p.phone_hash=?", "r.phone_hash=?", "h.phone_hash=?"])
        params.extend([index, index, index])
    if re.fullmatch(r"[0-9]{4}", value):
        clauses.append("(p.tail=? OR c.phone_tail=?)")
        params.extend([value, value])
    if not clauses:
        raise RuleError("请输入完整卡号、完整手机号或手机后四位")
    rows = db.execute("SELECT c.lookup,c.tail,c.holder,COALESCE(p.tail,c.phone_tail) AS phone_tail "
                      "FROM cards c LEFT JOIN payment_phones p ON p.card_id=c.id "
                      "LEFT JOIN card_phones h ON h.card_id=c.id LEFT JOIN card_phone_reviews r ON r.card_id=c.id WHERE " +
                      " OR ".join(clauses) + " ORDER BY c.tail,c.id LIMIT 51", params).fetchall()
    suffix_only = bool(phone and not rows)
    if suffix_only:
        rows = db.execute("SELECT c.lookup,c.tail,c.holder,c.phone_tail FROM cards c "
                          "LEFT JOIN payment_phones p ON p.card_id=c.id LEFT JOIN card_phone_reviews r ON r.card_id=c.id "
                          "WHERE p.card_id IS NULL AND r.phone_hash IS NULL AND c.phone_tail=? "
                          "ORDER BY c.tail,c.id LIMIT 51", (phone[-4:],)).fetchall()
    if len(rows) > 50:
        raise RuleError("同尾号卡较多，请改用完整原卡号或已登记的完整手机号")
    return {"matches": [{"selection": "ref:" + r["lookup"], "tail": r["tail"], "holder": r["holder"],
                         "phone_tail": r["phone_tail"]} for r in rows], "suffix_only": suffix_only}
