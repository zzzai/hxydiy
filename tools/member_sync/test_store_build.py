"""Ensure store and card identity cannot be changed by a scheduled invocation."""
from pathlib import Path
import hashlib
import unittest
from unittest.mock import Mock

from store_build import bind

ROOT = Path(__file__).parent


def profile(store):
    ns = {}
    hold = Mock()
    key = hashlib.sha256(b"hxy-anyang-huafu-002\x000001").hexdigest()
    hold.read_bytes.return_value = hashlib.sha256(key.encode()).hexdigest().encode()
    exec(bind('contracts.py', (ROOT / 'contracts.py').read_bytes(), store, hold), ns)
    return ns


class StoreScopeTests(unittest.TestCase):
    def test_origin_and_scope_remain_distinct(self):
        a, b = profile("ziwei"), profile("huafu")
        self.assertEqual(a["SHOP_ID"], 1581453)
        self.assertEqual(b["SHOP_ID"], 1582031)
        self.assertFalse(a["held"](a["source_key"]("0001")))
        self.assertTrue(b["held"](b["source_key"]("0001")))
        self.assertFalse(b["held"](b["source_key"]("0002")))
        self.assertNotEqual(a["source_key"]("0001"), b["source_key"]("0001"))
        self.assertIsNone(a["SHOP_MARKER"].fullmatch("华富世家店(1582031)"))
        self.assertIsNone(b["SHOP_MARKER"].fullmatch("华富世家店(1581453)"))
        self.assertTrue(b["SHOP_MARKER"].fullmatch("华富世家店(1582031)"))
        for name, kind in (("99会员权益卡","现金消费卡"),("500会员卡","储值消费卡"),
                           ("1000会员卡","储值消费卡"),("2000","储值消费卡")):
            row = {"card_name":name,"source_card_type":kind}
            self.assertTrue(b["supported_card"](row))
            self.assertFalse(a["supported_card"](row))
            self.assertFalse(b["supported_card"](dict(row, source_card_type="unknown")))

    def test_first_store_requires_empty_audit_proof(self):
        from datetime import datetime, timezone
        for store in ["ziwei", "huafu"]:
            c = profile(store)
            now = datetime.now(timezone.utc)
            index = dict(scope=c["SCOPE"], business_writes=0, observed_at_utc=now.isoformat(),
                         source_keys=[], source_cards=0, transaction_read_only=True)
            with self.assertRaises(c["Stop"]):
                c["index_keys"](index, now)
            if store == "huafu":
                self.assertEqual(c["index_keys"](dict(index,empty_store_verified=True),now),set())
            else:
                with self.assertRaises(c["Stop"]):
                    c["index_keys"](dict(index,empty_store_verified=True),now)

    def test_held_card_is_still_part_of_both_complete_source_reads(self):
        from datetime import datetime, timezone
        c = profile("huafu")
        now = datetime.now(timezone.utc)
        index = dict(scope=c["SCOPE"], business_writes=0, observed_at_utc=now.isoformat(),
                     source_keys=[], source_cards=0, transaction_read_only=True, empty_store_verified=True)
        row = dict(card_number="0001", card_name="荷小悦年度权益会员卡", source_card_type="储值消费卡",
                   store_name=c["SHOP"], masked_phone="139****0000", allow_cross_store_text="否",
                   balance_yuan="0.00", opened_at_date="2026-12-04", expires_at_date="2028-12-04", state_text="")
        detail = dict(row, phone="13900000000", expiry_text=row["expires_at_date"])
        page = dict(number=1, total=1, last=True, rows=[row])
        scan = dict(scope=c["SCOPE"], search_text="", shop_name=c["SHOP"], total=1, pages=[page],
                    details={c["source_key"]("0001"):detail})
        result = c["verify"](index, [scan, scan], now)
        self.assertEqual((result["source_cards"], result["held_cards"], result["new_cards"]), (1, 1, 0))
        self.assertEqual(result["status"], "no_new")
        self.assertEqual(result["candidates"], [])
        with self.assertRaises(c["Stop"]):
            c["verify"](index, [scan, dict(scan, details={})], now)

    def test_unreviewed_variants_cannot_be_packaged(self):
        guard = 'batch/import_member_card_batch.py'
        original = (ROOT / guard).read_bytes()
        self.assertIn(b'STORE_ID = 2',bind(guard,original,'huafu'))
        with self.assertRaises(ValueError):
            bind(guard,original+b'\n','huafu')
        with self.assertRaises(ValueError):
            bind(guard,original,'other')
