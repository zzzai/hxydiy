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


def test_native_source_starts_the_accepted_chrome_before_login(tmp_path, monkeypatch):
    import types
    from unittest.mock import MagicMock
    import source_worker
    from session import open_source_browser

    fake_pw = MagicMock()
    api = types.ModuleType("playwright.sync_api")
    api.sync_playwright = MagicMock()
    api.sync_playwright.return_value.__enter__.return_value = fake_pw
    monkeypatch.setitem(sys.modules, "playwright.sync_api", api)
    run_id = "20261203T025134Z-4d9bdeb9"
    (tmp_path / run_id).mkdir()
    monkeypatch.setattr(source_worker, "ROOT", tmp_path)
    monkeypatch.setattr(source_worker, "ensure_login", MagicMock(side_effect=Stop("source_login_latched")))

    reference = MagicMock()
    open_source_browser(reference)
    assert source_worker.collect(run_id) == 2
    assert fake_pw.chromium.launch.call_args == reference.chromium.launch.call_args
    assert reference.chromium.launch.call_args.kwargs["headless"] is False
    assert reference.chromium.launch.call_args.kwargs["chromium_sandbox"] is True
    source_worker.ensure_login.assert_called_once()
    fake_pw.chromium.launch.return_value.close.assert_called_once()
    assert json.loads((tmp_path / run_id / "source-failure.json").read_bytes())["code"] == "source_login_latched"
    assert not (tmp_path / run_id / "source-result.json").exists()


def test_server_reenrollment_is_bound_to_failed_readonly_login(tmp_path, monkeypatch):
    import credential_enroll as enrollment
    from types import SimpleNamespace

    gate = tmp_path / "native"
    rid = "20261203T025134Z-4d9bdeb9"
    run = gate / "runs" / rid
    run.mkdir(parents=True)
    (gate / "coordinator.lock").touch()
    target = tmp_path / "test.cred"
    target.write_bytes(b"sealed-first")
    state = tmp_path / "login-state.json"
    failed = dict(status="blocked", blocked=True, code="source_login_tenant_unproven",
                  stage="verify_tenant", updated_at="2026-12-03T02:52:24+00:00")
    receipt = dict(status="blocked", mode="readonly", code="source_collection_failed",
                   run_id=rid, business_writes=0, observed_at="2026-12-03T02:52:25+00:00")
    save(state, failed)
    save(run / "request.json", dict(mode="readonly", run_id=rid, started_at="2026-12-03T02:51:34+00:00"))
    save(run / "failure.json", receipt)
    save(run / "source-failure.json", dict(phase="login", code=failed["code"]))
    save(gate / "last-failure.json", receipt)
    monkeypatch.setattr(enrollment.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=b"sealed-second"))
    payload = json.dumps(dict(schema=1, origin="https://gray.aizhb.net", tenant_id=1581452,
                              shop_id=1581453, account="fixture", password="fixture")).encode()

    def replace(value=payload):
        enrollment.reenroll(value, rid, native=gate, state=state, target=target)

    with pytest.raises(ValueError):
        replace(b"{}")
    assert target.read_bytes() == b"sealed-first"
    assert json.loads(state.read_bytes()) == failed
    for name in ("owner.json", "pending.json"):
        (gate / name).touch()
        with pytest.raises(ValueError):
            replace()
        (gate / name).unlink()
    save(gate / "last-failure.json", dict(receipt, run_id="other"))
    with pytest.raises(ValueError):
        replace()
    save(gate / "last-failure.json", receipt)
    save(state, dict(failed, code="source_login_challenge_required"))
    with pytest.raises(ValueError):
        replace()
    assert target.read_bytes() == b"sealed-first"
    save(state, failed)
    replace()
    assert target.read_bytes() == b"sealed-second"
    assert json.loads(state.read_bytes())["blocked"] is False
    assert json.loads((run / "login-before-reenrollment.json").read_bytes()) == failed
    with pytest.raises(ValueError):
        replace()
