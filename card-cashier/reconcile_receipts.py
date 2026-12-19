"""Reconcile uploaded photos against posted sales. Only the reporting cache is writable."""
import argparse
from collections import Counter, defaultdict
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


def fresh_detail(state, db, row):
    scan = db.execute("""SELECT s.order_key AS request_key,s.mime,s.sha256,o.object_key FROM receipt_scans s
        LEFT JOIN receipt_objects o ON o.order_key=s.order_key WHERE s.order_key=? AND s.sha256=?""",
                      (row["request_key"], row["sha256"])).fetchone()
    return receipt_scan.scan(image(state, scan))["detail"]


def protected(db, state):
    warnings = []
    old = reviews.historical(db, state, "1=1", [], warnings)
    if warnings and (state / reviews.FILENAME).exists():
        raise ValueError("Invalid manual reviews")
    return set(old)


def run(state, apply=False, refresh=False, staged=None):
    """Recheck current revisions only. A weaker reading cannot replace a better one."""
    counts = Counter()
    with cashier.read(state) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        historical = protected(db, state)
        rows = list(match.candidates(db, "1=1", []))
        total = db.execute("SELECT count(*) FROM debits WHERE root_id IS NULL").fetchone()[0]
        counts["missing_photo"] = total - len(rows)
        groups = defaultdict(list)
        for row in rows:
            if row["id"] in historical or reviews.checked(db, row["id"], reviews.signature(row)):
                counts["preserved"] += 1
            else:
                groups[row["sha256"]].append(row)
        db.commit()
        for group in groups.values():
            first = group[0]
            size = len(group)
            if size != first["copies"]:
                counts["check"] += size
                continue
            try:
                previous = None
                try:
                    previous = match.evaluate_group(group, [match.read_detail(state, r) for r in group])
                except (match.Difference, FileNotFoundError):
                    pass
                if reviews.complete(previous):
                    counts["matched"] += size
                    continue
                if staged is not None:
                    details = [match.read_detail(staged, r) for r in group]
                elif refresh or any(not match.path(state, r["request_key"], r["sha256"]).is_file() for r in group):
                    details = [fresh_detail(state, db, first)] * size
                else:
                    details = [match.read_detail(state, r) for r in group]
                # A new parse cannot silently drop or contradict an existing reference.
                for index, r in enumerate(group):
                    try:
                        prior = match.read_detail(state, r)
                    except (match.Difference, FileNotFoundError):
                        continue
                    candidate = details[index]
                    for field in ("bill", "day", "payment", "local_id"):
                        original, fresh = prior.get(field), candidate.get(field)
                        if original and not fresh and field == "local_id" and (
                                prior["lines"] == candidate["lines"] and prior["paid"] == candidate["paid"]
                                and prior["bill"] and prior["bill"] == candidate["bill"]):
                            candidate = details[index] = dict(candidate, local_id=original)
                        elif original and match.normalized(original) != match.normalized(fresh or ""):
                            raise match.Difference("新旧票面信息不一致，请核对原图。")
                ticket = match.evaluate_group(group, details)
                if ticket["partial"]:
                    counts["partial"] += size
                    continue
                if previous and not compatible(previous, ticket):
                    raise match.Difference("新旧照片识别明细有差异，请核对原图。")
                if apply:
                    current = reviews.originals(db, [r["id"] for r in group])
                    frozen = protected(db, state)
                    if any(r["id"] not in current or r["id"] in frozen or
                           reviews.signature(current[r["id"]]) != reviews.signature(r) or
                           reviews.checked(db, r["id"], reviews.signature(r)) for r in group):
                        counts["changed"] += size
                        continue
                    for r, detail in zip(group, details):
                        match.save(state, r["request_key"], r["sha256"], r["revision"], detail)
                counts["improved"] += size
                print([r["id"] for r in group], "improved", flush=True)
            except match.Difference as exc:
                counts["check"] += size
                print(first["id"], "check", str(exc), flush=True)
            except Exception as exc:
                counts["failed"] += size
                print(first["id"], "failed", type(exc).__name__, flush=True)
    print(json.dumps(counts, sort_keys=True))
    return counts


def compatible(old, new):
    if any(old[key] != new[key] for key in ("bill", "payment", "day", "room", "hand_tag")):
        return False
    if len(old["lines"]) != len(new["lines"]):
        return False
    for a, b in zip(old["lines"], new["lines"]):
        if a["kind"] == "product" and a["name"] == "未辨认产品":
            a = dict(a, name=b["name"])
        if a != b:
            return False
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--apply", action="store_true", help="Persist confirmed improvements only")
    parser.add_argument("--refresh", action="store_true", help="Re-read unresolved photos through the configured service")
    args = parser.parse_args()
    if run(args.state, args.apply, args.refresh)["failed"]:
        raise SystemExit(1)
