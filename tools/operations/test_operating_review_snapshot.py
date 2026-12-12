import json
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.operations.operating_review_snapshot import archive


class SnapshotTests(unittest.TestCase):
    def test_no_overwrite_no_early_or_misdated_capture(self):
        today = date(2026, 12, 12)
        report = dict(version=1, stores=[], as_of="2026-12-12T09:59:59+08:00")
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertFalse(archive(folder, report, today))
            self.assertFalse(list(folder.iterdir()))
            report["as_of"] = "2026-12-12T10:00:00+08:00"
            self.assertTrue(archive(folder, report, today))
            self.assertFalse(archive(folder, {**report, "stores": [{}]}, today))
            with self.assertRaises(ValueError):
                archive(folder, report, date(2026, 12, 13))
            receipt, = folder.iterdir()
            self.assertEqual(receipt.name, "2026-12-12.json")
            self.assertEqual(receipt.stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads(receipt.read_text()), report)
