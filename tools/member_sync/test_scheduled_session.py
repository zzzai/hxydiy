"""Regression coverage for the real scheduled browser lifecycle, using a local fake source."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import runner
import session


def read(path):
    return json.loads(path.read_bytes())


class ClosedPage:
    def set_default_timeout(self, timeout):
        pass

    def is_closed(self):
        return True


class ScheduledSessionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.package = "1" * 64
        self.state = self.root / "state.json"
        runner.save(self.state, {"blocked": False, "last_success": "previous-confirmed-run"})

    def test_idle_browser_close_does_not_block_a_later_login(self):
        before = self.state.read_bytes()
        with patch.object(runner, "notify", return_value="test_only"):
            result = session.serve(self.root, self.package, ClosedPage())
        self.assertEqual(self.state.read_bytes(), before)
        self.assertFalse((self.root / "report.json").exists())
        self.assertEqual(result["status"], "idle_closed")

    def test_confirmed_receipt_survives_browser_cleanup_error(self):
        @contextmanager
        def page():
            yield object()
            raise OSError("private transport diagnostic")

        def finish(root, browser_page):
            runner.save(self.state, {"blocked": False, "last_success": "current-confirmed-run"})
            return {"status": "completed_and_verified", "run_id": "current-confirmed-run"}

        with patch.object(session, "scheduled_page", page, create=True), patch("finance_schedule.scheduled_sync", finish):
            result = session.scheduled_once(self.root, self.package)
        self.assertEqual(result["status"], "completed_and_verified")
        self.assertFalse(read(self.state)["blocked"])
        self.assertEqual(read(self.root / "request-result.json")["report"], result)
        self.assertFalse((self.root / "request.json").exists())
        self.assertNotIn("private transport diagnostic", (self.root / "request-result.json").read_text())

    def test_blocked_run_never_opens_browser_or_replaces_the_failure(self):
        runner.save(self.state, {"blocked": True, "code": "source_login_challenge_required", "run_id": "proof"})
        before = self.state.read_bytes()
        with patch.object(session, "scheduled_page", side_effect=AssertionError("no source visit"), create=True):
            result = session.scheduled_once(self.root, self.package)
        self.assertEqual(result["status"], "blocked_latched")
        self.assertEqual(result["run_id"], "proof")
        self.assertEqual(self.state.read_bytes(), before)

    def test_crash_during_submission_preserves_request_and_does_not_reinvoke_sync(self):
        @contextmanager
        def page():
            yield object()

        calls = []
        def interrupted(root, browser_page):
            calls.append("started")
            raise SystemExit("simulated process loss")

        with patch.object(session, "scheduled_page", page, create=True), patch("finance_schedule.scheduled_sync", interrupted), patch.object(runner, "notify", return_value="test_only"):
            with self.assertRaises(SystemExit):
                session.scheduled_once(self.root, self.package)
            pending = read(self.root / "request.json")
            result = session.scheduled_once(self.root, self.package)
        self.assertEqual(calls, ["started"])
        self.assertTrue(result["status"].startswith("blocked"))
        self.assertEqual(read(self.root / "request-result.json")["request_id"], pending["id"])
        self.assertNotIn("business_writes", result)
        self.assertTrue(read(self.state)["blocked"])
        self.assertNotEqual(read(self.state).get("mode"), "readonly")

    def test_known_business_failure_keeps_its_exact_batch_id(self):
        @contextmanager
        def page():
            yield object()

        original = {"blocked": True, "run_id": "exact-batch", "phase": "submitting",
                    "mode": "controlled_financial", "business_outcome": "inspect_exact_server_receipt"}
        def lost_response(root, browser_page):
            runner.save(self.state, original)
            raise OSError("private message")

        with patch.object(session, "scheduled_page", page), patch("finance_schedule.scheduled_sync", lost_response), patch.object(runner, "notify", return_value="test_only"):
            result = session.scheduled_once(self.root, self.package)
        self.assertEqual(read(self.state), original)
        self.assertEqual(result["run_id"], "exact-batch")
        self.assertNotIn("business_writes", result)

    def test_leftover_completed_request_returns_its_exact_receipt(self):
        ident = session.request(self.root, self.package)["request_id"]
        result = {"status": "completed_and_verified", "run_id": "confirmed"}
        runner.save(self.root / "request-result.json", {"request_id": ident, "report": result})
        with patch.object(session, "scheduled_page", side_effect=AssertionError("must not repeat")):
            self.assertEqual(session.scheduled_once(self.root, self.package), result)
        self.assertFalse((self.root / "request.json").exists())

    def test_browser_start_failure_is_a_readonly_stop_before_login(self):
        before = self.state.read_bytes()
        with patch.object(session.time, "sleep"), patch.object(session, "scheduled_page",
                side_effect=OSError("private message")) as launch:
            result = session.scheduled_once(self.root, self.package)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["business_writes"], 0)
        self.assertEqual(result["code"], "scheduled_browser_start_failed")
        self.assertEqual(launch.call_count, 2)
        self.assertEqual(self.state.read_bytes(), before)
        self.assertFalse((self.root / "request.json").exists())
        self.assertEqual(read(self.root / "request-result.json")["report"]["business_outcome"], "not_started")

    def test_logon_does_not_reopen_browser_after_verified_0200(self):
        run = "20261212T180033Z-fdda6335"
        folder = self.root / "finance-runs" / run
        (folder / "server-result").mkdir(parents=True)
        server = {"status": "applied_verified", "old_data_unchanged": True}
        runner.save(folder / "server-result" / "PRODUCTION-RESULT.json", server)
        runner.save(folder / "sync-result.json", dict(server, run_id=run, local_receipt_files_verified=36, model_calls=0))
        history = self.root / "schedule-history"
        history.mkdir()
        runner.save(history / "20261212T180004049621Z.json", {
            "status": "completed_and_verified", "run_id": run, "started_at_utc": "2026-12-12T18:00:04+00:00",
            "completed_at_utc": "2026-12-12T18:22:55+00:00"})
        runner.save(history / "20261212T193415123456Z.json", {"status": "blocked"})
        now = datetime(2026, 12, 12, 19, 34, tzinfo=timezone.utc)
        with patch.object(session, "datetime", wraps=datetime) as clock, patch.object(session, "scheduled_page") as page:
            clock.now.return_value = now
            result = session.scheduled_once(self.root, self.package)
            self.assertEqual(result["status"], "already_verified")
            self.assertEqual(result["run_id"], run)
            page.assert_not_called()
        with patch.object(session, "TARGET_STORE_ID", 2):
            self.assertIsNone(session.verified_today(self.root, now))
        self.assertIsNone(session.verified_today(self.root, datetime(2026, 12, 13, 18, tzinfo=timezone.utc)))
        runner.save(folder / "server-result" / "PRODUCTION-RESULT.json", dict(server, old_data_unchanged=False))
        with self.assertRaises(session.Stop):
            session.verified_today(self.root, now)

    def test_task_records_why_login_was_skipped_and_returns_failure(self):
        runner.save(self.state, {"blocked": True, "code": "source_adverse_state", "run_id": "proof"})
        args = ["session.py", "--root", str(self.root), "--package-sha256", self.package, "--scheduled"]
        with patch("sys.argv", args), patch.object(session, "check_runtime"), patch("builtins.print"):
            self.assertEqual(session.main(), 2)
        outcomes = list((self.root / "schedule-history").glob("*.json"))
        self.assertEqual(len(outcomes), 1)
        report = read(outcomes[0])
        self.assertEqual(report["status"], "blocked_latched")
        self.assertEqual(report["login"], "not_started")
        self.assertEqual(report["code"], "source_adverse_state")
        self.assertEqual(report["model_calls"], 0)

    def test_live_owner_prevents_a_second_browser(self):
        with runner.single_instance(self.root, "owner.lock"):
            with patch.object(session, "scheduled_page", side_effect=AssertionError("no second browser"), create=True):
                result = session.scheduled_once(self.root, self.package)
        self.assertEqual(result["status"], "already_running")
        self.assertFalse((self.root / "request.json").exists())


if __name__ == "__main__":
    unittest.main()
