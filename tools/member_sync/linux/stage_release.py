"""Install one immutable source-collector release; scheduling is activated separately."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

BASE = Path("/opt/hxy-zhb-collector")
LOCAL = Path(__file__).resolve().parent
SOURCE_FILES = ("runner.py", "collector.py", "contracts.py", "source_login.py", "source_credentials.py",
                "session.py", "financial_ui.py", "financial_collector.py", "financial_contracts.py",
                "ledger_collector.py", "payment_collector.py", "finance_schedule.py", "probe_existing.py",
                "notify.ps1", "check-private-root.ps1")
NATIVE_FILES = ("source_worker.py", "coordinator.py", "native_batch.py", "preview_worker.py", "receive_windows.py",
                "hxy-zhb-source@.service", "hxy-zhb-shadow.service", "hxy-zhb-sync.service", "hxy-zhb-sync.timer")


def install():
    if os.getuid() != 0 or (Path("/root/hxy-diy-private-operations/member-sync-agent/native") / "owner.json").exists():
        raise ValueError("initial pre-cutover staging only")
    releases = BASE / "releases"
    releases.mkdir(mode=0o755, exist_ok=True)
    paths = {p: LOCAL.parent / p for p in SOURCE_FILES}
    paths.update({"linux/" + p: LOCAL / p for p in NATIVE_FILES})
    members = {p: hashlib.sha256(source.read_bytes()).hexdigest() for p, source in paths.items()}
    manifest = (json.dumps(members, sort_keys=True, indent=2) + "\n").encode()
    version = hashlib.sha256(manifest).hexdigest()
    destination = releases / version
    if not destination.exists():
        with tempfile.TemporaryDirectory(dir=releases) as temporary:
            new = Path(temporary) / "release"
            (new / "linux").mkdir(parents=True)
            for name, source in paths.items():
                shutil.copyfile(source, new / name)
                (new / name).chmod(0o644)
            (new / "release-sha256.json").write_bytes(manifest)
            (new / "release-sha256.json").chmod(0o644)
            (new / "linux").chmod(0o755)
            new.chmod(0o755)
            new.rename(destination)
    else:
        if (destination / "release-sha256.json").read_bytes() != manifest or any(
                hashlib.sha256((destination / n).read_bytes()).hexdigest() != h for n, h in members.items()):
            raise ValueError("installed release integrity failed")
    with tempfile.TemporaryDirectory(dir=BASE) as tmp:
        pointer = Path(tmp) / "current"
        pointer.symlink_to(destination)
        pointer.replace(BASE / "current")
    print(version)


if __name__ == "__main__":
    install()
