"""Private, append-only, bounded shadow following the 10:00 operating review."""
from collections import Counter
from datetime import date, datetime, time, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile

from contracts import STORES, TZ, require
from operating_diagnosis import ONE, POLICY, WEEK, check_week, daily_totals, decide, follow_up, total
import pos_review_snapshot as pos

START = date(2026, 12, 14)
STOP = START + timedelta(days=14)
REVIEWS = Path("/var/lib/hxy-operating-review")
STATE = Path("/var/lib/hxy-operating-diagnosis")
INVALID = (OSError, ValueError, OverflowError, TypeError, IndexError, KeyError, AttributeError)


def load(path):
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 262144, "invalid_file")
    raw = path.read_bytes()
    return json.loads(raw), sha256(raw).hexdigest()


def save_once(path, data):
    with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf8") as temp:
        json.dump(data, temp, ensure_ascii=False, sort_keys=True)
        temp.flush()
        os.fsync(temp.fileno())
        try:
            os.link(temp.name, path)
        except FileExistsError:
            return False
    return True


def sources(base, today):
    result = {}
    for offset in range(3):
        parent = base / ("member-history-" + (today - offset * ONE).strftime("%Y%m%d"))
        if parent.is_symlink():
            continue
        for index in sorted(parent.glob("scheduled-*/receipt-sha256.json"), reverse=True):
            folder = index.parent
            if (folder.is_symlink() or index.is_symlink()
                    or not re.fullmatch(r"scheduled-\d{8}T\d{6}Z-[a-f0-9]{8}", folder.name)):
                continue
            try:
                pair = pos.assemble(folder, project=daily_totals)
                if pair is not None:
                    value, days = pair
                    store = value["store_id"]
                    result.setdefault(store, (value, days, sha256(index.read_bytes()).hexdigest()))
            except INVALID:
                continue
        if set(result) == set(STORES):
            break
    return result


def member_status(row, end):
    membership = row.get("membership") or {}
    info = membership.get("current") or {}
    if info.get("state") != "on_time" or info.get("through") != end.isoformat():
        return {"status": "not_current"}
    if membership.get("partial") is not False:
        return {"status": "partial"}
    cohort = membership.get("cohort")
    if not cohort or cohort.get("through") != end.isoformat():
        return {"status": "no_comparable_cohort"}
    values = {k: cohort[k] for k in ("initial", "additional", "still_one", "excluded")}
    require(all(type(v) is int and v >= 0 for v in values.values())
            and values["initial"] == sum(values[k] for k in ("additional", "still_one", "excluded")),
            "invalid_cohort")
    before = date.fromisoformat(cohort["before"])
    require(before < end, "invalid_cohort_days")
    return dict(status="confirmed_subset", before=before.isoformat(), **values)


def same_snapshot(row, source, end, captured):
    report, days, fingerprint = source
    shop = row["store_id"]
    require(report["store_id"] == shop and report["store_code"] == STORES[shop][1], "wrong_store")
    trade = row["trade"]
    stamp = datetime.fromisoformat(report["observed"])
    require(stamp.tzinfo and end < stamp.astimezone(TZ).date() and stamp <= captured, "wrong_time")
    require(report["origin"] == "scheduled" and report["full"]["through"] == end.isoformat(), "stale")
    require(stamp == datetime.fromisoformat(trade["observed"]), "different_observation")
    for key in ("full", "recent", "previous", "payments", "channels", "quality", "origin"):
        require(report[key] == trade[key], "different_snapshot")
    check_week(total(days, end), trade["recent"], end)
    check_week(total(days, end - WEEK), trade["previous"], end - WEEK)
    return days, fingerprint


def one_store(rows, source, captured, previous):
    if len(rows) != 1:
        return dict(state="gap", reason="missing_or_duplicate_shop")
    end = captured.date() - ONE
    row = rows[0]
    trade = row.get("trade")
    if not trade or trade["full"]["through"] != end.isoformat() or trade["origin"] != "scheduled":
        return dict(state="gap", reason="no_fresh_close")
    if not trade.get("recent") or not trade.get("previous"):
        return dict(state="gap", reason="short_history")
    if source is None:
        return dict(state="gap", reason="no_verified_source")
    days, fingerprint = same_snapshot(row, source, end, captured)
    if trade["quality"]["unpaired"]:
        return dict(state="gap", reason="item_mapping")
    output = decide(days, end)
    output["source_sha256"] = fingerprint
    try:
        output["membership"] = member_status(row, end)
    except INVALID:
        output["membership"] = {"status": "invalid"}
    output["coverage"] = dict(through=end.isoformat(), **{k: trade["quality"][k] for k in
                               ("closed_rows", "excluded", "no_quantity", "package", "unpaired")})
    output["group_cohorts"] = {k: {f: trade["channels"][k][f] for f in ("identified", "eligible_30")}
                               for k in ("meituan", "douyin")}
    if previous and previous.get("suggestion"):
        if previous["evidence"]["pairs"] != decide(days, end - WEEK).get("evidence", {}).get("pairs"):
            output["follow_up"] = {"status": "changed_or_short_baseline"}
        else:
            output["follow_up"] = follow_up(previous, total(days, end))
    return output


def build(now, archive, source_root, folder):
    day = now.date()
    proof, digest = load(archive / f"{day}.json")
    captured = datetime.fromisoformat(proof["as_of"])
    checkpoint = datetime.combine(day, time(10), TZ)
    require(proof["version"] == 1 and datetime.fromisoformat(proof["checkpoint"]) == checkpoint
            and checkpoint <= captured <= now, "wrong_checkpoint")
    captured = captured.astimezone(TZ)
    indexed = sources(source_root, day)
    prior = {}
    if day - WEEK >= START and (folder / f"{day - WEEK}.json").exists():
        earlier, _ = load(folder / f"{day - WEEK}.json")
        if earlier.get("date") == str(day - WEEK) and earlier.get("policy") == POLICY:
            prior = earlier["stores"]
    results = {}
    for shop in STORES:
        try:
            rows = [r for r in proof["stores"] if type(r["store_id"]) is int and r["store_id"] == shop]
            results[str(shop)] = one_store(rows, indexed.get(shop), captured, prior.get(str(shop)))
        except INVALID:
            results[str(shop)] = dict(state="gap", reason="validation_failed")
    return dict(policy=POLICY, mode="shadow", date=str(day), as_of=captured.isoformat(),
                recorded_at=now.isoformat(), review_sha256=digest, stores=results)


def run(now, archive, source_root, folder):
    now = now.astimezone(TZ)
    if not START <= now.date() < STOP or now.hour < 10:
        return "outside_window"
    path = folder / f"{now.date()}.json"
    if path.exists():
        prior, _ = load(path)
        require(prior["date"] == str(now.date()) and prior["mode"] == "shadow"
                and prior["policy"] == POLICY, "wrong_archive")
        return "already_saved"
    data = build(now, archive, source_root, folder)
    return "saved" if save_once(path, data) else "already_saved"


def report(folder, now):
    last = min(now.astimezone(TZ).date(), STOP - ONE)
    counts = {key: Counter() for key in ("1", "2")}
    absent = []
    latest = None
    for i in range((last - START).days + 1):
        day = START + i * ONE
        path = folder / f"{day}.json"
        if not path.exists():
            absent.append(str(day))
            continue
        result, _ = load(path)
        require(result["date"] == str(day) and result["mode"] == "shadow"
                and result["policy"] == POLICY, "wrong_archive")
        for key in counts:
            row = result["stores"][key]
            counts[key][row["state"]] += 1
            follow = row.get("follow_up") or {}
            if "below_baseline" in follow:
                counts[key]["tracked"] += 1
                counts[key]["still_below"] += int(follow["below_baseline"])
        if day == last:
            latest = result
    return dict(start=str(START), last=str(STOP - ONE), target=str(last) if last >= START else None,
                missing=absent, counts=counts, today=latest)


if __name__ == "__main__":
    at = datetime.now(TZ)
    if sys.argv[1:] == ["report"]:
        print(json.dumps(report(STATE, at), ensure_ascii=False))
    elif len(sys.argv) == 1:
        print(run(at, REVIEWS, pos.PRIVATE, Path(os.environ["STATE_DIRECTORY"])))
    else:
        raise SystemExit(2)
