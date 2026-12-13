from datetime import date, timedelta

from app.services.next_project_evaluation import evaluate_next_project


def test_next_project_model_uses_only_past_examples_and_one_future_visit():
    end = date(2026, 12, 12)
    start = end - timedelta(days=25)
    cutoff = end - timedelta(days=13)
    series = {
        "trainer": {start: {"A"}, start + timedelta(days=3): {"B"}},
        "repeat": {start: {"A"}, cutoff: {"B"}, end: {"A"}},
        "different": {start: {"C"}, end: {"X"}},
        "new": {end: {"X"}},
        "same_day": {start: {"A", "B"}, end: {"A"}},
    }
    result = evaluate_next_project(series, end)
    assert result == {"test_start": cutoff.isoformat(), "through": end.isoformat(),
                      "returners": 2, "scored": 1, "model_hits": 1, "last_project_hits": 0, "abstained": 1}
    series["trainer2"] = {start: {"A"}, start + timedelta(days=1): {"A"}}
    assert evaluate_next_project(series, end)["scored"] == 0
