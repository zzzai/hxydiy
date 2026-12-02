"""Verify source packets and ownership using ordinary SELECTs in a read-only transaction."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

FILES = ("collection-pass1.json", "collection-pass2.json", "ledger-pass1.json", "payments-pass1.json")
RUNTIME = ("finance_stage.py", "finance_packet.py", "financial_contracts.py", "contracts.py",
           "member_financial_import.py")


def check_owners(expected, candidates, card_rows, user_rows):
    owners = {}
    for key, user_id in card_rows:
        if key in owners:
            raise ValueError("duplicate source key")
        owners[key] = user_id
    users = {}
    for phone, user_id in user_rows:
        if phone in users:
            raise ValueError("ambiguous user")
        users[phone] = user_id
    if not set(candidates) <= set(expected):
        raise ValueError("candidate outside snapshot")
    for key, phone in expected.items():
        if key in candidates:
            if key in owners or candidates[key] != phone:
                raise ValueError("candidate ownership changed")
        elif key not in owners or phone not in users or owners[key] != users[phone]:
            raise ValueError("member ownership mismatch")
    return {"matched_existing_cards": len(owners), "pending_new_cards": len(candidates)}


def inspect_source(root, rid):
    from sqlalchemy import select, text
    from app.db.session import engine
    from app.models import MembershipCard, User
    from sqlalchemy.orm import Session

    completed = subprocess.run([sys.executable, "-B", str(root / "finance_stage.py"),
                                "--root", str(root), "--batch-key", "scheduled-finance-" + rid],
                               capture_output=True, timeout=180, cwd=root)
    if completed.returncode:
        raise ValueError("finance source verification failed")
    summary = json.loads(completed.stdout)
    sys.path.insert(0, str(root))
    from contracts import SCOPE, source_key
    snapshot = json.loads((root / "source" / "collection-pass2.json").read_bytes())
    expected = {source_key(row["card_number"]): row["phone"] for row in snapshot["cards"]}
    candidates = json.loads((root / "candidate-owners.json").read_bytes())
    with Session(engine) as db:
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        db.execute(text("SET LOCAL statement_timeout='30s'"))
        if db.scalar(text("SHOW transaction_read_only")) != "on":
            raise ValueError("read-only database required")
        cards = db.execute(select(MembershipCard.source_card_key, MembershipCard.user_id)
                           .where(MembershipCard.store_id == SCOPE["store_id"],
                                  MembershipCard.source == SCOPE["source"],
                                  MembershipCard.source_card_key.in_(expected))).all()
        users = db.execute(select(User.phone, User.id).where(User.phone.in_(set(expected.values())))).all()
        ownership = check_owners(expected, candidates, cards, users)
    return {"counts": {k: v for k, v in summary.items() if type(v) is int}, "ownership": ownership,
            "source_sha256": summary["source_snapshot_sha256"], "manifest_sha256": summary["manifest_sha256"],
            "database_read_only": True, "business_writes": 0}


def stage():
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="hxy-zhb-preview-") as private:
        root = Path(private)
        (root / "source").mkdir()
        expected = set(RUNTIME) | {"source/" + name for name in FILES} | {"candidate-owners.json"}
        with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as archive:
            for member in archive:
                if member.name not in expected or not member.isfile():
                    raise ValueError("invalid stage file")
                expected.remove(member.name)
                with (root / member.name).open("xb") as dest:
                    shutil.copyfileobj(archive.extractfile(member), dest)
        if expected:
            raise ValueError("incomplete stage")
        print(json.dumps(inspect_source(root, sys.argv[1])))


if __name__ == "__main__":
    stage()
