"""One server owner and one Shanghai scheduling slot, with a read-only acceptance gate."""
from datetime import datetime, time, timedelta, timezone
import argparse
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import subprocess
import sys
import uuid
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import native_batch as batch
from contracts import Stop, require
from runner import save, single_instance, utc

NATIVE = batch.AGENT / "native"
SOURCE = Path("/var/lib/hxy-zhb-source")
TZ = ZoneInfo("Asia/Shanghai")


def scheduling_slot(now):
    local = now.astimezone(TZ)
    day = local.date() if local.hour >= 2 else local.date() - timedelta(days=1)
    return day.isoformat()


def release_id():
    base = Path(__file__).resolve().parent.parent
    manifest = base / "release-sha256.json"
    files = json.loads(manifest.read_bytes())
    for name, expected in files.items():
        path = base / name
        require(path.resolve().is_relative_to(base) and not path.is_symlink() and batch.sha(path) == expected,
                "collector_release_integrity_failed")
    for unit in ("hxy-zhb-source@.service", "hxy-zhb-shadow.service", "hxy-zhb-sync.service", "hxy-zhb-sync.timer"):
        require(batch.sha(Path("/etc/systemd/system") / unit) == files["linux/" + unit], "systemd_unit_changed")
    return batch.sha(manifest)


def read(path):
    return json.loads(path.read_bytes())


def handoff(owner_file, release):
    require(owner_file.is_file(), "server_not_owner")
    owner = read(owner_file)
    require(owner.get("owner") == "hxy" and owner.get("release_sha256") == release
            and batch.ID.fullmatch(owner.get("acceptance_run", "")), "bad_cutover_receipt")
    result = NATIVE / "runs" / owner["acceptance_run"] / "accepted.json"
    require(batch.sha(result) == owner["acceptance_sha256"]
            and read(result).get("status") == "readonly_verified", "readonly_acceptance_missing")
    return owner


def fresh_run(mode):
    rid = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:8]
    root = NATIVE / "runs" / rid
    root.mkdir(mode=0o700, parents=True)
    save(root / "request.json", {"mode": mode, "run_id": rid, "started_at": utc()})
    return rid, root


def collect(rid, root):
    require(read(batch.AGENT / "server-state.json").get("blocked") is False, "existing_importer_latched")
    batch.verify_runtime()
    known = batch.index()
    save(root / "index.json", known)
    source_user = pwd.getpwnam("hxy-zhb-source")
    source = SOURCE / rid
    source.mkdir(mode=0o700)
    shutil.copyfile(root / "index.json", source / "index.json")
    os.chown(source / "index.json", source_user.pw_uid, source_user.pw_gid)
    os.chown(source, source_user.pw_uid, source_user.pw_gid)
    unit = "hxy-zhb-source@" + rid + ".service"
    result = subprocess.run(["systemctl", "start", unit], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, timeout=6100)
    # The oneshot service has exited; retain its exact evidence outside the browser user's reach.
    os.chown(source, 0, 0, follow_symlinks=False)
    source.chmod(0o700)
    if result.returncode != 0:
        try:
            failure = json.loads(batch.source_bytes(source, "source-failure.json"))
            if all(re.fullmatch(r"[a-z0-9_]{1,100}", failure.get(k, "")) for k in ("phase", "code")):
                save(root / "source-failure.json", {k: failure[k] for k in ("phase", "code")})
        except (OSError, ValueError, TypeError):
            pass
        raise Stop("source_collection_failed")
    cards = batch.freeze(source, root, known)
    finance = batch.preview(root, rid)
    return cards, finance


def execute(mode):
    require(os.geteuid() == 0, "server_coordinator_required")
    NATIVE.mkdir(mode=0o700, exist_ok=True)
    with single_instance(NATIVE, "coordinator.lock") as owned:
        if not owned:
            return {"status": "already_running", "business_writes": 0}
        release = release_id()
        slot = scheduling_slot(datetime.now(timezone.utc))
        owner_file = NATIVE / "owner.json"
        pending = NATIVE / "pending.json"
        if mode == "scheduled":
            owner = handoff(owner_file, release)
            if pending.exists():
                raise Stop("unresolved_exact_run")
            if slot < owner["first_slot"] or (NATIVE / "slots" / slot).exists():
                return {"status": "slot_already_handled", "business_writes": 0}
        elif owner_file.exists():
            raise Stop("already_cut_over")
        rid, root = fresh_run(mode)
        if mode == "scheduled":
            save(pending, {"run_id": rid, "slot": slot, "started_at": utc()})
        try:
            cards, finance = collect(rid, root)
            result = {"status": "readonly_verified", "run_id": rid, "login": "authenticated",
                      "scope": batch.SCOPE, "cards": cards, "finance": finance, "model_calls": 0,
                      "business_writes": 0, "release_sha256": release, "completed_at": utc()}
            save(root / "accepted.json", result)
            if mode == "readonly":
                save(NATIVE / "last-shadow.json", result)
            if mode == "scheduled":
                outcome = batch.submit(root, rid, cards)
                result = {"status": "completed_and_verified", "run_id": rid, "slot": slot, **outcome}
                save(root / "result.json", result)
                (NATIVE / "slots").mkdir(mode=0o700, exist_ok=True)
                save(NATIVE / "slots" / slot, result)
                pending.unlink()
            return result
        except Exception as exc:
            code = str(exc) if isinstance(exc, Stop) and re.fullmatch(r"[a-z0-9_]{1,100}", str(exc)) else "native_sync_failed"
            report = {"status": "blocked", "mode": mode, "run_id": rid, "code": code, "observed_at": utc()}
            if mode == "readonly":
                report["business_writes"] = 0
            save(root / "failure.json", report)
            save(NATIVE / "last-failure.json", report)
            raise Stop(code) from None


def pre_cutover(rid):
    require(batch.ID.fullmatch(rid) is not None, "invalid_run")
    evidence = NATIVE / "runs" / rid / "accepted.json"
    receipt = read(evidence)
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(receipt["completed_at"])).total_seconds()
    release = release_id()
    require(0 <= age <= 7200 and receipt.get("business_writes") == 0
            and receipt.get("status") == "readonly_verified" and receipt.get("scope") == batch.SCOPE
            and receipt.get("release_sha256") == release, "recent_readonly_acceptance_required")
    finance = receipt["finance"]
    owners = finance["ownership"]
    cards = receipt["cards"]
    require(receipt.get("login") == "authenticated" and receipt.get("model_calls") == 0
            and finance.get("database_read_only") is True and finance.get("business_writes") == 0
            and re.fullmatch(r"[0-9a-f]{64}", finance.get("manifest_sha256", ""))
            and re.fullmatch(r"[0-9a-f]{64}", cards.get("source_keyset_sha256", ""))
            and cards["source_cards"] > 0 and owners["pending_new_cards"] == cards["new_cards"]
            and owners["matched_existing_cards"] + owners["pending_new_cards"] == cards["source_cards"],
            "source_and_ownership_acceptance_incomplete")
    return evidence, release


def activate(rid, windows_receipt):
    require(batch.ID.fullmatch(rid) is not None, "invalid_run")
    with single_instance(NATIVE, "coordinator.lock") as free:
        require(free and not (NATIVE / "pending.json").exists(), "operation_in_progress")
        target = NATIVE / "owner.json"
        require(not target.exists(), "owner_already_recorded")
        evidence, release = pre_cutover(rid)
        win = read(windows_receipt)
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(win["checked_at"])).total_seconds()
        require(0 <= age <= 300 and win.get("name") == "HXY-MemberSync-Controlled"
                and win.get("disabled") is True and win.get("idle") is True
                and win.get("blocked") is False, "windows_handoff_unproven")
        require(read(batch.AGENT / "server-state.json").get("blocked") is False, "existing_importer_latched")
        local = datetime.now(TZ)
        first = local.date() if local.time() < time(2) else local.date() + timedelta(days=1)
        save(NATIVE / "windows-disabled.json", win)
        value = {"owner": "hxy", "release_sha256": release, "first_slot": first.isoformat(),
                 "acceptance_run": rid, "acceptance_sha256": batch.sha(evidence), "changed_at": utc()}
        save(target, value)
        return value


def timer_status():
    owner = handoff(NATIVE / "owner.json", release_id())
    properties = batch.checked(["systemctl", "show", "hxy-zhb-sync.timer",
        "-p", "ActiveState", "-p", "UnitFileState", "-p", "NextElapseUSecRealtime"], timeout=15).decode().splitlines()
    state = dict(line.split("=", 1) for line in properties)
    require(state["ActiveState"] == "active" and state["UnitFileState"] == "enabled", "timer_not_enabled")
    stamp = int(batch.checked(["date", "--date=" + state["NextElapseUSecRealtime"], "+%s"], timeout=10))
    next_fire = datetime.fromtimestamp(stamp, TZ)
    now = datetime.now(TZ)
    expected = datetime.combine(now.date(), time(2), TZ)
    if expected <= now:
        expected += timedelta(days=1)
    require(next_fire == expected, "next_0200_not_verified")
    return {"status": "server_timer_verified", "owner": owner["owner"], "next_fire": next_fire.isoformat()}


def inbox():
    result = {"receipts": [], "failure": None}
    if (NATIVE / "last-failure.json").is_file():
        failure = read(NATIVE / "last-failure.json")
        if failure.get("mode") == "scheduled":
            result["failure"] = {k: failure[k] for k in ("run_id", "code", "observed_at")}
    for folder in sorted((NATIVE / "runs").glob("*")):
        if not batch.ID.fullmatch(folder.name) or not (folder / "request.json").is_file():
            continue
        if read(folder / "request.json")["mode"] != "scheduled":
            continue
        archives = []
        if (folder / "membership-result.json").is_file() and read(folder / "membership-result.json")["status"] == "completed_and_verified":
            archives.append("cards")
        if (folder / "finance-result.json").is_file():
            archives.append("finance")
        if archives:
            result["receipts"].append({"run_id": folder.name, "archives": archives})
    return result


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("readonly", "scheduled", "activate", "check", "inbox", "timer-status"))
    parser.add_argument("--accepted-run")
    parser.add_argument("--windows-receipt", type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "inbox":
            outcome = inbox()
        elif args.mode == "timer-status":
            outcome = timer_status()
        elif args.mode == "check":
            pre_cutover(args.accepted_run)
            require(not (NATIVE / "owner.json").exists() and not (NATIVE / "pending.json").exists(), "cutover_in_progress")
            for command, state in (("is-enabled", "disabled"), ("is-active", "inactive")):
                status = subprocess.run(["systemctl", command, "hxy-zhb-sync.timer"], capture_output=True, text=True)
                require(status.stdout.strip() == state, "timer_not_in_standby")
            outcome = {"status": "ready_for_handoff"}
        elif args.mode == "activate":
            outcome = activate(args.accepted_run, args.windows_receipt)
        else:
            outcome = execute(args.mode)
        print(json.dumps(outcome, sort_keys=True))
    except Exception as error:
        code = str(error) if isinstance(error, Stop) and re.fullmatch(r"[a-z0-9_]{1,100}", str(error)) else "native_coordinator_failed"
        print(json.dumps({"status": "blocked", "code": code}))
        sys.exit(2)
