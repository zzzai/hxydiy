import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import prepare_cards


class OpeningTests(unittest.TestCase):
    def test_verified_contact_sheet_requires_exact_card_and_full_mobile(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"synthetic"; path.touch()
            rows = [["卡号","手机号"], ["000123",13900001234.0]]
            with patch.object(prepare_cards,"sheets",return_value=iter(rows)):
                batch = prepare_cards.contacts(path)
            self.assertEqual(batch["contacts"], [{"number":"000123","phone":"13900001234"}])
            for bad in ([123,"13900001234"], ["000123","139****1234"]):
                with patch.object(prepare_cards,"sheets",return_value=iter([rows[0],bad])), self.assertRaises(ValueError):
                    prepare_cards.contacts(path)

    def test_only_exact_primary_tier_and_principal_are_prepared(self):
        header = ["会员姓名", "手机号", "卡号", "卡名称", "卡类型", "总额", "卡内余额", "赠送金余额", "到期日期", "门店"]
        row = ["演示会员", "139****1234", "000001", "尊享卡", "储值消费卡", "300.30", "100.10", "200.20", "", "合成门店"]
        ignored = [row[:2] + [str(i+2).zfill(6), name] + row[4:] for i, name in enumerate(
            ("赠卡", "尊享卡副卡", "富桥卡", "CBD 店股东卡", "门店招待卡"))]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic"; path.touch()
            with patch.object(prepare_cards, "sheets", return_value=iter([header, row, *ignored])):
                batch = prepare_cards.prepare(path)
            self.assertEqual((batch["source_rows"], batch["excluded"]), (6, 5))
            card, = batch["cards"]
            self.assertEqual((card["opening"], card["number"], card["holder"], card["phone"]),
                             (10010, "000001", "演＊", "1234"))
            for bad in [row[:5] + ["399"] + row[6:], row[:2]+[1]+row[3:], row[:6]+["-0.01"]+row[7:]]:
                with patch.object(prepare_cards, "sheets", return_value=iter([header, bad])), self.assertRaises(ValueError):
                    prepare_cards.prepare(path)
            with patch.object(prepare_cards, "sheets", return_value=iter([header, row, row])), self.assertRaises(ValueError):
                prepare_cards.prepare(path)
