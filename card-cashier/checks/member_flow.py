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


class Quiet(WSGIRequestHandler):
    def log(self, *args):
        pass


def run(width):
    with TemporaryDirectory() as tmp:
        state = Path(tmp)
        batch, key = open_fixture(state)
        with cashier.write(state) as db:
            member_profile.attach(db, key, batch)
        for role in ("cashier", "admin"):
            cashier.add_staff(state, role, "synthetic-credential", role)
        messages = []
        server = make_server("127.0.0.1", 0, None, threaded=True, request_handler=Quiet)
        origin = f"http://127.0.0.1:{server.server_port}"
        server.app = create_app(state, origin, sms_sender=lambda phone, code: messages.append((phone, code)))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch("sms.secrets.randbelow", return_value=654321):
                subprocess.run(["node", str(Path(__file__).with_suffix(".cjs")), origin, str(width)],
                               env=os.environ, check=True, timeout=100)
            with cashier.read(state) as db:
                assert tuple(db.execute("SELECT COUNT(*), SUM(amount) FROM debits").fetchone()) == (1, 19990)
                assert messages == [("13900001234", "654321")]
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    for width in (1280, 390, 320):
        run(width)
