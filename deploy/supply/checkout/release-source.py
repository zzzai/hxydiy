#!/usr/bin/env python3
"""Gate and activate the reviewed supplier build; rollback preserves business data."""
import argparse
import base64
import ctypes
import fcntl
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.request

from importlib.util import module_from_spec, spec_from_file_location

BUNDLE = Path(__file__).resolve().parent
APP = Path("/opt/hxydhjxc")
ROOT = Path("/opt/hxy-diy-purchase")
SERVICE = "hxydhjxc.service"


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def run(*args, **options):
    return subprocess.run(args, check=True, **options)


def atomic_file(path, data, mode=0o644, user=0, group=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name("." + path.name + "." + str(os.getpid()))
    with temp.open("xb") as output:
        output.write(data)
    os.chown(temp, user, group)
    os.chmod(temp, mode)
    os.replace(temp, path)


def verify_adapter_read_access(adapter, user):
    files = [adapter / name for name in ("package.json", "tsconfig.json", "source-cli.ts", "original.sha256")]
    files.extend(sorted((adapter / "src/lib").rglob("*.ts")))
    for path in files:
        if path.resolve(strict=True) != path or not path.is_file():
            raise RuntimeError("Unexpected staged adapter file")
        meta = path.stat()
        if meta.st_uid == 0 and meta.st_mode & 0o444 == 0o400:
            os.chown(path, -1, user.pw_gid)
            path.chmod((meta.st_mode & 0o777) | 0o040)
        run("sudo", "-n", "-u", user.pw_name, "--", "test", "-r", str(path))


def exchange(first, second):
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renameat2(-100, os.fsencode(first), -100, os.fsencode(second), 2) != 0:
        raise OSError(ctypes.get_errno(), "Atomic file exchange failed")


def health():
    for _ in range(40):
        try:
            with urllib.request.urlopen("http://127.0.0.1:3000/api/health", timeout=2) as response:
                if json.load(response)["ok"]:
                    return
        except OSError:
            pass
        time.sleep(.5)
    raise RuntimeError("Native service health failed")


def authkeys(keys, address):
    lines, seen = [], set()
    for code, key in (("KH-001", "ziwei.pub"), ("KH-002", "huafu.pub")):
        parts = (keys / key).read_text().strip().split()
        if len(parts) < 2 or parts[0] != "ssh-ed25519" or len(base64.b64decode(parts[1], validate=True)) != 51 or parts[1] in seen:
            raise RuntimeError("Need two distinct dedicated ed25519 keys")
        seen.add(parts[1])
        lines.append('restrict,from="' + str(ipaddress.ip_address(address)) +
                     '",command="/usr/local/libexec/hxy-diy-purchase-login ' + code + '" ssh-ed25519 ' + parts[1])
    return ("\n".join(lines) + "\n").encode()


def register_user():
    try:
        account = pwd.getpwnam("hxy-purchase-gateway")
    except KeyError:
        run("useradd", "--system", "--create-home", "--home-dir", "/var/lib/hxy-purchase-gateway", "--shell", "/bin/sh", "hxy-purchase-gateway")
        account = pwd.getpwnam("hxy-purchase-gateway")
    if account.pw_dir != "/var/lib/hxy-purchase-gateway":
        raise RuntimeError("Unexpected gateway account")
    # Dedicated authorized_keys stays root-controlled.
    os.chown(account.pw_dir, 0, 0)
    os.chmod(account.pw_dir, 0o755)
    sshdir = Path(account.pw_dir) / ".ssh"
    sshdir.mkdir(mode=0o700, exist_ok=True)
    os.chown(sshdir, 0, 0)
    sshdir.chmod(0o755)
    return sshdir / "authorized_keys"


def schema_and_actors(db):
    helper = spec_from_file_location("checkout_restore", BUNDLE / "backup-check.py")
    module = module_from_spec(helper)
    helper.loader.exec_module(module)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        schema, data = module.fingerprint(db)
        if "DiyPurchaseReceipt" in data:
            raise RuntimeError("First cutover requires an inspected, absent receipt table")
        actors = {}
        for code, name in (("KH-001", "紫薇壹号店"), ("KH-002", "华富世家店")):
            rows = db.execute("""SELECT u.id FROM User u JOIN Store s ON s.id=u.storeId WHERE s.code=?
                AND s.name=? AND s.status='ACTIVE' AND u.status='ACTIVE' AND u.role='STORE'""", (code, name)).fetchall()
            if len(rows) != 1:
                raise RuntimeError("Store actor mapping is ambiguous or disabled")
            actors[code] = {"user_id": rows[0][0]}
        db.execute((BUNDLE / "receipt.sql").read_text())
        after_schema, after = module.fingerprint(db)
        if set(after) - set(data) != {"DiyPurchaseReceipt"} or after["DiyPurchaseReceipt"][0] or any(after.get(k) != v for k, v in data.items()) or [r for r in after_schema if r[2] != "DiyPurchaseReceipt"] != schema:
            raise RuntimeError("Existing source schema or data changed")
        return actors, {"original_tables": len(data), "original_rows": sum(v[0] for v in data.values()),
                        "old_fingerprints_identical": True, "new_receipts": 0}
    except BaseException:
        db.rollback()
        raise


def store_actors(db):
    actors = {}
    for code, name in (("KH-001", "紫薇壹号店"), ("KH-002", "华富世家店")):
        rows = db.execute("""SELECT u.id FROM User u JOIN Store s ON s.id=u.storeId WHERE s.code=?
            AND s.name=? AND s.status='ACTIVE' AND u.status='ACTIVE' AND u.role='STORE'""", (code, name)).fetchall()
        if len(rows) != 1:
            raise RuntimeError("Store actor mapping is ambiguous or disabled")
        actors[code] = {"user_id": rows[0][0]}
    return actors


def receipt_rows(path):
    with sqlite3.connect("file:" + str(path) + "?mode=ro", uri=True, timeout=10) as db:
        return db.execute("SELECT * FROM DiyPurchaseReceipt ORDER BY storeCode, requestId").fetchall()


def replace_symlink(path, target):
    temp = path.with_name("." + path.name + "." + str(os.getpid()))
    if temp.exists() or temp.is_symlink():
        temp.unlink()
    os.symlink(os.fspath(target), temp)
    os.replace(temp, path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["inspect", "activate", "update", "rollback"])
    parser.add_argument("--stage", required=True, type=Path)
    parser.add_argument("--prepared-sha", required=True)
    parser.add_argument("--keys", type=Path)
    parser.add_argument("--from-address")
    args = parser.parse_args()
    stage = args.stage.resolve(strict=True)
    if stage.parent != ROOT / "staging" or not re.fullmatch(r"purchase-release-[a-zA-Z0-9_-]+", stage.name):
        raise SystemExit("Unknown release location")
    prepared = stage / "prepared.json"
    if sha(prepared) != args.prepared_sha:
        raise SystemExit("Prepared evidence changed")
    record = json.loads(prepared.read_text())
    if sha(stage / "staged.sha256") != record["prepared_manifest"] or sha(stage / "original.sha256") != record["source_manifest"]:
        raise SystemExit("Release manifest changed")
    lock = (ROOT / "release.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    old_build = record["previous_native_build"]
    live_id = lambda: (APP / ".next/BUILD_ID").read_text().strip()
    pairs = [(APP / "src/lib/fulfillment.ts", stage / "native/src/lib/fulfillment.ts"),
             (APP / "prisma/schema.prisma", stage / "native/prisma/schema.prisma"), (APP / ".next", stage / "native/.next")]
    if args.action == "rollback":
        if live_id() != record["prepared_native_build"] or (stage / "native/.next/BUILD_ID").read_text().strip() != old_build:
            raise SystemExit("Refusing rollback from an unexpected build")
        updated = stage / "updated.json"
        if updated.is_file():
            previous = json.loads(updated.read_text())
            previous_adapter = Path(previous["previous_adapter"]).resolve(strict=True)
            pointer = ROOT / "current"
            if not pointer.is_symlink() or pointer.resolve(strict=True) != (stage / "adapter").resolve(strict=True):
                raise SystemExit("Current adapter is not this update")
            run("systemctl", "stop", SERVICE)
            for target, replacement in pairs:
                exchange(target, replacement)
            replace_symlink(pointer, previous_adapter)
            run("systemctl", "start", SERVICE); health()
            print("Restored previous build and adapter", old_build, previous_adapter)
            return
        keyfile = Path("/var/lib/hxy-purchase-gateway/.ssh/authorized_keys")
        if keyfile.exists():
            atomic_file(keyfile, b"")
        run("systemctl", "stop", SERVICE)
        # Leave the additive Prisma declaration and all order/receipt data in place.
        for i in (0, 2):
            exchange(*pairs[i])
        run("systemctl", "start", SERVICE); health()
        print("Restored previous native build", old_build)
        return
    if live_id() != old_build:
        raise SystemExit("Original native build moved")
    run("sha256sum", "--status", "-c", str(stage / "original.sha256"), cwd=APP)
    run("sha256sum", "--status", "-c", str(stage / "staged.sha256"), cwd=stage)
    health()
    if args.action == "inspect":
        print(json.dumps({"prepared_build": record["prepared_native_build"], "live_build": live_id(), "health": True}))
        return
    if args.action == "update":
        if os.getuid() != 0:
            raise SystemExit("Update requires root")
        current = ROOT / "current"
        if not current.is_symlink():
            raise SystemExit("No existing adapter to update")
        previous_adapter = current.resolve(strict=True)
        if previous_adapter.parent.parent != ROOT / "staging" or not previous_adapter.is_dir() or previous_adapter == (stage / "adapter").resolve(strict=True):
            raise SystemExit("Unexpected existing adapter pointer")
        keyfile = Path("/var/lib/hxy-purchase-gateway/.ssh/authorized_keys")
        if not keyfile.is_file():
            raise SystemExit("Gateway store keys are missing")
        key_lines = [line for line in keyfile.read_text().splitlines() if line.strip()]
        key_text = "\n".join(key_lines)
        if len(key_lines) != 2 or any(("hxy-diy-purchase-login " + code) not in key_text for code in ("KH-001", "KH-002")):
            raise SystemExit("Gateway store keys changed")
        actors_file = Path("/etc/hxy-diy-purchase/store-actors.json")
        if not actors_file.is_file():
            raise SystemExit("Store actor mapping is missing")
        with sqlite3.connect("file:" + str(APP / "prisma/dev.db") + "?mode=ro", uri=True, timeout=10) as db:
            if store_actors(db) != json.loads(actors_file.read_text()):
                raise SystemExit("Store actor mapping differs from live database")
        ubuntu = pwd.getpwnam("ubuntu")
        verify_adapter_read_access(stage / "adapter", ubuntu)
        backup = run("python3", str(BUNDLE / "backup-check.py"), "--database", str(APP / "prisma/dev.db"),
                     "--vault", "/var/backups/hxy-diy-purchase", "--receipt-sql", str(BUNDLE / "receipt.sql"),
                     "--expect-existing-receipt", capture_output=True, text=True).stdout.strip()
        switched, pointer_switched = [], False
        run("systemctl", "stop", SERVICE)
        try:
            before_receipts = receipt_rows(APP / "prisma/dev.db")
            for target, replacement in pairs:
                if replacement.is_file():
                    stat = target.stat()
                    os.chown(replacement, stat.st_uid, stat.st_gid)
                    os.chmod(replacement, stat.st_mode & 0o777)
                else:
                    run("chown", "-R", str(ubuntu.pw_uid) + ":" + str(ubuntu.pw_gid), str(replacement))
            for target, replacement in pairs:
                exchange(target, replacement)
                switched.append((target, replacement))
            replace_symlink(current, stage / "adapter")
            pointer_switched = True
            run("systemctl", "start", SERVICE); health()
            if live_id() != record["prepared_native_build"]:
                raise RuntimeError("Wrong native build after update")
            check = subprocess.run(["sudo", "-n", "-u", ubuntu.pw_name, "--", "sha256sum", "--status", "-c",
                                    str(ROOT / "current/original.sha256")], cwd=APP)
            if check.returncode != 0:
                raise RuntimeError("Gateway source checksum failed after update")
            if receipt_rows(APP / "prisma/dev.db") != before_receipts:
                raise RuntimeError("Receipt rows changed during update")
        except BaseException:
            run("systemctl", "stop", SERVICE)
            if pointer_switched:
                replace_symlink(current, previous_adapter)
            for target, replacement in reversed(switched):
                exchange(target, replacement)
            run("systemctl", "start", SERVICE); health()
            raise
        report = {"previous_build": old_build, "current_build": live_id(), "previous_adapter": str(previous_adapter),
                  "current_adapter": str(stage / "adapter"), "backup": backup, "receipt_rows_preserved": len(before_receipts),
                  "receipt_rows_sha256": hashlib.sha256(repr(before_receipts).encode()).hexdigest(),
                  "store_keys_preserved": 2, "store_actors_preserved": True, "gateway_source_check": "ok",
                  "native_health": True, "new_public_endpoint": False}
        path = stage / "updated.json"
        atomic_file(path, (json.dumps(report, indent=2) + "\n").encode(), 0o600)
        print(str(path), sha(path))
        return
    if not args.keys or not args.from_address or os.getuid() != 0:
        raise SystemExit("Activation requires root, two public keys and the approved DIY address")
    keys = authkeys(args.keys, args.from_address)
    ubuntu = pwd.getpwnam("ubuntu")
    verify_adapter_read_access(stage / "adapter", ubuntu)
    backup = run("python3", str(BUNDLE / "backup-check.py"), "--database", str(APP / "prisma/dev.db"),
                 "--vault", "/var/backups/hxy-diy-purchase", "--receipt-sql", str(BUNDLE / "receipt.sql"), capture_output=True, text=True).stdout.strip()
    keyfile = register_user()
    if keyfile.exists() and keyfile.read_bytes():
        raise SystemExit("Gateway already has active keys")
    for name in ("login", "source"):
        atomic_file(Path("/usr/local/libexec/hxy-diy-purchase-" + name), (BUNDLE / ("gateway-" + name + ".sh")).read_bytes(), 0o755)
    sudo = stage / "sudoers.check"
    sudo.write_text("hxy-purchase-gateway ALL=(ubuntu) NOPASSWD: /usr/local/libexec/hxy-diy-purchase-source KH-001, /usr/local/libexec/hxy-diy-purchase-source KH-002\n")
    run("visudo", "-cf", str(sudo))
    atomic_file(Path("/etc/sudoers.d/hxy-diy-purchase"), sudo.read_bytes(), 0o440)
    if (ROOT / "current").exists() or (ROOT / "current").is_symlink():
        raise SystemExit("Existing adapter requires an update plan")
    switched = []
    db = sqlite3.connect(APP / "prisma/dev.db", timeout=15)
    run("systemctl", "stop", SERVICE)
    try:
        actors, migration = schema_and_actors(db)
        atomic_file(Path("/etc/hxy-diy-purchase/store-actors.json"), json.dumps(actors).encode(), 0o640, 0, ubuntu.pw_gid)
        (ROOT / "current").symlink_to(stage / "adapter", target_is_directory=True)
        for target, replacement in pairs:
            if replacement.is_file():
                stat = target.stat()
                os.chown(replacement, stat.st_uid, stat.st_gid)
                os.chmod(replacement, stat.st_mode & 0o777)
            else:
                run("chown", "-R", str(ubuntu.pw_uid) + ":" + str(ubuntu.pw_gid), str(replacement))
            exchange(target, replacement); switched.append((target, replacement))
        run("systemctl", "start", SERVICE); health()
        if live_id() != record["prepared_native_build"]:
            raise RuntimeError("Wrong native build after switch")
        atomic_file(keyfile, keys, 0o644)
        db.commit()
    except BaseException:
        db.rollback()
        if keyfile.exists():
            atomic_file(keyfile, b"")
        run("systemctl", "stop", SERVICE)
        for target, replacement in reversed(switched):
            exchange(target, replacement)
        pointer = ROOT / "current"
        if pointer.is_symlink() and pointer.resolve() == stage / "adapter":
            pointer.unlink()
        run("systemctl", "start", SERVICE); health()
        raise
    finally:
        db.close()
    report = {"previous": old_build, "current": live_id(), "backup": backup, "migration": migration,
              "new_public_endpoint": False, "store_keys": 2, "native_health": True}
    path = stage / "activated.json"
    atomic_file(path, (json.dumps(report, indent=2) + "\n").encode(), 0o600)
    print(str(path), sha(path))


if __name__ == "__main__":
    main()
