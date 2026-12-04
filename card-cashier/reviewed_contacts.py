"""Reconcile the reviewed card workbook with the immutable opening ledger."""
import hashlib
import re
from pathlib import Path

import cashier
import member_profile
import phonebook
from prepare_cards import cents, profile_cell, sheets
from reconcile_phones import original_mask

RESULTS = {"": "existing", "查得完整手机号": "unique", "多份顾客档案登记同号": "shared",
           "仅有短号或非标准号码": "short", "原卡无姓名和手机号": "missing"}
HEADERS = {"原卡号", "原店门店", "卡名称", "卡类型", "主卡余额（元）", "登记手机号",
           "已核实手机号", "手机号状态", "本次核对结果"}


def prepare(path, opening_digest):
    data = iter(sheets(path))
    header = next((row for row in data if "原卡号" in row), ())
    if not all(header.count(field) == 1 for field in HEADERS):
        raise ValueError("Missing or duplicate columns in the reviewed workbook")
    rows = []
    for values in data:
        if not any(profile_cell(v) for v in values):
            continue
        row = dict(zip(header, values))
        number = row["原卡号"]
        status = RESULTS.get(profile_cell(row["本次核对结果"]))
        if (not isinstance(number, str) or not re.fullmatch(r"[0-9]{4,32}", number)
                or (row["卡名称"], row["卡类型"]) != ("尊享卡", "储值消费卡") or status is None
                or row["手机号状态"] != ("已核实" if status in ("existing", "unique") else "待核对")):
            raise ValueError("Inconsistent card or contact status in the reviewed workbook")
        rows.append(dict(number=number, store=profile_cell(row["原店门店"]), opening=cents(row["主卡余额（元）"]),
                         registered=profile_cell(row["登记手机号"]), verified=profile_cell(row["已核实手机号"]),
                         status=status))
    return {"sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(),
            "opening_sha256": opening_digest, "rows": rows}


def sync(db, key, batch, expected_digest):
    opening = db.execute("SELECT digest,accepted FROM imports").fetchone()
    if (not re.fullmatch(r"[a-f0-9]{64}", expected_digest) or batch["sha256"] != expected_digest
            or not opening or batch["opening_sha256"] != opening["digest"] or len(batch["rows"]) != opening["accepted"]):
        raise ValueError("Review must match the approved workbook and the entire active opening")
    profiles, vault = member_profile.vault(key), phonebook.cipher(key)
    seen = set()
    added = bound = 0
    for row in batch["rows"]:
        lookup = cashier.card_hash(key, row["number"])
        card = db.execute("SELECT c.id,c.opening,f.encrypted,p.phone_hash FROM cards c "
                          "JOIN card_profiles f ON f.card_id=c.id LEFT JOIN card_phones p ON p.card_id=c.id "
                          "WHERE c.lookup=?", (lookup,)).fetchone()
        if not card or lookup in seen or type(row["opening"]) is not int or row["opening"] != card["opening"]:
            raise ValueError("Duplicate, missing or mismatched opening card")
        seen.add(lookup)
        original = member_profile.decode(profiles, card["encrypted"], lookup, key)
        raw, registered, verified, status = original["手机号"], row["registered"], row["verified"], row["status"]
        if row["store"] != original["门店"] or not row["store"] or status not in RESULTS.values():
            raise ValueError("Reviewed source store or status disagrees with the original card")
        saved = db.execute("SELECT status,phone_hash FROM card_phone_reviews WHERE card_id=?", (card["id"],)).fetchone()
        if status == "existing":
            if (saved or registered != raw or not phonebook.mobile(verified)
                    or phonebook.phone_index(key, verified) != card["phone_hash"]):
                raise ValueError("Previously verified contact differs from the opening or active binding")
            continue

        index = None
        if status in ("unique", "shared"):
            if (not registered or phonebook.mobile(registered) != registered
                    or original_mask(registered) != original_mask(raw)
                    or (phonebook.mobile(raw) and phonebook.mobile(raw) != registered)):
                raise ValueError("Reviewed number disagrees with the original registered number")
            index = phonebook.phone_index(key, registered)
        elif registered != raw or bool(raw) != (status == "short") or original_mask(raw):
            raise ValueError("Short or missing number disagrees with the original record")
        if status == "unique":
            if verified != registered or not phonebook.independent(db, card["id"], index):
                raise ValueError("Reviewed SMS contact is not unique to the selected card")
        elif status == "shared":
            if verified or (card["phone_hash"] and card["phone_hash"] != index):
                raise ValueError("Shared number does not match the verified contact")
        elif verified or card["phone_hash"]:
            raise ValueError("An unverified contact conflicts with an SMS binding")
        if saved and saved["status"] == "unique" and status == "shared" and saved["phone_hash"] == index:
            db.execute("UPDATE card_phone_reviews SET status='shared' WHERE card_id=?", (card["id"],))
            added += 1
        elif saved:
            if (saved["status"], saved["phone_hash"]) != (status, index):
                raise ValueError("Reviewed contact differs from the stored review")
        else:
            encrypted = vault.encrypt(registered.encode("ascii")) if index else None
            db.execute("INSERT INTO card_phone_reviews(card_id,status,phone_hash,encrypted) VALUES(?,?,?,?)",
                       (card["id"], status, index, encrypted))
            added += 1
        if status == "shared":
            db.execute("UPDATE sms_challenges SET status='replaced',proof='' WHERE phone_hash=? AND status IN ('sent','sending')", (index,))
        if status == "unique":
            bound += phonebook.bind(db, key, [{"number": row["number"], "phone": verified}], cashier.card_hash)
    if added or bound:
        cashier.audit(db, "operator", "reviewed_contact_sync", f"{expected_digest}:{added}:{bound}")
    return {"cards_checked": len(seen), "reviews_added": added, "bindings_added": bound}


if __name__ == "__main__":
    import argparse
    import json
    import sys
    from collections import Counter

    parser = argparse.ArgumentParser()
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--opening-sha256", required=True)
    parser.add_argument("--manifest", action="store_true")
    args = parser.parse_args()
    batch = prepare(args.workbook, args.opening_sha256)
    if args.manifest:
        if sys.stdout.isatty():
            parser.error("Pipe the private manifest directly to the cashier server")
        print(json.dumps(batch, separators=(",", ":")))
    else:
        print(json.dumps({"sha256": batch["sha256"], "cards": len(batch["rows"]),
                          "status": dict(Counter(row["status"] for row in batch["rows"]))}))
