"""Print views and Excel-compatible exports of posted ledger entries."""
import csv
import io
import json
from tempfile import SpooledTemporaryFile

from flask import render_template, send_file

import cashier
from catalog import RuleError


def search_filter(query, exact=False):
    if not query:
        return [], []
    if not query.isascii() or not query.isdigit() or len(query) > (19 if exact else 18):
        raise RuleError("请输入收银单号或卡号后四位")
    if len(query) == 4 and not exact:
        return ["(d.id=? OR c.tail=?)"], [int(query), query]
    return ["d.id=?"], [int(query)]


def scope(staff, conditions, args):
    if staff["role"] != "admin":
        conditions = [*conditions, "d.staff_id=?"]
        args = [*args, staff["id"]]
    return " AND ".join(conditions) or "1=1", args


def entries(db, staff, query, exact=False):
    where, args = scope(staff, *search_filter(query, exact))
    rows = db.execute("""SELECT d.id,d.root_id,d.created,s.username,c.tail,d.before_amount,d.amount,d.after_amount,
        d.lines,m.id AS manual_id,a.username AS approver,
        CASE WHEN m.id IS NOT NULL THEN '人工核验' WHEN p.order_key IS NOT NULL THEN '消费密码' ELSE '短信验证' END AS verification
        FROM debits d JOIN cards c ON c.id=d.card_id LEFT JOIN pin_authorizations p ON p.order_key=d.request_key
        JOIN staff s ON s.id=d.staff_id LEFT JOIN manual_sales m ON m.order_key=d.request_key
        LEFT JOIN staff a ON a.id=m.reviewer WHERE """ + where + " ORDER BY d.id DESC", args)
    for row in rows:
        entry = dict(row)
        entry["items"] = json.loads(entry.pop("lines"))
        yield entry


def yuan(fen):
    return f"{fen // 100}.{fen % 100:02d}"


def line_label(line):
    extra = f'，加钟 {line["extra"]} 次' if line["extra"] else ""
    return f'{line["name"]} {line["minutes"]}分钟 × {line["qty"]}{extra}'


def line_summary(lines):
    return " / ".join(f"{line_label(line)}（{yuan(line['subtotal'])}元）" for line in lines)


def sheet_text(value):
    value = value or ""
    return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r", "\n")) else value


def export_csv(db, staff, query, exact=False):
    rows = entries(db, staff, query, exact)
    file = SpooledTemporaryFile(max_size=1024 * 1024, mode="w+b")
    text = io.TextIOWrapper(file, encoding="utf-8-sig", newline="")
    try:
        writer = csv.writer(text)
        writer.writerow(["单号", "类型", "关联原单", "交易时间", "卡尾号", "经手收银员", "核验方式",
                         "批准人", "扣前余额（元）", "实际扣款（元）", "扣后余额（元）", "项目清单"])
        for r in rows:
            writer.writerow([r["id"], "补扣" if r["root_id"] else "消费", r["root_id"] or "",
                             r["created"], "尾号 " + r["tail"], sheet_text(r["username"]),
                             r["verification"], sheet_text(r["approver"]),
                             yuan(r["before_amount"]), yuan(r["amount"]), yuan(r["after_amount"]), line_summary(r["items"])])
        text.flush()
    except BaseException:
        text.close()
        raise
    text.detach()
    file.seek(0)
    return send_file(file, mimetype="text/csv", as_attachment=True,
                     download_name="hetang-debits-" + cashier.now()[:10] + ".csv", conditional=False, etag=False)


def print_ledger(db, staff, query, exact=False):
    rows = list(entries(db, staff, query, exact))
    return render_template("ledger.html", rows=rows, query=query, yuan=yuan, lines=line_summary,
                           scope="全店" if staff["role"] == "admin" else "经手人 " + staff["username"],
                           total=sum(r["amount"] for r in rows), generated=cashier.now())


def print_receipt(db, staff, receipt_id):
    if not 0 < receipt_id < 2**63:
        raise RuleError("收银单号无效", 404)
    where, args = scope(staff, ["d.id=?"], [receipt_id])
    if not db.execute("SELECT 1 FROM debits d WHERE " + where, args).fetchone():
        raise RuleError("未找到可查看的收银单", 404)
    return render_template("receipt.html", r=cashier.receipt(db, receipt_id), yuan=yuan, line_label=line_label)
