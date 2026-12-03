"""Receive a newly entered store credential on stdin and seal it on the collection host."""
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

NAME = "hxy-zhb-login"
DEST = Path("/etc/credstore.encrypted") / (NAME + ".cred")


def enroll(raw, target=DEST):
    value = json.loads(raw)
    if (not isinstance(value, dict)
            or set(value) != {"schema", "origin", "tenant_id", "shop_id", "account", "password"}
            or type(value["schema"]) is not int or value["schema"] != 1
            or (value["origin"], value["tenant_id"], value["shop_id"]) !=
               ("https://gray.aizhb.net", 1581452, 1581453)
            or not isinstance(value["account"], str) or not 0 < len(value["account"]) <= 256
            or not isinstance(value["password"], str) or not 0 < len(value["password"]) <= 4096):
        raise ValueError("invalid input")
    sealed = subprocess.run(["/usr/bin/systemd-creds", "encrypt", "--with-key=host",
                             "--name=" + NAME, "-", "-"], input=raw, capture_output=True,
                            timeout=20, check=True).stdout
    if not sealed:
        raise ValueError("empty envelope")
    fd, temporary = tempfile.mkstemp(dir=target.parent, prefix=".hxy-zhb-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(sealed)
            stream.flush()
            os.fsync(stream.fileno())
        # First enrollment only. Replacing a credential requires explicit operator action.
        os.link(temporary, target)
        sync_directory(target.parent)
    finally:
        os.unlink(temporary)


def reenroll(raw, run_id, *, native=Path("/root/hxy-diy-private-operations/member-sync-agent/native"),
             state=Path("/var/lib/hxy-zhb-source/login/login-state.json"), target=DEST):
    """An operator may replace the credential after one exact pre-cutover login failure."""
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}", run_id):
        raise ValueError("invalid run")
    directory = native / "runs" / run_id
    with (native / "coordinator.lock").open("r+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if any((native / name).exists() for name in ("owner.json", "pending.json")):
            raise ValueError("active or unresolved ownership")
        failure = json.loads((directory / "failure.json").read_bytes())
        source = json.loads((directory / "source-failure.json").read_bytes())
        request = json.loads((directory / "request.json").read_bytes())
        if (failure != json.loads((native / "last-failure.json").read_bytes())
                or failure.get("run_id") != run_id or failure.get("mode") != "readonly"
                or failure.get("status") != "blocked" or failure.get("code") != "source_collection_failed"
                or failure.get("business_writes") != 0 or request.get("run_id") != run_id
                or request.get("mode") != "readonly" or source.get("phase") != "login"
                or source.get("code") not in ("source_login_tenant_unproven", "source_login_credentials_rejected")):
            raise ValueError("failed read-only login required")
        owner = state.parent.lstat()
        if not stat.S_ISDIR(owner.st_mode):
            raise ValueError("invalid login directory")
        fd = os.open(state, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            meta = os.fstat(stream.fileno())
            if (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or meta.st_uid != owner.st_uid
                    or meta.st_size > 2048):
                raise ValueError("invalid login state")
            record = stream.read(2049)
        previous = json.loads(record)
        if (set(previous) != {"status", "blocked", "code", "stage", "updated_at"}
                or previous.get("blocked") is not True or previous.get("status") != "blocked"
                or previous.get("code") != source["code"] or previous.get("stage") != "verify_tenant"
                or not datetime.fromisoformat(request["started_at"]) <= datetime.fromisoformat(previous["updated_at"])
                <= datetime.fromisoformat(failure["observed_at"])):
            raise ValueError("login state does not match the failed request")
        if target.is_symlink() or not target.is_file():
            raise ValueError("existing enrollment required")
        archive = directory / "login-before-reenrollment.json"
        # Seal the freshly supplied input first. Invalid input leaves the active credential and latch untouched.
        with tempfile.TemporaryDirectory(dir=target.parent) as staging:
            replacement = Path(staging) / "new.cred"
            enroll(raw, replacement)
            if not archive.exists():
                with archive.open("xb") as stream:
                    stream.write(record)
                    stream.flush()
                    os.fsync(stream.fileno())
            elif archive.read_bytes() != record:
                raise ValueError("different archived login state")
            os.replace(replacement, target)
            sync_directory(target.parent)
        # The service account owns its state. The locked coordinator cannot start another source run here.
        fd, name = tempfile.mkstemp(dir=state.parent, prefix=".enrolled-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                os.fchown(stream.fileno(), owner.st_uid, owner.st_gid)
                json.dump(dict(status="configured", blocked=False, after_readonly_run=run_id,
                               updated_at=datetime.now(timezone.utc).isoformat()), stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, state)
            sync_directory(state.parent)
        finally:
            Path(name).unlink(missing_ok=True)


def sync_directory(path):
    directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def wait_for_enrollment():
    # Subscribe before checking existence, so registration during setup cannot be lost.
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    fd = libc.inotify_init1(os.O_CLOEXEC)
    if fd < 0:
        raise OSError(ctypes.get_errno(), "inotify unavailable")
    try:
        if libc.inotify_add_watch(fd, os.fsencode(DEST.parent), 0x100 | 0x80) < 0:
            raise OSError(ctypes.get_errno(), "credential directory watch unavailable")
        while not DEST.is_file():
            os.read(fd, 65536)
    finally:
        os.close(fd)


if __name__ == "__main__":
    if sys.argv[1:] == ["--wait"]:
        wait_for_enrollment()
        sys.exit(0)
    replacing = len(sys.argv) == 3 and sys.argv[1] == "--replace-after"
    if len(sys.argv) != 1 and not replacing:
        sys.exit(2)
    try:
        payload = sys.stdin.buffer.read(65537)
        if len(payload) > 65536 or os.geteuid() != 0:
            raise ValueError("invalid enrollment")
        if replacing:
            reenroll(payload, sys.argv[2])
        else:
            enroll(payload)
    except Exception:
        print("credential_not_installed", file=sys.stderr)
        sys.exit(1)
    print("credential_installed")
