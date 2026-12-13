"""Owner-only review tool. Accept bounded second opinions tied to an exact shadow report."""
from datetime import date, datetime
import json
from pathlib import Path
import sys

from contracts import STORES, TZ, require
from diagnosis_shadow import POLICY, START, STATE, STOP, load, report, save_once
from operating_diagnosis import ONE

OPTIONS = {
    "group": "核对团购券种与项目对应关系",
    "mix": "核对项目替代与付款结构",
    "card": "核对含卡整单的比较基数",
    "noncard": "核对不含卡单量与单均金额",
    "observe": "证据暂不足以建议干预",
    "gap": "先核对缺失或不一致的数据",
}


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
    require(START <= day < STOP and day == now.astimezone(TZ).date(), "outside_pilot")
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


def brief(directory, now):
    info = report(directory, now)
    today = info["today"]
    info["reviewed"] = {}
    if info["target"]:
        end = date.fromisoformat(info["target"])
        for offset in range((end - START).days + 1):
            day = START + offset * ONE
            review = directory / f"review-{day}.json"
            if review.exists():
                prior, _ = load(review)
                require(prior["report_sha256"] == load(directory / f"{day}.json")[1], "changed_report")
                info["reviewed"][str(day)] = {k: v["choice"] for k, v in prior["decisions"].items()}
    if today:
        info["digest"] = load(directory / f"{today['date']}.json")[1]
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
