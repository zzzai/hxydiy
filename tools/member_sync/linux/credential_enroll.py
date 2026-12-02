"""Receive a newly entered store credential on stdin and seal it on the collection host."""
import json
import os
from pathlib import Path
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
        directory = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        os.unlink(temporary)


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
    if len(sys.argv) != 1:
        sys.exit(2)
    try:
        payload = sys.stdin.buffer.read(65537)
        if len(payload) > 65536 or os.geteuid() != 0:
            raise ValueError("invalid enrollment")
        enroll(payload)
    except Exception:
        print("credential_not_installed", file=sys.stderr)
        sys.exit(1)
    print("credential_installed")
