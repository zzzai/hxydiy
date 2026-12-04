#!/usr/bin/env python3
"""Exercise the Unix socket and two forced-command SSH keys against a local synthetic supplier clone."""
import argparse
from contextlib import closing
from datetime import datetime
import importlib.util
import json
import os
from pathlib import Path
import shlex
import shutil
import socket
import socketserver
import sqlite3
import subprocess
import sys
import tempfile
from threading import Thread
import time
from uuid import uuid4


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-copy", type=Path, required=True)
    parser.add_argument("--synthetic-db", type=Path, required=True)
    args = parser.parse_args()
    bundle = Path(__file__).resolve().parent
    source, sample = args.source_copy.resolve(), args.synthetic_db.resolve(strict=True)
    if not str(source).startswith("/tmp/hxy-purchase-source-") or not sample.is_relative_to(source) or sample.name != "checkout-test.db":
        raise SystemExit("An isolated supplier rehearsal is required")
    work = Path(tempfile.mkdtemp(prefix="hxy-purchase-ssh-"))
    os.umask(0o077)
    db = work / "checkout-test.db"
    with closing(sqlite3.connect(sample.as_uri() + "?mode=ro", uri=True)) as src, closing(sqlite3.connect(db)) as dst:
        src.backup(dst)
        stores = dst.execute("""SELECT s.code,u.id FROM User u JOIN Store s ON u.storeId=s.id
            WHERE u.name='合成采购人' AND u.role='STORE' ORDER BY s.code""").fetchall()
        assert [r[0] for r in stores] == ["KH-001", "KH-002"]
    actors = work / "actors.json"
    actors.write_text(json.dumps({code: {"user_id": user} for code, user in stores}))
    (work / "source-host").write_text("127.0.0.1")
    for k in ("host", "ziwei", "huafu"):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(work / k)], check=True)
    allowed = []
    for key, (code, _) in zip(("ziwei", "huafu"), stores):
        forced = work / ("force-" + key)
        argv = ["env", "-i", "PATH=" + os.environ["PATH"], "HOME=" + str(work), "DATABASE_URL=file:" + str(db),
            "LOCAL_MASTER=true", "WECOM_ENABLED=false", "KINGDEE_ENABLED=false", "HXY_DIY_PURCHASE_ACTOR_FILE=" + str(actors),
            shutil.which("node"), "--import", "tsx", str(source / "source-cli.ts"), code]
        forced.write_text("#!/bin/sh\nset -eu\ntest \"$SSH_ORIGINAL_COMMAND\" = hxy-diy-purchase-v1\ncd " + shlex.quote(str(source)) +
                          "\nexec " + shlex.join(argv) + "\n")
        forced.chmod(0o700)
        allowed.append('restrict,from="127.0.0.1",command="' + str(forced) + '" ' + (work / (key + ".pub")).read_text().strip())
    (work / "authorized_keys").write_text("\n".join(allowed) + "\n")
    with socket.socket() as port_probe:
        port_probe.bind(("127.0.0.1", 0))
        port = port_probe.getsockname()[1]
    (work / "known_hosts").write_text("[127.0.0.1]:" + str(port) + " " + " ".join((work / "host.pub").read_text().split()[:2]) + "\n")
    (work / "sshd").write_text("\n".join(["Port " + str(port), "ListenAddress 127.0.0.1", "HostKey " + str(work / "host"),
        "PidFile " + str(work / "pid"), "AuthorizedKeysFile " + str(work / "authorized_keys"), "AllowUsers root",
        "PermitRootLogin forced-commands-only", "PasswordAuthentication no", "KbdInteractiveAuthentication no",
        "UsePAM no", "StrictModes no", "DisableForwarding yes", "PermitTTY no", "LogLevel VERBOSE"]) + "\n")
    daemon = subprocess.Popen(["/usr/sbin/sshd", "-D", "-e", "-f", str(work / "sshd")], stderr=(work / "sshd.log").open("wb"))
    sys.path.insert(0, str(bundle.parents[2] / "hxy-server"))
    from app.services import manager_purchase as supply
    spec = importlib.util.spec_from_file_location("dispatch", bundle / "dispatch.py")
    dispatch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dispatch)

    class Proxy(socketserver.StreamRequestHandler):
        def handle(self):
            self.wfile.write(dispatch.forward(self.rfile.read(65537), work, "root", port))

    try:
        for _ in range(50):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=.3):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("Loopback-only sshd did not start")
        supply.CHECKOUT_SOCKET = work / "checkout.sock"
        with socketserver.ThreadingUnixStreamServer(str(supply.CHECKOUT_SOCKET), Proxy) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                results = []
                for code in supply.STORE_MAP:
                    key, items = str(uuid4()), [{"code": "QA-SOAP", "qty": 1.25}]
                    price = supply.read_quote(supply.exchange(code, key, "preview", items=items), items)
                    sent = supply.exchange(code, key, "confirm", quote_id=price["id"], items=items)
                    checked = supply.exchange(code, key, "lookup")
                    assert sent["order_no"] == checked["order_no"] and checked["source_status"] == "PENDING"
                    assert supply.shipment_snapshot(code, sent["order_no"])["order_no"] == sent["order_no"]
                    original = supply.exchange(code, key, "confirm", quote_id=price["id"], items=items)
                    assert original["order_no"] == sent["order_no"]
                    ship = """import { prisma } from '@/lib/db'; import { ensurePickLists, savePicking, shipPickLists } from '@/lib/fulfillment';
                    (async () => {
                      const order = await prisma.order.findUniqueOrThrow({where:{orderNo:process.env.TEST_ORDER}});
                      const pick = (await ensurePickLists(order.id))[0];
                      await savePicking(pick.id,Object.fromEntries(pick.items.map(i=>[i.id,i.orderedQty])));
                      const before = await prisma.integrationLog.count({where:{kind:"NOTIFY",refId:order.orderNo}});
                      await shipPickLists(order.id,[pick.id],{});
                      for (let i=0;i<60;i++) { if(await prisma.integrationLog.count({where:{kind:"NOTIFY",refId:order.orderNo}})>before) break;
                        await new Promise(done=>setTimeout(done,10)); }
                    })().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>prisma.$disconnect());"""
                    subprocess.run([str(source / "node_modules/.bin/tsx"), "-e", ship], cwd=source,
                        env={"PATH": os.environ["PATH"], "HOME": str(work), "DATABASE_URL": "file:" + str(db),
                             "LOCAL_MASTER": "true", "KINGDEE_ENABLED": "false", "WECOM_ENABLED": "false",
                             "TEST_ORDER": sent["order_no"]}, check=True)
                    batch = supply.shipment_snapshot(code, sent["order_no"])["shipments"][0]
                    assert batch["status"] == "SHIPPED" and batch["lines"][0]["shipped_qty"] == 1.25
                    counted = [{"code": "QA-SOAP", "unit": "盒", "quantity": "1.25"}]
                    signed = supply.receive_shipment(code, sent["order_no"], batch["shipment_id"], counted)["shipments"][0]
                    repeat = supply.receive_shipment(code, sent["order_no"], batch["shipment_id"], counted)["shipments"][0]
                    live = supply.exchange(code, key, "lookup")["shipments"][0]
                    assert signed["status"] == repeat["status"] == live["status"] == "RECEIVED"
                    assert len({datetime.fromisoformat(row["received_at"]) for row in (signed, repeat, live)}) == 1
                    results.append(price["lines"][0]["unit_price_milli"])
                assert len(set(results)) == 2
                # A real authorized key remains bound to its configured store even if a different payload is forwarded.
                saved = [(work / ("huafu" + suffix)).read_bytes() for suffix in ("", ".pub")]
                for suffix in ("", ".pub"):
                    (work / ("huafu" + suffix)).write_bytes((work / ("ziwei" + suffix)).read_bytes())
                try:
                    try:
                        supply.exchange("hxy-anyang-huafu-002", str(uuid4()), "preview", items=items)
                    except supply.SupplierError:
                        pass
                    else:
                        raise AssertionError("Cross-store key accepted")
                finally:
                    for suffix, previous in zip(("", ".pub"), saved):
                        (work / ("huafu" + suffix)).write_bytes(previous)
            finally:
                server.shutdown()
                thread.join()
    finally:
        daemon.terminate()
        daemon.wait(timeout=10)
    result = {"environment": "loopback Unix socket, OpenSSH server, two forced Ed25519 principals and original SQLite sidecar",
              "both_stores_confirmed_and_recovered_once": True, "both_stores_shipped_and_received_over_ssh": True,
              "signed_at_preserved_on_duplicate_and_lookup": True, "cross_store_key_rejected": True, "production_writes": 0}
    report = work / "socket-contract.json"
    report.write_text(json.dumps(result, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    main()
