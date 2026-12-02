"""Own one ephemeral Chrome session through a private pipe; accept fixed read-only requests."""
import argparse
import contextlib
from datetime import datetime, timezone
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import time
import uuid

import runner
from contracts import Stop
from collector import Collector, HOST

START_URL = "https://" + HOST + "/shair/components/shair-web/base-system/index.html"


def validate_request(value, package_sha):
    if (not isinstance(value, dict) or set(value) != {"id", "action", "package_sha256"}
            or value.get("action") != "controlled_sync"
            or value.get("package_sha256") != package_sha):
        raise Stop("invalid_local_request")
    try:
        if str(uuid.UUID(value["id"])) != value["id"]:
            raise ValueError()
    except (ValueError, TypeError, KeyError, AttributeError):
        raise Stop("invalid_local_request") from None
    return value["id"]


def request(root, package_sha):
    with runner.single_instance(root, "request.lock") as owned:
        if not owned:
            return {"status": "request_busy", "business_writes": 0}
        path = root / "request.json"
        if path.exists():
            value = json.loads(path.read_text(encoding="utf-8"))
            ident = validate_request(value, package_sha)
        else:
            ident = str(uuid.uuid4())
            runner.save(path, {"id": ident, "action": "controlled_sync", "package_sha256": package_sha})
        return {"status": "requested", "request_id": ident, "business_writes": 0, "model_calls": 0}


def status(root, package_sha, state):
    runner.save(root / "owner-status.json", {"state": state, "pid": os.getpid(),
                "updated_at_utc": runner.utc(), "package_sha256": package_sha,
                "mode": "controlled_membership_and_finance", "apply_enabled": True, "model_calls": 0})


def serve(root, package_sha, page, owner_held=False):
    # This function also accepts the already signed-in, manually verified pilot page.
    # Authentication remains only inside Chrome; no cookies or storage are exported.
    with (contextlib.nullcontext(True) if owner_held else runner.single_instance(root, "owner.lock")) as owned:
        if not owned:
            return {"status": "owner_exists"}
        page.set_default_timeout(15000)
        last_heartbeat = 0
        status(root, package_sha, "ready")
        while not page.is_closed():
            if time.monotonic() - last_heartbeat >= 20:
                status(root, package_sha, "waiting")
                last_heartbeat = time.monotonic()
            stop = root / "owner-stop.json"
            if stop.exists():
                value = json.loads(stop.read_bytes())
                if value == {"package_sha256": package_sha, "action": "handoff"}:
                    stop.unlink()
                    status(root, package_sha, "handoff")
                    return {"status": "handoff", "business_writes": 0}
                raise Stop("invalid_owner_handoff")
            path = root / "request.json"
            if path.exists():
                with runner.single_instance(root, "request.lock") as request_owned:
                    if not request_owned:
                        time.sleep(0.25)
                        continue
                    try:
                        value = json.loads(path.read_text(encoding="utf-8"))
                        ident = validate_request(value, package_sha)
                    except Exception:
                        def invalid():
                            raise Stop("invalid_local_request")
                        runner.run(root, lambda _: None, probe_fn=invalid)
                        status(root, package_sha, "blocked")
                        return {"status": "blocked"}
                    path.unlink()
                status(root, package_sha, "collecting")
                with runner.single_instance(root) as run_owned:
                    if run_owned:
                        check_runtime(root, package_sha)
                        from finance_schedule import scheduled_sync
                        report = scheduled_sync(root, page)
                    else:
                        report = {"status": "already_running", "business_writes": 0}
                runner.save(root / "request-result.json", {"request_id": ident, "report": report})
                status(root, package_sha, "blocked" if report["status"].startswith("blocked") else "ready")
                last_heartbeat = time.monotonic()
            try:
                page.wait_for_timeout(500)
            except Exception:
                if path.exists():
                    raise
                break
        if not (root / "request.json").exists():
            status(root, package_sha, "idle_closed")
            return {"status": "idle_closed", "business_writes": 0}

        def closed():
            raise Stop("source_browser_closed")
        report = runner.run(root, lambda _: None, probe_fn=closed)
        status(root, package_sha, "closed")
        return report


def check_runtime(root, package_sha):
    if not root.is_dir() or root.is_symlink() or any((p / ".git").exists() for p in [root, *root.parents]):
        raise Stop("private_root_invalid")
    if not runner.package_valid(package_sha):
        raise Stop("package_integrity_failed")
    if os.name == "nt":
        checked = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
            str(runner.HERE / "check-private-root.ps1"), "-PrivateRoot", str(root)],
            capture_output=True, timeout=15, creationflags=0x08000000)
        if checked.returncode:
            raise Stop("private_root_permissions")
    elif root.stat().st_mode & 0o077:
        raise Stop("private_root_permissions")


def open_source_browser(pw):
    # Real source authentication uses the accepted isolated, minimized Chrome session.
    return pw.chromium.launch(channel="chrome", headless=False, chromium_sandbox=True, args=["--start-minimized"])


@contextlib.contextmanager
def scheduled_page():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = open_source_browser(pw)
        try:
            page = browser.new_context(accept_downloads=False).new_page()
            page.goto(START_URL, wait_until="domcontentloaded", timeout=30000)
            yield page
        finally:
            browser.close()


def unresolved_request(root, ident):
    report = {"status": "blocked", "code": "scheduled_request_outcome_unconfirmed",
              "request_id": ident, "mode": "controlled_membership_and_finance",
              "business_outcome": "inspect_exact_receipts", "model_calls": 0}
    state_file = root / "state.json"
    current = json.loads(state_file.read_bytes()) if state_file.exists() else {}
    if current.get("blocked"):
        report["run_id"] = current.get("run_id")
    else:
        runner.save(state_file, dict(report, blocked=True))
        runner.save(root / "report.json", report)
    runner.save(root / "request-result.json", {"request_id": ident, "report": report})
    runner.notify(root)
    return report


def scheduled_once(root, package_sha):
    from finance_schedule import scheduled_sync
    with (
        runner.single_instance(root, "owner.lock") as owner,
        runner.single_instance(root) as work,
        runner.single_instance(root, "request.lock") as requests,
    ):
        if not (owner and work and requests):
            return {"status": "already_running", "business_writes": 0, "model_calls": 0}
        state_file = root / "state.json"
        pending = root / "request.json"
        receipt = root / "request-result.json"
        state = json.loads(state_file.read_bytes()) if state_file.exists() else {"blocked": False}
        if not isinstance(state, dict) or type(state.get("blocked")) is not bool:
            raise Stop("state_unreadable")
        if state["blocked"]:
            return {"status": "blocked_latched", "run_id": state.get("run_id"), "code": state.get("code"),
                    "business_writes": 0, "model_calls": 0}
        if pending.exists():
            ident = validate_request(json.loads(pending.read_bytes()), package_sha)
            previous = json.loads(receipt.read_bytes()) if receipt.exists() else {}
            if previous.get("request_id") == ident and previous.get("report", {}).get("status") == "completed_and_verified":
                pending.unlink()
                return previous["report"]
            return unresolved_request(root, ident)
        ident = str(uuid.uuid4())
        runner.save(pending, {"id": ident, "action": "controlled_sync", "package_sha256": package_sha})
        runner.save(receipt, {"request_id": ident, "report": {"status": "running", "started_at_utc": runner.utc()}})
        dispatched = False
        saved = False
        try:
            status(root, package_sha, "collecting")
            with scheduled_page() as page:
                dispatched = True
                report = scheduled_sync(root, page)
                # Commit the exact outcome before Chrome and its transport are torn down.
                runner.save(receipt, {"request_id": ident, "completed_at_utc": runner.utc(), "report": report})
                saved = True
        except Exception:
            if not saved:
                if dispatched:
                    return unresolved_request(root, ident)
                def failed_before_collection():
                    raise Stop("scheduled_browser_start_failed")
                report = runner.run(root, None, probe_fn=failed_before_collection, notify_fn=runner.notify)
                runner.save(receipt, {"request_id": ident, "completed_at_utc": runner.utc(), "report": report})
        pending.unlink()
        status(root, package_sha, "finished" if report["status"] == "completed_and_verified" else "blocked")
        return report


def scheduled_command(root, package_sha):
    started = datetime.now(timezone.utc)
    try:
        result = scheduled_once(root, package_sha)
    except (OSError, ValueError, Stop):
        result = {"status": "blocked", "code": "schedule_state_or_receipt_unreadable"}
    outcome = {"started_at_utc": started.isoformat(), "completed_at_utc": runner.utc(),
               "status": result["status"], "package_sha256": package_sha, "model_calls": 0,
               "login": "no_new_confirmation"}
    if result["status"] in {"blocked_latched", "already_running"}:
        outcome["login"] = "not_started"
    else:
        state = root / "login-state.json"
        if state.exists():
            try:
                login = json.loads(state.read_bytes())
                when = datetime.fromisoformat(login.get("updated_at", ""))
                if when >= started and login.get("status") in {"authenticated", "blocked"}:
                    outcome["login"] = login["status"]
            except (OSError, ValueError, TypeError, AttributeError):
                pass
    for key in ("code", "run_id"):
        value = result.get(key)
        if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", value):
            outcome[key] = value
    history = root / "schedule-history"
    history.mkdir(mode=0o700, exist_ok=True)
    runner.save(history / (started.strftime("%Y%m%dT%H%M%S%fZ") + ".json"), outcome)
    print(json.dumps(outcome))
    return 0 if result["status"] == "completed_and_verified" else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--package-sha256", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--serve", action="store_true")
    mode.add_argument("--scheduled", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    root = args.root.resolve()
    check_runtime(root, args.package_sha256)
    if args.scheduled:
        return scheduled_command(root, args.package_sha256)
    if not args.serve:
        result = request(root, args.package_sha256)
        with runner.single_instance(root, "owner.lock") as missing:
            if missing:
                # A fresh browser uses the enrolled local credential flow. No existing profile is read.
                subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()),
                    "--root", str(root), "--package-sha256", args.package_sha256, "--serve"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=0x08000000 if os.name == "nt" else 0)
        print(json.dumps(result))
        return 0
    from playwright.sync_api import sync_playwright
    with runner.single_instance(root, "owner.lock") as owned:
        if not owned:
            return 0
        with sync_playwright() as pw:
            browser = None
            try:
                browser = open_source_browser(pw)
                context = browser.new_context(accept_downloads=False)
                page = context.new_page()
                page.goto(START_URL, wait_until="domcontentloaded", timeout=30000)
                serve(root, args.package_sha256, page, owner_held=True)
            except Exception:
                def failed():
                    raise Stop("browser_owner_failed")
                runner.run(root, lambda _: None, probe_fn=failed)
                status(root, args.package_sha256, "failed")
            finally:
                if browser is not None:
                    browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
