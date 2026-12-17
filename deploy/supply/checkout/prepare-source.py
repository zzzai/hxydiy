#!/usr/bin/env python3
"""Build a separate native storefront and forced-command checkout without touching the live service."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import urllib.request


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--staging", type=Path, required=True)
    args = parser.parse_args()
    original = args.source.resolve(strict=True)
    artifacts = Path(__file__).resolve().parent
    args.staging.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="purchase-release-", dir=args.staging.resolve()))
    stage.chmod(0o755)
    native, adapter = stage / "native", stage / "adapter"
    native.mkdir(); adapter.mkdir()
    fixed = {"src/lib/orders.ts": "3636be93412b1469d5eee2d2e46ad1a7c45e447cef336852ffba7aa735cdc6dc",
             "src/lib/fulfillment.ts": "88804d484da5d2363cd47b58b646c277e14f4135c4ad0294e2901fa76578541d"}
    if any(digest(original / path) != sha for path, sha in fixed.items()):
        raise SystemExit("Reviewed supplier source moved")
    for runtime in ("node_modules/tsx", "node_modules/zod"):
        if not (original / runtime).exists():
            raise SystemExit("Adapter runtime dependency missing: " + runtime)
    if shutil.disk_usage(stage).free < 3 * 1024**3:
        raise SystemExit("Insufficient space for build and rollback")
    if not (original / ".next/BUILD_ID").is_file():
        raise SystemExit("Installed native build ID is missing")
    roots = ["package.json", "package-lock.json", "tsconfig.json", "next-env.d.ts", "next.config.ts", "prisma/schema.prisma"]
    paths = roots + [str(path.relative_to(original)) for path in sorted((original / "src").rglob("*")) if path.is_file()]
    (stage / "original.sha256").write_text("".join(digest(original / p) + "  " + p + "\n" for p in paths))
    for p in roots:
        (native / p).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original / p, native / p)
    schema = native / "prisma/schema.prisma"
    schema.write_text(schema.read_text().rstrip() + "\n\n" + (artifacts / "receipt.prisma").read_text())
    shutil.copytree(original / "src", native / "src")
    (native / "node_modules").symlink_to(original / "node_modules", target_is_directory=True)
    shutil.copytree(native / "src/lib", adapter / "src/lib")
    (adapter / "node_modules").symlink_to(original / "node_modules", target_is_directory=True)
    for p in ("tsconfig.json", "package.json"):
        shutil.copy2(original / p, adapter / p)
    for target, patches in ((native, ["fulfillment.patch"]), (adapter, ["fulfillment.patch", "orders.patch"])):
        for patch in patches:
            subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", str(artifacts / patch)], cwd=target, check=True)
    shutil.copy2(artifacts / "src/lib/diy-purchase.ts", adapter / "src/lib/diy-purchase.ts")
    shutil.copy2(artifacts / "source-cli.ts", adapter / "source-cli.ts")
    shared = ["src/lib/orders.ts", "src/lib/fulfillment.ts", "src/lib/pricing.ts", "src/lib/format.ts",
              "prisma/schema.prisma", "package-lock.json"]
    (adapter / "original.sha256").write_text("".join((digest(native / p) if p in {"src/lib/fulfillment.ts", "prisma/schema.prisma"} else digest(original / p)) +
        "  " + p + "\n" for p in shared))
    env = {"PATH": os.environ["PATH"], "HOME": str(stage), "DATABASE_URL": "file:" + str(stage / "smoke.db"),
           "AUTH_SECRET": "synthetic-native-build-and-health-only", "LOCAL_MASTER": "true", "WECOM_ENABLED": "false",
           "KINGDEE_ENABLED": "false", "ENABLE_CRON": "false", "NEXT_TELEMETRY_DISABLED": "1", "CI": "1"}
    with (stage / "native-build.log").open("w") as log:
        subprocess.run([str(original / "node_modules/.bin/prisma"), "db", "push", "--skip-generate"], cwd=native,
                       env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
        subprocess.run(["nice", "-n", "15", str(original / "node_modules/.bin/next"), "build"], cwd=native,
                       env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
    if (native / "src/app/api/internal/diy-purchase").exists():
        raise RuntimeError("The private checkout must not be built into the public supplier app")
    proc = subprocess.Popen([str(original / "node_modules/.bin/next"), "start", "-H", "127.0.0.1", "-p", "19731"],
                            cwd=native, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            if proc.poll() is not None:
                raise RuntimeError("Isolated native health server exited")
            try:
                with urllib.request.urlopen("http://127.0.0.1:19731/api/health", timeout=2) as reply:
                    if json.load(reply)["ok"]:
                        break
            except OSError:
                time.sleep(0.5)
        else:
            raise RuntimeError("Isolated native health check failed")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=15)
    # Keep loaded browser pages functional after the native build changes.
    subprocess.run(["cp", "-an", str(original / ".next/static") + "/.", str(native / ".next/static")], check=True)
    with (stage / "staged.sha256").open("w") as manifest:
        for root in (adapter, native / ".next"):
            for path in sorted(root.rglob("*")):
                if path.is_file() and not path.is_symlink() and "/.next/cache/" not in str(path):
                    manifest.write(digest(path) + "  " + str(path.relative_to(stage)) + "\n")
        for p in ("src/lib/fulfillment.ts", "prisma/schema.prisma"):
            manifest.write(digest(native / p) + "  native/" + p + "\n")
    receipt = {"utc": datetime.now(timezone.utc).isoformat(), "stage": str(stage),
               "previous_native_build": (original / ".next/BUILD_ID").read_text().strip(),
               "prepared_native_build": (native / ".next/BUILD_ID").read_text().strip(), "native_health": True,
               "public_private_route": False, "source_manifest": digest(stage / "original.sha256"),
               "prepared_manifest": digest(stage / "staged.sha256"), "production_writes": 0}
    path = stage / "prepared.json"
    path.write_text(json.dumps(receipt, indent=2) + "\n")
    print(str(path), digest(path))


if __name__ == "__main__":
    main()
