#!/usr/bin/python3
"""Refresh the validated, read-only branch projection atomically."""
import argparse
import json
import os
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from hxy_shelf_contract import FORMAT_V2, MAX_BYTES, SHANGHAI, timestamp, validate_snapshot

STATE=Path("/var/lib/hxy-manager-shelf")
CONFIG=Path("/etc/hxy-manager-shelf")


def _last_valid(target):
    try:
        if not target.is_file() or target.stat().st_size > MAX_BYTES:
            return None
        return validate_snapshot(json.loads(target.read_bytes()))
    except (OSError, ValueError, TypeError, OverflowError, RecursionError):
        return None


def already_refreshed_today(target, now):
    snapshot = _last_valid(target)
    if snapshot is None or snapshot["format"] != FORMAT_V2:
        return False
    last = timestamp(snapshot["as_of"])
    return last <= now + timedelta(minutes=3) and last.astimezone(SHANGHAI).date() == now.astimezone(SHANGHAI).date()


def main(verify_only=False):
    os.umask(0o027)
    target = STATE / "shelf.json"
    if not verify_only and already_refreshed_today(target, datetime.now(timezone.utc)):
        print("Today already has a validated shelf snapshot")
        return
    with tempfile.NamedTemporaryFile(dir=STATE,prefix=".incoming-",delete=False) as dest:
        temp=Path(dest.name)
    try:
        argv=["/usr/bin/ssh","-F","/dev/null","-T","-o","BatchMode=yes","-o","IdentitiesOnly=yes","-o","StrictHostKeyChecking=yes",
              "-o","UserKnownHostsFile="+str(CONFIG/"known_hosts"),"-o","GlobalKnownHostsFile=/dev/null","-o","ConnectTimeout=8",
              "-o","ServerAliveInterval=10","-o","ServerAliveCountMax=2","-o","PasswordAuthentication=no",
              "-i",str(CONFIG/"id_ed25519"),"hxy-shelf-feed@118.89.147.36","read-shelf-v2"]
        with temp.open("wb") as out:
            subprocess.run(argv,stdout=out,check=True,timeout=85)
            out.flush();os.fsync(out.fileno())
        if temp.stat().st_size>MAX_BYTES:raise ValueError("Projection too large")
        data=validate_snapshot(json.loads(temp.read_bytes()))
        if data["format"] != FORMAT_V2:
            raise ValueError("A complete v2 snapshot is required")
        observed=timestamp(data["as_of"])
        if not timedelta(minutes=-3)<=datetime.now(timezone.utc)-observed<=timedelta(minutes=5):
            raise ValueError("Source time out of range")
        previous = _last_valid(target)
        if previous is not None and timestamp(previous["as_of"])>observed:
            raise ValueError("Older snapshot rejected")
        if verify_only:
            counts = {branch["source_code"]: len(branch["warehouse_returns"]) for branch in data["stores"].values()}
            print(json.dumps({"format": data["format"], "as_of": data["as_of"], "warehouse_return_counts": counts}))
            return
        temp.chmod(0o640);os.replace(temp,target)
        print("Supply projection refreshed",len(data["products"]),"products,",len(data["stores"]),"branches")
    finally:
        temp.unlink(missing_ok=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-only", action="store_true", help="Check the official feed without replacing the shelf")
    main(parser.parse_args().verify_only)
