#!/usr/bin/env python3
"""Prepare dedicated branch keys or install the local socket dispatcher from a prepared key folder."""
import argparse
import ipaddress
import os
from pathlib import Path
import pwd
import shutil
import subprocess


def run(*args):
    subprocess.run(args, check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["prepare", "activate", "disable"])
    parser.add_argument("--keys", required=True, type=Path)
    parser.add_argument("--source-host")
    parser.add_argument("--verified-host-public-key", type=Path)
    args = parser.parse_args()
    folder = args.keys.resolve()
    if args.action == "disable":
        run("systemctl", "disable", "--now", "hxy-diy-purchase.socket")
        return
    if args.action == "prepare":
        if not args.source_host or not args.verified_host_public_key:
            raise SystemExit("A source address and the independently verified source public host key are required")
        host = str(ipaddress.ip_address(args.source_host))
        key = args.verified_host_public_key.read_text().split()
        if len(key) < 2 or key[0] != "ssh-ed25519":
            raise SystemExit("Expected an independently verified ed25519 host public key")
        os.umask(0o077)
        folder.mkdir(parents=True, exist_ok=False)
        (folder / "known_hosts").write_text(host + " " + " ".join(key[:2]) + "\n")
        (folder / "source-host").write_text(host + "\n")
        for name in ("ziwei", "huafu"):
            run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "hxy-diy-purchase-" + name, "-f", str(folder / name))
        print("Only ziwei.pub and huafu.pub are transferred to the supplier")
        return
    if os.getuid() != 0 or folder.stat().st_mode & 0o077:
        raise SystemExit("Activation requires root and privately held prepared keys")
    try:
        user = pwd.getpwnam("hxy-purchase-dispatch")
    except KeyError:
        run("useradd", "--system", "--no-create-home", "--shell", "/usr/sbin/nologin", "hxy-purchase-dispatch")
        user = pwd.getpwnam("hxy-purchase-dispatch")
    if user.pw_shell != "/usr/sbin/nologin":
        raise SystemExit("Unexpected dispatch user")
    config = Path("/etc/hxy-diy-purchase")
    config.mkdir(mode=0o750, exist_ok=True)
    os.chown(config, 0, user.pw_gid)
    config.chmod(0o750)
    for file in ("known_hosts", "source-host", "ziwei", "huafu"):
        path = config / file
        if path.exists() and path.read_bytes() != (folder / file).read_bytes():
            raise SystemExit("Refusing to replace an existing checkout credential")
        if not path.exists():
            with path.open("xb") as output:
                os.chmod(path, 0o600)
                output.write((folder / file).read_bytes())
        os.chown(path, user.pw_uid, user.pw_gid)
    bundle = Path(__file__).resolve().parent
    install = Path("/usr/local/lib/hxy-diy-purchase")
    install.mkdir(parents=True, exist_ok=True)
    shutil.copy2(bundle / "dispatch.py", install / "dispatch.py")
    for file in ("hxy-diy-purchase.socket", "hxy-diy-purchase@.service"):
        shutil.copy2(bundle / file, Path("/etc/systemd/system") / file)
    run("systemctl", "daemon-reload")
    run("systemctl", "enable", "--now", "hxy-diy-purchase.socket")
    run("systemctl", "is-active", "hxy-diy-purchase.socket")


if __name__ == "__main__":
    main()
