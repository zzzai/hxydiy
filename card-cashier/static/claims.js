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
};
let enrollmentKey = "",
  enrollmentCode = "",
  enrollmentResend = 0,
  claimsPageSeq = 0,
  claimsBefore = null;

function resetClaimForm() {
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
  $("claim-panel").hidden = !member || ui.user?.role !== "cashier" || Boolean(pending());
  if ($("claim-panel").hidden) return;
  const bound = member.sms_ready || member.pin_ready;
  $("claim-title").textContent = bound ? "登记本卡归属问题" : "首次认领会员卡";
  if (bound) {
    $("claim-basis").value = "dispute";
    $("claim-method").value = "inquiry";
  }
  $("claim-basis").disabled = bound;
  $("claim-method").disabled = bound;
  claimFields();
}
function claimFields() {
  const basis = $("claim-basis").value,
    method = $("claim-method").value;
  const review = ["exception", "dispute"].includes(basis);
  $("claim-number-field").hidden = basis !== "named_card";
  $("claim-record-fields").hidden = basis !== "records";
  $("claim-note-field").hidden = !review;
  $("claim-dispute-warning").hidden = basis !== "dispute";
  $("claim-method").querySelector('[value="inquiry"]').disabled = !review;
  if (!review && method === "inquiry") $("claim-method").value = "sms";
  $("claim-phone-fields").hidden = $("claim-method").value !== "sms";
  $("claim-pin-fields").hidden = $("claim-method").value !== "pin";
  $("claim-submit").textContent = review ? "登记并交管理员跟进" : "确认首次认领";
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
      inlineStatus("claim-status", "绑号验证码已发至尾号 " + sent.phone_tail + "，5 分钟内有效。");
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
on("manual-start", "click", async () => {
  if (!(await openTab("sale"))) return;
  if (ui.member) openEnrollment();
  else notify("查找并选中顾客主卡后，可在会员详情办理认领。");
});
$("claim-form").addEventListener("input", (event) => {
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
              (pending() || (ui.cart.size && !confirm("切换到这张卡将清空当前所选项目，继续？")))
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
        ...(action === "revoke" ? { active_id: item.active_id } : {}),
      });
      row.replaceWith(
        claimRow({
          ...item,
          status: result.status,
          note: note.value.trim(),
          reviewer: ui.user.username,
          revoked_id: action === "revoke" ? item.active_id : null,
        }),
      );
      refreshCounts();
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
      item.method === "inquiry" ? "完成跟进" : "确认归属并开通",
      () => decide(item.method === "inquiry" ? "resolve" : "approve"),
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
        approve.disabled = false;
        revoke.disabled = false;
      }),
      profile,
      label,
    );
    buttons.append(
      approve,
      button("驳回认领", () => decide("reject"), "quiet"),
    );
    if (item.method === "inquiry" && item.basis === "dispute" && item.active_id)
      buttons.append(revoke);
  } else buttons.append(button("撤回认领申请", () => decide("withdraw"), "quiet"));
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
