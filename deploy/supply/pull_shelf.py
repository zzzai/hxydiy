#!/usr/bin/python3
"""Refresh the validated, read-only branch projection atomically."""
import json
import os
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from hxy_shelf_contract import MAX_BYTES, SHANGHAI, timestamp, validate_snapshot

STATE=Path("/var/lib/hxy-manager-shelf")
CONFIG=Path("/etc/hxy-manager-shelf")


def already_refreshed_today(target, now):
    if not target.is_file():
        return False
    try:
        if target.stat().st_size > MAX_BYTES:
            return False
        last = timestamp(validate_snapshot(json.loads(target.read_bytes()))["as_of"])
    except (OSError, ValueError, TypeError, OverflowError, RecursionError):
        return False
    return last <= now + timedelta(minutes=3) and last.astimezone(SHANGHAI).date() == now.astimezone(SHANGHAI).date()


def main():
    os.umask(0o027)
    target = STATE / "shelf.json"
    if already_refreshed_today(target, datetime.now(timezone.utc)):
        print("Today already has a validated shelf snapshot")
        return
    with tempfile.NamedTemporaryFile(dir=STATE,prefix=".incoming-",delete=False) as dest:
        temp=Path(dest.name)
    try:
        argv=["/usr/bin/ssh","-F","/dev/null","-T","-o","BatchMode=yes","-o","IdentitiesOnly=yes","-o","StrictHostKeyChecking=yes",
              "-o","UserKnownHostsFile="+str(CONFIG/"known_hosts"),"-o","GlobalKnownHostsFile=/dev/null","-o","ConnectTimeout=8",
              "-o","ServerAliveInterval=10","-o","ServerAliveCountMax=2","-o","PasswordAuthentication=no",
              "-i",str(CONFIG/"id_ed25519"),"hxy-shelf-feed@118.89.147.36","read-shelf-v1"]
        with temp.open("wb") as out:
            subprocess.run(argv,stdout=out,check=True,timeout=85)
            out.flush();os.fsync(out.fileno())
        if temp.stat().st_size>MAX_BYTES:raise ValueError("Projection too large")
        data=validate_snapshot(json.loads(temp.read_bytes()))
        observed=timestamp(data["as_of"])
        if not timedelta(minutes=-3)<=datetime.now(timezone.utc)-observed<=timedelta(minutes=5):
            raise ValueError("Source time out of range")
        if target.exists() and timestamp(json.loads(target.read_bytes())["as_of"])>observed:
            raise ValueError("Older snapshot rejected")
        temp.chmod(0o640);os.replace(temp,target)
        print("Supply projection refreshed",len(data["products"]),"products,",len(data["stores"]),"branches")
    finally:
        temp.unlink(missing_ok=True)


if __name__=="__main__":
    main()
