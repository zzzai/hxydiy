"""Decision support on two complete, adjacent weeks. Only daily aggregates cross this boundary."""
from collections import Counter, defaultdict
from datetime import timedelta
from statistics import median_low

from app.domain.pos_review import CHANNELS, PROJECTS

WEEK = timedelta(days=7)
ONE = timedelta(days=1)
BUCKETS = ("card", "group", "other")
POLICY = "trade-shadow-v1"


def daily_totals(items):
    days = defaultdict(Counter)
    for day, row, total, _, projects, card in items:
        group = any(row[k] for k in CHANNELS.values())
        bucket = "card" if card else "group" if group else "other"
        counts = days[day]
        counts[bucket] += 1
        counts[bucket + "_cents"] += total
        counts["marked"] += int(group)
        for key, label in CHANNELS.items():
            counts[key] += int(bool(row[label]))
        counts["dual"] += int(all(row[label] for label in CHANNELS.values()))
        platform = ("dual" if all(row[label] for label in CHANNELS.values()) else
                    "meituan" if row[CHANNELS["meituan"]] else "douyin")
        for name in projects:
            if name not in PROJECTS:
                raise ValueError("unknown_project")
            counts["units"] += projects[name]
            counts[name] += projects[name]
            counts[bucket + "/" + name] += projects[name]
            if bucket == "group":
                counts[platform + "/" + name] += projects[name]
    return dict(days)


def total(days, end):
    week = Counter()
    for offset in range(7):
        row = days.get(end - offset * ONE)
        if row is None:
            return None
        week.update(row)
    week["bills"] = sum(week[k] for k in BUCKETS)
    week["gross_cents"] = sum(week[k + "_cents"] for k in BUCKETS)
    week["noncard"] = week["bills"] - week["card"]
    week["noncard_cents"] = week["gross_cents"] - week["card_cents"]
    return week


def check_week(week, actual, end):
    if week is None or not actual:
        raise ValueError("coverage_gap")
    if (actual["start"] != (end - 6 * ONE).isoformat() or actual["through"] != end.isoformat()
            or actual["card_bills"] != week["card"]
            or any(actual[k] != week[k] for k in ("bills", "gross_cents", "card_cents", "meituan", "douyin", "dual"))
            or week["marked"] != actual["meituan"] + actual["douyin"] - actual["dual"]
            or actual["projects"] != {name: week[name] for name in PROJECTS if week[name]}):
        raise ValueError("period_mismatch")


def major_fall(before, after, minimum, percent):
    return before - after >= minimum and (before - after) * 100 >= before * percent


def money(cents):
    return f"{cents / 100:,.2f}"


def largest_change(before, after, prefix="", direction=-1):
    diffs = {k: (after[prefix + k] - before[prefix + k]) * direction for k in PROJECTS}
    name = max(diffs, key=diffs.get)
    if diffs[name] <= 0:
        return None
    return {"item": name, "before": before[prefix + name], "now": after[prefix + name]}


def decide(days, end):
    a, b = total(days, end - WEEK), total(days, end)
    if a is None or b is None:
        return {"state": "gap", "reason": "coverage_gap"}
    keys = ("bills", "gross_cents", "card", "card_cents", "noncard", "noncard_cents",
            "group", "group_cents", "other", "other_cents", "marked", "meituan", "douyin", "dual", "units")
    pairs = {key: [a[key], b[key]] for key in keys}
    evidence = dict(weeks=[(end - 13 * ONE).isoformat(), (end - 7 * ONE).isoformat(),
                           (end - 6 * ONE).isoformat(), end.isoformat()], pairs=pairs,
                    largest_drop=largest_change(a, b), largest_gain=largest_change(a, b, direction=1))
    card = b["card_cents"] - a["card_cents"]
    noncard = b["noncard_cents"] - a["noncard_cents"]
    gross = card + noncard
    summary = (f"正常单 {a['bills']} → {b['bills']} 张，账单总额变化 {money(gross)} 元。"
               f"含卡整单变化 {money(card)} 元，其余账单变化 {money(noncard)} 元。")
    group_loss = largest_change(a, b, "group/")
    if group_loss:
        name = group_loss["item"]
        split = {k: [a[k + "/" + name], b[k + "/" + name]] for k in (*CHANNELS, "dual")}
        evidence["group_drop"] = dict(**group_loss, other_before=a["other/" + name],
                                      other_now=b["other/" + name], platform_split=split)
    down_days = sum(days[end - i * ONE].get("group", 0) < days[end - i * ONE - WEEK].get("group", 0)
                    for i in range(7))
    evidence["group_lower_weekdays"] = down_days
    # No use of later observations. Compare with non-overlapping older weeks, never other shops.
    history = []
    for i in range(1, 5):
        sample = total(days, end - i * WEEK)
        if sample is None:
            break
        history.append(sample["group"])
    evidence["prior_group_weeks_newest_first"] = history
    watch = "observe"
    suggestion = None
    if min(a["bills"], b["bills"]) < 20:
        return dict(state="insufficient", reason="small_sample", evidence=evidence)
    if (major_fall(a["group"], b["group"], 5, 20) and group_loss
            and group_loss["before"] - group_loss["now"] >= 4
            and down_days >= 3 and b["group"] < median_low(history)):
        watch = "group_mix"
        summary += (f"剔除含卡单后，团购标记单 {a['group']} → {b['group']} 张，"
                    f"其中「{name}」{group_loss['before']} → {group_loss['now']} 份。"
                    f"其余无团购标记账单 {a['other']} → {b['other']} 张。")
        platform = max(split, key=lambda k: split[k][0] - split[k][1])
        label = {"meituan": "美团单独标记", "douyin": "抖音单独标记", "dual": "双平台同时标记"}[platform]
        before, now = split[platform]
        summary += f"「{name}」中{label} {before} → {now} 份，7 天中有 {down_days} 天的团购标记单数低于上周同日。"
        replacement = b["other/" + name] - a["other/" + name]
        if replacement >= group_loss["before"] - group_loss["now"]:
            hypothesis = "无团购标记的同项目增量足以抵消降幅，可能发生付款方式变化。"
        else:
            hypothesis = "无团购标记的同项目未补足降幅。需要区分可售范围、收银归类和实际成交变化。"
        suggestion = dict(
            hypothesis=hypothesis,
            check=f"优先核对{label}的「{name}」，按同星期检查券种可售日期及收银项目映射。",
            counter="若项目改名或套餐拆分发生变化，先重核可比范围。若口径稳定，再查平台访问和核销。",
            follow="group")
    elif (major_fall(a["noncard_cents"], b["noncard_cents"], 50000, 15)
          and (major_fall(a["noncard"], b["noncard"], 4, 10)
               or major_fall(a["units"], b["units"], 5, 10))):
        watch = "noncard"
        summary += f"不含卡单 {a['noncard']} → {b['noncard']} 张，目录项目 {a['units']} → {b['units']} 份。"
        suggestion = dict(
            hypothesis="不含卡单减少和每张账单的项目组合变化都可能影响金额。",
            check="先核对降幅最大项目的名称、可售日期及同期优惠，再区分少结账和单均金额变化。",
            counter="若缺少营业日或项目改名，先排除统计范围变化。", follow="noncard_cents")
    elif gross < 0 and card <= -50000 and -card * 2 >= -gross:
        watch = "card_mix"
        suggestion = dict(
            hypothesis="上期集中办卡或单笔大额交易可能抬高比较基数。",
            check="先核对上周含卡整单的集中日期和大单，再单看不含卡单的趋势。",
            counter="若不含卡账单也持续减少，不能仅用大单解释。", follow="card_cents")
    elif major_fall(a["units"], b["units"], 8, 20):
        watch = "projects"
        suggestion = dict(
            hypothesis="目录内项目组合或名称对应关系可能已变。",
            check="对照减少最多和增加最多的项目，核实套餐拆分、改名和上架变化。",
            counter="若替代项目同步增长，先复核项目结构。", follow="units")
    return dict(state=watch, summary=summary, evidence=evidence, suggestion=suggestion)


def follow_up(report, later):
    """A later reading of the monitored signal, never a claim that the action was executed."""
    if not report.get("suggestion") or later is None:
        return None
    key = report["suggestion"]["follow"]
    before, current = report["evidence"]["pairs"][key]
    return dict(metric=key, before=before, current=current, later=later[key],
                below_baseline=later[key] < before)
