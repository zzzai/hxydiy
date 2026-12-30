"""Authenticated cashier and review routes at /card/."""

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
import uuid
from functools import wraps
from pathlib import Path

from flask import Flask, jsonify, redirect, request, send_file, send_from_directory
from werkzeug.security import check_password_hash, generate_password_hash

import cashier
import gifts
import ledger_reports
import manual_debits
import manual_sales
import member_claims
import member_profile
import phonebook
import receipt_reviews
import receipt_match
import receipt_scan
import receipt_storage
import sms
import settlements
from catalog import RuleError, calculate, menu_items

COOKIE = "__Secure-hetang-card"
LIFETIME = 8 * 3600


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def payload(*fields, optional=()):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not set(fields) <= data.keys() or data.keys() - set(fields) - set(optional):
        raise RuleError("请求字段有误，请刷新页面")
    for key in ("id", "debit_id"):
        if key in fields and (type(data[key]) is not int or not 0 < data[key] < 2**63):
            raise RuleError("单号无效")
    return data


def create_app(state=None, origin=None, *, sms_sender=None, sms_lookup=None):
    app = Flask(__name__, static_folder=None)
    state = Path(state or os.environ.get("CARD_STATE", "/var/lib/hxy-card-cashier"))
    origin = origin or os.environ.get("CARD_ORIGIN", "https://hexiaoyue.com")
    key = (state / "lookup.key").read_bytes()
    dummy = generate_password_hash(secrets.token_urlsafe(24))
    app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

    @app.before_request
    def verify_origin():
        if request.method == "POST" and request.headers.get("Origin") != origin:
            raise RuleError("请从本店收银页面操作", 403)

    @app.after_request
    def protect(response):
        response.headers.update({
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; "
                                       "img-src 'self' data: https://img.hexiaoyue.com; "
                                       "connect-src 'self'; object-src 'none'; base-uri 'none'; "
                                       "form-action 'self'; frame-ancestors 'none'",
        })
        return response

    @app.errorhandler(RuleError)
    def rule_error(exc):
        info = {"error": str(exc)}
        if exc.code:
            info["code"] = exc.code
        return jsonify(info), exc.status

    @app.errorhandler(sqlite3.OperationalError)
    def database_error(exc):
        app.logger.error("Ledger database error (%s)", getattr(exc, "sqlite_errorname", "unknown"))
        return jsonify(error="暂时无法确认结果，请用同一笔收银单重试"), 503

    def api(path, *, post=False, roles=(), mutation=False):
        def register(fn):
            @wraps(fn)
            def handler(**route_values):
                with (cashier.write(state) if mutation else cashier.read(state)) as db:
                    token = digest(request.cookies.get(COOKIE, ""))
                    staff = db.execute(
                        "SELECT s.id,s.username,s.role,t.csrf FROM sessions t JOIN staff s ON s.id=t.staff_id "
                        "WHERE t.token=? AND s.active=1 AND t.expires>?", (token, int(time.time())),
                    ).fetchone()
                    if not staff:
                        raise RuleError("请登录收银系统", 401)
                    supplied = request.headers.get("X-Card-CSRF")
                    if (post or supplied is not None) and not hmac.compare_digest(staff["csrf"], supplied or ""):
                        raise RuleError("登录账号已更新，请重新登录", 403, code="SESSION_CHANGED")
                    if roles and staff["role"] not in roles:
                        raise RuleError("当前账号没有此权限", 403)
                    try:
                        return fn(db, staff, **route_values)
                    except sms.WrongCode as exc:
                        # Commit the failed attempt counter without a debit.
                        return rule_error(exc)
            return app.route("/card/api/" + path, methods=["POST" if post else "GET"])(handler)
        return register

    @app.get("/card/")
    def index():
        return send_from_directory(cashier.BASE / "static", "index.html")

    @app.get("/card/assets/<name>")
    def asset(name):
        if name not in ("app.js", "manual.js", "claims.js", "style.css", "print.css", "print.js",
                        "hetang-white.png", "hetang-black.png", "hetang-mark.png"):
            return "", 404
        return send_from_directory(cashier.BASE / "static", name)

    @app.get("/card/health")
    def health():
        with cashier.read(state) as db:
            db.execute("SELECT value FROM settings WHERE name='mode'").fetchone()
        return {"service": "hetang-card-cashier", "status": "ok"}

    @app.post("/card/api/login")
    def login():
        data = payload("username", "password")
        name, password = data["username"], data["password"]
        if not isinstance(name, str) or not isinstance(password, str) or len(name) > 32 or len(password) > 160:
            raise RuleError("账号或密码有误", 401)
        now = int(time.time())
        # Nginx overwrites X-Real-IP at the perimeter.
        peer = digest(request.headers.get("X-Real-IP") or request.remote_addr or "local")
        buckets = [(peer, 40), (digest(peer + ":" + name), 8)]
        with cashier.write(state) as db:
            db.execute("DELETE FROM login_limits WHERE until_time<=?", (now,))
            for bucket, maximum in buckets:
                limit = db.execute("SELECT failures FROM login_limits WHERE bucket=?", (bucket,)).fetchone()
                if limit and limit[0] >= maximum:
                    raise RuleError("尝试次数过多，请在 10 分钟后再登录", 429)
                db.execute("INSERT INTO login_limits VALUES(?,1,?) ON CONFLICT(bucket) DO UPDATE SET "
                           "failures=failures+1", (bucket, now + 600))
            account = db.execute("SELECT * FROM staff WHERE username=? AND active=1", (name,)).fetchone()
            peer_window = db.execute("SELECT until_time FROM login_limits WHERE bucket=?", (peer,)).fetchone()[0]
        if not check_password_hash(account["password"] if account else dummy, password) or not account:
            raise RuleError("账号或密码有误", 401)
        raw, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        with cashier.write(state) as db:
            if not db.execute("SELECT 1 FROM staff WHERE id=? AND active=1 AND password=?",
                              (account["id"], account["password"])).fetchone():
                raise RuleError("账号状态已更新，请重新登录", 401)
            db.execute("DELETE FROM login_limits WHERE bucket=?", (buckets[1][0],))
            db.execute("UPDATE login_limits SET failures=MAX(0,failures-1) WHERE bucket=? AND until_time=?",
                       (peer, peer_window))
            db.execute("DELETE FROM sessions WHERE expires<=? OR token=?", (now, digest(request.cookies.get(COOKIE, ""))))
            db.execute("INSERT INTO sessions VALUES(?,?,?,?)", (digest(raw), account["id"], csrf, now + LIFETIME))
        response = jsonify(role=account["role"], username=account["username"], csrf=csrf)
        response.set_cookie(COOKIE, raw, max_age=LIFETIME, secure=True, httponly=True, samesite="Strict", path="/card/")
        return response

    @api("session")
    def session(db, staff):
        return dict(role=staff["role"], username=staff["username"], csrf=staff["csrf"])

    @api("logout", post=True, mutation=True)
    def logout(db, staff):
        db.execute("DELETE FROM sessions WHERE token=?", (digest(request.cookies[COOKIE]),))
        response = jsonify(ok=True)
        response.delete_cookie(COOKIE, path="/card/", secure=True, httponly=True, samesite="Strict")
        return response

    @api("catalog")
    def catalog(db, staff):
        return {"items": menu_items()}

    @api("password", post=True, mutation=True)
    def change_password(db, staff):
        body = payload("current", "new")
        old, new = body["current"], body["new"]
        if not isinstance(old, str) or not isinstance(new, str) or not 12 <= len(new) <= 128 or old == new:
            raise RuleError("请设置 12 至 128 位的新密码")
        stored = db.execute("SELECT password FROM staff WHERE id=?", (staff["id"],)).fetchone()[0]
        if not check_password_hash(stored, old):
            raise RuleError("当前密码有误", 403)
        db.execute("UPDATE staff SET password=? WHERE id=?", (generate_password_hash(new), staff["id"]))
        db.execute("DELETE FROM sessions WHERE staff_id=?", (staff["id"],))
        cashier.audit(db, staff["id"], "password_changed", staff["id"])
        response = jsonify(ok=True)
        response.delete_cookie(COOKIE, path="/card/", secure=True, httponly=True, samesite="Strict")
        return response

    @api("lookup", post=True)
    def lookup(db, staff):
        body = payload("card")
        return cashier.card_view(db, cashier.find_card(db, phonebook.selector(key, body["card"], cashier.card_hash)))

    def selected_card(db, selection):
        if not isinstance(selection, str) or not selection.startswith("ref:"):
            raise RuleError("请先查询并选择会员卡")
        lookup = phonebook.selector(key, selection, cashier.card_hash)
        return cashier.find_card(db, lookup)

    @api("member", post=True)
    def member(db, staff):
        db.execute("BEGIN")
        card = selected_card(db, payload("card")["card"])
        view = member_profile.detail(db, key, card, role=staff["role"])
        recovery = member_claims.open_recovery(db, card["id"])
        view["recovery_case"] = recovery["case_id"] if recovery and recovery["requester"] == staff["id"] else None
        issue = db.execute("SELECT id FROM member_claims WHERE card_id=? AND basis='phone_issue' AND status='pending'",
                           (card["id"],)).fetchone()
        view["pending_phone_issue"] = issue["id"] if issue else None
        view["credential_conflict"] = not (view["sms_ready"] or view["pin_ready"] or recovery) and bool(db.execute(
            "SELECT 1 FROM member_claims WHERE card_id=? AND status='active' UNION ALL SELECT 1 FROM card_phones p "
            "WHERE p.card_id=? AND NOT EXISTS(SELECT 1 FROM credential_recoveries k WHERE k.card_id=p.card_id)",
            (card["id"],card["id"])).fetchone())
        view["history"] = receipt_page(db, staff, ["d.card_id=?"], [card["id"]], 5)
        return view

    @api("member/history", post=True)
    def member_history(db, staff):
        data = payload("card", "before")
        before = data["before"]
        if type(before) is not int or not 0 < before < 2**63:
            raise RuleError("分页位置无效")
        card = selected_card(db, data["card"])
        return receipt_page(db, staff, ["d.card_id=?", "d.id<?"], [card["id"], before], 5)

    @api("search", post=True, mutation=True)
    def search(db, staff):
        value = payload("query")["query"]
        now = int(time.time())
        bucket = "card-search:" + str(staff["id"])
        count = db.execute("INSERT INTO login_limits VALUES(?,1,?) ON CONFLICT(bucket) DO UPDATE SET "
                           "failures=CASE WHEN until_time<=? THEN 1 ELSE failures+1 END, "
                           "until_time=CASE WHEN until_time<=? THEN excluded.until_time ELSE until_time END "
                           "RETURNING failures", (bucket, now+60, now, now)).fetchone()[0]
        if count > 40:
            raise RuleError("查询过于频繁，请稍后再试", 429)
        return phonebook.search(db, key, value, cashier.card_hash)

    @api("quote", post=True, roles=("cashier",))
    def quote(db, staff):
        body = payload("card", "items", optional=("funding",))
        card = cashier.find_card(db, phonebook.selector(key, body["card"], cashier.card_hash))
        cashier.can_spend(db, card)
        rows, total = calculate(body["items"])
        if "funding" in body:
            if body["funding"] != "gift":
                raise RuleError("扣款来源无效")
            cashier.check_dispute(db, card)
            gift = gifts.source(db, card)
            gifts.check(db, card, gift)
            charge, other = gifts.allocation(total, gift["available"])
            return dict(items=rows, total=total, before=gift["available"], after=gift["available"]-charge,
                        sufficient=True, funding="gift", charge=charge, external_paid=other)
        before = cashier.balance(db, card["id"])
        charge, other = gifts.allocation(total, before)
        return dict(items=rows, total=total, before=before, after=before-charge, charge=charge,
                    external_paid=other, sufficient=before >= total)

    def send_challenge(staff, reserve, body):
        with cashier.write(state) as tx:
            challenge, phone, code, *funding = reserve(tx, key, staff["id"], body)
            reserved = tx.execute("SELECT amount,card_id FROM sms_challenges WHERE id=?", (challenge,)).fetchone()
            before = funding[0] if funding else cashier.balance(tx, reserved["card_id"])
        try:
            business_id = (sms_sender or sms.send_code)(phone, code)
        except Exception:
            with cashier.write(state) as tx:
                tx.execute("UPDATE sms_challenges SET status='failed',proof='' WHERE id=? AND status='sending'", (challenge,))
            raise RuleError("短信暂未发出，请稍后重试；本笔未扣款", 503) from None
        with cashier.write(state) as tx:
            sent = tx.execute("UPDATE sms_challenges SET status='sent' WHERE id=? AND status='sending'", (challenge,))
            if not sent.rowcount:
                raise RuleError("短信请求已过期，请重新获取", 409)
            if isinstance(business_id, str) and business_id:
                tx.execute("INSERT INTO sms_dispatches(challenge,business_id,phone) VALUES(?,?,?)",
                           (challenge, business_id, phonebook.cipher(key).encrypt(phone.encode("ascii"))))
        return {"challenge": challenge, "phone_tail": phone[-4:], "ttl": sms.TTL, "resend_after": sms.RESEND,
                "amount": reserved["amount"], "before": before, "after": before - reserved["amount"]}

    @api("sms-log", post=True, roles=("cashier", "admin"))
    def sms_log(db, staff):
        db.execute("BEGIN")
        return sms.log_page(db, key, staff, payload(optional=("tail", "day", "delivery", "before")))

    @api("sms-log/status", post=True, roles=("cashier", "admin"))
    def sms_log_status(db, staff):
        return sms.delivery_status(state, key, None, staff, sms_lookup or sms.query_delivery, payload("record")["record"])

    @api("sms-history", post=True, roles=("cashier", "admin"))
    def sms_history(db, staff):
        db.execute("BEGIN")
        card = selected_card(db, payload("card")["card"])
        return sms.history(db, key, card, staff)

    @api("sms-status", post=True, roles=("cashier", "admin"))
    def sms_status(db, staff):
        data = payload("card", optional=("record",))
        ref = data.get("record")
        if "record" in data and (not isinstance(ref, str) or not re.fullmatch(r"[0-9a-f]{64}", ref)):
            raise RuleError("短信记录无效，请刷新后重试")
        card = selected_card(db, data["card"])
        return sms.delivery_status(state, key, card, staff, sms_lookup or sms.query_delivery, ref)

    @api("debit-code", post=True, roles=("cashier",))
    def debit_code(db, staff):
        return send_challenge(staff, cashier.sale_code, payload("card", "items", "before", "key", optional=("funding","manager_informed","external_paid","ticket")))

    @api("review-code", post=True, roles=("admin",))
    def review_code(db, staff):
        return send_challenge(staff, cashier.review_code, payload("id", optional=("manager_informed",)))

    @api("debits", post=True, roles=("cashier",), mutation=True)
    def debit(db, staff):
        return cashier.debit(db, key, staff["id"], payload("card", "items", "before", "key", "verified", optional=("challenge","code","pin","funding","manager_informed","external_paid","ticket")))

    def claim_data(*extra):
        return payload("card", "key", "basis", "evidence", "present", "method",
                       optional=("original_number","original_date","original_total","phone","case_id",*extra))

    @api("claim-code", post=True, roles=("cashier",))
    def claim_code(db, staff):
        return send_challenge(staff, member_claims.enrollment_code, claim_data())

    @api("claims", post=True, roles=("cashier",), mutation=True)
    def create_claim(db, staff):
        return member_claims.submit(db, key, staff, claim_data("pin","pin_confirm","challenge","code"))

    @api("claims")
    def claim_list(db, staff):
        before = request.args.get("before", 2**63 - 1, type=int)
        if not 0 < before < 2**63:
            raise RuleError("分页位置无效")
        return member_claims.list_page(db, staff, before, request.args.get("pending")=="1")

    @api("claims/decision", post=True, mutation=True)
    def decide_claim(db, staff):
        return member_claims.decide(db, key, staff, payload("id","decision",optional=("note","active_id","proof_kind","cashier_id")))

    @api("claims/transfer", post=True, roles=("admin",), mutation=True)
    def transfer_claim(db, staff):
        return member_claims.transfer_recovery(db, staff, payload("id","cashier_id","expected","reason"))

    @api("manual-sales", post=True, roles=("cashier",), mutation=True)
    def apply_manual(db, staff):
        return manual_sales.submit(db, key, staff, payload("card", "items", "before", "expected_total", "key",
                                                           "no_phone", "evidence_type", "evidence_ref"))

    def receipt_access(db, staff, order, upload=False):
        posted = db.execute("SELECT id FROM debits WHERE request_key=?", (order,)).fetchone()
        if posted:
            where, args = ledger_reports.scope(staff, ["d.id=?"], [posted[0]], exact=True)
            if db.execute("SELECT 1 FROM debits d WHERE " + where,args).fetchone():
                return
        else:
            if upload:
                db.execute("INSERT OR IGNORE INTO receipt_owners VALUES(?,?)",(order,staff["id"]))
            if db.execute("SELECT 1 FROM receipt_owners WHERE order_key=? AND staff_id=?",(order,staff["id"])).fetchone():
                return
        raise RuleError("该小票不在可查看范围内", 404)

    @api("receipts/check", post=True, roles=("admin",), mutation=True)
    def check_receipt(db, staff):
        data = payload("debit_id", "signature")
        did = data["debit_id"]
        token = receipt_reviews.check_token(db, did)
        if not token or token != data["signature"]:
            raise RuleError("小票或项目已变化，请刷新后重新核对", 409)
        db.execute("INSERT INTO receipt_checks VALUES(?,?,?,?) ON CONFLICT(debit_id) DO UPDATE SET "
                   "signature=excluded.signature,checked_by=excluded.checked_by,checked_at=excluded.checked_at",
                   (did, token, staff["id"], cashier.now()))
        cashier.audit(db, staff["id"], "receipt_checked", str(did) + ":" + token)
        return {"checked": True}

    def receipt_version(db, order):
        return db.execute("""SELECT s.sha256,coalesce(max(r.id),0) FROM (SELECT ? AS key) as source
            LEFT JOIN receipt_scans s ON s.order_key=source.key
            LEFT JOIN debits d ON d.request_key=source.key
            LEFT JOIN requests r ON r.debit_id=d.id AND r.status='approved'""", (order,)).fetchone()

    @api("receipts/scan", post=True, roles=("cashier", "admin"))
    def scan_receipt(db, staff):
        try:
            key = str(uuid.UUID((request.form.get("key") or "").strip()))
        except (ValueError, TypeError, AttributeError):
            raise RuleError("小票扫描标识无效，请刷新页面") from None
        upload = request.files.get("receipt")
        if upload is None:
            raise RuleError("请选择小票照片")
        data = upload.read(receipt_scan.MAX_BYTES + 1)
        kind = receipt_scan.sniff(data)
        if not kind or len(data) > receipt_scan.MAX_BYTES:
            raise RuleError("请上传不超过 8 MB 的 JPG、PNG 或 WebP 小票照片")
        with cashier.write(state) as tx:
            receipt_access(tx, staff, key, True)
            previous = tuple(receipt_version(tx, key))
        # Never block checkouts while waiting for the vision service and private storage.
        sha = hashlib.sha256(data).hexdigest()
        try:
            result = receipt_scan.scan(data)
        except RuleError as exc:
            if exc.status not in (503, 422):
                raise
            result = {"warnings": ["识别服务暂不可用，请稍后重试或手工核对。"], "confidence": "low"}
            if exc.status == 422:
                result["detail"] = receipt_match.extract({})
        detail = result.pop("detail", None)
        reason = receipt_match.retake_reason(detail) if detail else ""
        if reason:
            result = {"retake_reason": reason, "warnings": [reason], "confidence": "low"}
        if not detail:
            result["unavailable"] = True
        retain = bool(previous[0] and (reason or not detail))
        ext = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}[kind]
        object_key = "card-receipts/" + time.strftime("%Y%m%d") + "/" + key + "-" + sha + ext
        if not retain and previous[0] != sha:
            receipt_storage.upload(object_key, data, receipt_scan.MIME[kind])
        with cashier.write(state) as tx:
            if not tx.execute("SELECT 1 FROM sessions t JOIN staff s ON s.id=t.staff_id WHERE t.token=? "
                              "AND s.id=? AND s.active=1 AND t.csrf=? AND t.expires>?",
                              (digest(request.cookies.get(COOKIE, "")), staff["id"], staff["csrf"], int(time.time()))).fetchone():
                raise RuleError("登录状态已变化，请重新登录", 401)
            receipt_access(tx, staff, key)
            if tuple(receipt_version(tx, key)) != previous:
                raise RuleError("已有新图片或更正，请刷新后再核对", 409)
            if retain:
                # Recheck access and scan version even for a rejected replacement.
                return {**result, "retained": True, "key": key}
            if previous[0] != sha:
                tx.execute("INSERT INTO receipt_scans(order_key,sha256,mime,created) VALUES(?,?,?,?) "
                           "ON CONFLICT(order_key) DO UPDATE SET sha256=excluded.sha256,mime=excluded.mime,created=excluded.created",
                           (key, sha, receipt_scan.MIME[kind], cashier.now()))
                tx.execute("INSERT INTO receipt_objects(order_key,object_key,created) VALUES(?,?,?) "
                           "ON CONFLICT(order_key) DO UPDATE SET object_key=excluded.object_key,created=excluded.created",
                           (key, object_key, cashier.now()))
            if detail:
                receipt_match.save(state, key, sha, previous[1], detail)
            cashier.audit(tx, staff["id"], "receipt_scanned", key)
        posted = db.execute("SELECT id FROM debits WHERE request_key=?", (key,)).fetchone()
        if posted:
            issues = {}
            reviews = receipt_reviews.load(db, state, *ledger_reports.scope(staff, [], []), issues=issues)
            result["matched"] = receipt_reviews.complete(reviews.get(posted[0]))
            result["issue"] = issues.get(posted[0], "")
            result["entry_notice"] = reviews.get(posted[0], {}).get("entry_notice", "")
        return {**result, "key": key, "image_url": "/card/api/receipts/" + key + "/image"}

    @api("receipts/<uuid:order_key>/image")
    def receipt_image(db, staff, order_key):
        receipt_access(db, staff, str(order_key))
        row = db.execute("SELECT s.mime,o.object_key FROM receipt_scans s "
                         "LEFT JOIN receipt_objects o ON o.order_key=s.order_key WHERE s.order_key=?",
                         (str(order_key),)).fetchone()
        if not row:
            raise RuleError("未找到这张小票", 404)
        if row["object_key"]:
            return redirect(receipt_storage.signed_url(row["object_key"]), code=302)
        ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[row["mime"]]
        found = state / "receipts" / (str(order_key) + ext)
        if not found.is_file():
            raise RuleError("小票文件不存在", 404)
        return send_file(found, mimetype=row["mime"], conditional=False, etag=False, max_age=0)

    @api("ticket-status", post=True, roles=("cashier", "admin"))
    def ticket_status(db, staff):
        info = settlements.ticket(payload("ticket"), cashier.now()[:10], 1)
        db.execute("BEGIN")
        limit, paid = settlements.ticket_status(db, info)
        result = {"total": limit, "paid": paid}
        if limit is not None:
            rows = db.execute("""SELECT d.id,d.staff_id,sc.outside FROM sale_context sc
                JOIN debits d ON d.id=sc.debit_id WHERE sc.store=? AND sc.business_day=? AND sc.bill=?
                ORDER BY d.id""", (info["store"],info["day"],info["number"])).fetchall()
            result["outside"] = sum(r["outside"] for r in rows)
            result["receipts"] = [r["id"] for r in rows if staff["role"] == "admin" or r["staff_id"] == staff["id"]]
        return result

    @api("manual-debits", post=True, roles=("cashier", "admin"), mutation=True)
    def manual_debit(db, staff):
        body = payload("card", "items", "before", "expected_total", "key", "evidence_type",
                       "evidence_ref", "reason", "verified", "funding", "ticket",
                       optional=("manager_informed", "external_paid", "meta"))
        if body["verified"] is not True:
            raise RuleError("请先核对本单、凭证和扣减金额")
        funding = body["funding"]
        if funding not in ("principal", "gift"):
            raise RuleError("请选择扣款来源")
        if funding == "principal" and "external_paid" not in body:
            del body["funding"]
        card, order, fp, total, lines = cashier.sale_details(db, key, staff["id"], body)
        if type(body["expected_total"]) is not int or body["expected_total"] != total:
            raise RuleError("扣减金额与本单项目不一致，请刷新后重新核对", 409)
        info = settlements.ticket(body, cashier.now()[:10], sum(line["subtotal"] for line in lines))
        proof = manual_debits.evidence(body["evidence_type"], body["evidence_ref"], body["reason"])
        if not info["number"] or info["number"] != settlements.number(proof[1]):
            raise RuleError("请填写与凭证一致的结账单号")
        meta = body.get("meta") or {}
        manual_debits.meta_values(meta)
        meta = dict(meta, bill_no=info["number"], payment_label=info["payment_store"])
        fp = digest(json.dumps([fp, proof, meta], sort_keys=True))
        posted = manual_debits.existing(db, order, staff["id"])
        if posted:
            if db.execute("SELECT fingerprint FROM debits WHERE id=?", (posted,)).fetchone()[0] != fp:
                raise RuleError("该笔已结算，内容已变更，请查看原单", 409)
            return cashier.receipt(db, posted)
        if db.execute("SELECT 1 FROM debits WHERE request_key=?", (order,)).fetchone():
            raise RuleError("原单已结算，请先查扣款记录", 409)
        gift = gifts.source(db, card) if funding == "gift" else None
        cashier.check_sale(db, card, body["before"], total, gift)
        if not gift and not body["before"]:
            raise RuleError("本金余额已变化，请重新查卡", 409)
        outside = body.get("external_paid", 0)
        settlements.check(db, info, total + outside)
        did = manual_debits.post(db, staff, card, order, fp, total, lines, *proof,
                                 funding=funding, meta=meta, external_paid=outside)
        settlements.save(db, did, info, outside)
        return cashier.receipt(db, did)

    @api("manual-sales")
    def manual_list(db, staff):
        before = request.args.get("before", 2**63 - 1, type=int)
        if not 0 < before < 2**63:
            raise RuleError("分页位置无效")
        return manual_sales.list_page(db, staff, before, request.args.get("pending") == "1", selected_request())

    @api("pending-counts")
    def pending_counts(db, staff):
        own = " AND requester=?" if staff["role"] != "admin" else ""
        args = [staff["id"]] if own else []
        counts = db.execute("SELECT (SELECT COUNT(*) FROM requests WHERE status='pending'" + own + "),"
                            "(SELECT COUNT(*) FROM member_claims WHERE status='pending'" + own + ")",
                            args + args).fetchone()
        return {"manual": 0, "requests": counts[0], "claims": counts[1]}

    def selected_request():
        if "id" not in request.args:
            return None
        value = request.args.get("id", type=int)
        if value is None or not 0 < value < 2**63:
            raise RuleError("申请号无效")
        return value

    @api("manual-sales/decision", post=True, mutation=True)
    def decide_manual(db, staff):
        return manual_sales.decision(db, staff, payload("id", "decision", optional=("verified", "note")))

    def receipt_page(db, staff, conditions, args, limit, exact=False):
        where, args = ledger_reports.scope(staff, conditions, args, exact)
        entries = db.execute("SELECT d.id FROM debits d JOIN cards c ON c.id=d.card_id WHERE " +
                             where + " ORDER BY d.id DESC LIMIT ?", [*args, limit + 1]).fetchall()
        items = []
        for row in entries[:limit]:
            item = cashier.receipt(db, row[0])
            assignment = db.execute("SELECT a.cashier_id,s.username FROM receipt_assignments a JOIN staff s "
                                    "ON s.id=a.cashier_id WHERE a.debit_id=?", (row[0],)).fetchone()
            item["can_request_change"] = staff["role"] == "cashier" and (
                item["staff"] == staff["username"] or bool(assignment and assignment[0] == staff["id"]))
            if staff["role"] == "admin":
                item["assignment"] = dict(assignment) if assignment else None
            items.append(item)
        return {"items": items, "more": len(entries) > limit}

    @api("admin/handover", roles=("admin",))
    def handover(db, staff):
        day = request.args.get("day", cashier.now()[:10])
        settlements.ticket({"ticket": {"day": day}}, cashier.now()[:10], 1)
        db.execute("BEGIN")
        warnings = []
        data = ledger_reports.handover(db, day, reviewed_items(db, staff, warnings))
        data["warnings"] = warnings
        fmt = request.args.get("format")
        return ledger_reports.handover_file(data, fmt) if fmt in ("print", "csv") else data

    @api("admin/closing", roles=("admin",))
    def closing(db, staff):
        db.execute("BEGIN")
        return ledger_reports.closing_file(db)

    @api("admin/overview", roles=("admin",))
    def admin_overview(db, staff):
        db.execute("BEGIN")
        today = cashier.now()[:10]
        pending_receipts = db.execute(
            "SELECT COUNT(*) FROM debits d WHERE d.root_id IS NULL AND NOT EXISTS "
            "(SELECT 1 FROM receipt_scans s WHERE s.order_key=d.request_key)").fetchone()[0]
        overdue_receipts = db.execute(
            "SELECT COUNT(*) FROM debits d WHERE d.root_id IS NULL AND NOT EXISTS "
            "(SELECT 1 FROM receipt_scans s WHERE s.order_key=d.request_key) "
            "AND d.created < strftime('%Y-%m-%dT%H:%M:%S', datetime('now','+8 hours','-1 day'))").fetchone()[0]
        pending_claims = db.execute(
            "SELECT COUNT(*) FROM member_claims WHERE status='pending'").fetchone()[0]
        pending_requests = db.execute(
            "SELECT COUNT(*) FROM requests WHERE status='pending'").fetchone()[0]
        recent = [cashier.receipt(db, row[0]) for row in db.execute(
            "SELECT id FROM debits ORDER BY id DESC LIMIT 5").fetchall()]
        warnings = []
        reviews = reviewed_items(db, staff, warnings)
        for item in recent:
            item["automatic"] = receipt_reviews.complete(reviews.get(item["id"])) and reviews[item["id"]].get("automatic", False)
            item["reviewed"] = receipt_reviews.complete(reviews.get(item["id"])) or receipt_reviews.checked(
                db, item["id"], receipt_reviews.check_token(db, item["id"]))
        daily = ledger_reports.handover(db, today, reviews)
        daily["warnings"] = warnings
        return {"date": today, "today_count": daily["total"]["count"], "today_amount": daily["total"]["net"], "daily": daily,
                "pending_receipts": pending_receipts, "overdue_receipts": overdue_receipts,
                "pending_claims": pending_claims, "pending_requests": pending_requests, "recent": recent}

    def reviewed_items(db, staff, warnings=None, issues=None, insights=None):
        scope = ledger_reports.scope(staff, [], [])
        reviews = receipt_reviews.load(db, state, *scope, warnings=warnings, issues=issues)
        if insights is not None:
            receipt_match.load_insights(db, state, *scope, reviews, insights, issues=issues)
        return reviews

    @api("history")
    def history(db, staff):
        before = request.args.get("before", 2**63 - 1, type=int)
        if not 0 < before < 2**63:
            raise RuleError("分页位置无效")
        db.execute("BEGIN")
        warnings, issues, insights = [], {}, {}
        reviews = reviewed_items(db, staff, warnings, issues, insights=insights)
        conditions, args = ledger_reports.search_filter(*record_filter(), reviews=reviews)
        extra, extra_args = history_filters(db, staff, reviews)
        base_conditions, base_args = [*conditions, *extra], [*args, *extra_args]
        limit = 5 if request.args.get("recent") == "1" else 30
        result = receipt_page(db, staff, [*base_conditions, "d.id<?"], [*base_args, before],
                              limit, exact="id" in request.args)
        if request.args.get("recent") != "1":
            sms.attach_to_debits(db, key, staff, result["items"])
            if staff["role"] == "admin":
                result["warnings"] = warnings
            for item in result["items"]:
                token = receipt_reviews.check_token(db, item["id"]) if item["has_receipt_image"] else None
                item["reviewed"] = receipt_reviews.complete(reviews.get(item["id"])) or receipt_reviews.checked(db, item["id"], token)
                if item["id"] in issues and not item["reviewed"] and item.get("net"):
                    item["receipt_issue"] = issues[item["id"]]
                if item["id"] in insights and item["has_receipt_image"]:
                    item["receipt_insight"] = insights[item["id"]]
                if token and staff["role"] == "admin":
                    item["check_token"] = token
                if item["id"] in reviews:
                    item["receipt_review"] = reviews[item["id"]]
            result["summary"] = ledger_reports.summarize(db, staff, base_conditions, base_args, exact="id" in request.args)
            if "before" not in request.args:
                result["consumption"] = ledger_reports.consumption_summary(
                    db, staff, base_conditions, base_args, exact="id" in request.args, reviews=reviews)
                result["payment_stores"] = sorted(set(ledger_reports.payment_stores(db, staff)) |
                                                  {r["payment"] for r in reviews.values() if r.get("payment")})
        return result

    def history_filters(db, staff, reviews):
        conditions, args = [], []
        if request.args.get("receipt") == "pending":
            conditions.append("d.root_id IS NULL AND NOT EXISTS (SELECT 1 FROM receipt_scans s WHERE s.order_key=d.request_key)")
        elif request.args.get("receipt") == "unreviewed":
            where, values = ledger_reports.scope(staff, ["d.root_id IS NULL"], [])
            rows = db.execute("SELECT d.id FROM debits d JOIN receipt_scans rs ON rs.order_key=d.request_key WHERE " + where, values)
            ids = [row[0] for row in rows if not receipt_reviews.complete(reviews.get(row[0])) and not receipt_reviews.checked(
                db, row[0], receipt_reviews.check_token(db, row[0]))]
            conditions.append("d.id IN (" + ",".join("?" for _ in ids) + ")" if ids else "0")
            args.extend(ids)
        period = request.args.get("range", "")
        if period == "today":
            conditions.append("substr(d.created,1,10)=date('now','+8 hours')")
        elif period == "7d":
            conditions.append("substr(d.created,1,10)>=date('now','+8 hours','-6 days')")
        elif period == "30d":
            conditions.append("substr(d.created,1,10)>=date('now','+8 hours','-29 days')")
        source = request.args.get("source", "")
        if source == "gift":
            conditions.append("EXISTS (SELECT 1 FROM gift_tenders gt WHERE gt.order_key=d.request_key)")
        elif source == "principal":
            conditions.append("NOT EXISTS (SELECT 1 FROM gift_tenders gt WHERE gt.order_key=d.request_key)")
        store = request.args.get("store", "").strip()
        if store:
            db.create_function("receipt_payment", 1, lambda key: reviews.get(key, {}).get("payment") or "")
            conditions.append("COALESCE(NULLIF((SELECT payment_store FROM sale_context WHERE debit_id=coalesce(d.root_id,d.id)),''),"
                              "NULLIF((SELECT trim(sm.payment_label) FROM manual_debit_meta sm "
                              "WHERE sm.order_key=COALESCE((SELECT request_key FROM debits WHERE id=d.root_id),d.request_key)),''),"
                              "receipt_payment(coalesce(d.root_id,d.id)))=?")
            if store != "missing" and (not store.startswith("name:") or not store[5:]):
                raise RuleError("请选择有效的付款门店")
            args.append("" if store == "missing" else store[5:])
        staff_name = request.args.get("staff", "").strip()
        if staff_name:
            conditions.append("EXISTS (SELECT 1 FROM staff hs WHERE hs.id=d.staff_id AND hs.username=?)")
            args.append(staff_name)
        return conditions, args

    def record_filter():
        if "id" in request.args:
            return str(selected_request()), True
        return request.args.get("q", "").strip(), False

    @api("history/items/export")
    def export_items(db, staff):
        db.execute("BEGIN")
        warnings, issues = [], {}
        reviews = reviewed_items(db, staff, warnings, issues)
        conditions, args = ledger_reports.search_filter(*record_filter(), reviews=reviews)
        extra, extra_args = history_filters(db, staff, reviews)
        return ledger_reports.export_consumption(db, staff, [*conditions, *extra], [*args, *extra_args],
                                                 exact="id" in request.args, reviews=reviews)

    @api("history/export")
    def export_history(db, staff):
        db.execute("BEGIN")
        reviews = reviewed_items(db, staff)
        conditions, args = history_filters(db, staff, reviews)
        return ledger_reports.export_csv(db, staff, *record_filter(), reviews=reviews,
                                         conditions=conditions, extra_args=args)

    @api("history/print")
    def print_history(db, staff):
        db.execute("BEGIN")
        reviews = reviewed_items(db, staff)
        conditions, args = history_filters(db, staff, reviews)
        return ledger_reports.print_ledger(db, staff, *record_filter(), reviews=reviews,
                                           conditions=conditions, extra_args=args)

    @api("receipts/<int:receipt_id>/print")
    def print_receipt(db, staff, receipt_id):
        db.execute("BEGIN")
        return ledger_reports.print_receipt(db, staff, receipt_id, reviewed_items(db, staff))

    @api("my-receipt/<uuid:order_key>")
    def my_receipt(db, staff, order_key):
        return cashier.order_result(db, staff["id"], str(order_key))

    @api("my-receipt/<uuid:order_key>/close", post=True, roles=("cashier","admin"), mutation=True)
    def close_unposted(db, staff, order_key):
        payload()
        return cashier.close_order(db, staff["id"], str(order_key))

    @api("cashiers", roles=("admin",))
    def assignable_cashiers(db, staff):
        return {"items": [dict(r) for r in db.execute("SELECT id,username FROM staff WHERE active=1 AND role='cashier' ORDER BY username")]}

    @api("assign", post=True, roles=("admin",), mutation=True)
    def assign(db, staff):
        return cashier.assign_receipt(db, staff["id"], payload("debit_id","cashier_id","expected","reason"))

    @api("requests", post=True, roles=("cashier",), mutation=True)
    def request_change(db, staff):
        return cashier.request_change(db, staff["id"], payload("debit_id", "reason", "items", optional=("base_revision","key")))

    @api("requests/withdraw", post=True, roles=("cashier",), mutation=True)
    def withdraw_change(db, staff):
        return cashier.withdraw_change(db, staff["id"], payload("id")["id"])

    @api("requests")
    def requests_list(db, staff):
        before = request.args.get("before", 2**63 - 1, type=int)
        if not 0 < before < 2**63:
            raise RuleError("分页位置无效")
        pending = request.args.get("pending") == "1"
        sql = ("SELECT r.*,s.username,c.tail,d.lines AS original,v.username AS reviewer_name,x.withdrawn_at,gt.note AS gift_note,"
               "EXISTS(SELECT 1 FROM payment_phones p WHERE p.card_id=c.id) AS sms_ready,"
               "EXISTS(SELECT 1 FROM member_claims m WHERE m.card_id=c.id AND m.method='pin' AND m.status='active') AS pin_ready,"
               "COALESCE((SELECT p.proposed FROM requests p WHERE p.debit_id=r.debit_id AND p.id<r.id "
               "AND p.status='approved' ORDER BY p.id DESC LIMIT 1),d.lines) AS previous_items "
               "FROM requests r JOIN staff s ON s.id=r.requester LEFT JOIN staff v ON v.id=r.reviewer "
               "LEFT JOIN change_submissions x ON x.request_id=r.id "
               "JOIN debits d ON d.id=r.debit_id JOIN cards c ON c.id=d.card_id "
               "LEFT JOIN gift_tenders gt ON gt.order_key=d.request_key WHERE r.id<?")
        args = [before]
        request_id = selected_request()
        if request_id is not None:
            sql += " AND r.id=?"
            args.append(request_id)
        if pending:
            sql += " AND r.status='pending'"
        if staff["role"] != "admin":
            sql += " AND r.requester=?"
            args.append(staff["id"])
        rows = db.execute(sql + " ORDER BY r.id DESC LIMIT 31", args).fetchall()
        assigned = []
        if staff["role"] == "cashier" and not request_id and "before" not in request.args:
            assigned = [dict(r) for r in db.execute("SELECT debit_id,reason FROM receipt_assignments WHERE cashier_id=? ORDER BY debit_id",
                                                   (staff["id"],))]
        return {"assigned": assigned, "items": [{**dict(r), "status": "withdrawn" if r["withdrawn_at"] else r["status"],
                           "sms_ready": bool(r["sms_ready"]), "proposed": json.loads(r["proposed"]), "original": json.loads(r["original"]),
                           "previous_items": json.loads(r["previous_items"])}
                          for r in rows[:30]], "more": len(rows) > 30}

    @api("review", post=True, roles=("admin",), mutation=True)
    def review(db, staff):
        return cashier.review(db, key, staff["id"], payload("id", "decision", "note", optional=("challenge","code","pin","manager_informed")))

    return app
