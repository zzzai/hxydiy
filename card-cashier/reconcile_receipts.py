"""Reconcile uploaded photos against posted sales. Only the reporting cache is writable."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

import cashier
import receipt_match as match
import receipt_reviews as reviews
import receipt_scan
import receipt_storage


def image(state, row):
    key = row["object_key"]
    if key:
        url = receipt_storage.signed_url(key)
        if not url.startswith("https://"):
            raise ValueError("Private images require HTTPS")
        with urlopen(url, timeout=15) as response:
            data = response.read(receipt_scan.MAX_BYTES+1)
    else:
        ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[row["mime"]]
        data = (state / "receipts" / (row["request_key"]+ext)).read_bytes()
    if hashlib.sha256(data).hexdigest() != row["sha256"]:
        raise ValueError("Image digest mismatch")
    return data


def run(state, apply=False):
    counts = Counter()
    with cashier.read(state) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        historical = reviews.historical(db, state, "1=1", [])
        rows = list(match.candidates(db, "1=1", []))
        total = db.execute("SELECT count(*) FROM debits WHERE root_id IS NULL").fetchone()[0]
        counts["missing_photo"] = total - len(rows)
        db.commit()
        for row in rows:
            did, key, digest = row["id"], row["request_key"], row["sha256"]
            if did in historical:
                counts["preserved"] += 1
                continue
            try:
                dest = match.path(state, key, digest)
                if dest.is_file():
                    cached = json.loads(dest.read_text(encoding="utf8"))
                    if (cached["revision"], cached["sha256"], cached["version"]) != (row["revision"], digest, match.VERSION):
                        counts["changed"] += 1
                        continue
                    detail = cached["detail"]
                else:
                    scan = db.execute("""SELECT s.request_key,s.mime,s.sha256,o.object_key FROM receipt_scans s
                        LEFT JOIN receipt_objects o ON o.order_key=s.order_key WHERE s.order_key=? AND s.sha256=?""",
                                      (key, digest)).fetchone()
                    detail = receipt_scan.scan(image(state, scan))["detail"]
                    current = reviews.originals(db, [did]).get(did)
                    if not current or reviews.signature(current) != reviews.signature(row):
                        counts["changed"] += 1
                        continue
                    if apply:
                        match.save(state, key, digest, row["revision"], detail)
                if row["duplicate"]:
                    counts["split"] += 1
                    continue
                ticket = match.evaluate(row, detail)
                status = "partial" if ticket["partial"] else "matched"
                counts[status] += 1
                print(did, status, len(ticket["lines"]), flush=True)
            except match.Difference as exc:
                counts["check"] += 1
                print(did, "check", str(exc), flush=True)
            except Exception as exc:
                counts["failed"] += 1
                print(did, "failed", type(exc).__name__, flush=True)
    print(json.dumps(counts, sort_keys=True))
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--apply", action="store_true", help="Persist recognition only; never edit the ledger")
    args = parser.parse_args()
    if run(args.state, args.apply)["failed"]:
        raise SystemExit(1)
