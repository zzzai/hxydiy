"""Conservative daily meeting evidence from already authorized ASR output."""

import math
import re
from collections.abc import Mapping, Sequence

# A subject and a settled action must be audible in one short, contiguous passage.
_SUBJECT = re.compile(
    r"打水房|足疗区|煮药区|收银台|仓库|茶水区|卫生间|淋浴间|休息区|通道|房间|"
    r"药材|草本包|护理盐|耗材|毛巾|浴巾|防滑垫|货架|库存|布草|"
    r"巡检|整改|清洁|消毒|交接班|排班|技师|新同事|岗前|复练|接待|服务话术|"
    r"顾客约定|会员回访|顾客回访|投诉|差评|收货|配送|到货|领用|盘点|安全出口"
)
_VERB = r"(?:移走|移到|清点|核对|领用|签收|收货|检查|复查|复核|盘点|收起|更换|换好|消毒|清洁|擦洗|回访|联系|处理|登记|陪练|复练|带练|培训|补货|补齐|交接|跟进|关闭|开放|清空|修好|摆放)"
_SETTLED = re.compile(
    rf"(?:由|交给|安排)(?:当班|值班|早班|晚班|午班)?(?:店长|技师|前台|同事|[0-9０-９]{{1,3}}号)"
    rf"[^。！？!?\n，,；;]{{0,14}}{_VERB}"
    rf"|(?:今天|明天|今晚|本班|当班|早班|午班|晚班|交班)(?:前|后|时|再|先|来|要|会|负责|统一|全部|重新|逐一|一次|一遍|我们|去|做){{0,4}}{_VERB}"
    rf"|(?:已确认|已经|已完成|已)(?:全部|逐一|重新|按单|现场|全部完成|进行|完成|正常){{0,3}}{_VERB}"
    rf"|(?:决定|确定|统一)(?:先|今天|明天|当班|暂停|暂时|重新|正常|由店长|照常){{0,3}}{_VERB}"
    r"|(?:维持|沿用|照旧执行)(?:原有|原来|原定|原)?(?:安排|计划|排班|流程|做法)"
    r"|(?:继续)?按原(?:来|有|定)?(?:安排|计划|排班|流程)(?:执行|领用|进行|交接|办理|处理|发放|收货)"
)
_UNCERTAIN = re.compile(
    r"[?？]|是否|能否|要不要|是不是|能不能|行不行|[吗么呢](?:[，。！,.!?？;；]|\s|$)|谁来|怎么办|不知道|没(?:有)?决定|还没定|尚未|未确定|不确定|"
    r"比如|举例|例如|假如|假设|如果|举个例|试麦|录音测试|我们假装|"
    r"隔壁店|另一家店|别的门店|别的店|不在本店|电视剧|播放广告|广告词|"
    r"(?:不是|并非|不能|不要|没让|没安排)(?:今天|本店|由|交给|安排|继续|按原)"
)
# Explicit negation or a correction can qualify an earlier passage, even across parts.
_NEGATED_ACTION = re.compile(
    r"(?:没(?:有)?|未曾?|并非|无需|不(?:再|用|要|是|必|能|会|应)?)"
    r"(?:再|继续|按时|正式|明确|提前|打算|需要|准备|曾经|负责)*"
    rf"(?:由|让|请|安排|交给|指定|执行|采用|维持|沿用|按原|决定|确认|完成|{_VERB})"
)
_QUALIFIED = re.compile(
    r"取消|作废|撤(?:回|销)|不算数|不作数|说错了|更正|暂缓|推迟|不成立|"
    r"收回(?:刚才|刚刚|前面|上面|上一|原定|这|那|安排|决定)|"
    r"比如|举例|例如|例句|例子|假如|假设|假装|如果|试音|试麦|录音测试|测试录音|"
    r"隔壁(?:店|饭店|餐厅|超市)|另一家店|别的门店|别的店|不在本店|电视剧|广告词"
)
_TIME_LEAD = re.compile(r"^(?:今天|明天|今晚|本班|当班|早班|午班|晚班|交班)(?:前|后|时)?")
_TEST_WORDS = re.compile(
    r"^(?:(?:喂|你好|一二三四?|[1234]{1,4}|试音|试麦克风|试麦|"
    r"(?:测试|试试)(?:一下)?(?:录音|麦克风|声音)|(?:声音|麦克风|录音)(?:试音|测试)|"
    r"测试(?:开始|结束|完成)|开始|结束|好了|收到)[\s，,。.!！、;；]*)+$"
)
_SENTENCE = re.compile(r"[^。！？!?\r\n]+[。！？!?]?")
_PREFIX = re.compile(r"^\s*\[\d{1,2}:\d{1,2}(?::\d{1,2})?(?:\.\d{1,3})?\s*,\s*\d{1,2}:\d{1,2}(?::\d{1,2})?(?:\.\d{1,3})?\]\s*")


def _result(verdict, reason, evidence=()):
    return {"verdict": verdict, "reason": reason, "evidence": list(evidence)}


def _seconds(part):
    value = part.get("duration_seconds")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return 0
    return max(value, 0)


def _sentences(text):
    for match in _SENTENCE.finditer(text):
        value = _PREFIX.sub("", match.group().strip()).strip()
        if value:
            yield value


def _evidence(part, quote):
    return {
        "part_index": part["index"],
        "start_seconds": 0,
        "end_seconds": _seconds(part),
        "quote": quote,
    }


def _decision_in(part, text):
    previous = ""
    for sentence in _sentences(text):
        if len(sentence) > 200 or _UNCERTAIN.search(sentence):
            previous = ""
            continue
        action = _SETTLED.search(sentence)
        if action:
            if _SUBJECT.search(sentence):
                return _evidence(part, sentence)
            # A reply can finish the preceding shop issue only if it starts with the directive.
            passage = previous + sentence
            lead = _TIME_LEAD.match(sentence)
            if (previous and _SUBJECT.search(previous) and action.start() in (0, lead.end() if lead else 0)
                    and len(passage) <= 240 and passage in text):
                return _evidence(part, passage)
        previous = sentence
    return None


def judge_transcribed_parts(parts: Sequence[Mapping]) -> dict:
    """Return only verbatim, replayable evidence; unrecognized speech goes to review."""
    if not parts:
        return _result("review", "缺少可核对的原声片段，请回听。")
    usable = []
    for part in parts:
        index = part.get("index")
        text = part.get("text")
        if (not isinstance(index, int) or isinstance(index, bool) or index < 0 or not _seconds(part)
                or part.get("asr_status") != "transcribed" or not isinstance(text, str) or not text.strip()):
            return _result("review", "有片段未取得可核对的转写，请回听原音。")
        usable.append((part, text.strip()))

    tests = []
    evidence = None
    qualified = False
    for part, text in usable:
        sentences = list(_sentences(text))
        if sentences and len(text) <= 180 and all(_TEST_WORDS.fullmatch(s) for s in sentences):
            tests.append(_evidence(part, text))
            continue
        if any((_NEGATED_ACTION.search(s) or _QUALIFIED.search(s)) and not _TEST_WORDS.fullmatch(s)
               for s in sentences):
            qualified = True
        if evidence is None:
            evidence = _decision_in(part, text)
    if len(tests) == len(usable):
        return _result("invalid", "全部可辨认发言仅为试音，没有门店议题。", tests[:3])
    if qualified:
        return _result("review", "转写含否定、变更或示例，请回听原音确认实际安排。")
    if evidence:
        return _result("valid", "原声提到本店工作和明确安排或已完成的交接事项。", [evidence])
    return _result("review", "还需听原音确认本店议题及本次结论或安排。")
