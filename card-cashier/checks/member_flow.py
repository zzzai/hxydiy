"""Run the Chromium member-selection regression on a disposable, local-only ledger."""
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from werkzeug.serving import WSGIRequestHandler, make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cashier
import member_profile
from test_member_profile import open_fixture
from webapp import create_app
import receipt_match


class Quiet(WSGIRequestHandler):
    def log(self, *args):
        pass


def synthetic_photo(image):
    detail = receipt_match.extract(dict(document="store", bill_no="B-22", room="Test", payment_label="付款店",
        confidence="high", warnings=[], due_cents=5000, total_cents=5000,
        lines=[dict(name="测试消费",mode="选",tech="100",minutes=None,qty=1,paid=5000,due=5000),
               dict(name="测试茶水",mode="商品",qty=2,paid=0,due=0)]))
    if image[-1] in (11, 13):
        detail["photo_issue"] = "blur"
        return dict(bill_no="BLURRED", total_cents=1, room="Unknown", detail=detail)
    return dict(bill_no="B-22", total_cents=5000, detail=detail)


def run(width, scenario):
    with TemporaryDirectory() as tmp:
        state = Path(tmp)
        if scenario == "gift_flow":
            from test_gifts import gift_fixture
            gift_fixture(state)
        else:
            batch, key = open_fixture(state)
            with cashier.write(state) as db:
                member_profile.attach(db, key, batch)
        for role in ("cashier", "admin"):
            cashier.add_staff(state, role, "synthetic-credential", role)
        if scenario == "operations_flow":
            from test_manual_sales import seed_legacy_sale
            with cashier.write(state) as db:
                cashier_id = db.execute("SELECT id FROM staff WHERE username='cashier'").fetchone()[0]
                seed_legacy_sale(db, key, cashier_id, dict(card="000010002", before=60000,
                                 key="29f860cd-6568-454a-b3a0-e65d83c18033", items=[dict(sku="feet", qty=1, extra=0)],
                                 evidence_type="named_card", evidence_ref="Synthetic historical slip"))
        if scenario in ("recovery_flow","settlement_flow"):
            cashier.add_staff(state, "relief", "synthetic-credential", "cashier")
        messages = []
        server = make_server("127.0.0.1", 0, None, threaded=True, request_handler=Quiet)
        origin = f"http://127.0.0.1:{server.server_port}"
        def send_sms(phone, code):
            messages.append((phone, code))
            return "synthetic-" + str(len(messages))

        server.app = create_app(state, origin, sms_sender=send_sms, sms_lookup=lambda *_: "delivered")
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with (patch("sms.secrets.randbelow", return_value=654321),
                  patch("receipt_scan.scan",side_effect=synthetic_photo), patch("receipt_storage.upload"),
                  patch("receipt_storage.signed_url",return_value=origin + "/card/assets/style.css"),
                  patch("sms.RESEND", 0 if scenario in ("operations_flow", "custom_price_flow", "gift_flow") else 60)):
                script = Path(__file__).with_name(("manual_flow" if scenario == "claim_phone_flow" else scenario) + ".cjs")
                command = ["node", str(script), origin, str(width)]
                if scenario == "member_flow":
                    command += [str(state), sys.executable]
                elif scenario == "claim_phone_flow":
                    command.append(scenario)
                subprocess.run(command, env=os.environ, check=True, timeout=150)
            with cashier.read(state) as db:
                expected = {"settlement_flow": (3,72000), "operations_flow": (2, 33980), "member_flow": (2, 57960), "manual_flow": (2, 45960),
                            "claim_phone_flow": (1, 7990), "recovery_flow": (1, 7990), "custom_price_flow": (1, 11774), "gift_flow": (2, 30000)}[scenario]
                assert tuple(db.execute("SELECT COUNT(*), SUM(amount) FROM debits").fetchone()) == expected
                phones = {"settlement_flow": [], "operations_flow": ["13900001234"] * 3, "member_flow": ["13911111234", "13900001234"],
                          "manual_flow": [], "claim_phone_flow": ["13955556666"] * 2, "recovery_flow": ["13900001234"],
                          "custom_price_flow": ["13900001234"] * 3, "gift_flow": ["13900001001"] * 3}[scenario]
                assert messages == [(phone, "654321") for phone in phones]
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    scenarios = ("settlement_flow", "member_flow", "operations_flow", "manual_flow", "claim_phone_flow", "recovery_flow", "custom_price_flow", "gift_flow")
    parser.add_argument("--scenario", choices=scenarios)
    parser.add_argument("--width", type=int, choices=(1280, 390, 320))
    args = parser.parse_args()
    for scenario in ([args.scenario] if args.scenario else scenarios):
        for width in ([args.width] if args.width else [1280, 390, 320]):
            run(width, scenario)
