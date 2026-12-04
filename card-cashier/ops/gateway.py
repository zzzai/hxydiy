"""Install the /card/ paths in the existing apex TLS virtual host with a checked backup."""

import argparse
import fcntl
import hashlib
import ipaddress
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.request import urlopen

TARGET = Path("/root/hetang-yuese-investment/nginx-proxy.conf")
CONTAINER = "hetang-nginx"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def build(config, gateway):
    address = ipaddress.IPv4Address(gateway)
    if not address.is_private or address.is_loopback:
        raise ValueError("Use the private Nginx network gateway")
    blocks = [m for m in re.finditer(r"(?ms)^server\s*\{.*?^\}", config)
              if re.search(r"(?m)^\s*server_name\s+hexiaoyue\.com\s", m[0])
              and re.search(r"(?m)^\s*listen\s+443\s", m[0])]
    if len(blocks) != 1:
        raise ValueError("A unique apex TLS server is required")
    block = blocks[0]
    if re.search(r"location\s+(?:(?:=|\^~)\s+)?/card(?:/|\s|\{)", block[0]):
        raise ValueError("The cashier path is already configured; inspect it before changing")
    anchor = re.search(r"(?m)^    location / \{\n\s*proxy_pass http://frontend;", block[0])
    if not anchor:
        raise ValueError("Expected apex frontend fallback not found")
    location = f"""    location = /card {{ return 302 https://hexiaoyue.com/card/; }}
    location ^~ /card/ {{
        if ($host != hexiaoyue.com) {{ return 302 https://hexiaoyue.com$request_uri; }}
        proxy_pass http://{address}:18436;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        client_max_body_size 16k;
        proxy_read_timeout 40s;
    }}

"""
    start = block.start() + anchor.start()
    return config[:start] + location + config[start:]


def nginx(*args):
    call = subprocess.run(["docker", "exec", CONTAINER, "nginx", *args], capture_output=True)
    if call.returncode:
        raise RuntimeError(call.stderr.decode(errors="replace")[-1500:])


def install(expected, gateway, output):
    with TARGET.open("r+b") as live:
        fcntl.flock(live, fcntl.LOCK_EX)
        original = live.read()
        if sha(original) != expected:
            raise ValueError("The shared gateway changed since inspection")
        cfg = build(original.decode(), gateway).encode()
        backup = output / ("apex-before-" + expected[:16] + ".conf")
        with backup.open("xb") as f:
            f.write(original)
        def save(data):
            live.seek(0)
            live.write(data)
            live.truncate()
            live.flush()
            os.fsync(live.fileno())
        # The proxy bind-mounts this file, so preserve its inode.
        try:
            save(cfg)
            nginx("-t")
            nginx("-s", "reload")
            for attempt in range(6):
                try:
                    import json
                    with urlopen("https://hexiaoyue.com/card/health", timeout=5) as response:
                        if json.load(response) == {"service": "hetang-card-cashier", "status": "ok"}:
                            break
                except Exception:
                    pass
                time.sleep(1)
            else:
                raise RuntimeError("New public route did not pass its health check")
        except BaseException:
            if sha(TARGET.read_bytes()) == sha(cfg):
                save(original)
                nginx("-t")
                nginx("-s", "reload")
            raise
        return sha(cfg)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--expected", required=True)
    parser.add_argument("--gateway", required=True)
    parser.add_argument("--backup-dir", required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    print(install(args.expected, args.gateway, args.backup_dir))
