"""Read the scoped source through its normal UI. This service has no DIY write access."""
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from collector import Collector
from contracts import Stop, require
from finance_schedule import collection_failure_state, verify_evidence
from financial_ui import collect_finance, member_query
from runner import run, save
from session import START_URL, open_source_browser
from source_credentials import decode_credentials
from source_login import ensure_login

ROOT = Path("/var/lib/hxy-zhb-source")
ID = re.compile(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}")


def load_login(_root):
    path = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "hxy-zhb-login"
    with path.open("rb") as stream:
        raw = stream.read(65537)
    require(len(raw) <= 65536, "credential_invalid")
    return decode_credentials(raw)


def collect(run_id):
    require(ID.fullmatch(run_id) is not None, "invalid_run")
    root = ROOT / run_id
    require(root.is_dir() and not root.is_symlink(), "private_stage_missing")
    phase = "browser"
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = open_source_browser(pw)
            try:
                context = browser.new_context(accept_downloads=False, locale="zh-CN", timezone_id="Asia/Shanghai")
                page = context.new_page()
                page.goto(START_URL, wait_until="domcontentloaded", timeout=45000)
                phase = "login"
                try:
                    login = ensure_login(page, ROOT / "login", load=load_login)
                except Stop:
                    save(root / "login-screen.json", collection_failure_state(page))
                    raise
                phase = "scope"
                member_query(page)
                phase = "membership"
                index = json.loads((root / "index.json").read_bytes())
                card = run(root, lambda known: Collector(page, known).collect(),
                           probe_fn=lambda: index, notify_fn=lambda _: "handled_by_coordinator")
                require(card["status"] in ("no_new", "readonly_passed"),
                        card.get("code", "card_collection_incomplete"))
                phase = "finance"
                source = root / "finance"
                source.mkdir(mode=0o700)
                collect_finance(page, source)
                verify_evidence(source)
                save(root / "source-result.json", dict(status="collected", login=login["status"],
                     scope=card["scope"], cards_run=card["run_id"], source_cards=card["source_cards"],
                     new_cards=card["new_cards"], business_writes=0, model_calls=0))
            finally:
                browser.close()
        return 0
    except Exception as exc:
        code = str(exc) if isinstance(exc, Stop) and re.fullmatch(r"[a-z0-9_]{1,100}", str(exc)) else "source_stage_failed"
        save(root / "source-failure.json", dict(phase=phase, code=code, business_writes=0))
        return 2


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(collect(sys.argv[1]))
