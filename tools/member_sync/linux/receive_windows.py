"""Receive exact server receipts and surface new failures when the operator PC is online."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile

ID = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}")
OPTIONS = ["-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=10"]
REMOTE = "/root/hxy-diy-private-operations"


def run(args, timeout):
    return subprocess.run(args, check=True, capture_output=True, timeout=timeout,
                          creationflags=subprocess.CREATE_NO_WINDOW).stdout


def receive(root, rid, kind):
    if not ID.fullmatch(rid) or kind not in ("cards", "finance"):
        raise ValueError("unrecognized receipt")
    target = root / rid / kind
    if target.is_dir():
        return
    remote = (REMOTE + "/member-sync-agent/batches/" + rid if kind == "cards" else
              REMOTE + "/member-history-" + rid[:8] + "/scheduled-" + rid)
    target.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temporary:
        incoming = Path(temporary) / "checked"
        incoming.mkdir()
        run(["scp", "-q", "-r", *OPTIONS, "hxy:" + remote + "/.", str(incoming)], 1800)
        inventory = json.loads((incoming / "receipt-sha256.json").read_bytes())
        if "PRODUCTION-RESULT.json" not in inventory:
            raise ValueError("receipt incomplete")
        for name, expected in inventory.items():
            relative = PurePosixPath(name)
            path = incoming / name
            if (relative.is_absolute() or ".." in relative.parts or "\\" in name or ":" in name
                    or not path.resolve().is_relative_to(incoming) or path.is_symlink()):
                raise ValueError("unsafe receipt")
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError("receipt hash mismatch")
        incoming.rename(target)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    root = args.root.resolve(strict=True)
    shell = ["powershell.exe", "-NoProfile", "-NonInteractive", "-File"]
    run(shell + [str(here / "check-private-root.ps1"), "-PrivateRoot", str(root)], 30)
    receipts = root / "server-receipts"
    receipts.mkdir(exist_ok=True)
    inbox = json.loads(run(["ssh", "-T", *OPTIONS, "hxy", "cd /opt/hxy-zhb-collector/current && "
                           "/usr/bin/python3 -I -B linux/coordinator.py inbox"], 30))
    failure = inbox.get("failure")
    if failure:
        rid = failure.get("run_id", "")
        if not ID.fullmatch(rid) or not re.fullmatch(r"[a-z0-9_]+", failure.get("code", "")):
            raise ValueError("invalid alert")
        report = receipts / ("alert-" + rid + ".json")
        notified = receipts / ("notified-" + rid)
        if not notified.exists():
            report.write_text(json.dumps(failure), encoding="utf-8")
            run(shell + [str(here / "notify.ps1"), "-ReportPath", str(report)], 25)
            notified.touch()
    for item in inbox["receipts"]:
        for kind in item["archives"]:
            receive(receipts, item["run_id"], kind)


if __name__ == "__main__":
    main()
