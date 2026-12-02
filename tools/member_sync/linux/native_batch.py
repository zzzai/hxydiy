"""Verify frozen source evidence and call the existing controlled coordinators."""
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from contracts import SCOPE, Stop, digest, index_keys, require, source_key, verify
from finance_schedule import FILES, verify_evidence
from runner import save
from preview_worker import RUNTIME as FINANCE_RUNTIME

PRIVATE = Path("/root/hxy-diy-private-operations")
AGENT = PRIVATE / "member-sync-agent"
PIN = AGENT / "runtime" / "0022472db73068339f4870a62dd58ae8d7b21747"
MANIFEST_SHA = "51919cdf676eef03d19d211b732f4945d008928af51b494c28ac24e525db565b"
ID = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked(args, *, data=None, timeout=240):
    result = subprocess.run(args, input=data, capture_output=True, timeout=timeout)
    require(result.returncode == 0, "controlled_command_failed")
    return result.stdout


def verify_runtime():
    manifest = PIN / "runtime-manifest.json"
    require(sha(manifest) == MANIFEST_SHA, "server_runtime_changed")
    items = json.loads(manifest.read_bytes())
    for name, expected in items.items():
        path = PIN / name
        require(not path.is_symlink() and path.resolve().is_relative_to(PIN) and sha(path) == expected,
                "server_runtime_integrity_failed")
    require(set(FINANCE_RUNTIME) | {"server.py", "finance_server.py"} <= set(items), "server_runtime_incomplete")


def index():
    result = checked(["docker", "exec", "-i", "--env", "PYTHONPATH=/app",
                      "--env", "PGOPTIONS=-c default_transaction_read_only=on",
                      "hxy-diy-api", "python", "-B", "-"],
                     data=(HERE.parent / "probe_existing.py").read_bytes(), timeout=40)
    value = json.loads(result)
    index_keys(value, datetime.now(timezone.utc))
    return value


def source_bytes(root, relative):
    # Walk components relative to open directory descriptors, without following links.
    parts = Path(relative).parts
    require(parts and all(p not in (".", "..", "/") for p in parts), "invalid_evidence_path")
    flags = os.O_RDONLY | os.O_NOFOLLOW
    directory = os.open(root, flags | os.O_DIRECTORY)
    try:
        for name in parts[:-1]:
            nxt = os.open(name, flags | os.O_DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = nxt
        with os.fdopen(os.open(parts[-1], flags | os.O_NONBLOCK, dir_fd=directory), "rb") as stream:
            meta = os.fstat(stream.fileno())
            require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1, "unsafe_source_evidence")
            return stream.read()
    finally:
        os.close(directory)


def freeze(root, stage, known):
    result = json.loads(source_bytes(root, "source-result.json"))
    require(result.get("status") == "collected" and result.get("login") == "authenticated"
            and result.get("scope") == SCOPE, "server_login_or_scope_unproven")
    rid = result["cards_run"]
    require(ID.fullmatch(rid) is not None, "bad_card_run_id")
    cards = stage / "cards"
    cards.mkdir(mode=0o700)
    for name in ("source-private.json", "index-private.json", "candidates-private.json"):
        (cards / name).write_bytes(source_bytes(root, "runs/" + rid + "/" + name))
    require(json.loads((cards / "index-private.json").read_bytes()) == known, "index_changed")
    scans = json.loads((cards / "source-private.json").read_bytes())
    claims = json.loads((cards / "candidates-private.json").read_bytes())
    observed = datetime.fromisoformat(claims["verified_at_utc"])
    require(0 <= (datetime.now(timezone.utc) - observed).total_seconds() <= 7200, "card_observation_expired")
    accepted = verify(known, scans, now=observed)
    require(claims == accepted and accepted["source_evidence_sha256"] == digest(scans), "card_evidence_mismatch")
    finance = stage / "source"
    finance.mkdir(mode=0o700)
    for name in FILES:
        (finance / name).write_bytes(source_bytes(root, "finance/" + name))
    verify_evidence(finance)
    balances = json.loads((finance / "collection-pass2.json").read_bytes())
    keys = sorted(source_key(card["card_number"]) for card in balances["cards"])
    require(len(keys) == accepted["source_cards"] and hashlib.sha256("\n".join(keys).encode()).hexdigest()
            == accepted["source_keyset_sha256"], "card_and_finance_scope_differ")
    return {k: accepted[k] for k in ("status", "verified_at_utc", "source_cards", "new_cards", "candidate_people",
                                      "source_keyset_sha256", "source_evidence_sha256", "existing_source_cards_missing")}


def preview(stage, rid):
    verify_evidence(stage / "source")
    claims = json.loads((stage / "cards" / "candidates-private.json").read_bytes())
    save(stage / "candidate-owners.json", {item["source_key"]: item["phone"] for item in claims["candidates"]})
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        archive.add(stage / "candidate-owners.json", arcname="candidate-owners.json", recursive=False)
        for name in FINANCE_RUNTIME:
            archive.add(PIN / name, arcname=name, recursive=False)
        for name in FILES:
            archive.add(stage / "source" / name, arcname="source/" + name, recursive=False)
    code = (HERE / "preview_worker.py").read_text()
    response = checked(["docker", "exec", "-i", "--env", "PYTHONPATH=/app",
                        "--env", "PGOPTIONS=-c default_transaction_read_only=on",
                        "hxy-diy-api", "python", "-B", "-c", code, rid], data=buffer.getvalue(), timeout=580)
    result = json.loads(response)
    require(result.get("database_read_only") is True and result.get("business_writes") == 0,
            "ownership_not_verified_readonly")
    return result


def verify_receipt(folder, result):
    inventory = json.loads((folder / "receipt-sha256.json").read_bytes())
    require("PRODUCTION-RESULT.json" in inventory, "missing_result_inventory")
    for name, expected in inventory.items():
        path = folder / name
        require(not path.is_symlink() and path.resolve().is_relative_to(folder) and sha(path) == expected,
                "receipt_integrity_failed")
    require(json.loads((folder / "PRODUCTION-RESULT.json").read_bytes()) == result, "result_mismatch")
    return len(inventory)


def submit(stage, rid, cards):
    verify_runtime()
    card_result = {"status": "no_new", "business_writes": 0}
    if cards["new_cards"]:
        batch = AGENT / "batches" / rid
        batch.mkdir(mode=0o700)
        args = []
        for field in ("source", "index", "candidates"):
            name = field + "-private.json"
            shutil.copyfile(stage / "cards" / name, batch / name)
            args.extend(["--" + field + "-sha256", sha(batch / name)])
        card_result = json.loads(checked([sys.executable, "-B", str(PIN / "server.py"),
                          "--runtime-sha256", MANIFEST_SHA, "--run-id", rid, *args], timeout=1200))
        require(card_result.get("status") == "completed_and_verified", "membership_result_unverified")
        verify_receipt(batch, card_result)
    save(stage / "membership-result.json", card_result)
    verify_evidence(stage / "source")
    parent = PRIVATE / ("member-history-" + rid[:8])
    parent.mkdir(mode=0o700, exist_ok=True)
    batch = parent / ("scheduled-" + rid)
    batch.mkdir(mode=0o700)
    shutil.copytree(stage / "source", batch / "source")
    hashes = {name: sha(batch / "source" / name) for name in FILES}
    save(batch / "upload-sha256.json", hashes)
    finance = json.loads(checked([sys.executable, "-B", str(PIN / "finance_server.py"),
                        "--runtime-sha256", MANIFEST_SHA, "--run-id", rid,
                        "--upload-sha256", sha(batch / "upload-sha256.json")], timeout=1200))
    require(finance.get("status") in ("applied_verified", "no_new")
            and finance.get("old_data_unchanged") is True, "finance_result_unverified")
    verify_receipt(batch, finance)
    save(stage / "finance-result.json", finance)
    return {"cards": card_result["status"], "finance": finance["status"]}
