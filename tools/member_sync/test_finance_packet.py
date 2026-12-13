"""Synthetic source observations exercise unknowns, identity and revision exclusion."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import sys
import pytest
sys.path[:0]=[str(Path(__file__).resolve().parent),str(Path(__file__).resolve().parents[2]/'hxy-server')]
from contracts import SCOPE,SHOP,Stop
from finance_packet import compile_packet,encode_packet,decode_packet
from app.services.member_financial_import import packet_sha256
from app.domain.member_consumption import compute_bill_savings

@pytest.fixture
def evidence(tmp_path):
    card={'card_number':' 00001','phone':'13900000001','card_name':'荷小悦会员卡','store_name':SHOP,
          'source_balance_cents':9000,'source_bonus_cents':0,'list_balance_cents':9000,'observed_at':'2026-11-15T01:00:00+00:00'}
    bill={'bill_no':'SYN-01','time':'2026-11-14 10:00','payment':'￥79','shop':SHOP,
          'items':[{'type':'项','name':'Synthetic','quantity':'×1','settled':'¥79','original':'原价¥119'}],
          'detail':{'bill_no':'SYN-01','observed_title':'单据详情-SYN-01','scope_and_time':['消费门店：'+SHOP,'客流：1'],
                    'financial_summary':['消费总额： ￥79'],'refund_status':'unknown','source_current_status':'unknown'}}
    collection={'schema':'source-member-finance-observation@1','scope':SCOPE,'status':'collected_unverified',
                'business_writes':0,'total_cards':1,'observed_at':'2026-11-15T01:01:00+00:00','cards':[card],
                'card_pages':[{'number':1,'rows':[' 00001'],'last':True}],
                'histories':{'13900000001':{'total':1,'pages':[{'number':1,'rows':[bill],'last':True}]}}}
    dates=['2026-01-01 00:00','2026-11-16 09:00']
    ledger={'schema':'source-ledger-observation@1','shop_id':1581453,'business_writes':0,'status':'collected_unverified',
            'query_dates':dates,'source_total':1,'pages':[{'number':1,'last':True,'source_rows':1,
            'rows':[{'单号':'SYN-01','消费门店':SHOP,'状态':'正常单(已结账)','金额总计':'￥79','结账时间':'2026-11-14 10:00:00'}]}]}
    payments={'schema':'source-payment-observation@1','shop_id':1581453,'business_writes':0,'status':'collected_unverified',
              'query_dates':dates,'source_total':0,'pages':[{'number':1,'last':True,'source_rows':0,'rows':[]}]}
    values={'collection-pass1.json':deepcopy(collection),'collection-pass2.json':collection,'ledger-pass1.json':ledger,'payments-pass1.json':payments}
    def write():
        for name,value in values.items():(tmp_path/name).write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
        return compile_packet(tmp_path,'synthetic-finance')
    return values,write

def test_compiler_preserves_unknown_refund_and_exact_balance(evidence):
    _,write=evidence;p,_,report=write()
    assert p.balances[0].card_number==' 00001' and p.balances[0].total_cents==9000
    assert p.balances[0].principal_cents is None
    assert p.bills[0].bill.refund_status=='unknown' and p.bills[0].bill.settled_total_cents==7900
    assert compute_bill_savings(p.bills[0].bill).savings_cents is None
    assert report['verified_savings_bills']==0 and report['visible_bills']==1
    restored=decode_packet(json.loads(encode_packet(p)))
    assert restored==p and packet_sha256(restored)==p.manifest_sha256

@pytest.mark.parametrize('change',['phone','balance','title','page','amount','bonus'])
def test_incomplete_or_conflicting_evidence_blocks(evidence,change):
    values,write=evidence;c=values['collection-pass2.json']
    if change=='phone':c['cards'][0]['phone']='13900000002'
    if change=='balance':c['cards'][0]['list_balance_cents']=8000
    if change=='title':c['histories']['13900000001']['pages'][0]['rows'][0]['detail']['observed_title']='单据详情-WRONG'
    if change=='page':c['card_pages'][0]['last']=False
    if change=='amount':values['ledger-pass1.json']['pages'][0]['rows'][0]['金额总计']='￥80'
    if change=='bonus':
        for name in ('collection-pass1.json','collection-pass2.json'):values[name]['cards'][0]['source_bonus_cents']=100
    with pytest.raises(Stop):write()

def test_revisions_are_excluded_without_picking_latest(evidence):
    values,write=evidence;l=values['ledger-pass1.json'];old=dict(l['pages'][0]['rows'][0],状态='已撤单(已重录)')
    l['pages'][0]['rows'].append(old);l['source_total']=2;l['pages'][0]['source_rows']=2
    p,_,report=write();assert p.bills==() and report['revision_conflicts']==1

def test_shared_bill_never_assigned_to_first_owner(evidence):
    values,write=evidence
    for name in ('collection-pass1.json','collection-pass2.json'):
        values[name]['histories']['13900000001']['pages'][0]['rows'][0]['detail']['scope_and_time'][1]='客流：2'
    p,_,report=write();assert p.bills==() and report['shared_or_unresolved_bills']==1


def scope_example(evidence):
    values, write = evidence
    for filename in ("collection-pass1.json", "collection-pass2.json"):
        c = values[filename]
        c["schema"] = "source-member-finance-observation@2"
        history = next(iter(c["histories"].values()))
        history["total"] = 3
        pg = history["pages"][0]
        pg["excluded_other_store_rows"] = 1
        pg["rows"][0]["detail"]["scope_and_time"].append("结账时间：2026-11-14 10:00:00")
        second = deepcopy(pg["rows"][0])
        second["bill_no"] = second["detail"]["bill_no"] = "SYN-02"
        second["detail"]["observed_title"] = "单据详情-SYN-02"
        pg["rows"].append(second)
    ledger = values["ledger-pass1.json"]
    ledger["source_total"] = ledger["pages"][0]["source_rows"] = 2
    ledger["pages"][0]["rows"].append(dict(ledger["pages"][0]["rows"][0], 单号="SYN-02"))
    return values, write


def test_scoped_history_preserves_source_count_and_only_projects_target_bills(evidence):
    _, write = scope_example(evidence)
    packet, _, report = write()
    assert [b.bill.source_bill_no for b in packet.bills] == ["SYN-01", "SYN-02"]
    assert report["excluded_other_store_rows"] == 1
    assert packet.coverage_gaps["excluded_other_store_rows"] == 1


@pytest.mark.parametrize("incorrect", [None, False, -1, 0, 2, "1"])
def test_scoped_history_requires_exact_per_page_accounting(evidence, incorrect):
    values, write = scope_example(evidence)
    page = next(iter(values["collection-pass2.json"]["histories"].values()))["pages"][0]
    if incorrect is None:
        del page["excluded_other_store_rows"]
    else:
        page["excluded_other_store_rows"] = incorrect
    with pytest.raises(Stop):
        write()


def test_scoped_history_requires_matching_exclusions_in_both_reads(evidence):
    values, write = scope_example(evidence)
    h = next(iter(values["collection-pass2.json"]["histories"].values()))
    h["total"] = 4
    h["pages"][0]["excluded_other_store_rows"] = 2
    with pytest.raises(Stop, match="source_history_scope_changed_between_passes"):
        write()


def test_target_detail_cannot_carry_two_different_stores(evidence):
    values, write = scope_example(evidence)
    for filename in ("collection-pass1.json", "collection-pass2.json"):
        h = next(iter(values[filename]["histories"].values()))
        h["pages"][0]["rows"][0]["detail"]["scope_and_time"].append("消费门店：华富世家店")
    with pytest.raises(Stop, match="bill_shop_unproven"):
        write()


def test_eligible_scoped_bill_requires_ledger_settlement_time(evidence):
    values, write = scope_example(evidence)
    values["ledger-pass1.json"]["pages"][0]["rows"][0]["结账时间"] = "2026-11-14 10:01:00"
    with pytest.raises(Stop, match="ledger_settlement_time_mismatch"):
        write()


def test_store_snapshot_preserves_nonmembers_without_attributing_their_bills(evidence):
    values, write = evidence
    ledger = values["ledger-pass1.json"]
    ledger.update(store_name=SHOP, source_total=4)
    page = ledger["pages"][0]
    member = page["rows"][0]
    member.update({"数量": "x1", "消费内容": "Synthetic", "入账": "￥79",
                   "美团点评": "￥79(券码:1111111111111，2222222222222)", "抖音团购": ""})
    guest = {**member, "单号": "GUEST", "美团点评": "￥20(券码:1111111111111，--)"}
    void = {**guest, "单号": "REISSUE", "状态": "已撤单(已重录)"}
    page.update(source_rows=4, store_rows=[member, guest, void, {**guest, "单号": "REISSUE"}])
    page["content_cells"] = [{"消费内容": ["Synthetic"], "数量": ["x1"]} for _ in range(4)]
    page["content_cells"][1] = {"消费内容": ["Synthetic"], "数量": []}
    payment = values["payments-pass1.json"]
    receipt = dict(transaction="TX", status="支付成功", method="Synthetic", amount="20", association="GUEST(20)",
                   time="2026-11-14 10:00:00", refund_time="", matched=False)
    payment.update(source_total=1)
    payment["pages"][0].update(source_rows=1, store_rows=[receipt])
    packet, _, report = write()
    assert len(packet.bills) == 1
    stats = report["store"]
    assert stats["ledger_rows"] == 4 and stats["single_normal_bills"] == 2
    assert stats["version_conflicts"] == 1 and stats["linked_payments"] == 1
    assert stats["paired_contents"] == {"bills": 1, "lines": 1, "unpaired_bills": 1}
    assert stats["channels"]["meituan"] == {
        "marked_bills": 2, "bills_with_unique_code": 1, "unique_codes": 1, "repeated_codes": 1,
        "missing_codes": 1, "identified": 1, "eligible_30": 0, "returned_30": 0}
    assert not any(s in json.dumps(report) for s in ("GUEST", "1111111111111", "13900000001"))
    assert report == write()[2]
    receipt["time"] = "2026-11-17 15:00:00"
    with pytest.raises(Stop, match="store_snapshot_time"):
        write()
    receipt["time"] = "2026-11-14 10:00:00"
    guest["消费门店"] = "Other"
    with pytest.raises(Stop, match="store_snapshot_bill"):
        write()
    page["store_rows"].pop()
    with pytest.raises(Stop, match="store_snapshot_page"):
        write()
