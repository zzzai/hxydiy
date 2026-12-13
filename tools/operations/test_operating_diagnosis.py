from collections import Counter
from datetime import datetime, time
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/member_sync"), str(ROOT / "hxy-server"), str(ROOT / "tools/operations")]

import diagnosis_owner as owner
import diagnosis_shadow as job
import operating_diagnosis as agent
from diagnosis_replay import replay
from tools.operations.test_pos_review import fixture, save_receipt

START, ONE, WEEK = job.START, job.ONE, job.WEEK
AT = datetime.combine(START, time(10, 2), job.TZ)
END = START - ONE
NAME = "精选草本泡"


def days():
    return {END - i*ONE: Counter({"other": 6, "other_cents": 60000, "group": 6 if i >= 7 else 3,
            "group_cents": 60000 if i >= 7 else 30000, "units": 10 if i >= 7 else 7,
            "marked": 6 if i >= 7 else 3, NAME: 10 if i >= 7 else 7, "other/"+NAME: 4,
            "group/"+NAME: 6 if i >= 7 else 3, "meituan/"+NAME: 6 if i >= 7 else 3,
            "meituan": 6 if i >= 7 else 3}) for i in range(21)}


def weekly(data, end):
    w = agent.total(data, end)
    return dict(start=str(end-6*ONE), through=str(end), card_bills=w["card"],
                projects={NAME: w[NAME]}, **{k: w[k] for k in ("bills", "gross_cents", "card_cents",
                                           "meituan", "douyin", "dual")})


def test_all_windows_cutoff_and_separate_outcomes():
    history = days()
    assert agent.decide(history, END-WEEK)["state"] == "observe"
    assert agent.decide(history, END)["state"] == "group_mix"
    assert agent.decide(history, END)["evidence"]["group_lower_weekdays"] == 7
    assert agent.decide(history, END)["evidence"]["group_drop"]["platform_split"]["meituan"] == [42, 21]
    case = [weekly(history, END)]
    earlier = replay(history, case)["cases"][0]
    assert earlier["outcome"] is None
    for i in range(1, 8):
        history[END + i*ONE] = history[END - WEEK]
    later = replay(history, case)["cases"][0]
    assert later["outcome"]["below_baseline"] is False
    assert {**later, "outcome": None} == earlier
    del history[END - ONE]
    assert agent.decide(history, END)["state"] == "gap"
    with pytest.raises(ValueError):
        replay(history, case)


def test_cross_platform_and_card_booked_once():
    data = fixture()
    ordinary = job.pos.summarize(*data)
    report, daily = job.pos.summarize(*data, project=agent.daily_totals)
    assert ordinary == report
    assert sum(d["dual/"+NAME] for d in daily.values()) == 2
    assert sum(d["group"] for d in daily.values()) == 1
    assert sum(d["card"] for d in daily.values()) == 2
    assert sum(d["other"] for d in daily.values()) == 1
    assert not any(v in str(daily) for v in ("PRIVATE", "123456789", "13900000000"))


def test_drivers_and_limits():
    base = days()
    for i in range(7):
        base[END - i*ONE] = base[END-WEEK].copy()
    base[END-WEEK].update(card=1, card_cents=600000)
    card = agent.decide(base, END)
    assert card["state"] == "card_mix" and card["suggestion"]["follow"] == "card_cents"
    for i in range(7):
        base[END-i*ONE].update(other=-3, other_cents=-30000)
    assert agent.decide(base, END)["state"] == "noncard"
    small = {dt: Counter(other=1) for dt in base}
    assert agent.decide(small, END)["state"] == "insufficient"
    assert agent.decide({}, END)["reason"] == "coverage_gap"
    assert owner.options(agent.decide(small, END)) == ["gap"]


def fake_source(shop):
    d = days()
    item = dict(store_id=shop, store_code=job.STORES[shop][1], origin="scheduled", observed=AT.isoformat(),
                full={"through": str(END)}, recent=weekly(d, END), previous=weekly(d, END-WEEK),
                quality=dict(closed_rows=231, excluded=0, no_quantity=0, package=0, unpaired=0),
                channels={k: dict(identified=0, eligible_30=0) for k in ("meituan", "douyin")}, payments={})
    return item, d, str(shop)*64


def setup(tmp_path, monkeypatch):
    inputs = {k: fake_source(k) for k in (1, 2)}
    monkeypatch.setattr(job, "sources", lambda base, day: inputs)
    proof = dict(version=1, checkpoint=AT.replace(minute=0).isoformat(), as_of=AT.isoformat(),
                 stores=[{"store_id": k, "trade": src[0]} for k, src in inputs.items()])
    path = tmp_path / f"{START}.json"
    output = tmp_path / "private"
    output.mkdir()
    path.write_text(json.dumps(proof))
    return path, output, inputs


def test_owner_only_append_and_finite_window(tmp_path, monkeypatch):
    path, output, inputs = setup(tmp_path, monkeypatch)
    before = path.read_bytes()
    def run(at):
        return job.run(at, tmp_path, tmp_path, output)
    for at in [AT - ONE, AT.replace(hour=9), AT + 14*ONE]:
        assert run(at) == "outside_window"
    assert not list(output.iterdir())
    assert run(AT) == "saved"
    assert run(AT) == "already_saved"
    assert path.read_bytes() == before
    result = owner.brief(output, AT)
    assert result["today"]["stores"]["1"]["state"] == "group_mix"
    assert result["today"]["stores"]["2"]["membership"]["status"] == "not_current"
    assert result["today"]["stores"]["2"]["group_cohorts"]["douyin"]["eligible_30"] == 0
    assert len(result["reviewed"]) == 0
    picks = {"1": "group", "2": "observe"}
    for digest, choice in [("0"*64, picks), (result["digest"], {**picks, "1": "send"})]:
        with pytest.raises(ValueError):
            owner.record(output, AT, START, digest, choice)
    assert owner.record(output, AT, START, result["digest"], picks) == "recorded"
    assert owner.record(output, AT, START, result["digest"], picks) == "already_recorded"
    with pytest.raises(ValueError):
        owner.record(output, AT, START, result["digest"], {**picks, "1": "observe"})
    assert owner.brief(output, AT)["reviewed"][str(START)] == picks
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in output.iterdir())
    assert owner.brief(output, AT+ONE)["today"] is None
    assert len(owner.brief(output, AT+20*ONE)["missing"]) == 13


@pytest.mark.parametrize("fault", ["wrong_shop", "changed", "stale", "duplicate", "missing", "future", "unpaired"])
def test_bad_input_isolated(tmp_path, monkeypatch, fault):
    path, output, inputs = setup(tmp_path, monkeypatch)
    data = json.loads(path.read_bytes())
    row = data["stores"][0]
    if fault == "wrong_shop":
        inputs[1] = inputs[2]
    if fault == "changed":
        row["trade"]["recent"]["bills"] += 1
    if fault == "stale":
        row["trade"]["full"]["through"] = str(END-ONE)
    if fault == "duplicate":
        data["stores"].append(row)
    if fault == "missing":
        inputs.pop(1)
    if fault == "future":
        inputs[1][0]["observed"] = (AT+ONE).isoformat()
    if fault == "unpaired":
        row["trade"]["quality"]["unpaired"] = inputs[1][0]["quality"]["unpaired"] = 1
    path.write_text(json.dumps(data))
    stores = job.build(AT, tmp_path, tmp_path, output)["stores"]
    assert stores["1"]["state"] == "gap"
    assert stores["2"]["state"] == "group_mix"


def test_utc_receipt_and_failure_closed(tmp_path):
    first = save_receipt(tmp_path, 1, "applied_verified")
    save_receipt(tmp_path, 2, "no_new")
    assert set(job.sources(tmp_path, START)) == {1, 2}
    (first/"source/ledger-pass1.json").write_text("null")
    assert set(job.sources(tmp_path, START)) == {2}
    assert set(job.sources(tmp_path, START+ONE)) == set()


def test_membership_never_guesses():
    row = dict(membership=dict(current=dict(state="on_time", through=str(END)), partial=True,
               cohort=dict(through=str(END), before=str(END-WEEK), initial=12, additional=3, still_one=8, excluded=1)))
    assert job.member_status(row, END)["status"] == "partial"
    row["membership"]["partial"] = False
    assert job.member_status(row, END)["additional"] == 3
    row["membership"]["cohort"]["excluded"] = 0
    with pytest.raises(ValueError):
        job.member_status(row, END)


def test_daily_and_review_record_until_trial_ends(tmp_path, monkeypatch):
    path, output, inputs = setup(tmp_path, monkeypatch)
    baseline = json.loads(path.read_text())
    for i in range(14):
        now = AT + i * ONE
        end = now.date() - ONE
        capture = dict(baseline, checkpoint=now.replace(minute=0).isoformat(), as_of=now.isoformat())
        for row in capture["stores"]:
            k = row["store_id"]
            daybins = {dt+i*ONE: val for dt, val in days().items()}
            if i >= 7:
                for n in range(7):
                    daybins[end - WEEK - n*ONE] = days()[END].copy()
            trade = row["trade"]
            trade.update(observed=now.isoformat(), full=dict(through=str(end)),
                         recent=weekly(daybins, end), previous=weekly(daybins, end-WEEK))
            inputs[k] = trade, daybins, "a"*64
        (tmp_path/f"{now.date()}.json").write_text(json.dumps(capture))
        assert job.run(now, tmp_path, tmp_path, output) == "saved"
        info = owner.brief(output, now)
        if i >= 7:
            assert info["today"]["stores"]["2"]["follow_up"]["below_baseline"]
        picks = {"1": "group", "2": "noncard"} if i < 7 else {"1": "observe", "2": "observe"}
        if 0 < i < 7:
            assert info["evaluation"]["1"]["same_rule_focus"]
            assert info["evaluation"]["2"]["same_choice_focus"]
        assert owner.record(output, now, now.date(), info["digest"], picks) == "recorded"
    assert job.run(AT + 14*ONE, tmp_path, tmp_path, output) == "outside_window"
    result = owner.brief(output, AT + 14*ONE)
    assert result["counts"]["1"]["tracked"] == 7
    assert result["phase"] == "finished" and result["today"] is None
    assert len(result["reviewed"]) == 14
    for key, metric in (("1", "group"), ("2", "noncard_cents")):
        stats = result["evaluation"][key]
        assert len(stats["ai_follow_up"]) == 7 and stats["ai_pending"] == 0
        assert all(v["status"] == "observed" and v["metric"] == metric
                   for v in stats["ai_follow_up"].values())
        assert stats["ai"] == {"starts": 1, "continued": 6}
    assert len(list(output.iterdir())) == 28 and not result["missing"]


def test_missing_date_or_inconsistent_review(tmp_path, monkeypatch):
    path, output, inputs = setup(tmp_path, monkeypatch)
    review = json.loads(path.read_bytes())
    review["as_of"] = (AT - ONE).isoformat()
    path.write_text(json.dumps(review))
    with pytest.raises(ValueError):
        job.run(AT, tmp_path, tmp_path, output)
    with pytest.raises(ValueError, match="invalid_file"):
        job.run(AT + ONE, tmp_path, tmp_path, output)
    assert not list(output.iterdir())


def test_no_symlink_no_free_text_and_baseline_revisions(tmp_path, monkeypatch):
    path, output, inputs = setup(tmp_path, monkeypatch)
    link = tmp_path/"link"
    link.symlink_to(path)
    with pytest.raises(ValueError):
        job.load(link)
    proof = json.loads(path.read_bytes())
    row = proof["stores"][0]
    row["membership"] = {"current": {"state": "PRIVATE"}}
    old = agent.decide(days(), END)
    old["evidence"]["pairs"]["card"] = [4, 5]
    result = job.one_store([row], inputs[1], AT, old)
    assert result["follow_up"]["status"] == "changed_or_short_baseline"
    assert "PRIVATE" not in json.dumps(result)


def test_calendar_distinguishes_waiting_from_missing_without_reusing_yesterday(tmp_path, monkeypatch):
    path, output, _ = setup(tmp_path, monkeypatch)
    first = AT.replace(hour=0, minute=0)
    for now, phase in [(first - ONE, "before_trial"), (first, "scheduled"),
                       (AT.replace(hour=9, minute=59), "scheduled"), (AT, "awaiting_snapshot")]:
        view = owner.brief(output, now)
        assert view["phase"] == phase
        assert view["missing"] == [] and view["today"] is None and "digest" not in view
    due = owner.brief(output, AT.replace(minute=10))
    assert due["missing"] == [str(START)] and due["phase"] == "missing"
    assert job.run(AT, tmp_path, tmp_path, output) == "saved"
    assert owner.brief(output, AT)["phase"] == "ready"
    morning = owner.brief(output, first+ONE)
    assert morning["today"] is None and morning["missing"] == [] and not morning["reviewed"]
    assert owner.brief(output, first+2*ONE)["missing"] == [str(START+ONE)]
    assert owner.brief(output, first+14*ONE)["phase"] == "finished"


def test_noncard_split_keeps_cents_and_excludes_card_volume():
    pairs = dict(noncard=[73, 60], noncard_cents=[1025266, 759300], card=[3, 13])
    impacts = owner.noncard_change(pairs)
    assert sum(impacts.values()) == -265966
    assert impacts["volume_cents"] == -182582
    assert owner.noncard_change(dict(noncard=[0, 18], noncard_cents=[0, 5000])) is None
    assert owner.noncard_change(dict(noncard=[2, 0], noncard_cents=[100, 0])) is None


def test_review_tracks_selected_metric_and_prioritizes_new_evidence():
    import copy
    first = agent.decide(days(), END)
    changed = copy.deepcopy(first)
    changed["evidence"]["group_drop"]["item"] = "招牌草本泡"
    gap = dict(state="gap", reason="no_fresh_close")
    stream = {START: first, START+ONE: first, START+2*ONE: changed, START+3*ONE: gap,
              START+4*ONE: first, START+6*ONE: first}
    choices = {START: "noncard", START+ONE: "noncard", START+2*ONE: "group",
               START+3*ONE: "gap", START+6*ONE: "group"}
    stats = owner.assess(stream, choices)
    assert (stats["rule"]["starts"], stats["rule"]["continued"]) == (4, 1)
    assert (stats["ai"]["starts"], stats["ai"]["continued"]) == (3, 1)
    assert stats["different"] == 2 and stats["compared"] == 4
    assert stats["unreviewed"] == 1 and stats["held"] == 1
    assert not stats["ai_follow_up"]
    later = copy.deepcopy(first)
    for pair in later["evidence"]["pairs"].values():
        pair[0] = pair[1]
    later["evidence"]["pairs"]["noncard_cents"][1] += 100
    stream[START+WEEK] = later
    follow = owner.assess(stream, choices)["ai_follow_up"][str(START)]
    assert follow["metric"] == "noncard_cents" and follow["later"] == follow["current"] + 100
    later["evidence"]["pairs"]["bills"][0] += 1
    assert owner.assess(stream, choices)["ai_follow_up"][str(START)] == {"status": "baseline_changed"}
    stream[START+WEEK] = gap
    assert owner.assess(stream, choices)["ai_follow_up"][str(START)] == {"status": "unavailable"}


def test_edited_or_wrong_day_opinion_never_counts(tmp_path, monkeypatch):
    _, output, _ = setup(tmp_path, monkeypatch)
    job.run(AT, tmp_path, tmp_path, output)
    row = owner.brief(output, AT)
    owner.record(output, AT, START, row["digest"], {"1": "group", "2": "observe"})
    path = output / f"review-{START}.json"
    opinion = json.loads(path.read_text())
    bad = dict(opinion, date=str(START+ONE))
    path.write_text(json.dumps(bad))
    with pytest.raises(ValueError):
        owner.brief(output, AT)
    opinion["decisions"]["2"]["choice"] = "send"
    path.write_text(json.dumps(opinion))
    with pytest.raises(ValueError):
        owner.brief(output, AT)


def test_not_yet_mature_and_missing_follow_up_are_separate(tmp_path, monkeypatch):
    _, output, _ = setup(tmp_path, monkeypatch)
    job.run(AT, tmp_path, tmp_path, output)
    view = owner.brief(output, AT)
    owner.record(output, AT, START, view["digest"], {"1": "group", "2": "observe"})
    early = owner.brief(output, (AT + WEEK).replace(hour=9))["evaluation"]
    assert early["1"]["ai_pending"] == 1 and not early["1"]["ai_follow_up"]
    assert early["2"]["ai_pending"] == 0 and early["2"]["different"] == 1
    late = owner.brief(output, (AT + WEEK).replace(minute=10))["evaluation"]
    assert late["1"]["ai_pending"] == 0
    assert late["1"]["ai_follow_up"][str(START)] == {"status": "unavailable"}
    assert not late["2"]["ai_follow_up"]


def test_platform_changes_break_continuity_and_cash_recovery_is_not_a_decline():
    import copy
    first = agent.decide(days(), END)
    second = copy.deepcopy(first)
    split = second["evidence"]["group_drop"]["platform_split"]
    split["meituan"], split["douyin"] = split["douyin"], split["meituan"]
    assert owner.focus("group", first) != owner.focus("group", second)
    first["evidence"]["pairs"]["card_cents"] = [150000, 10000]
    second["evidence"]["pairs"]["card_cents"] = [10000, 150000]
    assert owner.focus("card", first) != owner.focus("card", second)


def test_previous_card_peak_and_same_weekday_concentration_reconcile(tmp_path, monkeypatch):
    _, output, inputs = setup(tmp_path, monkeypatch)
    bins = days()
    bins[END - WEEK].update(card=2, card_cents=120000)
    bins[END - ONE]["other_cents"] -= 5000
    bins[END]["other_cents"] -= 10000
    detail = job.concentrations(bins, END)
    assert detail["previous_card_peak"] == {"day": str(END-WEEK), "bills": 2, "cents": 120000}
    assert [r["day"] for r in detail["noncard_drops"]] == [str(END), str(END-ONE)]
    assert detail["noncard_drops"][0]["compared_to"] == str(END-WEEK)
    assert detail["other_days_delta_cents"] == -150000
    assert sum(r["delta_cents"] for r in detail["noncard_drops"]) + detail["other_days_delta_cents"] == -225000
    bins[END]["other_cents"] += 300000
    assert not job.concentrations(bins, END)["noncard_drops"]
    assert job.run(AT, tmp_path, tmp_path, output) == "saved"
    view = owner.brief(output, AT)
    for shop, (_, data, _) in inputs.items():
        evidence = view["today"]["stores"][str(shop)]
        assert evidence["concentrations"] == job.concentrations(data, END)
        assert evidence["concentrations"]["previous_card_peak"] is None
        assert view["evaluation"][str(shop)]["noncard_change"]["volume_cents"] == -210000
