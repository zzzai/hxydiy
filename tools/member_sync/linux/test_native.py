"""Regression tests for the server ownership, release and shadow-mode boundaries."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coordinator as coord
import native_batch as batch
from contracts import Stop
from preview_worker import check_owners
from runner import save


def test_read_only_owners_cover_each_existing_and_candidate_card():
    assert check_owners({"old": "p", "new": "q"}, {"new": "q"}, [("old", 1)], [("p", 1)]) == {
        "matched_existing_cards": 1, "pending_new_cards": 1}
    assert check_owners({"old": "p", "second": "p"}, {"second": "p"}, [("old", 1)], [("p", 1)])["pending_new_cards"] == 1
    for rows, users, pending in [
        ([("old", 3)], [("p", 2)], {}), ([], [("p", 2)], {}),
        ([("old", 2)], [("p", 2), ("p", 3)], {}), ([("old", 2)], [("p", 2)], {"old": "p"}),
        ([], [], {"old": "wrong"}), ([], [], {"missing": "p"}),
    ]:
        with pytest.raises(ValueError):
            check_owners({"old": "p"}, pending, rows, users)


def test_scheduled_slot_is_beijing_0200():
    assert coord.scheduling_slot(datetime(2026, 12, 3, 17, 59, tzinfo=timezone.utc)) == "2026-12-03"
    assert coord.scheduling_slot(datetime(2026, 12, 3, 18, 0, tzinfo=timezone.utc)) == "2026-12-04"


def test_source_files_cannot_follow_symlinks(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    private = tmp_path / "other"
    private.mkdir()
    (private / "member").write_bytes(b"outside")
    (source / "sub").symlink_to(private, target_is_directory=True)
    (source / "alias").symlink_to(private / "member")
    for key in ("alias", "sub/member"):
        with pytest.raises(OSError):
            batch.source_bytes(source, key)
    (source / "normal").write_bytes(b"within")
    assert batch.source_bytes(source, "normal") == b"within"


@pytest.fixture
def native(tmp_path, monkeypatch):
    gate = tmp_path / "native"
    gate.mkdir()
    monkeypatch.setattr(coord, "NATIVE", gate)
    monkeypatch.setattr(coord.os, "geteuid", lambda: 0)
    monkeypatch.setattr(coord, "release_id", lambda: "fixed")
    return gate


def test_shadow_cannot_reach_either_importer(native):
    with patch.object(coord, "collect", return_value=({"new_cards": 2}, {})), patch.object(batch, "submit") as submit:
        report = coord.execute("readonly")
    assert report["status"] == "readonly_verified"
    assert report["business_writes"] == 0
    assert not (native / "owner.json").exists() and not (native / "pending.json").exists()
    submit.assert_not_called()
    with pytest.raises(Stop, match="server_not_owner"):
        coord.execute("scheduled")


def test_single_daily_slot_and_latched_submit_failure(native, monkeypatch):
    monkeypatch.setattr(coord, "handoff", lambda *_: {"first_slot": "2020-01-01"})
    with patch.object(coord, "collect", return_value=({"new_cards": 0}, {})), patch.object(batch, "submit", return_value={"cards":"no_new", "finance":"no_new"}) as submit:
        assert coord.execute("scheduled")["status"] == "completed_and_verified"
        assert coord.execute("scheduled")["status"] == "slot_already_handled"
        submit.assert_called_once()
    with patch.object(coord, "scheduling_slot", return_value="2050-01-01"), patch.object(coord, "collect", return_value=({"new_cards": 1}, {})), patch.object(batch, "submit", side_effect=RuntimeError) as submit:
        with pytest.raises(Stop, match="native_sync_failed"):
            coord.execute("scheduled")
        with pytest.raises(Stop, match="unresolved_exact_run"):
            coord.execute("scheduled")
        submit.assert_called_once()


def test_cutover_requires_valid_readonly_receipt_and_idle_windows(native, monkeypatch):
    rid = "20261203T001000Z-0123aabb"
    directory = native / "runs" / rid
    directory.mkdir(parents=True)
    accepted = dict(status="readonly_verified", scope=batch.SCOPE, business_writes=0,
                    release_sha256="fixed", completed_at=coord.utc(), login="authenticated", model_calls=0,
                    cards=dict(source_cards=2, new_cards=1, source_keyset_sha256="b"*64),
                    finance=dict(database_read_only=True, business_writes=0, manifest_sha256="a"*64,
                                 ownership=dict(pending_new_cards=1, matched_existing_cards=1)))
    save(directory / "accepted.json", accepted)
    monkeypatch.setattr(batch, "AGENT", native.parent)
    save(native.parent / "server-state.json", {"blocked": False})
    state = native.parent / "windows.json"
    win = dict(name="HXY-MemberSync-Controlled", checked_at=coord.utc(), disabled=False, idle=True, blocked=False)
    save(state, win)
    with pytest.raises(Stop, match="windows_handoff_unproven"):
        coord.activate(rid, state)
    save(state, dict(win, disabled=True))
    assert coord.activate(rid, state)["owner"] == "hxy"
    assert coord.handoff(native / "owner.json", "fixed")["acceptance_run"] == rid
    save(directory / "accepted.json", dict(accepted, business_writes=1))
    with pytest.raises(Stop, match="readonly_acceptance_missing"):
        coord.handoff(native / "owner.json", "fixed")



def test_freeze_verifies_members_and_balance_snapshot_together(tmp_path):
    from test_member_sync import fixture, OLD, NEW
    import runner
    source = tmp_path / "browser"
    stage = tmp_path / "accepted"
    source.mkdir()
    stage.mkdir()
    index, scans = fixture()
    card = runner.run(source, lambda _: scans, probe_fn=lambda: index)
    save(source / "source-result.json", dict(status="collected", login="authenticated",
         scope=batch.SCOPE, cards_run=card["run_id"]))
    finance = source / "finance"
    finance.mkdir()
    observation = dict(status="collected_unverified", business_writes=0, observed_at=coord.utc(),
                       cards=[{"card_number": OLD}, {"card_number": NEW}])
    for name in batch.FILES:
        save(finance / name, observation)
    result = batch.freeze(source, stage, index)
    assert result["source_cards"] == 2 and result["new_cards"] == 1
    other = tmp_path / "different"
    other.mkdir()
    save(finance / "collection-pass2.json", dict(observation, cards=[{"card_number": NEW}]))
    with pytest.raises(Stop, match="card_and_finance_scope_differ"):
        batch.freeze(source, other, index)
