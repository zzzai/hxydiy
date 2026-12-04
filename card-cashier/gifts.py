"""Debit-only promotional balances belonging to the same transferred primary card."""
from catalog import RuleError

NOTE = "店长知悉"


def capture_opening(db, card_id, fields):
    from prepare_cards import cents
    amount = cents(fields["赠送金余额"])
    db.execute("INSERT INTO gift_openings(card_id,opening) VALUES(?,?) ON CONFLICT(card_id) DO NOTHING",
               (card_id, amount))
    if db.execute("SELECT opening FROM gift_openings WHERE card_id=?", (card_id,)).fetchone()[0] != amount:
        raise ValueError("Promotional opening disagrees with the immutable original card profile")


def backfill(db, key):
    import member_profile
    vault = member_profile.vault(key)
    missing = db.execute("SELECT c.id,c.lookup,p.encrypted FROM card_profiles p JOIN cards c ON c.id=p.card_id "
                         "LEFT JOIN gift_openings g ON g.card_id=c.id WHERE g.card_id IS NULL").fetchall()
    for row in missing:
        fields = member_profile.decode(vault, row["encrypted"], row["lookup"], key)
        capture_opening(db, row["id"], fields)


def source(db, card):
    result = db.execute("SELECT opening,available FROM gift_balances WHERE card_id=?", (card["id"],)).fetchone()
    if not result:
        raise RuleError("本卡尚无原店赠送金记录", 409)
    return result


def check(db, card, gift):
    from cashier import balance
    if balance(db, card["id"]) != 0:
        raise RuleError("请先使用主卡本金，本金用完后才可使用赠送金", 409)
    if gift["available"] <= 0:
        raise RuleError("本卡没有可抵扣的赠送金", 409)


def allocation(total, before):
    charged = min(total, before)
    return charged, total - charged


def tender(db, order):
    return db.execute("SELECT external_paid,note FROM gift_tenders WHERE order_key=?", (order,)).fetchone()


def post_tender(db, order, card, other):
    db.execute("INSERT INTO gift_tenders(order_key,card_id,external_paid,note) VALUES(?,?,?,?)",
               (order, card["id"], other, NOTE))
