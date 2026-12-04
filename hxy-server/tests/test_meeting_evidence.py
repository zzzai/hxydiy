import pytest

from app.domain.meeting_evidence import judge_transcribed_parts


def part(text, index=0, status="transcribed", seconds=22):
    return {"index": index, "text": text, "asr_status": status, "duration_seconds": seconds}


@pytest.mark.parametrize("speech", [
    "仓库护理盐已清点，今天按原计划领用。",
    "打水房的纸箱挡住了通道。今天由当班店长移到仓库，午班复查。",
    "毛巾按原计划发放。",
])
def test_short_work_decision_preserves_exact_evidence(speech):
    result = judge_transcribed_parts([part(speech, index=1)])
    assert result["verdict"] == "valid"
    evidence, = result["evidence"]
    assert evidence["quote"] in speech
    assert (evidence["part_index"], evidence["start_seconds"], evidence["end_seconds"]) == (1, 0, 22)


@pytest.mark.parametrize("speech", [
    "要不要今天安排店长清点仓库？", "听不清楚。", "明天去超市买菜。",
    "例如仓库护理盐已清点，今天按原计划领用。", "这个仓库还没决定由店长处理。",
    "昨天看电视剧，仓库护理盐已清点。", "今天我们在讨论工作。", "   ",
])
def test_uncertain_and_unrelated_speech_needs_review(speech):
    assert judge_transcribed_parts([part(speech)])["verdict"] == "review"


def test_full_test_only_and_missing_segments():
    assert judge_transcribed_parts([part("一二三，试麦克风，录音测试结束。")])["verdict"] == "invalid"
    assert judge_transcribed_parts([part("试音。"), part("不知在说什么", 1)])["verdict"] == "review"
    assert judge_transcribed_parts([part("仓库已清点。"),part("", 1, "failed")])["verdict"] == "review"
    assert judge_transcribed_parts([part("仓库已清点。", seconds=float("nan"))])["verdict"] == "review"
    assert judge_transcribed_parts([])["verdict"] == "review"

@pytest.mark.parametrize("speech", [
    "仓库没有安排店长清点。",
    "今天没安排店长清点仓库。",
    "关于仓库，今天不由店长盘点。",
    "仓库今天由店长盘点吗",
    "仓库今天是否由店长盘点",
    "仓库由店长负责，不用清点。今天按原计划清点？",
    "仓库今天由店长盘点。这个安排取消了。",
    "这段仅用来做试音，仓库今天由店长盘点。",
    "录音测试用例。仓库今天由店长盘点。",
    "假设现在开会。仓库今天由店长盘点。",
    "仓库。饭店今天由店长检查菜单。",
])
def test_negated_retracted_or_illustrative_instructions_need_playback(speech):
    result = judge_transcribed_parts([part(speech)])
    assert result["verdict"] == "review"
    assert result["evidence"] == []


@pytest.mark.parametrize("other", [
    "更正一下，刚才的安排作废。",
    "上一段是试音的例句。",
    "刚才没有安排店长清点。",
])
def test_later_part_can_disqualify_the_earlier_evidence(other):
    assert judge_transcribed_parts([part("仓库今天由店长盘点。"), part(other, 1)])["verdict"] == "review"


def test_a_microphone_check_can_precede_an_actual_work_decision():
    row = judge_transcribed_parts([part("试音。"), part("仓库今天由店长盘点。", 1)])
    assert row["verdict"] == "valid" and row["evidence"][0]["part_index"] == 1


def test_short_directive_can_refer_to_the_immediately_preceding_shop_issue():
    speech = "打水房的通道被纸箱堵住了。今天由店长移走。"
    row = judge_transcribed_parts([part(speech)])
    assert row["verdict"] == "valid" and row["evidence"][0]["quote"] == speech
