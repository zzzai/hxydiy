"""Prices from the Hetang Yuese service menu, in integer fen."""

import re


MAIN_MENU = (
    ("basic70", "初级专业", 70, 19990, 9990),
    ("basic90", "初级专业", 90, 25990, 9990),
    ("advanced70", "高级国医", 70, 25990, 12990),
    ("advanced90", "高级国医", 90, 29990, 12990),
    ("star70", "明星足疗", 70, 28990, 14990),
    ("star", "明星足疗", 90, 36990, 14990),
    ("spa70", "SPA", 70, 37990, 19990),
    ("model", "模特SPA", 90, 49990, 19990),
    ("crew", "空乘SPA", 100, 79990, 23990),
)
SMALL_MENU = (
    ("star-ear", "明星采耳", 30, 11990, 0),
    ("model-ear", "模特采耳", 50, 15990, 0),
    ("tea", "茶艺", 60, 23990, 0),
    ("face", "洗脸", 60, 25990, 0),
    ("feet", "修脚", 30, 7990, 0),
)
CATALOG = {sku: dict(sku=sku, name=name, minutes=minutes, price=price, extra_price=extra)
           for sku, name, minutes, price, extra in MAIN_MENU + SMALL_MENU}

CUSTOM_SKU = "custom-price"
MAX_AMOUNT_FEN = 10**12
CATALOG[CUSTOM_SKU] = dict(sku=CUSTOM_SKU, name="自定义金额项目", minutes=None, price=None, extra_price=0)


def menu_items():
    items = [{**CATALOG[row[0]], "group": group}
             for group, rows in (("main", MAIN_MENU), ("small", SMALL_MENU)) for row in rows]
    if CUSTOM_SKU in CATALOG:
        items.append({**CATALOG[CUSTOM_SKU], "group": "custom"})
    return items


class RuleError(ValueError):
    def __init__(self, message, status=400, *, code=None):
        super().__init__(message)
        self.status = status
        self.code = code


def line_key(line):
    return line["sku"], line.get("line_id", "")


def calculate(items, *, previous_lines=()):
    if not isinstance(items, list) or not items:
        raise RuleError("请选择消费项目")
    lines, seen = [], set()
    for item in items:
        fields = {"sku", "qty", "extra"}
        if isinstance(item, dict) and item.get("sku") == CUSTOM_SKU:
            fields.add("amount_fen")
            fields.update(item.keys() & {"description", "line_id", "kind", "units", "waived_fen"})
        if isinstance(item, dict) and "named_qty" in item:
            fields.add("named_qty")
            if "selected_qty" in item:
                fields.add("selected_qty")
        if not isinstance(item, dict) or set(item) != fields:
            raise RuleError("项目格式有误，请重新选择")
        sku, qty, extra = item["sku"], item["qty"], item["extra"]
        if not isinstance(sku, str) or sku not in CATALOG:
            raise RuleError("项目无效或重复")
        if "line_id" in item:
            value = item["line_id"]
            if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", value):
                raise RuleError("自定义项目行号无效，请重新添加这一项")
        key = line_key(item)
        if key in seen:
            raise RuleError("项目无效或重复")
        if type(qty) is not int or not 1 <= qty <= 99 or type(extra) is not int or not 0 <= extra <= 99:
            raise RuleError("请核对项目份数和加钟次数")
        service = CATALOG[sku]
        if sku == CUSTOM_SKU:
            amount = item["amount_fen"]
            if qty != 1 or extra != 0 or type(amount) is not int or not (0 if item.get("kind") == "product" else 1) <= amount <= MAX_AMOUNT_FEN:
                raise RuleError("请为自定义项目输入大于零、精确到分的金额")
            service = {**service, "price": amount}
            if "kind" in item:
                if item["kind"] not in ("service", "product"):
                    raise RuleError("请选择服务项目或产品")
                service["kind"] = item["kind"]
            if item.get("kind") == "product":
                units = item.get("units")
                if type(units) is not int or not 1 <= units <= 999:
                    raise RuleError("请填写产品件数，范围为 1 到 999")
                service["units"] = units
                if "waived_fen" in item:
                    waived = item["waived_fen"]
                    if type(waived) is not int or not 0 < waived <= MAX_AMOUNT_FEN:
                        raise RuleError("请核对餐券折免金额")
                    service["waived_fen"] = waived
            elif "units" in item or "waived_fen" in item:
                raise RuleError("只有产品可以填写件数")
            if "line_id" in item:
                service["line_id"] = item["line_id"]
            if "description" in item:
                value = item["description"]
                description = value.strip() if isinstance(value, str) else ""
                if not 1 <= len(description) <= 60 or not description.isprintable():
                    raise RuleError("请用一行填写项目或产品说明，最多 60 个字")
                service["description"] = description
            elif not any(line_key(old) == key and "description" not in old and old["price"] == amount
                         for old in previous_lines):
                raise RuleError("请填写项目或产品说明，再确认本单")
        if "named_qty" in item:
            named = item["named_qty"]
            if sku == CUSTOM_SKU and item.get("kind") != "service":
                raise RuleError("只有服务项目可以记录排钟和点钟")
            if type(named) is not int or not 0 <= named <= qty:
                raise RuleError("点钟份数不能超过本项服务份数")
            selected = item.get("selected_qty", 0)
            if type(selected) is not int or not 0 <= selected <= qty - named:
                raise RuleError("点钟和选钟合计不能超过服务份数")
            service = {**service, "named_qty": named}
            if selected:
                service["selected_qty"] = selected
        if extra and not service["extra_price"]:
            raise RuleError("该项目没有加钟价格")
        seen.add(key)
        lines.append({**service, "qty": qty, "extra": extra,
                      "subtotal": qty * service["price"] + extra * service["extra_price"]})
    lines.sort(key=lambda line: line["sku"])
    return lines, sum(line["subtotal"] for line in lines)
