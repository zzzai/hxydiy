"""Receipt-backed manual debits for offline settlement.

Principal is always consumed before promotional gift balance. The manual path
only bypasses the customer verification step; it never bypasses the ledger
ordering rule. Both are internal balances, never a bank-card charge.
"""
import json

import cashier
import gifts
from catalog import RuleError

EVIDENCE = {"signed_receipt", "store_order", "manager_handover"}
NOTE = "店长知悉"


def _text(value, low, high, label):
    if not isinstance(value, str) or not low <= len(value.strip()) <= high:
        raise RuleError(f"请填写 {low} 至 {high} 字的{label}")
    return value.strip()


def evidence(evidence_type, evidence_ref, reason):
    if evidence_type not in EVIDENCE:
        raise RuleError("请选择有效的凭证类型")
    return (evidence_type, _text(evidence_ref, 2, 160, "凭证编号或线索"),
            _text(reason, 2, 240, "扣减说明"))


def existing(db, order_key, admin_id):
    """Return an already-posted debit for an idempotent retry."""
    row = db.execute("SELECT admin_id FROM manual_debits WHERE order_key=?", (order_key,)).fetchone()
    if not row:
        return None
    if row["admin_id"] != admin_id:
        raise RuleError("这笔手工扣减由其他账号提交", 409)
    debit = db.execute("SELECT id FROM debits WHERE request_key=?", (order_key,)).fetchone()
    if debit is None:
        raise RuleError("手工扣减记录存在但未入账，请检查账本", 409)
    return debit["id"]


META_FIELDS = ("bill_no", "hand_tag", "room", "technician", "payment_label", "note")


def meta_values(meta):
    if meta is None:
        return None
    if not isinstance(meta, dict) or set(meta) - set(META_FIELDS):
        raise RuleError("结账信息格式有误")
    values = []
    for name in META_FIELDS:
        value = meta.get(name, "")
        if not isinstance(value, str) or len(value.strip()) > 80:
            raise RuleError("结账信息每项最多 80 字")
        values.append(value.strip())
    return tuple(values) if any(values) else None


def post(db, admin, card, order_key, fingerprint, amount, lines,
         evidence_type, evidence_ref, reason, funding=None, meta=None, external_paid=0):
    """Post one receipt-backed debit inside the caller's transaction.

    ``funding`` is auto-selected when omitted: principal first, gift only when
    the principal balance is zero.
    """
    if db.execute("SELECT 1 FROM staff WHERE id=? AND role IN ('admin','cashier') AND active=1",
                  (admin["id"],)).fetchone() is None:
        raise RuleError("当前账号不能执行手工扣减", 403)
    evidence_type, evidence_ref, reason = evidence(evidence_type, evidence_ref, reason)
    metadata = meta_values(meta)
    previous = existing(db, order_key, admin["id"])
    if previous:
        return previous
    principal = cashier.balance(db, card["id"])
    if funding not in (None, "principal", "gift"):
        raise RuleError("扣款来源无效")
    if funding is None:
        funding = "principal" if principal > 0 else "gift"
    if funding == "principal":
        if principal <= 0:
            raise RuleError("主卡本金已用完，请使用本卡赠送金", 409)
        gift = None
        before = principal
    else:
        if principal > 0:
            raise RuleError("请先使用主卡本金，本金用完后才可使用赠送金", 409)
        gift = gifts.source(db, card)
        before = gift["available"]
    if amount <= 0 or amount > before:
        raise RuleError(("主卡本金不足，整单未扣款" if funding == "principal" else "赠送金余额不足，整单未扣款"), 409)
    db.execute(
        "INSERT INTO manual_debits(order_key,card_id,admin_id,created,fingerprint,lines,amount,"
        "before_amount,evidence_type,evidence_ref,reason) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (order_key, card["id"], admin["id"], cashier.now(), fingerprint,
         json.dumps(lines, ensure_ascii=False), amount, before, evidence_type, evidence_ref, reason),
    )
    if metadata:
        db.execute("INSERT INTO manual_debit_meta(order_key,bill_no,hand_tag,room,technician,payment_label,note) "
                   "VALUES(?,?,?,?,?,?,?)", (order_key, *metadata))
    debit_id = cashier.record(db, card, admin["id"], order_key, fingerprint, amount, lines,
                              gift=gift, external_paid=external_paid)
    cashier.audit(db, admin["id"], "manual_gift_debit", json.dumps(
        {"order_key": order_key, "card_id": card["id"], "amount": amount,
         "funding": funding, "evidence_type": evidence_type, "evidence_ref": evidence_ref,
         "reason": reason, "meta": metadata},
        ensure_ascii=False,
    ))
    return debit_id
