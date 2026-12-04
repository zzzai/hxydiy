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
