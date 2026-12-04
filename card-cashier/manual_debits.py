"""Administrator-verified gift balance debits for receipt-backed offline adjustments.

This is intentionally narrower than the retired per-sale approval workflow:
only an active administrator may post it, the card must carry a signed offline
receipt reference, and the ledger row is immutable and separately audited.
It never bypasses a card's bank-card authorization; the gift balance is an
internal promotional liability.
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


def post(db, admin, card, order_key, fingerprint, amount, lines,
         evidence_type, evidence_ref, reason):
    """Post one administrator-verified gift debit inside the caller's transaction."""
    if db.execute("SELECT 1 FROM staff WHERE id=? AND role IN ('admin','cashier') AND active=1",
                  (admin["id"],)).fetchone() is None:
        raise RuleError("当前账号不能执行赠送金手工扣减", 403)
    evidence_type, evidence_ref, reason = evidence(evidence_type, evidence_ref, reason)
    previous = existing(db, order_key, admin["id"])
    if previous:
        return previous
    gift = gifts.source(db, card)
    before = gift["available"]
    if amount <= 0 or amount > before:
        raise RuleError("赠送金余额不足，整单未扣款", 409)
    db.execute(
        "INSERT INTO manual_debits(order_key,card_id,admin_id,created,fingerprint,lines,amount,"
        "before_amount,evidence_type,evidence_ref,reason) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (order_key, card["id"], admin["id"], cashier.now(), fingerprint,
         json.dumps(lines, ensure_ascii=False), amount, before, evidence_type, evidence_ref, reason),
    )
    debit_id = cashier.record(db, card, admin["id"], order_key, fingerprint, amount, lines,
                              gift=gift, external_paid=0)
    cashier.audit(db, admin["id"], "manual_gift_debit", json.dumps(
        {"order_key": order_key, "card_id": card["id"], "amount": amount,
         "evidence_type": evidence_type, "evidence_ref": evidence_ref, "reason": reason},
        ensure_ascii=False,
    ))
    return debit_id
