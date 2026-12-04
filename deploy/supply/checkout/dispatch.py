#!/usr/bin/python3
"""Forward one checkout message using its separately restricted, branch-bound SSH key."""
import json
from pathlib import Path
import subprocess
import sys

CONFIG = Path("/etc/hxy-diy-purchase")
STORES = {"KH-001": "ziwei", "KH-002": "huafu"}


def forward(raw, config=CONFIG, user="hxy-purchase-gateway", port=22):
    if not raw or len(raw) > 65536:
        raise ValueError("request size")
    record = json.loads(raw)
    key = STORES[record["store_code"]]
    if record["action"] not in {"preview", "confirm", "lookup", "order_lookup", "receive"}:
        raise ValueError("request action")
    host = (config / "source-host").read_text().strip()
    cmd = ["/usr/bin/ssh", "-p", str(port), "-F", "/dev/null", "-T", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
           "-o", "StrictHostKeyChecking=yes", "-o", "GlobalKnownHostsFile=/dev/null",
           "-o", "UserKnownHostsFile=" + str(config / "known_hosts"), "-o", "ConnectTimeout=5",
           "-o", "PasswordAuthentication=no", "-i", str(config / key), user + "@" + host, "hxy-diy-purchase-v1"]
    result = subprocess.run(cmd, input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30, check=True)
    if len(result.stdout) > 512 * 1024:
        raise ValueError("reply size")
    reply = json.loads(result.stdout)
    return json.dumps(reply).encode()


if __name__ == "__main__":
    try:
        sys.stdout.buffer.write(forward(sys.stdin.buffer.read(65537)))
    except (KeyError, OSError, ValueError, subprocess.SubprocessError):
        sys.stdout.buffer.write(b'{"status":503,"data":{"error":"Supply unavailable"}}')
