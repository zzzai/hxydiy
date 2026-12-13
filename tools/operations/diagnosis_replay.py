"""Walk-forward replay from approved aggregate day bins. Never installed in the daily service."""
from collections import Counter
from datetime import date

from operating_diagnosis import ONE, WEEK, check_week, decide, follow_up, total


def replay(days, reviews):
    cases = []
    counts = Counter()
    for period in reviews:
        end = date.fromisoformat(period["through"])
        check_week(total(days, end), period, end)
        if end < min(days) + 13 * ONE:
            continue
        visible = {key: value for key, value in days.items() if key <= end}
        decision = decide(visible, end)
        if decision != decide(days, end):
            raise ValueError("future_observation_used")
        later = follow_up(decision, total(days, end + WEEK))
        counts["windows"] += 1
        counts[decision["state"]] += 1
        if decision.get("suggestion"):
            counts["flags"] += 1
        if later:
            counts["mature_flags"] += 1
            counts["still_below"] += int(later["below_baseline"])
        cases.append({"through": str(end), **decision, "outcome": later})
    return dict(counts=dict(counts), cases=cases)
