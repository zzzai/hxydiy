"use strict";

const claimMethods = { sms: "本人短信", pin: "消费密码", inquiry: "仅登记线索" };
const claimStates = {
  active: "已认领",
  pending: "待管理员核对",
  rejected: "已驳回",
  withdrawn: "已撤回",
  resolved: "已处理",
  retired: "已撤销认领",
};
const claimBases = {
  named_card: "原记名卡或本人电子卡",
  records: "原店日期及充值记录",
  exception: "资料待核对",
  dispute: "归属争议",
  phone_issue: "原付款号码核对",
  replacement: "已核准的凭据更换",
};
let enrollmentKey = "",
  enrollmentCode = "",
  enrollmentResend = 0,
  claimsPageSeq = 0,
  claimsBefore = null,
  claimContext = "",
  claimDirty = false;

function clearClaimSecrets() {
  $("claim-code").value = $("claim-pin").value = $("claim-pin-again").value = "";
}

function resetClaimForm() {
  claimDirty = false;
  claimContext = "";
  $("claim-form").reset();
  $("claim-form").inert = false;
  $("claim-panel").open = false;
  inlineStatus("claim-status");
  enrollmentKey = "";
  enrollmentCode = "";
  enrollmentResend = 0;
}
function configureClaimPanel() {
  const member = ui.member;
  $("sms-help").hidden = !member || Boolean(pending());
  $("report-phone").hidden = ui.user?.role !== "cashier" || !(member?.sms_ready || member?.credential_conflict) || Boolean(member?.pending_phone_issue);
  $("check-delivery").textContent = ui.user?.role === "admin" ? "查询最近短信回执" : "号码是我的，查发送结果";
  $("claim-panel").hidden = !member || ui.user?.role !== "cashier" || Boolean(pending()) || Boolean(member.pending_phone_issue);
  if ($("claim-panel").hidden) return;
  const bound = member.sms_ready || member.pin_ready || member.credential_conflict;
  const context = [member.ref, bound, member.recovery_case].join("/");
  if (claimContext !== context) {
    resetClaimForm();
    claimContext = context;
    $("claim-basis").value = member.recovery_case ? "replacement" : bound ? "dispute" : "named_card";
    $("claim-method").value = bound ? "inquiry" : "sms";
  }
  $("claim-title").textContent = member.recovery_case ? "完成换绑 · 受理单 " + member.recovery_case : bound ? "登记本卡归属问题" : "首次认领会员卡";
  $("claim-basis").disabled = bound || Boolean(member.recovery_case);
  $("claim-method").disabled = bound;
  claimFields();
}
function claimFields() {
  const basis = $("claim-basis").value,
    method = $("claim-method").value;
  const review = ["exception", "dispute", "phone_issue"].includes(basis);
  $("claim-number-field").hidden = basis !== "named_card";
  $("claim-record-fields").hidden = basis !== "records";
  $("claim-note-field").hidden = !review;
  $("claim-dispute-warning").hidden = !["dispute", "phone_issue"].includes(basis);
  $("claim-method").querySelector('[value="inquiry"]').disabled = !review;
  if (!review && method === "inquiry") $("claim-method").value = "sms";
  $("claim-phone-fields").hidden = $("claim-method").value !== "sms";
  $("claim-pin-fields").hidden = $("claim-method").value !== "pin";
  $("claim-submit").textContent = basis === "replacement" ? "确认新消费凭据" : basis === "phone_issue" ? "提交核对并暂停本卡扣款" : review ? "登记并交管理员跟进" : "确认首次认领";
  $("claim-code-send").disabled = Date.now() < enrollmentResend;
}
function enrollmentData() {
  if (!ui.member || !$("claim-present").checked) throw new Error("请先确认已与顾客核对本卡资料。");
  const basis = $("claim-basis").value,
    method = $("claim-method").value;
  const data = {
    card: ui.number,
    key: (enrollmentKey ||= crypto.randomUUID()),
    present: true,
    method,
    basis,
    evidence: $("claim-note-field").hidden ? "" : $("claim-note").value.trim(),
  };
  if (basis === "replacement") data.case_id = ui.member.recovery_case;
  if (basis === "named_card") data.original_number = $("claim-number").value.trim();
  if (basis === "records") {
    data.original_date = $("claim-date").value;
    data.original_total = $("claim-total").value.trim();
  }
  if (method === "sms") data.phone = $("claim-phone").value.trim();
  return data;
}
async function enroll(sendOnly) {
  if (locked() || !ui.member) return;
  const selection = ui.number,
    owner = ui.user;
  ui.submitting = true;
  $("claim-form").inert = true;
  try {
    const data = enrollmentData();
    if (sendOnly) {
      const sent = await api("claim-code", data);
      if (ui.user !== owner || ui.number !== selection) return;
      enrollmentCode = sent.challenge;
      enrollmentResend = Date.now() + sent.resend_after * 1000;
      claimFields();
      setTimeout(
        () => {
          if (ui.number === selection) claimFields();
        },
        sent.resend_after * 1000 + 20,
      );
      inlineStatus("claim-status", "绑号短信已提交，接收号码尾号 " + sent.phone_tail + "，5 分钟内有效。");
      return;
    }
    if (data.method === "sms") {
      if (!enrollmentCode) throw new Error("请先向本人手机号发送绑号验证码。");
      data.challenge = enrollmentCode;
      data.code = $("claim-code").value;
    } else if (data.method === "pin") {
      data.pin = $("claim-pin").value;
      data.pin_confirm = $("claim-pin-again").value;
    }
    const result = await api("claims", data);
    if (ui.user !== owner || ui.number !== selection) return;
    resetClaimForm();
    const member = await api("member", { card: selection });
    if (ui.user !== owner || ui.number !== selection) return;
    ui.member = member;
    showProfile(false);
    inlineStatus(
      "claim-status",
      "认领单 " +
        result.id +
        " · " +
        claimStates[result.status] +
        (result.status === "active" ? "。现在可以选项目收银。" : "。可在「会员认领」查看进度。"),
    );
    refreshCounts();
  } catch (err) {
    if (ui.user === owner && ui.number === selection)
      inlineStatus(
        "claim-status",
        err.message + (err.status ? "" : " 可在「会员认领」查看本次办理结果。"),
      );
  } finally {
    if (ui.user === owner) {
      ui.submitting = false;
      $("claim-form").inert = false;
      if (sendOnly && enrollmentCode && ui.number === selection) $("claim-code").focus();
    }
  }
}
function openEnrollment() {
  if (!ui.member || pending() || locked()) return;
  showProfile(false);
  $("claim-panel").open = true;
  $("claim-title").focus();
  $("claim-panel").scrollIntoView({ block: "nearest" });
}
on("checkout-claim", "click", openEnrollment);
on("checkout-sms-help", "click", () => {
  if (locked() || pending()) return;
  showProfile(false);
  $("sms-help").open = true;
  $("check-delivery").focus();
});
on("report-phone", "click", () => {
  if (locked() || !(ui.member?.sms_ready || ui.member?.credential_conflict) || pending()) return;
  openEnrollment();
  $("claim-basis").value = "phone_issue";
  $("claim-method").value = "inquiry";
  claimFields();
  $("claim-note").focus();
});
const smsDelivery = {
  sending: "发送中", accepted: "已受理 · 暂无回执", waiting: "已受理 · 待回执",
  delivered: "已送达", failed: "发送失败", unconfirmed: "发送未获确认", unavailable: "未留存回执",
};
const smsVerification = {
  used: "已验证", replaced: "已失效", locked: "已锁定", expired: "已过期", unused: "未验证", inactive: "未验证",
};
const smsPurpose = {debit: "消费扣款", claim: "会员认领", review: "更正补扣"};
const smsTime = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
});
let smsLogSeq = 0, smsLogBefore = null, smsLogCount = 0;
function clearSmsLog() {
  ++smsLogSeq;
  smsLogBefore = null;
  $("sms-log-filters").reset();
  $("sms-log-rows").replaceChildren();
  $("sms-log-count").textContent = $("sms-log-scope").textContent = "";
  $("sms-log-table").hidden = $("sms-log-more").hidden = true;
  inlineStatus("sms-log-status");
}
function openSmsLog() {
  $("sms-log-scope").textContent = ui.user.role === "admin" ? "本店全部经手人 · 最新发送在前" : "仅我发送的短信 · 最新发送在前";
  return loadSmsLog();
}
function showSmsLogCount() {
  const shown = $("sms-log-rows").childElementCount;
  $("sms-log-count").textContent = "共 " + smsLogCount + " 条" + (shown < smsLogCount ? " · 已显示 " + shown + " 条" : "");
  $("sms-log-table").hidden = !shown;
  $("sms-log-more").hidden = !smsLogBefore;
}
function smsLogRow(item) {
  const row = el("tr");
  const cells = Array.from($("sms-log-table").querySelectorAll("th"), heading => {
    const cell = el("td");
    cell.dataset.label = heading.textContent;
    row.append(cell);
    return cell;
  });
  cells[0].append(el("time", smsTime.format(item.created * 1000)));
  cells[1].append(el("strong", item.holder), el("small", "卡尾号 " + item.card_tail));
  cells[2].textContent = item.phone_tail || "未留存";
  cells[3].append(el("span", smsPurpose[item.purpose]));
  if (item.amount !== null) cells[3].append(el("small", money(item.amount)));
  cells[4].textContent = item.operator;
  cells[6].textContent = smsVerification[item.verification];
  appendSmsDelivery(cells[5], item, delivery => {
    if ($("sms-log-delivery").value !== "waiting") return;
    row.remove();
    --smsLogCount;
    showSmsLogCount();
    inlineStatus("sms-log-status", "该条短信" + smsDelivery[delivery] + "，已移出待回执列表。");
  });
  return row;
}
function appendSmsDelivery(cell, item, resolved) {
  const badge = el("span", smsDelivery[item.delivery], "sms-delivery");
  badge.dataset.state = item.delivery;
  cell.append(badge);
  if (item.record) {
    const note = el("small");
    note.setAttribute("role", "status");
    const check = button("查询回执", async () => {
      const user = ui.user;
      note.textContent = "查询中…";
      try {
        const result = await api("sms-log/status", {record: item.record});
        if (!cell.isConnected || ui.user !== user) return;
        if (result.delivery === "waiting") note.textContent = "待回执，请稍后再查。";
        else if (result.delivery === "unknown") note.textContent = "暂时查不到回执。";
        else if (result.delivery === "none") note.textContent = "记录已过期，请刷新。";
        else {
          badge.textContent = smsDelivery[result.delivery];
          badge.dataset.state = result.delivery;
          check.remove();
          note.remove();
          if (resolved) resolved(result.delivery);
        }
      } catch (err) {
        if (cell.isConnected && ui.user === user) note.textContent = err.message;
      }
    });
    cell.append(check, note);
  }
}
function debitSmsRecords(debit, log) {
  const messages = debit.sms_records || [];
  if (!messages.length) return debit.verification === "短信验证"
    ? el("small", "短信发送记录 · 暂无可查看的本单记录", "muted") : "";
  const box = el("section", undefined, "debit-sms");
  const line = el("div", undefined, "debit-sms-line");
  box.append(el("b", "短信发送记录"), line);
  log.append(el("summary", "短信记录"));
  for (const [index, item] of messages.entries()) {
    const entry = el("div", undefined, "debit-sms-line");
    const phone = item.phone_tail ? "手机尾号 " + item.phone_tail : "未留存尾号";
    const result = smsVerification[item.verification];
    entry.append(el("time", smsTime.format(item.created * 1000)), el("span", phone), el("span", result));
    if (index === 0) {
      // One live receipt action per message. Keep the expanded record in sync.
      const delivery = el("span", smsDelivery[item.delivery]);
      entry.append(delivery);
      appendSmsDelivery(line, item, status => { delivery.textContent = smsDelivery[status]; });
      line.append(el("span", phone), el("span", result));
    } else appendSmsDelivery(entry, item);
    log.append(entry);
  }
  return box;
}
async function loadSmsLog(append = false) {
  const user = ui.user, seq = ++smsLogSeq;
  const current = () => ui.user === user && ui.tab === "sms-log" && seq === smsLogSeq;
  const rows = $("sms-log-rows"), more = $("sms-log-more");
  const filters = {tail: $("sms-log-tail").value.trim(), day: $("sms-log-day").value,
    delivery: $("sms-log-delivery").value};
  if (append && smsLogBefore) filters.before = smsLogBefore;
  else {
    smsLogBefore = null;
    rows.replaceChildren();
    $("sms-log-count").textContent = "";
    $("sms-log-table").hidden = more.hidden = true;
  }
  more.disabled = false;
  if (filters.tail && !/^[0-9]{4}$/.test(filters.tail)) return inlineStatus("sms-log-status", "请输入完整的四位尾号。");
  more.disabled = true;
  inlineStatus("sms-log-status", "正在查询短信记录…");
  try {
    const result = await api("sms-log", filters);
    if (!current()) return;
    rows.append(...result.items.map(smsLogRow));
    smsLogBefore = result.before;
    smsLogCount = result.count;
    showSmsLogCount();
    inlineStatus("sms-log-status", result.count ? "" :
      (filters.tail || filters.day || filters.delivery ? "没有符合条件的短信记录。" : "暂无短信发送记录。"));
  } catch (err) {
    if (current()) inlineStatus("sms-log-status", err.message + " 请重试。");
  } finally {
    if (current()) more.disabled = false;
  }
}
on("sms-log-filters", "submit", () => loadSmsLog());
on("sms-log-more", "click", () => loadSmsLog(true));
on("sms-log-refresh", "click", () => loadSmsLog());
on("sms-log-reset", "click", () => {
  $("sms-log-filters").reset();
  return loadSmsLog();
});
for (const id of ["sms-log-day", "sms-log-delivery"]) on(id, "change", () => loadSmsLog());
$("sms-log-tail").addEventListener("input", () => loadSmsLog());

let smsHistorySeq = 0;
function clearSmsHistory() {
  ++smsHistorySeq;
  $("sms-history-rows").replaceChildren();
  $("sms-history-scope").textContent = "";
  inlineStatus("sms-history-status");
  if ($("sms-history-dialog").open) $("sms-history-dialog").close();
}
function smsHistoryRow(item) {
  const row = el("article", undefined, "sms-entry");
  const title = el("div", undefined, "sms-entry-title");
  const label = smsPurpose[item.purpose] + (item.amount === null ? "" : " · " + money(item.amount));
  const badge = el("span", smsDelivery[item.delivery] || "暂无回执", "sms-delivery");
  badge.dataset.state = item.delivery;
  title.append(el("strong", label), badge);
  const tail = item.phone_tail ? "手机尾号 " + item.phone_tail : "未留存尾号";
  row.append(title, el("time", smsTime.format(item.created * 1000)),
    el("div", tail + " · 经手 " + item.operator + " · 验证码" + smsVerification[item.verification], "muted"));
  if (item.record) row.append(button("查询回执", () => loadSmsHistory(item.record), "soft"));
  return row;
}
async function loadSmsHistory(record) {
  const seq = ++smsHistorySeq, card = ui.number, user = ui.user;
  const current = () => seq === smsHistorySeq && user === ui.user && card === ui.number && $("sms-history-dialog").open;
  const refresh = $("sms-history-refresh"), rows = $("sms-history-rows");
  refresh.disabled = true;
  rows.querySelectorAll("button").forEach(b => b.disabled = true);
  inlineStatus("sms-history-status", record ? "正在查询运营商回执…" : "正在读取发送记录…");
  try {
    let hint = "";
    if (record) {
      const r = await api("sms-status", {card, record});
      if (!current()) return;
      if (r.delivery === "unknown") hint = "暂时查不到回执，请稍后再试。";
      if (r.delivery === "waiting") hint = "运营商尚未返回结果，请稍后再查。";
      if (r.delivery === "none") hint = "这条记录已超出回执查询范围。";
    }
    const {items} = await api("sms-history", {card});
    if (!current()) return;
    rows.replaceChildren(...items.map(smsHistoryRow));
    inlineStatus("sms-history-status", items.length ? hint :
      (user.role === "admin" ? "本店暂无这张卡的短信记录。" : "暂无你为这张卡发送的短信记录。"));
  } catch (err) {
    if (current()) inlineStatus("sms-history-status", err.message);
  } finally {
    if (current()) {
      refresh.disabled = false;
      rows.querySelectorAll("button").forEach(b => b.disabled = false);
    }
  }
}
on("sms-history-open", "click", () => {
  if (!ui.member || !ui.user) return;
  $("sms-history-scope").textContent = "卡尾号 " + ui.member.tail +
    (ui.user.role === "admin" ? " · 本店全部经手人" : " · 仅我发送的短信");
  $("sms-history-dialog").showModal();
  return loadSmsHistory();
});
on("sms-history-refresh", "click", () => loadSmsHistory());
on("sms-history-close", "click", clearSmsHistory);
$("sms-history-dialog").addEventListener("cancel", clearSmsHistory);

on("check-delivery", "click", async () => {
  const selection = ui.number, user = ui.user;
  const labels = {
    none: "最近 24 小时没有可查询的短信。",
    waiting: "短信已受理，正在等待运营商回执。",
    delivered: "运营商回执显示已送达，请顾客查看短信和拦截箱。",
    failed: "运营商回执显示发送失败，请核对号码后重试。",
    unconfirmed: "发送请求未获确认，请稍后重试。",
    unknown: "暂时查不到运营商回执。"
  };
  try {
    const r = await api("sms-status", {card: selection});
    if (ui.user === user && ui.number === selection)
      inlineStatus("delivery-result", labels[r.delivery] + (user.role === "cashier" ? " 本单项目已保留，可返回收银，间隔 60 秒后重发。" : ""));
  } catch (err) {
    if (ui.user === user && ui.number === selection) inlineStatus("delivery-result", err.message);
  }
});
on("manual-start", "click", async () => {
  if (!(await openTab("sale"))) return;
  if (ui.member) openEnrollment();
  else notify("查找并选中顾客主卡后，可在会员详情办理认领。");
});
$("claim-form").addEventListener("input", (event) => {
  claimDirty = true;
  if (event.target.id === "claim-code") return;
  enrollmentKey = "";
  if (["claim-pin", "claim-pin-again"].includes(event.target.id)) return;
  enrollmentCode = "";
  $("claim-code").value = "";
  if (event.target.id === "claim-method") {
    $("claim-pin").value = $("claim-pin-again").value = "";
  }
  claimFields();
});
on("claim-form", "submit", () => enroll(false));
on("claim-code-send", "click", () => enroll(true));

async function loadClaims(append = false) {
  const seq = ++claimsPageSeq,
    owner = ui.user,
    box = $("claims-rows");
  $("claims-pending").setAttribute("aria-pressed", String(ui.claimsPending));
  $("claims-all").setAttribute("aria-pressed", String(!ui.claimsPending));
  const query = new URLSearchParams();
  if (ui.claimsPending) query.set("pending", "1");
  if (append && claimsBefore) query.set("before", claimsBefore);
  try {
    const result = await api("claims?" + query);
    if (seq !== claimsPageSeq || ui.tab !== "manual" || ui.user !== owner) return;
    if (!append) box.replaceChildren();
    for (const item of result.items) {
      box.append(claimRow(item));
      claimsBefore = item.id;
    }
    if (!box.childElementCount)
      box.append(el("p", ui.claimsPending ? "没有待处理的认领。" : "暂无会员认领记录。", "muted"));
    $("claims-more").hidden = !result.more;
    inlineStatus("claims-status");
  } catch (err) {
    if (seq === claimsPageSeq && ui.user === owner)
      inlineStatus("claims-status", err.message + " 可刷新认领记录。");
  }
}
function claimRow(item) {
  const row = el("article", undefined, "record");
  row.dataset.claimId = item.id;
  row.append(
    el("strong", "认领单 " + item.id + " · " + claimStates[item.status]),
    el(
      "span",
      item.holder +
        " · 卡尾号 " +
        item.tail +
        " · " +
        claimMethods[item.method] +
        (item.phone_tail ? "（尾号 " + item.phone_tail + "）" : ""),
    ),
    el("small", item.created.slice(0, 16).replace("T", " ") + "　经手 " + item.cashier),
    el("div", claimBases[item.basis] + (item.evidence ? "　" + item.evidence : "")),
  );
  if (item.needs_replacement) {
    row.append(el("div", "已核准，请受理收银员陪同顾客绑定新号或设置消费密码。"));
    if (ui.user.role === "admin") row.append(assignmentForm(item, true));
  }
  if (item.note) row.append(el("div", (item.reviewer || "") + "　" + item.note));
  if (item.revoked_id)
    row.append(el("span", "已撤销本店认领单 " + item.revoked_id + "，需重新认领。"));
  if (item.status !== "pending") {
    if (ui.user.role === "cashier")
      row.append(
        button(
          item.status === "active" ? "回到本卡收银" : "回到本卡办理",
          async () => {
            if (locked()) return;
            const same = ui.number === item.selection;
            if (
              !same &&
              (pending() || ((ui.cart.size || claimDirty) && !confirm("切换会员会清除当前项目和认领草稿，继续？")))
            )
              return;
            if (!(await openTab("sale"))) return;
            if (same) await refreshProfile();
            else {
              const seq = ++ui.lookupSeq,
                owner = ui.user;
              const member = await api("member", { card: item.selection });
              if (ui.user !== owner || ui.lookupSeq !== seq || ui.tab !== "sale") return;
              resetSale();
              await showSelectedMember(item.selection, member);
            }
            if (item.status === "active" && (ui.member?.pin_ready || ui.member?.sms_ready))
              startSale();
            else openEnrollment();
          },
          "soft",
        ),
      );
    return row;
  }
  const proof = el("select"), receiver = el("select");
  proof.setAttribute("aria-label", "顾客提供的独立凭据");
  receiver.setAttribute("aria-label", "换绑受理收银员");
  for (const [value, label] of [["", "选择独立核对的凭据"], ["named_card", "本人出示的记名原卡或电子卡"], ["records", "顾客出示的原店交易凭据"]])
    proof.add(new Option(label, value));
  const note = el("textarea"),
    feedback = el("p"),
    buttons = el("div", undefined, "actions");
  feedback.setAttribute("role", "status");
  async function decide(action) {
    if (locked()) return;
    if (action === "withdraw" && !window.confirm("撤回这份待核对的认领申请？")) return;
    if (
      action === "revoke" &&
      !window.confirm("已核实原认领有误，撤销该本店消费凭据并要求重新认领？")
    )
      return;
    ui.submitting = true;
    try {
      const result = await api("claims/decision", {
        id: item.id,
        decision: action,
        note: note.value.trim(),
        ...(["recover","revoke"].includes(action) ? { active_id: item.active_id } : {}),
        ...(action === "recover" ? { proof_kind: proof.value, cashier_id: Number(receiver.value) } : {}),
      });
      if (ui.claimsPending) {
        row.remove();
        if (!reviewDraft()) await loadClaims();
      } else {
        row.replaceWith(claimRow({ ...item, status: result.status, note: note.value.trim(), reviewer: ui.user.username,
          needs_replacement: action === "recover", recovery_cashier: Number(receiver.value), revoked_id: action === "revoke" ? item.active_id : null }));
      }
      await refreshCounts();
      notify("认领单 " + item.id + " · " + claimStates[result.status]);
    } catch (err) {
      feedback.textContent = err.message + " 可刷新核对处理结果。";
    } finally {
      ui.submitting = false;
    }
  }
  if (ui.user.role === "admin") {
    const profile = el("div"),
      label = el("label", "核对结果和顾客后续办理方式");
    label.append(note);
    const approve = button(
      item.basis === "phone_issue" ? "已核实归属，允许换绑" : item.method === "inquiry" ? "完成跟进" : "确认归属并开通",
      () => decide(item.basis === "phone_issue" ? "recover" : item.method === "inquiry" ? "resolve" : "approve"),
      "primary",
    );
    const revoke = button("撤销有误的本店认领", () => decide("revoke"), "quiet");
    revoke.disabled = true;
    approve.disabled = true;
    row.append(
      button("查看新店保存的原卡资料", async () => {
        const member = await api("member", { card: item.selection });
        if (!row.isConnected) return;
        profile.replaceChildren(...member.groups.map((g) => profileGroup(g.title, g.fields)));
        if (item.basis === "phone_issue") {
          const users = await api("cashiers");
          if (!row.isConnected) return;
          receiver.replaceChildren(new Option("选择当班受理人", ""));
          for (const u of users.items) {
            receiver.add(new Option(u.username, u.id));
            if (u.username === item.cashier) receiver.value = String(u.id);
          }
        }
        approve.disabled = false;
        revoke.disabled = false;
      }),
      profile,
      label,
    );
    if (item.basis === "phone_issue") row.append(proof, receiver);
    buttons.append(
      approve,
      button(item.basis === "phone_issue" ? "已核实原凭据有效，驳回换绑" : "驳回认领", () => decide("reject"), "quiet"),
    );
    if (item.method === "inquiry" && item.basis === "dispute" && item.active_id)
      buttons.append(revoke);
  } else if (item.basis !== "phone_issue") buttons.append(button("撤回认领申请", () => decide("withdraw"), "quiet"));
  row.append(buttons, feedback);
  return row;
}
for (const [id, pending] of [
  ["claims-pending", true],
  ["claims-all", false],
  ["claims-refresh", null],
]) {
  on(id, "click", () => {
    if (locked() || (reviewDraft() && !window.confirm("刷新将清除未提交的处理意见，继续？")))
      return;
    if (pending !== null) ui.claimsPending = pending;
    return loadClaims();
  });
}
on("claims-more", "click", () => loadClaims(true));
