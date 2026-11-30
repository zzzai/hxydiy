from app.core.config import settings
from app.core.workbench_scope import store_enabled


def test_store_rollouts_are_independent_and_fail_closed(monkeypatch):
    monkeypatch.setattr(settings, "technician_training_stores", "1, 2")
    monkeypatch.setattr(settings, "technician_feedback_stores", "1")
    monkeypatch.setattr(settings, "technician_followup_stores", "")
    assert store_enabled("training", 2)
    assert store_enabled("feedback", 1)
    assert not store_enabled("feedback", 2)
    assert not store_enabled("followups", 1)
    assert not store_enabled("training", 3)
    assert not store_enabled("training", True)
    for invalid in ("1,any", "*", "1,", "01", "１２"):
        monkeypatch.setattr(settings, "technician_training_stores", invalid)
        assert not store_enabled("training", 1)
