"""Owner-only review tool. Accept bounded second opinions tied to an exact shadow report."""
from datetime import date, datetime
import json
from fractions import Fraction
from pathlib import Path
import sys

from contracts import STORES, TZ, require
from diagnosis_shadow import POLICY, START, STATE, STOP, load, report, save_once
from operating_diagnosis import ONE, WEEK

OPTIONS = {
    "group": "核对团购券种与项目对应关系",
    "mix": "核对项目替代与付款结构",
    "card": "核对含卡整单的比较基数",
    "noncard": "核对不含卡单量与单均金额",
    "observe": "证据暂不足以建议干预",
    "gap": "先核对缺失或不一致的数据",
}

RULE_CHOICE = {"group_mix": "group", "noncard": "noncard", "card_mix": "card",
               "projects": "mix", "observe": "observe", "gap": "gap", "insufficient": "gap"}
METRICS = {"group": "group", "noncard": "noncard_cents", "card": "card_cents", "mix": "units"}


def options(row):
    if row["state"] in ("gap", "insufficient"):
        return ["gap"]
    facts = row["evidence"]
    pairs = facts["pairs"]
    allowed = ["observe"]
    if facts.get("group_drop") and pairs["group"][0] > pairs["group"][1]:
        allowed.append("group")
    if facts.get("largest_drop"):
        allowed.append("mix")
    if pairs["card_cents"][1] != pairs["card_cents"][0]:
        allowed.append("card")
    if pairs["noncard_cents"][1] < pairs["noncard_cents"][0]:
        allowed.append("noncard")
    return allowed


def select(result, choices):
    require(set(choices) == set(result["stores"]) == {str(k) for k in STORES}, "scope")
    chosen = {}
    for key, row in result["stores"].items():
        value = choices[key]
        require(value in options(row), "unsupported_choice")
        chosen[key] = {"signal": row["state"], "choice": value, "meaning": OPTIONS[value]}
    return chosen


def record(directory, now, day, digest, choices):
    require(START <= day < STOP and day == now.astimezone(TZ).date()
            and now.astimezone(TZ).hour >= 10, "outside_pilot")
    result, actual = load(directory / f"{day}.json")
    require(digest == actual and result["date"] == str(day) and result["policy"] == POLICY
            and result["mode"] == "shadow", "wrong_report")
    payload = dict(report_sha256=actual, date=str(day), reviewed_at=now.isoformat(),
                   decisions=select(result, choices))
    target = directory / f"review-{day}.json"
    if not save_once(target, payload):
        prior, _ = load(target)
        require(prior["report_sha256"] == actual and prior["decisions"] == payload["decisions"],
                "review_already_recorded")
        return "already_recorded"
    return "recorded"


def noncard_change(pairs):
    before, current = pairs["noncard"]
    old, new = pairs["noncard_cents"]
    if min(before, current) <= 0:
        return None
    volume = round(Fraction(old * (current - before), before))
    return {"volume_cents": volume, "average_cents": new - old - volume}


def focus(choice, row):
    """Only adjacent calendar days with the same focus can be a continuation."""
    if choice not in METRICS:
        return None
    facts = row["evidence"]
    if choice == "group":
        drop = facts["group_drop"]
        split = drop["platform_split"]
        platform = max(("meituan", "douyin", "dual"), key=lambda k: split[k][0] - split[k][1])
        return choice, drop["item"], platform
    if choice == "mix":
        return choice, facts["largest_drop"]["item"]
    before, current = facts["pairs"][METRICS[choice]]
    return choice, current < before


def cadence(rows, choices):
    seen = {}
    continued = 0
    for day in sorted(choices):
        key = focus(choices[day], rows[day])
        if key is not None:
            continued += int(seen.get(day - ONE) == key)
            seen[day] = key
    return dict(starts=len(seen) - continued, continued=continued)


def reading(first, later, choice):
    if not later or RULE_CHOICE[later["state"]] == "gap":
        return {"status": "unavailable"}
    previous = first["evidence"]["pairs"]
    observed = later["evidence"]["pairs"]
    if any(observed[key][0] != pair[1] for key, pair in previous.items()):
        return {"status": "baseline_changed"}
    check = later.get("follow_up") or {}
    if check.get("status") == "changed_or_short_baseline":
        return {"status": "baseline_changed"}
    metric = METRICS[choice]
    before, current = previous[metric]
    return dict(status="observed", metric=metric, before=before,
                current=current, later=observed[metric][1])


def assess(rows, choices, *, through=None):
    """Compare only decisions supported by a report. No score for agreement or later movements."""
    rules = {day: RULE_CHOICE[row["state"]] for day, row in rows.items()}
    comparable = [day for day in choices if rules[day] != "gap"]
    cutoff = through if through is not None else max(rows, default=None)
    pending = sum(choice in METRICS and day + WEEK > cutoff for day, choice in choices.items())
    follow = {str(day): reading(rows[day], rows.get(day + WEEK), choice)
              for day, choice in choices.items() if choice in METRICS and day + WEEK <= cutoff}
    return dict(rule=cadence(rows, rules), ai=cadence(rows, choices), compared=len(comparable),
                different=sum(rules[day] != choices[day] for day in comparable),
                unreviewed=len(rows) - len(choices), held=sum(v == "gap" for v in rules.values()),
                ai_follow_up=follow, ai_pending=pending)


def brief(directory, now):
    snapshots = {}
    info = report(directory, now, snapshots=snapshots)
    reviewed = {}
    for day, (result, digest) in snapshots.items():
        review = directory / f"review-{day}.json"
        if review.exists():
            prior, _ = load(review)
            require(prior["date"] == str(day) and prior["report_sha256"] == digest, "changed_report")
            choices = {k: v["choice"] for k, v in prior["decisions"].items()}
            require(prior["decisions"] == select(result, choices), "invalid_review")
            reviewed[day] = choices
    info["reviewed"] = {str(day): picks for day, picks in reviewed.items()}
    today = info["today"]
    cutoff = date.fromisoformat(info["target"]) if info["target"] else None
    if info["phase"] in ("scheduled", "awaiting_snapshot"):
        cutoff -= ONE
    info["evaluation"] = {}
    for shop in info["counts"]:
        rows = {day: value[0]["stores"][shop] for day, value in snapshots.items()}
        selected = {day: picks[shop] for day, picks in reviewed.items()}
        stats = assess(rows, selected, through=cutoff)
        if today:
            current = today["stores"][shop]
            if RULE_CHOICE[current["state"]] != "gap":
                stats["noncard_change"] = noncard_change(current["evidence"]["pairs"])
                prior = cutoff - ONE
                if prior in selected:
                    choice = selected[prior]
                    stats["previous_choice"] = choice
                    stats["same_choice_focus"] = (
                        choice in METRICS and choice in options(current)
                        and focus(choice, current) == focus(choice, rows[prior])
                    )
                if prior in rows:
                    key = focus(RULE_CHOICE[current["state"]], current)
                    stats["same_rule_focus"] = key is not None and key == focus(
                        RULE_CHOICE[rows[prior]["state"]], rows[prior])
        info["evaluation"][shop] = stats
    if today:
        info["digest"] = snapshots[cutoff][1]
        info["options"] = {k: {v: OPTIONS[v] for v in options(row)} for k, row in today["stores"].items()}
    return info


if __name__ == "__main__":
    current = datetime.now(TZ)
    args = sys.argv[1:]
    if args == ["brief"]:
        print(json.dumps(brief(STATE, current), ensure_ascii=False))
    elif len(args) == 5 and args[0] == "review":
        print(record(STATE, current, date.fromisoformat(args[1]), args[2], {"1": args[3], "2": args[4]}))
    else:
        raise SystemExit(2)
