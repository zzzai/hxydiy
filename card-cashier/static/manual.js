"use strict";

const evidenceNames = {
  enrollment: "原店办卡凭据",
  topup: "原店充值凭据",
  named_card: "原店记名主卡",
};
const manualStates = {
  pending: "待核验 · 尚未扣款",
  approved: "已批准并扣款",
  rejected: "已驳回 · 未扣款",
  withdrawn: "已撤回 · 未扣款",
  stale: "需重新办理 · 未扣款",
};

async function submitManual() {
  if (locked() || pending() || !ui.member?.can_select_items || ui.member.sms_ready) return;
  if (!$("manual-form").reportValidity()) return;
  const items = cartLines(),
    amount = totalOf(items);
  if (!items.length || amount > ui.member.balance) return;
  ui.order ||= crypto.randomUUID();
  ui.busy = true;
  $("submit-manual").disabled = true;
  updatePayment();
  let result;
  try {
    result = await api("manual-sales", {
      card: ui.number,
      before: ui.member.balance,
      expected_total: amount,
      items,
      key: ui.order,
      no_phone: $("evidence-shown").checked,
      evidence_type: $("evidence-type").value,
      evidence_ref: $("evidence-ref").value.trim(),
    });
  } catch (err) {
    saleStatus(err.message + " 可在「人工核验」核对申请记录。");
    if (ui.user) $("checkout-status").append(button("查看人工核验申请", () => openTab("manual")));
    return;
  } finally {
    ui.busy = false;
    $("submit-manual").disabled = false;
    updatePayment();
  }
  resetSale();
  $("receipt").replaceChildren();
  ui.manualPending = false;
  await openTab("manual", result.id);
  notify("人工核验申请 " + result.id + "，" + manualStates[result.status] + "。");
}

async function manualPage(append, target = null) {
  const seq = target ? ui.manualSeq : ++ui.manualSeq;
  const query = new URLSearchParams();
  if (!target && ui.manualPending) query.set("pending", "1");
  if (target || ui.focusId) query.set("id", target ? target.dataset.manualId : ui.focusId);
  if (append) query.set("before", ui.manualBefore);
  $("manual-pending").setAttribute("aria-pressed", String(ui.manualPending));
  $("manual-all").setAttribute("aria-pressed", String(!ui.manualPending));
  if (!target && !append) $("manual-outcome").replaceChildren();
  const r = target
    ? await api("manual-sales?" + query)
    : await readList("manual", "manual-sales?" + query, append, () => seq === ui.manualSeq);
  if (!r) return;
  const box = $("manual-rows");
  if (target) {
    if (seq !== ui.manualSeq || !target.isConnected) return;
    const item = r.items[0];
    if (!item) {
      target.remove();
    } else if (ui.manualPending && item.status !== "pending") {
      target.remove();
      $("manual-outcome").replaceChildren(manualRow(item));
    } else {
      target.replaceWith(manualRow(item));
    }
    if (!box.children.length && !$("manual-more").hidden) return manualPage(true);
    if (!box.children.length) box.append(el("p", "暂无待核验申请。", "muted"));
    return;
  }
  for (const x of r.items) {
    box.append(manualRow(x));
    ui.manualBefore = x.id;
  }
  if (!box.children.length)
    box.append(el("p", ui.manualPending ? "暂无待核验申请。" : "暂无人工核验记录。", "muted"));
  $("manual-more").hidden = !r.more;
}

function manualRow(x) {
  const row = el("article", undefined, "record");
  row.dataset.manualId = x.id;
  row.append(
    el("strong", "申请 " + x.id + " · " + manualStates[x.status]),
    el(
      "small",
      x.created.slice(0, 16).replace("T", " ") +
        "　经手 " +
        x.cashier +
        "　" +
        x.holder +
        " · 卡尾号 " +
        x.tail,
    ),
    el("div", evidenceNames[x.evidence_type] + "　" + x.evidence_ref),
    details("申请项目", x.items, x.status === "pending"),
    el("b", "本单 " + money(x.amount) + "　申请时余额 " + money(x.before_amount)),
    el("span", "按申请金额扣后 " + money(x.before_amount - x.amount)),
  );
  if (x.decided)
    row.append(
      el("div", x.decided.slice(0, 16).replace("T", " ") + "　" + x.reviewer + "　" + x.note),
    );
  if (x.receipt_id)
    row.append(
      el("span", "已入账 · 收银单 " + x.receipt_id),
      button("查看扣款记录", () => openTab("history", x.receipt_id)),
      receiptPrintLink(x.receipt_id),
    );
  if (ui.user.role === "cashier" && ["withdrawn", "rejected", "stale"].includes(x.status))
    row.append(button("重新办理本单", () => resumeManual(x)));
  if (x.status !== "pending") return row;
  if (ui.user.role === "cashier") {
    row.append(
      button("撤回申请", async () => {
        if (window.confirm("撤回这张尚未扣款的申请？")) await decideManual(row, x, "withdraw");
      }),
    );
    return row;
  }
  const profile = el("div");
  const noteLabel = el("label", "核验结果或驳回原因");
  const note = el("textarea");
  note.maxLength = 240;
  note.placeholder = "填写核对了哪份凭证、与原店档案是否相符";
  noteLabel.append(note);
  const checked = el("input");
  checked.type = "checkbox";
  checked.disabled = true;
  const checkLabel = el("label", undefined, "manual-check");
  checkLabel.append(checked, document.createTextNode("已核对持卡人、原店档案、凭证和本单金额"));
  const approve = button(
    "批准并扣款 " + money(x.amount),
    async () => {
      if (!checked.checked || note.value.trim().length < 2) return;
      await decideManual(row, x, "approve", note.value.trim(), true);
    },
    "primary",
  );
  const reject = button("驳回申请", async () => {
    if (note.value.trim().length < 2) return;
    await decideManual(row, x, "reject", note.value.trim());
  });
  function update() {
    approve.disabled = !checked.checked || note.value.trim().length < 2;
    reject.disabled = note.value.trim().length < 2;
  }
  checked.addEventListener("change", update);
  note.addEventListener("input", update);
  update();
  row.append(
    button("查看原店档案", async () => {
      const c = await api("member", { card: x.selection });
      if (!row.isConnected) return;
      const labels = ["会员姓名", "卡号", "开卡日期", "门店", "总充值金额", "卡内余额"];
      const fields = c.groups
        .flatMap((group) => group.fields)
        .filter(([label]) => labels.includes(label));
      profile.replaceChildren(profileGroup("原店档案", fields));
      checked.disabled = false;
    }),
    profile,
    noteLabel,
    checkLabel,
    approve,
    reject,
  );
  return row;
}

async function resumeManual(x) {
  if (locked() || pending()) {
    notify("请先核对上一笔扣款结果。");
    return;
  }
  if (ui.cart.size && !window.confirm("重新办理会替换当前未提交的项目，继续？")) return;
  const seq = ui.manualSeq;
  notify("正在核对原卡余额和可办理的项目…");
  const member = await api("member", { card: x.selection });
  if (seq !== ui.manualSeq || ui.tab !== "manual") return;
  notify();
  if (!(await openTab("sale"))) return;
  resetSale();
  await showSelectedMember(x.selection, member);
  if (ui.number !== x.selection || !ui.member?.can_select_items) return;
  for (const item of x.items) {
    if (ui.menu.some((s) => s.sku === item.sku))
      ui.cart.set(item.sku, { qty: item.qty, extra: item.extra });
  }
  startSale();
  drawBasket();
  notify("已取回本单项目，请按当前余额和价格重新核对。");
}

async function decideManual(row, x, decision, note, verified) {
  if (locked()) return;
  ui.submitting = true;
  try {
    const result = await api("manual-sales/decision", { id: x.id, decision, note, verified });
    refreshCounts();
    notify(
      "申请 " +
        result.id +
        " · " +
        manualStates[result.status] +
        (result.status === "stale" ? "。" + result.note : ""),
    );
    await manualPage(false, row);
    if (result.receipt_id && ui.user) $("notice").append("　", receiptPrintLink(result.receipt_id));
  } catch (err) {
    notify(err.message);
    if (row.isConnected) {
      const recovery = button("核对本申请结果", () => manualPage(false, row));
      row.append(recovery);
      recovery.focus();
    }
  } finally {
    ui.submitting = false;
  }
}

on("manual-form", "submit", submitManual);
on("manual-start", "click", async () => {
  if (!(await openTab("sale"))) return;
  if (ui.member && !ui.member.sms_ready && ui.member.can_select_items) {
    startSale();
    if (ui.cart.size) menuView("checkout");
    $("manual-evidence").open = true;
  } else if (ui.member) {
    showProfile();
    notify(
      ui.member.sms_ready
        ? "这张卡已绑定手机号，请短信收银。办理其他会员可点「查其他会员」。"
        : ui.member.checkout_blocked,
    );
  } else {
    notify("先查询顾客主卡，再选择项目和填写原店凭证。");
    $("card-no").focus();
  }
});
for (const [id, pendingOnly] of [
  ["manual-pending", true],
  ["manual-all", false],
]) {
  on(id, "click", () => {
    if (locked() || (reviewDraft() && !window.confirm("切换列表会清除未提交的核验意见，继续？")))
      return;
    ui.manualPending = pendingOnly;
    ui.focusId = null;
    return manualPage(false);
  });
}
on("manual-refresh", "click", () => {
  if (!locked() && (!reviewDraft() || window.confirm("刷新会清除未提交的核验意见，继续？")))
    return manualPage(false);
});
on("manual-more", "click", () => manualPage(true));
on("manual-retry", "click", () => manualPage($("manual-retry").dataset.append === "true"));
