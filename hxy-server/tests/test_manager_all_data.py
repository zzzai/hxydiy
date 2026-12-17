"""HTTP-level contract smoke for manager all-data + AI routes (synthetic SQLite)."""
import json
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.api import manager_records as routes
from app.core.config import settings
from app.db.session import Base
from app.models import AuditLog, MembershipCard, MembershipConsumptionBatch, MembershipConsumptionBill, MembershipConsumptionLine, Staff, StaffScopeAssignment
from app.services import manager_records as records
from test_member_followups import env, header

BASE = "/api/v1/admin/v2/manager"


def _now():
    return datetime.now(UTC)


@pytest.fixture
def all_data(env, monkeypatch):
    client, sessions, _ = env
    client.app.include_router(routes.router, prefix="/api/v1")
    Base.metadata.create_all(sessions.kw["bind"])
    now = _now()
    with sessions.begin() as db:
        db.add(Staff(id=4, store_id=1, username="fake-4", name="店员4", password_hash="unused", role="staff", technician_id=None))
        db.add(StaffScopeAssignment(id=401, staff_id=4, scope_type="store", scope_id=1, role="store_staff", status="active"))
        db.add(MembershipCard(id=1, user_id=1, store_id=1, source=settings.member_source, source_card_key="card-a",
                              card_type="stored", started_at=now - timedelta(days=30), balance_cents=27400,
                              status="active", observed_at=now))
        db.flush()
        db.add(MembershipConsumptionBatch(id=1, source=settings.member_source, store_id=1, batch_key="batch-a",
                                          source_snapshot_sha256="a" * 64, manifest_sha256="b" * 64,
                                          query_range_start=now - timedelta(days=30), query_range_end=now,
                                          observed_at=now, status="applied", evidence_ref="synthetic"))
        db.flush()
        db.add(MembershipConsumptionBill(
            id=1, batch_id=1, source=settings.member_source, store_id=1, source_bill_no="BILL-1",
            bill_type="service", bill_status="normal_settled", occurred_at=now - timedelta(days=1),
            currency="CNY", store_price_total_cents=8900, settled_total_cents=5900,
            attribution_status="owned", refund_status="unknown", source_row_sha256="c" * 64,
            content_sha256="d" * 64, raw_evidence_ref="synthetic", user_id=1, card_id=1,
        ))
        db.flush()
        db.add(MembershipConsumptionLine(id=1, bill_id=1, line_order=1, description="精选草本泡",
                                         quantity=1, settled_cents=5900, line_sha256="e" * 64))
    monkeypatch.setattr(records, "read_report_source", lambda phone, report_id=None, **kw: (
        {"items": [{"report_id": "R1", "reported_at": now, "title": "检测报告"}], "limit": 20, "offset": 0, "has_more": False}
        if report_id is None else
        {"report_id": "R1", "reported_at": now, "title": "检测报告",
         "physiques": [{"name": "痰湿质", "score": 65.0}, {"name": "平和质", "score": 80.0}],
         "risk_estimate": [{"code": "sleepProblems", "name": "睡眠问题", "value": "轻风险", "value_desp": "轻风险", "value_ext": ""},
                           {"code": "immunity", "name": "免疫力", "value": "正常", "value_desp": "正常", "value_ext": ""}],
         "physical_therapy_index": [], "meridian_bar_chart": [],
         "heart_rate": 59.0, "blood_oxygen": 98.0, "moisture": 0,
         "original_report_url": "https://yk.qianmaitcm.com/print_smart_healthcare/#/discriminateRingReport?reportId=R1"}
    ))
    return client, sessions


def test_member_directory_record_and_store_scope(all_data, monkeypatch):
    client, sessions = all_data
    directory = client.get(BASE + "/member-directory", headers=header(1))
    assert directory.status_code == 200, directory.text
    assert directory.json()["total"] == 1
    item = directory.json()["items"][0]
    assert item["phone"] and "****" in item["phone_masked"]
    assert item["balance_cents"] == 27400 and item["total_settled_cents"] == 5900
    record = client.get(BASE + "/member-records/1", headers=header(1))
    assert record.status_code == 200, record.text
    data = record.json()
    assert data["member"]["phone"] and data["member"]["member"] == "合成会员"
    assert data["cards"][0]["balance_cents"] == 27400
    assert data["consumption"]["total_settled_cents"] == 5900
    assert data["consumption"]["items"][0]["projects"][0]["name"] == "精选草本泡"
    assert client.get(BASE + "/member-records/2", headers=header(1)).status_code == 404
    assert client.get(BASE + "/member-records/1", headers=header(2)).status_code == 404
    assert client.get(BASE + "/member-records/1?store_id=2", headers=header(1)).status_code == 422
    # Full store data is open to same-store technicians and staff (user authorized
    # customer consent + staff access); other stores stay 404.
    for who in (11, 12):
        assert client.get(BASE + "/member-directory", headers=header(who)).status_code == 200
        assert client.get(BASE + "/member-records/1", headers=header(who)).status_code == 200
    assert client.get(BASE + "/member-directory", headers=header(21)).status_code == 200
    assert client.get(BASE + "/member-records/1", headers=header(21)).status_code == 404
    # Plain store staff role (non-technician) also gets same-store full data.
    from app.api.admin import create_staff_token
    from app.core.staff_access import bind_staff_request_scope, reset_staff_request_scope, staff_read_only_request_allowed
    # The synthetic test app only mounts routers, not main.py's scope-binding
    # middleware; verify the allowlist separately and stub the request-scope
    # check for this HTTP call.
    for method, path, expected in (
        ("GET", "/api/v1/admin/v2/manager/member-directory", True),
        ("GET", "/api/v1/admin/v2/manager/member-records/1", True),
        ("GET", "/api/v1/admin/v2/manager/member-records/1/tcm-reports/R1", True),
        ("GET", "/api/v1/admin/v2/manager/revenue-overview", True),
        ("POST", "/api/v1/admin/v2/manager/ai/ask", True),
        ("POST", "/api/v1/admin/v2/manager/ai/member-analysis", True),
        ("POST", "/api/v1/admin/v2/manager/ai/member-segments", True),
        ("GET", "/api/v1/admin/v2/manager/daily", False),
        ("POST", "/api/v1/admin/v2/manager/daily/submit", False),
    ):
        token = bind_staff_request_scope(method, path)
        try:
            assert staff_read_only_request_allowed() is expected, (method, path)
        finally:
            reset_staff_request_scope(token)
    monkeypatch.setattr("app.domain.staff_workspaces.staff_read_only_request_allowed", lambda: True)
    staff_headers = {"Authorization": "Bearer " + create_staff_token(4, "staff")}
    assert client.get(BASE + "/member-directory", headers=staff_headers).status_code == 200
    assert client.get(BASE + "/member-records/1", headers=staff_headers).status_code == 200
    with sessions.begin() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "manager_view_member_record").limit(1)) is not None


def test_tcm_revenue_and_wellness(all_data):
    client, sessions = all_data
    tcm = client.get(BASE + "/member-records/1/tcm-reports", headers=header(1))
    assert tcm.status_code == 200 and tcm.json()["items"][0]["report_id"] == "R1"
    detail = client.get(BASE + "/member-records/1/tcm-reports/R1", headers=header(1))
    assert detail.status_code == 200 and detail.json()["physiques"][0]["name"] == "痰湿质"
    assert len(detail.json()["risk_estimate"]) == 2 and detail.json()["risk_estimate"][0]["value"] == "轻风险"
    assert detail.json()["original_report_url"].startswith("https://yk.qianmaitcm.com/")
    assert client.get(BASE + "/member-records/1/tcm-reports/R1", headers=header(11)).status_code == 200
    assert client.get(BASE + "/member-records/1/tcm-reports/R1", headers=header(21)).status_code == 404
    revenue = client.get(BASE + "/revenue-overview?days=30", headers=header(1))
    assert revenue.status_code == 200, revenue.text
    assert revenue.json()["last_30_days"]["settled_cents"] == 5900
    assert revenue.json()["projects"][0]["name"] == "精选草本泡"
    wellness = client.get(BASE + "/wellness-overview", headers=header(1))
    assert wellness.status_code == 200, wellness.text
    assert wellness.json()["members_with_reports"] == 1
    assert any(row["name"] == "痰湿质" for row in wellness.json()["physiques"])
    risk = next(row for row in wellness.json()["risks"] if row["name"] == "睡眠问题")
    assert risk["light"] == 1 and risk["abnormal"] == 1


def test_ai_member_and_store_endpoints(all_data, monkeypatch):
    client, sessions = all_data
    from app.services import manager_ai

    manager_ai._CACHE.clear()
    manager_ai._DAILY_COUNTS.clear()
    captured = []

    def fake_call(messages, *, max_tokens=1400):
        captured.append(messages)
        prompt = messages[-1]["content"]
        if "question" in prompt:
            return '{"answer":"今日先处理巡检问题，优先跟进高价值会员。","sources":["工作台"],"cautions":[],"data_gaps":[]}', {}
        if '"segments"' in prompt and '"totals"' in prompt:
            return ('{"headline":"先回访首访高潜会员","summary":"规则分层覆盖全店","segments":['
                    '{"key":"first_visit_recent","description":"首访后近期回访，确认体验与下次时间","follow_up":{"should_follow_up":"暂不联系","timing":"本周内","channel":"电话或企微","approach":"先问体验再约下次","avoid":"不推高客单"}},'
                    '{"key":"high_balance_dormant","description":"高余额未到店优先激活","follow_up":{"timing":"本周内","channel":"电话","approach":"核实卡权益","avoid":"不推新卡"}}],'
                    '"cautions":["仅作参考"],"data_gaps":[],"next_focus":"先回访首访高潜会员"}', {})
        if "tcm_latest" in prompt:
            return '{"segment":"高余额待激活","summary":"会员有储值余额并到店消费，可做轻回访。","priority":"medium","reasons":["有余额","近期有消费"],"next_action":"本周电话回访","suggested_services":["草本泡"],"followup_script":"您好，想了解下上次体验如何？","follow_up":{"should_follow_up":"建议跟进","timing":"本周内","channel":"电话","approach":"先问体验再约下次","avoid":"不推高客单"},"cautions":["非诊断"],"data_gaps":[]}', {}
        return '{"headline":"先跟进高余额会员","summary":"门店会员余额充足","findings":["有储值余额"],"actions":["安排轻回访"],"cautions":["不推高客单"],"data_gaps":[]}', {}

    monkeypatch.setattr(manager_ai, "_call", fake_call)
    analysis = client.post(BASE + "/ai/member-analysis", headers=header(1), json={"member_id": 1})
    assert analysis.status_code == 200, analysis.text
    assert analysis.json()["priority_label"] == "可安排跟进"
    assert analysis.json()["followup_script"]
    assert analysis.json()["segment"] == "首访高潜"
    assert analysis.json()["follow_up"]["should_follow_up"] == "建议跟进" and analysis.json()["follow_up"]["timing"] == "本周内"
    assert analysis.json()["generated_at"].endswith("+08:00")
    assert "138" not in json_text(analysis) and "合成会员" not in json_text(analysis)
    advice = client.post(BASE + "/ai/store-advice", headers=header(1), json={"signals": {"issues": 2}})
    assert advice.status_code == 200 and advice.json()["findings"]
    assert advice.json()["generated_at"].endswith("+08:00")
    assert client.post(BASE + "/ai/member-analysis", headers=header(11), json={"member_id": 1}).status_code == 200
    assert client.post(BASE + "/ai/member-analysis", headers=header(21), json={"member_id": 1}).status_code == 404
    segments = client.post(BASE + "/ai/member-segments", headers=header(11), json={})
    assert segments.status_code == 200, segments.text
    seg = segments.json()
    assert seg["total_members"] == 1 and seg["assigned_count"] == 1 and seg["coverage_complete"] is True
    assert seg["segments"][0]["key"] == "first_visit_recent" and seg["segments"][0]["name"] == "首访高潜" and seg["segments"][0]["count"] == 1
    # Rules decide who/whether to follow up; wording service cannot change that.
    assert seg["segments"][0]["follow_up"]["should_follow_up"] == "建议跟进"
    assert seg["segments"][0]["follow_up"]["timing"] == "首访后 7–14 天"
    assert "体验回访" in seg["segments"][0]["description"] and seg["strategy_enhanced"] is False
    assert seg["generated_at"].endswith("+08:00")
    assert client.post(BASE + "/ai/member-segments", headers=header(21), json={}).status_code == 200
    ask = client.post(BASE + "/ai/ask", headers=header(1), json={"question": "今天先做什么？", "signals": {"issues": 2}})
    assert ask.status_code == 200 and ask.json()["answer"]
    assert ask.json()["generated_at"].endswith("+08:00")
    assert client.post(BASE + "/ai/ask", headers=header(1), json={"question": "x" * 301}).status_code == 422
    member_prompts = []
    store_prompts = []
    for messages in captured:
        system = messages[0]["content"]
        user = json.loads(messages[-1]["content"])
        if "rule_segment" in user:
            member_prompts.append((system, user))
        else:
            store_prompts.append((system, user.get("store_context", user)))
    assert member_prompts and all("北京时间" in system and ctx["timezone"] == "Asia/Shanghai"
                                  and len(ctx["today"]) == 10 and ctx["today"][4] == "-"
                                  for system, ctx in member_prompts)
    assert store_prompts and all("北京时间" in system and ctx["timezone"] == "Asia/Shanghai"
                                 and ctx["as_of"].endswith("+08:00") for system, ctx in store_prompts)
    with sessions.begin() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "manager_ai_member_analysis").limit(1)) is not None
        assert db.scalar(select(AuditLog).where(AuditLog.action == "manager_ai_member_segments").limit(1)) is not None


def test_ai_quota_uses_beijing_day(monkeypatch):
    from app.services import manager_ai as module

    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 17)

    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return cls(2026, 12, 17, 23, 30)
            return cls(2026, 12, 18, 7, 30, tzinfo=tz)

    monkeypatch.setattr(module, "date", FixedDate)
    monkeypatch.setattr(module, "datetime", FixedDatetime)
    module._DAILY_COUNTS.clear()
    try:
        module._check_quota(999)
        assert list(module._DAILY_COUNTS) == [("2026-12-18", 999)]
    finally:
        module._DAILY_COUNTS.clear()


def json_text(response):
    return response.text
