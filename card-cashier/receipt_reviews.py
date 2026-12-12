"""Read verified receipt details for reporting only. Never update a posted basket."""
import hashlib
import json
import logging


FILENAME = "receipt-reviews.json"


def signature(row):
    # Invalidate the entire ticket after a replacement image or a later approved correction.
    payload = [row[k] for k in ("id", "request_key", "revision", "sha256", "basket")]
    return hashlib.sha256(json.dumps(payload).encode()).hexdigest()


def originals(db, ids, where="1=1", args=()):
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    rows = db.execute(f"""
        SELECT d.id,d.request_key,d.card_id,s.sha256,COALESCE(r.id,0) AS revision,
               COALESCE(r.proposed,d.lines) AS basket
        FROM debits d
        LEFT JOIN receipt_scans s ON s.order_key=d.request_key
        LEFT JOIN requests r ON r.id=(SELECT MAX(x.id) FROM requests x
            WHERE x.debit_id=d.id AND x.status='approved')
        WHERE d.root_id IS NULL AND d.id IN ({marks}) AND ({where})""", [*ids, *args])
    return {r["id"]: r for r in rows}


def validate(ticket, originals_by_id):
    ids = ticket["ids"]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("Invalid receipt grouping")
    if any(i not in originals_by_id for i in ids):
        return False
    rows = [originals_by_id[i] for i in ids]
    if [signature(r) for r in rows] != ticket["signatures"]:
        return False
    if len({r["card_id"] for r in rows}) != 1:
        raise ValueError("Receipt cannot span different cards")
    if len(ids) > 1 and (not rows[0]["sha256"] or len({r["sha256"] for r in rows}) != 1):
        raise ValueError("Split receipt images must match")
    baskets = [json.loads(row["basket"]) for row in rows]
    if not all(baskets):
        return False
    due = sum(line["subtotal"] for basket in baskets for line in basket)
    outside = ticket["outside"]
    if type(outside) is not int or outside < 0 or not ticket["lines"]:
        raise ValueError("Invalid receipt totals")
    for line in ticket["lines"]:
        for field in ("quantity", "queued", "named", "selected", "extra", "extra_amount", "amount", "waived"):
            if type(line[field]) is not int or line[field] < 0:
                raise ValueError("Invalid receipt line")
        count = line["queued"] + line["named"] + line["selected"]
        if (not line["quantity"] or not isinstance(line["name"], str) or not line["name"].strip()
                or line["kind"] not in ("service", "product") or not isinstance(line["technician"], str)):
            raise ValueError("Invalid item")
        if line["kind"] == "service":
            if (count != line["quantity"] or line["waived"] or line["extra_amount"] > line["amount"]
                    or type(line["minutes"]) is not int or not line["minutes"] > 0):
                raise ValueError("Invalid service counts")
        elif count or line["extra"] or line["extra_amount"] or line["minutes"] is not None:
            raise ValueError("A product cannot have bookings")
    if sum(line["amount"] for line in ticket["lines"]) != due + outside:
        raise ValueError("Receipt total does not reconcile")
    return True


def load(db, state, where, args):
    try:
        tickets = json.loads((state / FILENAME).read_text(encoding="utf-8"))
        ids = [i for ticket in tickets for i in ticket["ids"]]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate receipt reference")
        rows = originals(db, ids, where, args)
        reviews = {}
        for ticket in tickets:
            if validate(ticket, rows):
                public = {k: ticket[k] for k in ("ids", "bill", "source", "note", "outside", "lines")}
                reviews.update((i, public) for i in ticket["ids"])
        return reviews
    except FileNotFoundError:
        return {}
    except (OSError, TypeError, ValueError, KeyError):
        logging.getLogger(__name__).error("Invalid receipt supplement. Using original sales.")
        return {}
