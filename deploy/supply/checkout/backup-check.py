#!/usr/bin/env python3
"""Make a live read-only SQLite backup and prove the additive migration on its isolated restore."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile


def fingerprint(db):
    schema = db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name").fetchall()
    result = {}
    for kind, name, table, ddl in schema:
        if kind != "table":
            continue
        quoted = '"' + name.replace('"', '""') + '"'
        rows = sorted(hashlib.sha256(repr(tuple(row)).encode()).digest() for row in db.execute("SELECT * FROM " + quoted))
        result[name] = [len(rows), hashlib.sha256(b"".join(rows)).hexdigest()]
    return schema, result


def verify(db):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise RuntimeError("SQLite integrity check failed")
    return db.execute("PRAGMA foreign_key_check").fetchall()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--vault", type=Path, required=True)
    parser.add_argument("--receipt-sql", type=Path, required=True)
    parser.add_argument("--expect-existing-receipt", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    source = args.database.resolve(strict=True)
    args.vault.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.vault.stat().st_mode & 0o077:
        raise SystemExit("Backup vault must be private")
    output = Path(tempfile.mkdtemp(prefix="checkout-", dir=args.vault))
    backup, packed, restored = (output / s for s in ("source.db", "source.db.gz", "restore.db"))
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=8)) as live:
        live.execute("PRAGMA query_only=ON")
        with closing(sqlite3.connect(backup)) as saved:
            live.backup(saved)
    with backup.open("rb") as src, gzip.open(packed, "wb", compresslevel=6) as dst:
        shutil.copyfileobj(src, dst)
    with gzip.open(packed, "rb") as src, restored.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    if sha(restored) != sha(backup):
        raise RuntimeError("Restore does not match backup")
    if args.expect_existing_receipt:
        with closing(sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)) as old, closing(sqlite3.connect(restored.as_uri() + "?mode=ro", uri=True)) as restored_db:
            legacy_fks = verify(old)
            old_schema, baseline = fingerprint(old)
            if fingerprint(restored_db) != (old_schema, baseline):
                raise RuntimeError("Restored fingerprint differs")
            if "DiyPurchaseReceipt" not in baseline:
                raise RuntimeError("Supplier receipt table is missing; use initial installation gate")
            receipt = {
                "environment": "isolated restore of online read-only supplier backup",
                "mode": "existing-receipt-update",
                "utc": datetime.now(timezone.utc).isoformat(),
                "backup": str(packed),
                "backup_sha256": sha(packed),
                "restored_image_sha256": sha(backup),
                "ddl_sha256": sha(args.receipt_sql),
                "existing_tables": len(baseline),
                "existing_rows": sum(x[0] for x in baseline.values()),
                "existing_receipt_rows": baseline["DiyPurchaseReceipt"][0],
                "existing_schema_unchanged": True,
                "all_table_fingerprints_match": True,
                "foreign_key_findings": len(legacy_fks),
                "isolated_addition": None,
                "production_writes": 0,
            }
        path = output / "backup-restore-report.json"
        path.write_text(json.dumps(receipt, indent=2) + "\n")
        print(str(path), sha(path))
        return
    with closing(sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)) as old, closing(sqlite3.connect(restored)) as trial:
        legacy_fks = verify(old)
        old_schema, baseline = fingerprint(old)
        if "DiyPurchaseReceipt" in baseline:
            raise RuntimeError("Supplier receipt table already exists; inspect before first installation")
        if fingerprint(trial) != (old_schema, baseline):
            raise RuntimeError("Initial restored fingerprint differs")
        trial.execute("PRAGMA foreign_keys=ON")
        trial.execute(args.receipt_sql.read_text())
        trial.commit()
        current_schema, after = fingerprint(trial)
        if set(after) - set(baseline) != {"DiyPurchaseReceipt"} or after["DiyPurchaseReceipt"][0] != 0:
            raise RuntimeError("Unexpected migration result")
        if [row for row in current_schema if row[2] != "DiyPurchaseReceipt"] != old_schema:
            raise RuntimeError("Existing schema changed")
        if any(after.get(name) != value for name, value in baseline.items()) or verify(trial) != legacy_fks:
            raise RuntimeError("Existing data or foreign-key findings changed")
    receipt = {
        "environment": "isolated restore of online read-only supplier backup", "utc": datetime.now(timezone.utc).isoformat(),
        "backup": str(packed), "backup_sha256": sha(packed), "restored_image_sha256": sha(backup),
        "ddl_sha256": sha(args.receipt_sql), "existing_tables": len(baseline),
        "existing_rows": sum(x[0] for x in baseline.values()), "original_order_count": baseline["Order"][0],
        "original_order_line_count": baseline["OrderItem"][0], "existing_schema_unchanged": True,
        "all_legacy_table_fingerprints_match": True, "foreign_key_findings": len(legacy_fks),
        "isolated_addition": "DiyPurchaseReceipt", "isolated_receipts": 0, "production_writes": 0,
    }
    path = output / "backup-restore-report.json"
    path.write_text(json.dumps(receipt, indent=2) + "\n")
    print(str(path), sha(path))


if __name__ == "__main__":
    main()
