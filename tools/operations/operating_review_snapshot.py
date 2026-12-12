"""Capture one daily, host-local, aggregate-only pilot receipt."""
import json
import os
import subprocess
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

LOCAL = ZoneInfo("Asia/Shanghai")


def archive(directory, value, today):
    if value.get("version") != 1 or not isinstance(value.get("stores"), list):
        raise ValueError("Invalid operating review")
    observed = datetime.fromisoformat(value["as_of"]).astimezone(LOCAL)
    if observed.date() != today:
        raise ValueError("Snapshot is not from today")
    if observed.hour < 10:
        return False
    target = directory / (today.isoformat() + ".json")
    with NamedTemporaryFile(dir=directory, mode="w", encoding="utf-8") as temp:
        json.dump(value, temp, ensure_ascii=False, separators=(",", ":"))
        temp.flush()
        os.fsync(temp.fileno())
        try:
            os.link(temp.name, target)
        except FileExistsError:
            return False
    return True


def main():
    directory = Path(os.environ["STATE_DIRECTORY"])
    output = subprocess.check_output([
        "/usr/bin/docker", "exec", "-e", "PYTHONDONTWRITEBYTECODE=1",
        "hxy-diy-api", "python", "-m", "scripts.operating_review_daily",
    ], timeout=45)
    result = json.loads(output)
    saved = archive(directory, result, datetime.now(LOCAL).date())
    print("saved" if saved else "skipped", len(result["stores"]), "stores")


if __name__ == "__main__":
    main()
