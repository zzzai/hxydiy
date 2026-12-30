"""Server-only provisioning, opening reconciliation and online SQLite backups."""

import argparse
import json
import os
import secrets
import shutil
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import cashier
import gifts
import manual_debits
import member_profile
import phonebook
import reviewed_contacts
import receipt_match


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, default=Path(os.environ.get("CARD_STATE", "/var/lib/hxy-card-cashier")))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    sub.add_parser("import-profiles")
    review = sub.add_parser("sync-reviewed-contacts")
    review.add_argument("--sha256", required=True)
    imp = sub.add_parser("import")
    imp.add_argument("--sha256", required=True)
    imp.add_argument("--count", required=True, type=int)
    imp.add_argument("--opening-sum", required=True, type=int)
    imp.add_argument("--confirmed-primary", required=True, action="store_true")
    phones = sub.add_parser("bind-phones")
    phones.add_argument("--sha256", required=True)
    phones.add_argument("--count", required=True, type=int)
    mode = sub.add_parser("mode")
    mode.add_argument("mode", choices=["pending", "exclusive"])
    manual = sub.add_parser("manual-gift-debit")
    manual.add_argument("--actor", required=True)
    manual.add_argument("--card-tail", required=True)
    manual.add_argument("--phone-tail", required=True)
    manual.add_argument("--items", required=True)
    manual.add_argument("--amount", required=True, type=int)
    manual.add_argument("--evidence-type", required=True, choices=sorted(manual_debits.EVIDENCE))
    manual.add_argument("--evidence-ref", required=True)
    manual.add_argument("--reason", required=True)
    manual.add_argument("--key", default=None)
    manual.add_argument("--confirm", action="store_true")
    staff = sub.add_parser("account")
    staff.add_argument("username")
    staff.add_argument("role", choices=["cashier", "admin"])
    staff.add_argument("--handoff", type=Path, required=True)
    revoke = sub.add_parser("disable")
    revoke.add_argument("username")
    sub.add_parser("verify")
    backup = sub.add_parser("backup")
    backup.add_argument("directory", type=Path)
    args = parser.parse_args()
    state = args.state
    if args.command == "init":
        cashier.initialize(state)
    elif args.command == "account":
        password = secrets.token_urlsafe(20)
        # Exclusive creation keeps previous credentials intact on retries.
        with args.handoff.open("x", encoding="utf-8") as out:
            cashier.add_staff(state, args.username, password, args.role)
            out.write(f"荷塘悦色 · 尊享卡收银\nhttps://hexiaoyue.com/card/\n账号 {args.username}\n密码 {password}\n")
    elif args.command == "disable":
        with cashier.write(state) as db:
            staff_id = db.execute("UPDATE staff SET active=0 WHERE username=? RETURNING id", (args.username,)).fetchone()
            if not staff_id:
                raise ValueError("Unknown account")
            db.execute("DELETE FROM sessions WHERE staff_id=?", (staff_id[0],))
            cashier.audit(db, "operator", "account_disabled", args.username)
    elif args.command == "import":
        batch = json.load(sys.stdin)
        if (batch["sha256"] != args.sha256 or len(batch["cards"]) != args.count
                or sum(r["opening"] for r in batch["cards"]) != args.opening_sum):
            raise ValueError("The opening batch does not match the approved preview")
        result = cashier.import_batch(state, batch, args.confirmed_primary)
        print(json.dumps(result))
    elif args.command == "import-profiles":
        batch = json.load(sys.stdin)
        with cashier.write(state) as db:
            result = member_profile.attach(db, (state / "lookup.key").read_bytes(), batch)
        print(json.dumps(result))
    elif args.command == "sync-reviewed-contacts":
        batch = json.load(sys.stdin)
        with cashier.write(state) as db:
            result = reviewed_contacts.sync(db, (state / "lookup.key").read_bytes(), batch, args.sha256)
        print(json.dumps(result))
    elif args.command == "bind-phones":
        batch = json.load(sys.stdin)
        if batch["sha256"] != args.sha256 or not 0 < len(batch["contacts"]) == args.count:
            raise ValueError("Verified contact source digest or count differs from the preview")
        key = (state / "lookup.key").read_bytes()
        with cashier.write(state) as db:
            if "opening_sha256" in batch:
                opening = db.execute("SELECT digest,accepted FROM imports WHERE singleton=1").fetchone()
                if not opening or opening["digest"] != batch["opening_sha256"] or args.count > opening["accepted"]:
                    raise ValueError("Contact source does not match the active opening batch")
            added = phonebook.bind(db, key, batch["contacts"], cashier.card_hash)
            if added:
                cashier.audit(db, "operator", "verified_phone_import", f"{args.sha256}:{added}")
            print(json.dumps({"added": added, "bound": db.execute("SELECT COUNT(*) FROM card_phones").fetchone()[0]}))
    elif args.command == "mode":
        cashier.set_mode(state, args.mode)
    elif args.command == "manual-gift-debit":
        items = json.loads(args.items)
        key = args.key or str(uuid.uuid4())
        with cashier.write(state) as db:
            admin = db.execute("SELECT id,username,role FROM staff WHERE username=? AND role='admin' AND active=1",
                               (args.actor,)).fetchone()
            if not admin:
                raise ValueError("Active administrator not found")
            cards = db.execute("SELECT * FROM cards WHERE tail=? AND phone_tail=?",
                               (args.card_tail, args.phone_tail)).fetchall()
            if len(cards) != 1:
                raise ValueError(f"Expected exactly one card, found {len(cards)}")
            card = cards[0]
            posted = manual_debits.existing(db, key, admin["id"])
            if posted:
                print(json.dumps({"applied": True, "receipt": cashier.receipt(db, posted)},
                                 ensure_ascii=False))
                return
            gift = gifts.source(db, card)
            body = {"card": "ref:" + card["lookup"], "key": key, "before": gift["available"],
                    "items": items, "funding": "gift", "manager_informed": True, "external_paid": 0}
            card, key, fingerprint, total, lines = cashier.sale_details(
                db, (state / "lookup.key").read_bytes(), admin["id"], body)
            if total != args.amount:
                raise ValueError(f"Amount mismatch: calculated {total}, supplied {args.amount}")
            preview = {"card_id": card["id"], "tail": card["tail"], "holder": card["holder"],
                       "before": gift["available"], "amount": total, "after": gift["available"] - total,
                       "items": lines, "key": key, "evidence_type": args.evidence_type,
                       "evidence_ref": args.evidence_ref.strip(), "reason": args.reason.strip()}
            if not args.confirm:
                print(json.dumps({"preview": preview, "applied": False}, ensure_ascii=False))
                return
            debit_id = manual_debits.post(db, admin, card, key, fingerprint, total, lines,
                                          args.evidence_type, args.evidence_ref, args.reason)
            print(json.dumps({"applied": True, "receipt": cashier.receipt(db, debit_id)},
                             ensure_ascii=False))
    elif args.command == "verify":
        with cashier.read(state) as db:
            check = db.execute("PRAGMA quick_check").fetchone()[0]
            batch = db.execute("SELECT * FROM imports").fetchone()
            count, opening = db.execute("SELECT COUNT(*),COALESCE(SUM(opening),0) FROM cards").fetchone()
            debits = db.execute("SELECT COUNT(*) FROM debits").fetchone()[0]
            if check != "ok" or (batch and (batch["accepted"] != count or batch["opening_sum"] != opening)):
                raise RuntimeError("Opening ledger reconciliation failed")
            print(json.dumps(dict(integrity=check, imported=count, opening_sum=opening, debit_count=debits,
                                  remaining_sum=db.execute("SELECT COALESCE(SUM(available),0) FROM principal_balances").fetchone()[0],
                                  gift_remaining_sum=db.execute("SELECT COALESCE(SUM(available),0) FROM gift_balances").fetchone()[0],
                                  source=batch["digest"] if batch else None,
                                  mode=db.execute("SELECT value FROM settings WHERE name='mode'").fetchone()[0])))
    elif args.command == "backup":
        dest = args.directory / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        dest.mkdir(parents=True, mode=0o700)
        with cashier.read(state) as db, sqlite3.connect(dest / "ledger.sqlite3") as target:
            db.backup(target)
            if target.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("Backup verification failed")
        shutil.copy2(state / "lookup.key", dest / "lookup.key")
        supplement = state / "receipt-reviews.json"
        if supplement.is_file():
            shutil.copy2(supplement, dest / supplement.name)
        directory = state / receipt_match.DIRECTORY
        if directory.is_dir():
            target = dest / receipt_match.DIRECTORY
            target.mkdir(mode=0o700)
            for path in directory.glob("*.json"):
                shutil.copy2(path, target / path.name)
        print(dest.name)


if __name__ == "__main__":
    main()
