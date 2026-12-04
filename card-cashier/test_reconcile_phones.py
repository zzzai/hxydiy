import unittest
from reconcile_phones import match


class PhoneSyncTests(unittest.TestCase):
    def test_requires_independent_identity_and_unique_phone_and_card(self):
        def card(no, name, phone="139****1234", kind="尊享卡"):
            return {"卡号": no, "卡名称": kind, "卡类型": "储值消费卡", "门店": "test", "会员姓名": name, "手机号": phone}
        def customer(name, phone):
            return {"门店": "test", "会员姓名": name, "手机号": phone}
        cards = [card("00001","甲"),card("00002","乙"),card("00003","丙"),
                 card("00004","丁","1234"),card("00005","丁","139****1111"),
                 card("00006","丁","139****1111","副卡"),card("00007","戊","13900002345")]
        customers = [customer("甲","13901001234"),customer("甲","13901001234"),
                     customer("乙","13902001234"),customer("丙","13902001234"),
                     customer("丁","13955551111"),customer("丁","13955551234"),customer("戊","13944442345")]
        bound, held = match(list(enumerate(cards,2)),list(enumerate(customers,2)))
        self.assertEqual(bound,[{"number":"00001","phone":"13901001234"}])
        self.assertEqual(len(held),5)
        self.assertEqual({row[0] for row in held},{3,4,5,6,8})
