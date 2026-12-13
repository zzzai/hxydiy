"""Evaluate a same-store next-project model. No identities, project names or contact decisions leave this module."""
from collections import Counter, defaultdict
from datetime import timedelta


def evaluate_next_project(series, through):
    """Hold out the last 14 closed days and score one future visit per returning person."""
    cutoff = through - timedelta(days=13)
    transitions = defaultdict(Counter)
    evaluation = []
    for visits in series.values():
        past = sorted(d for d in visits if d < cutoff)
        future = sorted(d for d in visits if cutoff <= d <= through)
        # One vote per customer per transition prevents a frequent visitor dominating the store.
        pairs = set()
        for left, right in zip(past, past[1:]):
            if len(visits[left]) == 1 and len(visits[right]) == 1:
                pairs.add((next(iter(visits[left])), next(iter(visits[right]))))
        for previous, project in pairs:
            transitions[previous][project] += 1
        if past and future and len(visits[past[-1]]) == 1 and visits[future[0]]:
            evaluation.append((next(iter(visits[past[-1]])), visits[future[0]]))

    matched = baseline = abstained = 0
    for previous, actual in evaluation:
        choices = transitions[previous].most_common(2)
        if not choices or (len(choices) > 1 and choices[0][1] == choices[1][1]):
            abstained += 1
            continue
        matched += choices[0][0] in actual
        baseline += previous in actual
    return {
        "test_start": cutoff.isoformat(), "through": through.isoformat(),
        "returners": len(evaluation), "scored": len(evaluation) - abstained,
        "model_hits": matched, "last_project_hits": baseline, "abstained": abstained,
    }
