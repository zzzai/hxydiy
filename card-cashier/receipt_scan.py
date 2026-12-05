"""DeepSeek vision prefill for a photographed settlement receipt.

The scan is an input helper only; it never posts a debit. The cashier must
review the fields and confirm them through the normal manual-debit route.
"""
import base64
import json
import os
import re
import urllib.error
import urllib.request

from catalog import RuleError

MAX_BYTES = 8 * 1024 * 1024
ENDPOINT = "https://api.deepseek.com/chat/completions"
DEFAULT_MODEL = "deepseek-flash"
MIME = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}

PROMPT = """你是荷塘悦色收银台的小票识别助手。只读取图片中清晰可见的文字，不猜测缺失内容。
请输出一个 JSON 对象，不要输出 Markdown，不要输出解释。字段：
- bill_no: 结账单号，字符串；看不清填空字符串
- hand_tag: 手牌号，字符串；看不清填空字符串
- room: 房间号，字符串；看不清填空字符串
- technician: 技师编号，多个用 / 分隔；看不清填空字符串
- payment_label: 付款方式或付款门店，字符串；看不清填空字符串
- note: 备注，字符串；不要输出完整手机号，手机号只保留后四位，例如 ****8888
- total_cents: 合计金额（单位分，整数）；看不清填 0
- confidence: high、medium 或 low
- warnings: 字符串数组，列出看不清或可能不一致的地方
不要编造项目、金额、单号或技师。"""


def sniff(data):
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "WEBP"
    return None


def _text(value, limit=80):
    if not isinstance(value, str):
        return ""
    value = value.strip()
    value = re.sub(r"(?<!\d)1[3-9]\d{9}(?!\d)",
                   lambda m: "****" + m.group(0)[-4:], value)
    return value[:limit]


def _total(value):
    if type(value) is int:
        return value if 0 <= value <= 10**12 else 0
    if isinstance(value, float):
        return int(round(value))
    if isinstance(value, str) and re.fullmatch(r"\d+(?:\.\d{1,2})?", value.strip()):
        return int(round(float(value.strip()) * 100))
    return 0


def scan(image, api_key=None):
    kind = sniff(image or b"")
    if not kind:
        raise RuleError("请上传 JPG、PNG 或 WebP 小票照片")
    if len(image) > MAX_BYTES:
        raise RuleError("小票照片不能超过 8 MB")
    api_key = (api_key or os.environ.get("CARD_AI_API_KEY", "")).strip()
    if not api_key:
        raise RuleError("小票识别服务尚未配置", 503)
    data_url = "data:" + MIME[kind] + ";base64," + base64.b64encode(image).decode("ascii")
    payload = {
        "model": os.environ.get("CARD_AI_MODEL", DEFAULT_MODEL),
        "thinking": {"type": "disabled"},
        "max_tokens": 700,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": [
                {"type": "text", "text": "识别这张收银小票，输出约定 JSON。"},
                {"type": "image_url", "image_url": {"url": data_url}},
            ]},
        ],
    }
    request = urllib.request.Request(
        os.environ.get("CARD_AI_BASE_URL", "https://api.deepseek.com").rstrip("/") + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=50) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise RuleError("识别服务暂不可用，请稍后重试或手工填写", 503) from None
    except (urllib.error.URLError, TimeoutError):
        raise RuleError("识别服务连接失败，请稍后重试或手工填写", 503) from None
    try:
        content = json.loads(body)["choices"][0]["message"]["content"]
        data = json.loads(content)
    except (KeyError, IndexError, TypeError, ValueError):
        raise RuleError("未能识别这张小票，请换清晰照片或手工填写", 422) from None
    result = {
        "bill_no": _text(data.get("bill_no")),
        "hand_tag": _text(data.get("hand_tag"), 40),
        "room": _text(data.get("room"), 40),
        "technician": _text(data.get("technician"), 40),
        "payment_label": _text(data.get("payment_label"), 40),
        "note": _text(data.get("note")),
        "total_cents": _total(data.get("total_cents")),
        "confidence": data.get("confidence") if data.get("confidence") in ("high", "medium", "low") else "low",
        "warnings": [_text(x, 120) for x in data.get("warnings", []) if isinstance(x, str)][:8],
    }
    if not any(result[k] for k in ("bill_no", "hand_tag", "room", "technician", "total_cents")):
        raise RuleError("票面关键字段看不清，请换清晰照片或手工填写", 422)
    return result
