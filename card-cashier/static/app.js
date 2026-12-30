"use strict";
const $ = (id) => document.getElementById(id);
const customSku = "custom-price";
const money = (n) => "¥" + (n / 100).toFixed(2);
const sessionChannel =
  typeof BroadcastChannel === "function" ? new BroadcastChannel("hetang-card-session") : null;
const workspaceTabs = ["overview", "sale", "history", "sms-log", "manual", "requests"];
const ui = {
  user: null,
  csrf: "",
  menu: [],
  member: null,
  number: "",
  quote: null,
  order: "",
  challenge: "",
  expiresAt: 0,
  submitting: false,
  sending: false,
  busy: false,
  historyBefore: null,
  requestBefore: null,
  pendingOnly: true,
  correction: null,
  lookupSeq: 0,
  revision: 0,
  cart: new Map(),
  group: "all",
  tab: "sale",
  historyQuery: "",
  receiptFilter: "",
  historyRange: "",
  historySource: "",
  historyStore: "",
  historyStaff: "",
  recent: [],
  scanMismatch: false,
  focusId: null,
  recentSeq: 0,
  countSeq: 0,
  historySeq: 0,
  requestsSeq: 0,
  manualSeq: 0,
  manualBefore: null,
  manualPending: false,
  changeLines: new Map(),
  lookupTimer: 0,
  resendAt: 0,
  tick: 0,
};
function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function notify(message = "") {
  $("notice").textContent = message;
  $("notice").hidden = !message;
}
function on(id, event, fn) {
  $(id).addEventListener(event, async (e) => {
    e.preventDefault();
    try {
      notify();
      await fn(e);
    } catch (err) {
      notify(err.message);
    }
  });
}
async function api(path, data) {
  const session = ui.user;
  const opts = {
    credentials: "same-origin",
    cache: "no-store",
    headers: { Accept: "application/json" },
  };
  if (ui.csrf && path !== "session" && path !== "login") opts.headers["X-Card-CSRF"] = ui.csrf;
  if (data !== undefined) {
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.headers["X-Card-CSRF"] = ui.csrf;
    opts.body = JSON.stringify(data);
  }
  let response;
  try {
    response = await fetch("/card/api/" + path, opts);
  } catch {
    throw new Error("网络中断，请检查连接后重试。");
  }
  const result = await response.json().catch(() => ({ error: "暂时无法确认结果，请稍后重试" }));
  if (session && session !== ui.user && path !== "login")
    throw new Error("登录账号已更新，请重新登录。");
  if (!response.ok || result.error) {
    if (
      (response.status === 401 || result.code === "SESSION_CHANGED") &&
      path !== "login" &&
      session === ui.user
    )
      signedOut();
    const err = new Error(result.error || "请求失败");
    err.status = response.status;
    err.code = result.code;
    throw err;
  }
  return result;
}
function signedOut() {
  ui.user = null;
  $("receipt-reminder").hidden = true;
  clearSmsLog();
  resetSale();
  ui.csrf = "";
  ui.correction = null;
  ui.changeLines.clear();
  ui.menu = [];
  ui.sending = false;
  ui.busy = false;
  ui.submitting = false;
  ui.historySeq++;
  ui.requestsSeq++;
  ui.historyQuery = "";
  ui.focusId = null;
  ui.recentSeq++;
  ui.countSeq++;
  $("tab-manual").querySelector("span").textContent = "会员认领";
  $("tab-requests").querySelector("span").textContent = "更正申请";
  for (const id of ["account", "workspace", "correction", "password-panel"]) $(id).hidden = true;
  ui.manualSeq++;
  for (const id of [
    "history-rows",
    "consumption-scope",
    "consumption-rows",
    "history-store",
    "consumption-totals",
    "request-rows",
    "manual-rows",
    "manual-outcome",
    "claims-rows",
    "recent-rows",
    "change-menu",
    "receipt",
  ])
    $(id).replaceChildren();
  $("password-form").reset();
  $("change-reason").value = "";
  $("change-origin").textContent = "";
  $("change-totals").replaceChildren();
  $("retry-session").hidden = true;
  $("history-query").value = "";
  $("history-reset").hidden = true;
  $("workspace-nav").hidden = false;
  $("login-status").hidden = true;
  concealPasswords();
  $("password").value = "";
  $("login-screen").hidden = false;
}
function pendingKey() {
  return "hetang.pending." + ui.user.username;
}
if (sessionChannel)
  sessionChannel.onmessage = () => {
    if (ui.user) {
      signedOut();
      inlineStatus("login-status", "另一窗口已切换登录状态，请重新登录。");
    }
  };
function pending() {
  if (!ui.user) return null;
  const saved = sessionStorage.getItem(pendingKey());
  return saved ? JSON.parse(saved) : null;
}
function inlineStatus(id, message = "") {
  $(id).textContent = message;
  $(id).hidden = !message;
}
function concealPasswords() {
  for (const b of document.querySelectorAll(".password-toggle")) {
    $(b.dataset.field).type = "password";
    b.textContent = "显示";
    b.setAttribute("aria-pressed", "false");
    b.setAttribute("aria-label", b.dataset.field === "password" ? "显示登录密码" : "显示新密码");
  }
}
function missingCustomDescription(order) {
  return order?.items?.some((line) => line.sku === customSku && !line.description);
}
function lineKey(line) {
  return line.line_id || line.sku;
}
function storedSelection(line) {
  const selection = { sku: line.sku, qty: line.qty, extra: line.extra };
  if (line.named_qty !== undefined) selection.named_qty = line.named_qty;
  if (line.selected_qty) selection.selected_qty = line.selected_qty;
  if (line.waived_fen) selection.waived_fen = line.waived_fen;
  if (line.kind) selection.kind = line.kind;
  if (line.units) selection.units = line.units;
  if (line.sku === customSku) {
    if (line.line_id) selection.line_id = line.line_id;
    selection.amount_fen = line.price;
    if (line.description) selection.description = line.description;
  }
  return selection;
}
function bookingText(qty, named, selected = 0) {
  if (selected) return [["排钟", qty-named-selected], ["点钟", named], ["选钟", selected]].filter(([,n]) => n).map(([k,n]) => k+" "+n+" 份").join("，");
  if (named === undefined) return "钟类未记录";
  if (!named) return "排钟 " + qty + " 份";
  if (named === qty) return "点钟 " + qty + " 份";
  return "排钟 " + (qty - named) + " 份，点钟 " + named + " 份";
}
function lineText(l) {
  if (l.sku === customSku) {
    const label = l.description || "原单未填说明";
    if (l.kind === "product") return "产品 · " + label + " × " + l.units + " 件 · 合计 " + money(l.price) + (l.waived_fen ? " · 折免 " + money(l.waived_fen) : "");
    const type = l.kind === "service" ? bookingText(l.qty, l.named_qty, l.selected_qty) : "未分类";
    return l.name + " · " + label + " · 手输金额 " + money(l.price) + " · " + type;
  }
  return l.name + " " + l.minutes + "分钟 × " + l.qty + (l.extra ? "，加钟 " + l.extra + " 次" : "") +
    " · " + bookingText(l.qty, l.named_qty, l.selected_qty);
}
function cartLines() {
  return Array.from(ui.cart.values());
}
function totalOf(lines) {
  return lines.reduce((sum, line) => {
    const service = ui.menu.find((s) => s.sku === line.sku);
    return sum + (service.sku === customSku ? line.amount_fen : line.qty * service.price + line.extra * service.extra_price);
  }, 0);
}
function saleStatus(message = "") {
  $("checkout-status").textContent = message;
  $("checkout-status").hidden = !message;
}
function menuView(view) {
  $("sale-layout").dataset.view = view;
  if (window.matchMedia("(max-width: 760px)").matches)
    $(view === "checkout" ? "checkout" : "menu-panel").scrollIntoView({ block: "start" });
}
function resetProof() {
  ui.revision++;
  ui.quote = null;
  ui.order = "";
  ui.challenge = "";
  ui.expiresAt = 0;
  $("sms-code").value = "";
  $("confirmation").hidden = true;
  $("recover").hidden = true;
  $("close-order").hidden = true;
  if (ui.member)
    $("sms-instruction").textContent = "验证码将发至本卡绑定手机尾号 " + ui.member.phone_tail;
  saleStatus();
}
function resetSale(focus = false) {
  clearSmsHistory();
  if ($("custom-dialog").open) $("custom-dialog").close();
  if ($("admin-manual").open) $("admin-manual").close();
  clearEvidence();
  clearTimeout(ui.lookupTimer);
  clearInterval(ui.tick);
  ui.lookupSeq++;
  ui.member = null;
  ui.number = "";
  ui.resendAt = 0;
  ui.cart.clear();
  clearGiftChecks();
  $("sms-help").open = false;
  inlineStatus("delivery-result");
  $("assigned-receipts").replaceChildren();
  ui.group = "all";
  resetProof();
  $("matches").replaceChildren();
  $("member").replaceChildren();
  $("profile-fields").replaceChildren();
  $("member-receipts").replaceChildren();
  $("more-member-receipts").hidden = true;
  $("profile-status").textContent = "";
  $("member-profile").hidden = true;
  $("view-profile").hidden = true;
  $("start-sale").hidden = true;
  $("profile-recover").hidden = true;
  $("profile-close").hidden = true;
  $("pending-banner").hidden = true;
  $("pending-message").textContent = "";
  $("start-sale").disabled = false;
  $("refresh-member").disabled = false;
  $("recheck-phone").disabled = false;
  resetClaimForm();
  $("sale-menu").replaceChildren();
  $("basket").replaceChildren();
  $("sms-instruction").textContent = "";
  $("sum").textContent = "";
  $("after").textContent = "";
  $("selected-card").hidden = true;
  $("sale-layout").hidden = true;
  $("sale-layout").dataset.view = "menu";
  $("lookup-panel").hidden = false;
  $("card-no").value = "";
  if (focus) {
    $("card-no").focus({ preventScroll: true });
    recentRecords();
  }
}
function cardThumbnail(tail) {
  const card = el("span", undefined, "card-thumbnail");
  card.setAttribute("aria-hidden", "true");
  card.append(el("span", tail));
  return card;
}
function showMember(full = false) {
  const c = ui.member,
    box = $("member");
  const heading = el("div", undefined, "member-identity");
  const identifiers = el("div", undefined, "member-identifiers");
  const original =
    full && c.groups.length ? Object.fromEntries(c.groups.flatMap((group) => group.fields)) : null;
  identifiers.append(
    el("small", original ? "原卡号 " + original["卡号"] : "卡尾号 " + c.tail),
    el("small", "手机尾号 " + (c.phone_tail || "未登记")),
  );
  heading.append(el("strong", c.name || c.holder), identifiers);
  const amount = el("div", undefined, "member-balance");
  amount.append(el("span", "本店可扣本金"), el("strong", money(c.balance)));
  if (c.gift_balance > 0) amount.append(el("small", "赠卡余额 " + money(c.gift_balance)));
  box.replaceChildren(cardThumbnail(c.tail), heading, amount);
  if (c.expiry) box.append(el("small", "有效至 " + c.expiry));
}
function profileGroup(title, rows) {
  const section = el("section", undefined, "profile-group");
  const list = el("dl");
  for (const [label, value] of rows) {
    const pair = el("div");
    pair.append(el("dt", label), el("dd", value === "" ? "原表未填" : value));
    list.append(pair);
  }
  section.append(el("h3", title), list);
  return section;
}
function showProfile(focus = true) {
  const c = ui.member;
  showMember(true);
  $("sale-layout").hidden = true;
  $("view-profile").hidden = true;
  $("member-profile").hidden = false;
  configureClaimPanel();
  $("start-sale").hidden = !c.can_select_items;
  $("start-sale").textContent = ui.cart.size ? "继续本单收银" : c.gift_checkout ? "用本卡赠送金收银" : "选项目收银";
  const unresolved = Boolean(pending());
  if (unresolved) $("start-sale").textContent = "继续原单验证";
  $("profile-recover").hidden = !unresolved;
  $("profile-close").hidden = !unresolved;
  inlineStatus(
    "profile-status",
    [
      c.can_select_items && !c.sms_ready && !c.pin_ready ? "可先选项目并核对金额。" : "",
      c.pending_phone_issue ? "号码核对单 " + c.pending_phone_issue + " 待管理员审核。" : c.recovery_case ? "请完成已核准的换绑后继续收银。" : c.checkout_blocked,
      unresolved ? "上一笔收银结果待确认，请先核对。" : "",
    ]
      .filter(Boolean)
      .join(" "),
  );
  const groups = $("profile-fields");
  groups.replaceChildren(
    profileGroup("本店账本", [
      ["主卡类型", "尊享主卡"],
      ["主卡余额", money(c.opening)],
      ["赠卡余额（赠送金）", c.gift_balance == null ? "原档待核实" : money(c.gift_balance)],
      [c.gift_spent ? "主卡已扣" : "本店已扣", money(c.spent)],
      ...(c.gift_spent ? [["赠送金已扣", money(c.gift_spent)]] : []),
      ["扣款笔数", String(c.debit_count)],
      ["消费确认", c.sms_ready ? "短信发送至尾号 " + c.phone_tail : c.pin_ready ? "顾客本人输入消费密码" : "待首次认领"],
    ]),
  );
  if (c.groups.length) {
    groups.append(
      el(
        "p",
        "以下为原店转出时的资料。当前本金和赠送金余额见上方本店账本。",
        "profile-note",
      ),
    );
    for (const group of c.groups) {
      const fields = group.fields.map(([label, value]) =>
        label === "手机号" ? ["登记手机号", c.registered_phone] : [label, value],
      );
      groups.append(profileGroup(group.title, fields));
    }
  } else {
    groups.append(el("p", "原店会员资料尚未导入。", "attention"));
  }
  drawMemberReceipts(c.history);
  if (focus) {
    $("profile-title").focus({ preventScroll: true });
    $("selected-card").scrollIntoView({ block: "nearest" });
  }
}
async function refreshProfile(keepCheckout = false) {
  const member = ui.member;
  if (!member || ui.busy || ui.sending || ui.submitting || $("refresh-member").disabled) return;
  if (!keepCheckout && $("member-profile").hidden) showProfile();
  $("refresh-member").disabled = true;
  $("recheck-phone").disabled = true;
  $("start-sale").disabled = true;
  const status = keepCheckout ? saleStatus : (message) => inlineStatus("profile-status", message);
  status("正在核对余额和消费凭据…");
  try {
    const current = await api("member", { card: ui.number });
    if (ui.member !== member) return;
    ui.member = current;
    if (
      (current.balance !== member.balance || current.gift_balance !== member.gift_balance || current.sms_ready !== member.sms_ready || current.credential_revision !== member.credential_revision || current.phone_tail !== member.phone_tail) &&
      !pending()
    )
      resetProof();
    if (keepCheckout && current.can_select_items) {
      showMember();
      drawBasket();
      saleStatus(
        current.sms_ready
          ? "本卡手机号已核实，请核对金额后发送验证码。"
          : current.pin_ready ? "本卡已设置消费密码，可继续收银。" : "本卡待认领，本单项目已保留。",
      );
    } else showProfile(false);
    $("start-sale").disabled = false;
  } catch (err) {
    if (ui.member !== member) return;
    status(err.message + " 请重新检查资料。");
  }
  $("refresh-member").disabled = false;
  $("recheck-phone").disabled = false;
}
function drawMemberReceipts(history) {
  const box = $("member-receipts");
  box.replaceChildren();
  const own = ui.user.role === "cashier";
  $("member-history-title").textContent = own ? "本店消费明细 · 我经手的" : "本店消费明细";
  if (!history.items.length)
    box.append(el("p", own ? "暂无本人经手的本卡消费。" : "这张卡在本店暂无消费。", "muted"));
  for (const r of history.items) {
    const row = el("div", undefined, "member-receipt");
    const original = r.items.map(lineText).join("、");
    const effective = r.effective_items.map(lineText).join("、");
    row.append(
      el("strong", (r.parent ? "补扣 " : "扣款 ") + money(r.amount)),
      el("small", "单号 " + r.id + " · " + r.at.replace("T", " ").slice(0, 16) + " · " + r.staff),
      el("span", original),
    );
    if (r.gift || r.external_paid) row.append(el("small", fundingText(r)));
    if (effective !== original) row.append(el("span", "更正后项目：" + effective));
    if (!r.parent && (r.supplements || r.refund_amount))
      row.append(el("small", "更正后净扣 " + money(r.net) + " · 更正后余额 " + money(r.settled_after)), receiptPrintLink(r.id));
    else row.append(el("small", "扣后余额 " + money(r.after)), receiptPrintLink(r.id));
    box.append(row);
  }
  $("more-member-receipts").hidden = !history.more;
  $("more-member-receipts").disabled = Boolean(history.loading);
}
async function moreMemberReceipts() {
  const card = ui.member;
  if (!card?.history.more || card.history.loading) return;
  const button = $("more-member-receipts");
  card.history.loading = true;
  button.disabled = true;
  try {
    const page = await api("member/history", {
      card: ui.number,
      before: card.history.items.at(-1).id,
    });
    if (ui.member !== card) return;
    card.history.items.push(...page.items);
    card.history.more = page.more;
    drawMemberReceipts(card.history);
  } finally {
    card.history.loading = false;
    if (ui.member === card) button.disabled = false;
  }
}
function startSale() {
  if (
    !ui.member ||
    ui.user?.role !== "cashier" ||
    !ui.member.can_select_items ||
    ui.sending ||
    ui.busy ||
    ui.submitting ||
    $("start-sale").disabled
  )
    return;
  $("member-profile").hidden = true;
  $("view-profile").hidden = false;
  clearClaimSecrets();
  $("sale-layout").hidden = false;
  showMember();
  menuView("menu");
  drawMenu();
  drawBasket();
  $("menu-panel").querySelector("button").focus({ preventScroll: true });
}
function updateMenu() {
  $("custom-project").hidden = !ui.menu.some((s) => s.sku === customSku);
  for (const choice of $("sale-menu").querySelectorAll("button[data-sku]")) {
    const qty = ui.cart.get(choice.dataset.sku)?.qty || 0;
    choice.classList.toggle("chosen", qty > 0);
    choice.lastChild.textContent = qty ? "已选 " + qty : "＋";
  }
}
function menuCard(s, recent = false) {
  const pick = el("button", undefined, "service-pick");
  pick.type = "button";
  pick.dataset.sku = s.sku;
  pick.setAttribute("aria-label", (recent ? "最近使用，选取" : "添加") + s.name + s.minutes + "分钟");
  pick.append(
    el("strong", s.name),
    el("small", s.minutes + " 分钟"),
    el("span", money(s.price), "unit-price"),
    el("span", "＋", "pick-mark"),
  );
  pick.addEventListener("click", () => changeLine(s.sku, "qty", 1));
  return pick;
}
function drawMenu() {
  const box = $("sale-menu");
  box.replaceChildren();
  for (const tab of document.querySelectorAll("button[data-group]"))
    tab.setAttribute("aria-pressed", String(tab.dataset.group === ui.group));
  if (ui.group === "all" && ui.recent.length) {
    const recent = ui.recent.map((sku) => ui.menu.find((s) => s.sku === sku)).filter(Boolean);
    if (recent.length) {
      box.append(el("h3", "最近使用"));
      const grid = el("div", undefined, "service-grid");
      for (const s of recent) grid.append(menuCard(s, true));
      box.append(grid);
    }
  }
  for (const group of ["main", "small"]) {
    if (ui.group !== "all" && group !== ui.group) continue;
    box.append(el("h3", group === "main" ? "主项" : "小项"));
    const grid = el("div", undefined, "service-grid");
    for (const s of ui.menu.filter((item) => item.group === group)) grid.append(menuCard(s));
    box.append(grid);
  }
  updateMenu();
}
function canEditCart() {
  if (locked()) return false;
  if (pending()) {
    saleStatus("请先确认上一笔扣款结果。");
    $("recover").hidden = false;
    return false;
  }
  return true;
}
function changeLine(key, field, step) {
  if (!canEditCart()) return;
  const data = { ...(ui.cart.get(key) || { sku: key, qty: 0, extra: 0 }) };
  const next = data[field] + step;
  if (next < 0 || next > 99) return;
  data[field] = next;
  if (field === "qty") { delete data.named_qty; delete data.selected_qty; }
  if (field === "qty" && next > 0 && key !== customSku) rememberSku(key);
  setCartLine(key, data);
}
function rememberSku(sku) {
  if (!ui.user || sku === customSku) return;
  ui.recent = [sku, ...ui.recent.filter((item) => item !== sku)].slice(0, 6);
  try { localStorage.setItem("card-recent:" + ui.user.username, JSON.stringify(ui.recent)); } catch { /* ignore */ }
}
function setCartLine(key, data) {
  if (data.qty) ui.cart.set(key, data);
  else ui.cart.delete(key);
  const hadCode = Boolean(ui.challenge);
  clearGiftChecks();
  resetProof();
  updateMenu();
  drawBasket();
  if (!ui.cart.size && $("sale-layout").dataset.view === "checkout") menuView("menu");
  if (hadCode) saleStatus("消费项目已变更，请重新获取本单验证码。");
}
function updateCustomKind() {
  const product = $("custom-kind").value === "product";
  $("custom-units-row").hidden = !product;
  $("custom-waiver-row").hidden = !product;
  $("custom-amount-label").textContent = product ? "产品实收合计（元，赠品填 0）" : "本次项目金额（元）";
  $("custom-description").placeholder = product ? "例如：艾草足浴包" : "例如：肩颈护理";
}
$("custom-kind").addEventListener("change", updateCustomKind);
function openCustomAmount(correction, key = null) {
  if (correction ? locked() : !canEditCart()) return;
  const selection = correction ? ui.changeLines : ui.cart;
  const existing = selection.get(key);
  const dialog = $("custom-dialog"), input = $("custom-amount"), descriptionInput = $("custom-description");
  $("custom-kind").value = existing ? existing.kind || "" : "service";
  $("custom-units").value = existing?.units || 1;
  $("custom-waiver").value = existing?.waived_fen ? (existing.waived_fen / 100).toFixed(2) : "";
  updateCustomKind();
  descriptionInput.value = existing?.description || "";
  input.value = existing ? (existing.amount_fen / 100).toFixed(2) : "";
  inlineStatus("custom-error");
  $("custom-add-next").hidden = Boolean(existing);
  inlineStatus("custom-added");
  $("custom-save").textContent = existing ? "保存修改" : correction ? "加入更正清单" : "加入本单";
  $("custom-form").onsubmit = (event) => {
    event.preventDefault();
    const description = descriptionInput.value.trim();
    if (!description || [...description].length > 60 || /[\p{C}\p{Z}]/u.test(description.replaceAll(" ", ""))) {
      inlineStatus("custom-error", "请用一行填写具体项目或产品，最多 60 个字。");
      descriptionInput.focus();
      return;
    }
    const kind = $("custom-kind").value;
    const units = kind === "product" ? $("custom-units").valueAsNumber : undefined;
    if (kind === "product" && (!Number.isInteger(units) || units < 1 || units > 999)) {
      inlineStatus("custom-error", "产品件数请填 1 到 999 之间的整数。");
      $("custom-units").focus();
      return;
    }
    const value = input.value.trim().replace(/^\./, "0.");
    const parts = /^(\d+)(?:\.(\d{0,2}))?$/.exec(value);
    const amount = parts ? Number(parts[1]) * 100 + Number((parts[2] || "").padEnd(2, "0")) : 0;
    const waived = kind === "product" ? currencyInput($("custom-waiver").value || "0") : 0;
    if (waived === null) return inlineStatus("custom-error", "请核对餐券折免金额。");
    if (!parts || !Number.isSafeInteger(amount) || (amount < 1 && kind !== "product") || amount > 10 ** 12) {
      inlineStatus("custom-error", amount > 10 ** 12 ? "金额超出范围，请核对小数点。" : "请输入大于零的金额，最多两位小数，例如 12.50。");
      input.focus();
      return;
    }
    if (correction ? locked() : !canEditCart()) return;
    if (!existing || existing.amount_fen !== amount || existing.description !== description ||
        (existing.kind || "") !== kind || existing.units !== units || (existing.waived_fen || 0) !== waived) {
      const line = existing ? { ...existing } : { sku: customSku, line_id: crypto.randomUUID(), qty: 1, extra: 0 };
      if (kind) line.kind = kind;
      else delete line.kind;
      if (kind !== "service") { delete line.named_qty; delete line.selected_qty; }
      if (waived) line.waived_fen = waived;
      else delete line.waived_fen;
      if (units) line.units = units;
      else delete line.units;
      line.amount_fen = amount;
      line.description = description;
      if (correction) {
        selection.set(lineKey(line), line);
        drawChange();
      } else {
        setCartLine(lineKey(line), line);
      }
    }
    if (!existing && event.submitter === $("custom-add-next")) {
      descriptionInput.value = input.value = $("custom-waiver").value = "";
      $("custom-units").value = 1;
      inlineStatus("custom-error");
      inlineStatus("custom-added", "已加入「" + description + "」 " + money(amount));
      descriptionInput.focus();
    } else {
      dialog.close();
    }
  };
  dialog.showModal();
  descriptionInput.focus();
  descriptionInput.select();
}
function stepper(s, field, value, adjust) {
  const ctrl = el("div", undefined, "stepper");
  const name = s.name + s.minutes + "分钟" + (field === "qty" ? "份数" : "加钟次数");
  for (const step of [-1, 0, 1]) {
    if (!step) {
      ctrl.append(el("span", String(value)));
      continue;
    }
    const b = el("button", step < 0 ? "−" : "＋");
    b.type = "button";
    b.dataset.control = s.sku + "-" + field + "-" + step;
    b.setAttribute("aria-label", (step < 0 ? "减少" : "增加") + name);
    b.disabled = (step < 0 && !value) || (step > 0 && value >= 99);
    b.addEventListener("click", () => adjust(s.sku, field, step));
    ctrl.append(b);
  }
  return ctrl;
}
function bookingControl(line, label, correction) {
  const control = el("div", undefined, "cart-control booking");
  const key = lineKey(line);
  function selectBooking(named, selected = 0) {
    if (correction ? locked() : !canEditCart()) return;
    const next = { ...line };
    if (named === undefined) delete next.named_qty;
    else next.named_qty = named;
    if (selected) next.selected_qty = selected;
    else delete next.selected_qty;
    if (correction) {
      ui.changeLines.set(key, next);
      drawChange();
    } else {
      setCartLine(key, next);
    }
  }
  control.append(el("small", "钟类"));
  if (line.qty === 1) {
    const choices = el("div", undefined, "booking-options");
    for (const [name, named, selected = 0] of [["未记录", undefined], ["排钟", 0], ["点钟", 1], ["选钟", 0, 1]]) {
      const option = button(name, () => selectBooking(named, selected));
      option.setAttribute("aria-label", label + " " + name);
      option.setAttribute("aria-pressed", String(line.named_qty === named && (line.selected_qty || 0) === selected));
      option.dataset.control = key + "-booking-" + name;
      choices.append(option);
    }
    control.append(choices);
  } else {
    const group = el("div", undefined, "clock-counts");
    for (const [key, title] of [["named_qty", "点钟"], ["selected_qty", "选钟"]]) {
      const select = el("select");
      select.setAttribute("aria-label", label + title + "份数");
      select.add(new Option("未记录", ""));
      const other = (key === "named_qty" ? line.selected_qty : line.named_qty) || 0;
      for (let n = 0; n <= line.qty - other; n++) select.add(new Option(title + n, String(n)));
      select.value = line.named_qty === undefined ? "" : String(line[key] || 0);
      select.addEventListener("change", () => {
        if (select.value === "") selectBooking(undefined);
        else if (key === "named_qty") selectBooking(Number(select.value), other);
        else selectBooking(other, Number(select.value));
      });
      group.append(select);
    }
    group.append(el("small", bookingText(line.qty, line.named_qty, line.selected_qty)));
    control.append(group);
  }
  return control;
}
function editableLine(s, l, adjust, correction = false) {
  const row = el("div", undefined, "cart-row");
  const head = el("div", undefined, "stat");
  if (s.sku === customSku) {
    head.append(el("strong", l.description || "原单未填说明"), el("b", money(l.amount_fen)));
    const actions = el("div", undefined, "actions");
    const key = lineKey(l);
    row.setAttribute("role", "group");
    row.setAttribute("aria-label", (l.description || "原单未填说明") + " " + money(l.amount_fen));
    actions.append(button("编辑自定义项目", () => openCustomAmount(correction, key)),
                   button("移除项目", () => adjust(key, "qty", -1), "quiet"));
    row.append(head);
    if (l.kind === "service") row.append(bookingControl(l, l.description, correction));
    else row.append(el("small", l.kind === "product" ? "产品 · " + l.units + " 件" : "未分类"));
    row.append(actions);
    return row;
  }
  head.append(
    el("strong", s.name + " · " + s.minutes + "分钟"),
    el("b", money(s.price * l.qty + s.extra_price * l.extra)),
  );
  const quantity = el("div", undefined, "cart-control");
  quantity.append(el("small", "份数"), stepper(s, "qty", l.qty, adjust));
  row.append(head, quantity, bookingControl(l, s.name + s.minutes + "分钟", correction));
  if (s.extra_price) {
    const extra = el("div", undefined, "cart-control");
    extra.append(
      el("small", "加钟 30 分钟 · " + money(s.extra_price)),
      stepper(s, "extra", l.extra, adjust),
    );
    row.append(extra);
  }
  return row;
}
function clearGiftChecks() {
  $("gift-informed").checked = false;
  $("gift-other").checked = false;
}
function currencyInput(value) {
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(value.trim());
  if (!match) return null;
  const cents = Number(match[1]) * 100 + Number((match[2] || "").padEnd(2, "0"));
  return cents <= 10 ** 12 ? cents : null;
}
function localDay() {
  return new Intl.DateTimeFormat("sv-SE", {timeZone: "Asia/Shanghai"}).format(new Date());
}
function moveTicket(manual) {
  $(manual ? "ticket-manual" : "ticket-panel").append($("ticket-fields"));
}
function clearEvidence() {
  dismissRetake();
  moveTicket(false);
  for (const id of ["admin-evidence-ref", "admin-hand-tag", "admin-room", "admin-technician",
                    "admin-payment-label", "admin-note", "admin-reason", "admin-receipt-file", "ticket-total"])
    $(id).value = "";
  $("ticket-panel").open = false;
  $("ticket-day").value = localDay();
  $("ticket-store").value = "";
  if (ui.user) {
    try { $("ticket-store").value = localStorage.getItem("card-store:" + ui.user.username) || ""; } catch {}
  }
  for (const id of ["ticket-status", "admin-scan-status", "admin-manual-status"]) inlineStatus(id);
  ui.paid = 0;
  ui.scanned = null;
  ui.scanTotal = 0;
  ui.scanMismatch = false;
  $("scan-difference").hidden = true;
  $("difference-confirm").checked = false;
  $("admin-receipt-scan").disabled = false;
}
function ticketData(total) {
  const store = $("ticket-store").value.trim();
  const number = $("admin-evidence-ref").value.trim();
  const payment_store = $("admin-payment-label").value.trim();
  const value = $("ticket-total").value.trim();
  if (!store && !number && !payment_store && !value) return {};
  if (number && !store) throw new Error("请填写服务门店。");
  const limit = value ? currencyInput(value) : total;
  if (!limit || limit < total + (ui.paid || 0)) throw new Error("本单超过整票剩余金额，请核对分扣。");
  return {ticket: {store, number, payment_store, day: $("ticket-day").value, total: limit, paid: ui.paid || 0}};
}
function giftFunding(total) {
  const gift = ui.member?.gift_checkout;
  const other = Math.max(0, total - (gift ? ui.member.gift_balance : ui.member.balance));
  if (!gift) return other ? {funding: "principal", external_paid: other} : {};
  return {funding: "gift", manager_informed: $("gift-informed").checked, external_paid: other};
}
function giftReady() {
  if (!ui.member) return false;
  const total = totalOf(cartLines());
  const gift = ui.member.gift_checkout;
  const balance = gift ? ui.member.gift_balance : ui.member.balance;
  return total > 0 && balance > 0 && (!gift || $("gift-informed").checked) &&
    (total <= balance || $("gift-other").checked);
}
function renderGift(total) {
  const gift = ui.member.gift_checkout;
  const balance = gift ? ui.member.gift_balance : ui.member.balance;
  const other = Math.max(0, total - balance);
  $("gift-checkout").hidden = !gift && !other;
  $("funding-legend").textContent = gift ? "使用本卡赠送金" : "本金抵扣，差额另付";
  $("gift-informed").parentElement.hidden = !gift;
  $("gift-split").textContent = (gift ? "可用赠送金 " : "本卡本金 ") + money(balance) + " · 本单抵扣 " + money(total - other);
  $("gift-other-row").hidden = !other;
  $("gift-other-label").textContent = "已另收差额 " + money(other);
}
function fundingText(r) {
  return (r.gift ? "本卡赠送金 · " + r.gift.note : "主卡本金") +
    (r.external_paid ? " · 其他实付 " + money(r.external_paid) : "");
}
function drawBasket() {
  if (!ui.member) return;
  const focus = document.activeElement?.dataset.control;
  const lines = cartLines(),
    total = totalOf(lines),
    box = $("basket");
  box.replaceChildren();
  for (const line of lines)
    box.append(
      editableLine(
        ui.menu.find((s) => s.sku === line.sku),
        line,
        changeLine,
      ),
    );
  if (!lines.length) box.append(el("p", "点选项目加入本单", "basket-empty muted"));
  $("totals").hidden = !lines.length;
  $("sum").textContent = money(total);
  renderGift(total);
  const gift = ui.member.gift_checkout;
  const available = gift ? ui.member.gift_balance : ui.member.balance;
  const charge = Math.min(total, available);
  const remaining = available - charge;
  $("after-label").textContent = gift ? "赠送金预计扣后余额" : "预计扣后余额";
  $("after").textContent = remaining >= 0 ? money(remaining) : "—";
  $("shortfall").textContent = total > available ? "余额不足，还差 " + money(total - available) : "";
  $("shortfall").hidden = total <= available || ui.member.gift_checkout || $("gift-other").checked;
  $("phone-required").hidden = ui.member.sms_ready || ui.member.pin_ready;
  $("payment").hidden = (!gift && total > available && !$("gift-other").checked) || (!ui.member.sms_ready && !ui.member.pin_ready);
  const pin = ui.member.pin_ready;
  $("checkout-sms-help").hidden = !ui.member.sms_ready;
  $("payment-proof-label").textContent = pin ? "请顾客本人输入消费密码" : "顾客短信验证码";
  $("sms-code").type = pin ? "password" : "text";
  $("sms-code").autocomplete = pin ? "off" : "one-time-code";
  $("sms-code").placeholder = pin ? "六位消费密码" : "请顾客本人输入六位验证码";
  if (pin) $("sms-instruction").textContent = "请顾客核对本单金额，再自行输入消费密码。";
  const qty = lines.reduce((n, l) => n + (l.kind === "product" ? 0 : l.qty), 0);
  const units = lines.reduce((n, l) => n + (l.units || 0), 0);
  const counts = [qty && qty + " 份", units && units + " 件"].filter(Boolean).join("、");
  $("mobile-cart").hidden = !lines.length;
  $("mobile-total").textContent = counts + "　" + money(total);
  $("charge").textContent = (gift ? "确认赠送金抵扣 " : "确认扣款 ") + money(charge);
  if (focus) {
    const next = Array.from(box.querySelectorAll("[data-control]")).find(
      (b) => b.dataset.control === focus,
    );
    if (next && !next.disabled) next.focus({ preventScroll: true });
  }
  updatePayment();
}
function updateAdminManual() {
  const total = totalOf(cartLines());
  const available = ui.member?.balance > 0 ? ui.member.balance : ui.member?.gift_balance;
  const ready =
    ["admin", "cashier"].includes(ui.user?.role) &&
    Boolean(ui.member) &&
    ui.cart.size > 0 &&
    total > 0 &&
    available > 0 && giftReady() && !pending() &&
    !ui.busy &&
    !ui.sending;
  $("admin-manual-open").hidden = !ready;
  $("admin-manual-submit").disabled = !ready;
  if (ready) {
    const funding = ui.member.balance > 0 ? "主卡本金" : "赠送金";
    const available = funding === "主卡本金" ? ui.member.balance : ui.member.gift_balance;
    $("admin-manual-summary").textContent = (ui.member.name || "会员") + " · 卡尾号 " + ui.member.tail +
      " · " + funding + "抵扣 " + money(Math.min(total, available)) + " · 扣后 " + money(Math.max(0, available - total)) +
      (total > available ? " · 已另收 " + money(total - available) : "");
  } else {
    $("admin-manual-summary").textContent = "";
  }
  if (!ready && $("admin-manual").open) $("admin-manual").close();
}
function updatePayment() {
  updateAdminManual();
  $("checkout-upload-receipt").hidden = !ui.member || !ui.cart.size || ui.busy;
  if (ui.challenge && ui.expiresAt && Date.now() >= ui.expiresAt && !ui.busy && !ui.sending)
    expireProof("验证码已过期，请重新发送。");
  if (ui.member) {
    for (const id of ["gift-informed", "gift-other"]) $(id).disabled = locked() || Boolean(pending());
  }
  const wait = Math.max(0, Math.ceil((ui.resendAt - Date.now()) / 1000));
  const send = $("send-code");
  if (!wait && !ui.challenge) clearInterval(ui.tick);
  send.textContent = ui.sending
    ? "正在发送…"
    : wait
      ? "重新发送（" + wait + " 秒）"
      : ui.challenge
        ? "重新发送验证码"
        : "发送验证码";
  const pin = ui.member?.pin_ready;
  if (pin) send.textContent = "核对本单并输入消费密码";
  send.hidden = Boolean(pin && ui.quote) || Boolean(pending()?.manual);
  send.disabled = (!ui.member?.sms_ready && !pin) || ui.sending || ui.busy || (!pin && wait > 0) ||
    !ui.cart.size || !giftReady() || missingCustomDescription(pending());
  send.className = ui.challenge ? "quiet resend" : "primary wide";
  $("charge").disabled =
    (!ui.member?.sms_ready && !pin) ||
    ui.busy ||
    ui.sending ||
    !giftReady() || !(pin ? ui.quote : ui.challenge) ||
    !/^[0-9]{6}$/.test($("sms-code").value);
  $("switch-card").disabled = ui.busy || ui.sending;
  $("view-profile").disabled = ui.busy || ui.sending;
}
function expireProof(message) {
  ui.challenge = "";
  ui.expiresAt = 0;
  $("confirmation").hidden = true;
  $("sms-code").value = "";
  $("sms-instruction").textContent = "验证码将发至本卡绑定手机尾号 " + (ui.member?.phone_tail || "");
  saleStatus(message);
}
async function searchCards(automatic = false) {
  clearTimeout(ui.lookupTimer);
  if (ui.member || ui.busy) return;
  const query = $("card-no").value.trim();
  const seq = ++ui.lookupSeq,
    box = $("matches");
  if (!query) {
    box.replaceChildren();
    return;
  }
  box.replaceChildren(el("p", "正在查询…", "muted"));
  let result;
  try {
    result = await api("search", { query });
  } catch (err) {
    if (seq === ui.lookupSeq) box.replaceChildren(el("p", err.message, "attention"));
    return;
  }
  if (seq !== ui.lookupSeq || !ui.user) return;
  const { matches, suffix_only } = result;
  if (!matches.length) {
    box.replaceChildren(el("p", "未查到主卡，请核对手机后四位或改输完整原卡号。", "attention"));
    return;
  }
  if (!automatic && matches.length === 1 && !suffix_only)
    return selectMember(matches[0].selection, seq);
  const description = suffix_only
    ? "仅匹配手机后四位，请核对卡尾号选卡。"
    : matches.length > 1
      ? "有 " + matches.length + " 张卡匹配，请向顾客核对卡尾号。"
      : "找到一张主卡";
  box.replaceChildren(el("p", description, "match-summary"));
  for (const m of matches) {
    const identical =
      matches.filter(
        (x) => x.holder === m.holder && x.tail === m.tail && x.phone_tail === m.phone_tail,
      ).length > 1;
    const choice = el("button", undefined, "match-choice");
    choice.type = "button";
    choice.append(
      el("strong", m.holder),
      el("span", "卡尾号 " + m.tail),
      el("small", "手机尾号 " + (m.phone_tail || "未登记")),
      el("span", identical ? "请输完整卡号" : "查看会员 ›", "match-action"),
    );
    choice.disabled = identical;
    choice.addEventListener("click", () =>
      selectMember(m.selection, ++ui.lookupSeq).catch((err) => notify(err.message)),
    );
    box.append(choice);
  }
}
async function selectMember(selection, seq) {
  let c;
  try {
    c = await api("member", { card: selection });
  } catch (err) {
    if (seq === ui.lookupSeq && ui.user) {
      if (!$("matches").querySelector("button")) $("matches").replaceChildren();
      notify(err.message + " 可重新查卡。");
    }
    return;
  }
  if (seq !== ui.lookupSeq || !ui.user) return;
  await showSelectedMember(selection, c);
}
async function showSelectedMember(selection, c) {
  const order = pending();
  if (order?.manual) return recoverReceipt();
  if (order && order.ref !== c.ref) {
    if (!$("matches").querySelector("button")) $("matches").replaceChildren();
    notify("上一笔结果待确认，请先查询卡尾号 " + order.tail + "。");
    return;
  }
  if (ui.number !== selection) {
    clearEvidence();
    resetClaimForm();
    $("sms-help").open = false;
    inlineStatus("delivery-result");
  }
  clearGiftChecks();
  $("gift-informed").checked = Boolean(order?.funding?.manager_informed);
  $("gift-other").checked = Boolean(order?.funding?.external_paid);
  ui.member = c;
  ui.number = selection;
  $("receipt").replaceChildren();
  $("matches").replaceChildren();
  $("lookup-panel").hidden = true;
  $("selected-card").hidden = false;
  ui.cart = new Map((order?.items || []).map((line) => [lineKey(line), line]));
  resetProof();
  if (order) {
    ui.order = order.key;
    $("recover").hidden = false;
    $("close-order").hidden = false;
  }
  $("sms-instruction").textContent = "验证码将发至本卡绑定手机尾号 " + c.phone_tail;
  showProfile();
  if (order) await recoverReceipt();
}
function receiptView(r) {
  resetSale(true);
  refreshCounts();
  const box = el("div", undefined, "receipt-banner");
  box.dataset.orderKey = r.request_key;
  box.dataset.postedId = r.id;
  box.append(
    el("strong", "已扣款 " + money(r.amount)),
    el("span", (fundingText(r) || r.funding_source || "扣款") + "　·　扣后余额 " + money(r.after)),
    el("small", "收银单 " + r.id + "　" + r.at.slice(0, 16).replace("T", " ") + "　" + r.verification),
    details("本单项目与金额", r.items),
    r.has_receipt_image ? receiptFigure(r.receipt_image_url) : button("上传小票", () => pickReceipt(r.request_key, () => openTab("history", r.id)), "soft"),
    r.manual ? el("p", "核销凭证：" + (r.manual_meta?.bill_no || r.manual.evidence_ref) +
      (r.manual_meta?.hand_tag ? "　手牌 " + r.manual_meta.hand_tag : "") +
      (r.manual_meta?.room ? "　房间 " + r.manual_meta.room : "") +
      (r.manual_meta?.technician ? "　技师 " + r.manual_meta.technician : "") +
      (r.manual_meta?.payment_label ? "　付款门店 " + r.manual_meta.payment_label : "") +
      "　" + r.manual.reason, "muted") : "",
    receiptPrintLink(r.id),
    button("查看扣款记录", () => openTab("history", r.id)),
  );
  $("receipt").replaceChildren(box);
}
function finishPending(owner, order, result) {
  if (!ui.user || pendingKey() !== owner || pending()?.key !== order.key) return true;
  if (!result.receipt && !result.closed) return false;
  sessionStorage.removeItem(owner);
  notify();
  if (result.receipt) receiptView(result.receipt);
  else {
    resetSale(true);
    notify("未入账单已结束，可以接待下一位。");
  }
  return true;
}
async function closePending() {
  const order = pending();
  if (!order || locked() || !window.confirm("结束这笔未入账单？如果已扣款，将显示原收据。")) return;
  const owner = pendingKey();
  ui.submitting = true;
  try {
    const result = await api("my-receipt/" + order.key + "/close", {});
    finishPending(owner, order, result);
  } finally {
    ui.submitting = false;
  }
}
async function recoverReceipt() {
  const order = pending();
  if (!order) return;
  const owner = pendingKey();
  const result = await api("my-receipt/" + order.key);
  if (finishPending(owner, order, result)) return;
  if (order.manual) {
    $("pending-banner").hidden = false;
    inlineStatus("pending-message", "暂未查到凭证单，请核对结果或结束未入账单。");
    return;
  }
  if (ui.member && ui.member.ref === order.ref) {
    const card = await api("member", { card: ui.number });
    if (
      !ui.user ||
      owner !== pendingKey() ||
      pending()?.key !== order.key ||
      ui.member?.ref !== card.ref
    )
      return;
    const available = order.funding?.funding === "gift" ? card.gift_balance : card.balance;
    if (available !== order.quote.before) {
      // The balance only decreases. Once it has changed the old order can no longer be charged.
      const latest = await api("my-receipt/" + order.key);
      if (finishPending(owner, order, latest)) return;
      sessionStorage.removeItem(owner);
      ui.member = card;
      clearGiftChecks();
      resetProof();
      showMember();
      if (!$("member-profile").hidden || !card.can_select_items) showProfile();
      drawBasket();
      saleStatus("原单未扣款，余额已更新。请核对金额后重新结账。");
      return;
    }
  }
  ui.order = order.key;
  const message = missingCustomDescription(order)
    ? "上一笔自定义项目未填说明，且暂未查到扣款。请先结束未入账单，再重新开单填写说明。"
    : "暂未查到扣款记录。可以继续原单，或结束未入账单。";
  if (!$("member-profile").hidden)
    inlineStatus(
      "profile-status",
      [ui.member?.checkout_blocked, message]
        .filter(Boolean)
        .join(" "),
    );
  if (!ui.member) inlineStatus("pending-message", "暂未查到扣款记录，请核对原单或结束未入账单。");
  saleStatus(message);
}
async function sendSaleCode() {
  if (
    ui.busy ||
    ui.sending ||
    $("sale-layout").hidden ||
    (!ui.member?.sms_ready && !ui.member?.pin_ready) ||
    $("send-code").disabled
  )
    return;
  const lines = cartLines(),
    selection = ui.number,
    rev = ui.revision,
    operator = ui.user;
  ui.sending = true;
  saleStatus();
  updatePayment();
  try {
    const gift = ui.member.gift_checkout;
    const q = await api("quote", { card: selection, items: lines, ...(gift ? { funding: "gift" } : {}) });
    if (rev !== ui.revision || !ui.user) return;
    const order = pending();
    if (order && (order.quote.before !== q.before || order.ref !== ui.member.ref)) {
      await recoverReceipt();
      if (ui.member && pending()) saleStatus("余额已变动，请先在扣款记录核对原单。");
      return;
    }
    if (q.total !== totalOf(lines) || q.before !== (gift ? ui.member.gift_balance : ui.member.balance)) {
      const current = await api("member", { card: selection });
      if (rev !== ui.revision || !ui.user) return;
      ui.member = current;
      clearGiftChecks();
      expireProof("");
      showMember();
      if (!current.can_select_items) showProfile();
      drawBasket();
      saleStatus("金额或余额已更新，请核对后再次确认。");
      return;
    }
    if (!q.sufficient && !giftReady()) {
      saleStatus("余额不足，请调整消费项目。");
      return;
    }
    q.context = order?.quote.context || ticketData(q.total);
    ui.order = order?.key || ui.order || crypto.randomUUID();
    if (ui.member.pin_ready) {
      ui.quote = q;
      $("confirmation").hidden = false;
      $("sms-code").value = "";
      $("sms-code").focus();
      return;
    }
    const sent = await api("debit-code", {
      card: selection,
      items: lines,
      before: q.before,
      ...giftFunding(q.total),
      ...q.context,
      key: ui.order,
    });
    if (rev !== ui.revision || !ui.user) return;
    ui.quote = q;
    ui.challenge = sent.challenge;
    ui.expiresAt = Date.now() + sent.ttl * 1000;
    ui.resendAt = Date.now() + sent.resend_after * 1000;
    $("sms-instruction").textContent = "消费短信已提交，接收号码尾号 " + sent.phone_tail + "，5 分钟内有效。";
    $("confirmation").hidden = false;
    $("sms-code").value = "";
    $("sms-code").focus();
    if (window.matchMedia("(max-width: 760px)").matches)
      $("confirmation").scrollIntoView({ block: "nearest" });
    clearInterval(ui.tick);
    ui.tick = setInterval(updatePayment, 1000);
  } catch (err) {
    if (rev === ui.revision) {
      if (err.code === "ORDER_CLOSED" && pending()) await recoverReceipt();
      else saleStatus(err.message);
    }
  } finally {
    if (ui.user === operator) {
      ui.sending = false;
      updatePayment();
    }
  }
}
function dismissRetake() {
  const dialog = $("retake-dialog");
  dialog.oncancel = $("retake-now").onclick = $("retake-later").onclick = null;
  if (dialog.open) dialog.close();
}
function promptRetake(data, choose, done) {
  const dialog = $("retake-dialog");
  $("retake-reason").textContent = data.retake_reason;
  $("retake-state").textContent = (data.retained ? "已保留原图。" : "这张照片已保存，待核对。") +
    (done ? "本单已入账，补传不会重复扣款。" : "本单项目和金额保持不变。");
  $("retake-later").textContent = data.retained ? "保留原图" : "稍后补拍";
  dialog.oncancel = $("retake-later").onclick = () => {
    dismissRetake();
    if (done) done(data);
  };
  // Keep the prompt open if the user cancels the browser file picker.
  $("retake-now").onclick = choose;
  if (!dialog.open) dialog.showModal();
}
function scanUnavailable(data) {
  return (data.retained ? "已保留原图。" : "照片已上传。") + data.warnings[0];
}
async function scanReceipt() {
  if (!["admin", "cashier"].includes(ui.user?.role) || !ui.member || !ui.cart.size || ui.busy) return;
  const file = $("admin-receipt-file").files?.[0];
  const status = (message) => {
    $("admin-scan-status").textContent = message;
    $("admin-scan-status").hidden = !message;
    if (message) notify(message);
  };
  if (!file) return status("请先选择小票照片。");
  if (file.size > 8 * 1024 * 1024) return status("小票照片不能超过 8 MB。");
  ui.order = ui.order || crypto.randomUUID();
  const form = new FormData();
  form.append("receipt", file);
  form.append("key", ui.order);
  const scanKey = ui.order;
  const sameUpload = () => ui.order === scanKey && $("admin-receipt-file").files[0] === file;
  $("admin-receipt-scan").disabled = true;
  status("正在上传并识别门店项目、钟类和产品…");
  try {
    const response = await fetch("/card/api/receipts/scan", {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-Card-CSRF": ui.csrf },
      body: form,
    });
    const data = await response.json().catch(() => ({ error: "识别服务返回异常" }));
    if (!response.ok || data.error) throw new Error(data.error || "识别失败");
    if (!sameUpload()) return;
    ui.scanned = scanKey;
    if (data.retake_reason || data.unavailable) {
      $("admin-scan-status").classList.add("mismatch");
      if (data.unavailable) return status(scanUnavailable(data));
      status((data.retained ? "已保留原图。" : "") + "请重拍门店结账单。" + data.retake_reason);
      if ($("admin-manual").open) promptRetake(data, () => $("admin-receipt-file").click());
      return;
    }
    ui.scanTotal = data.total_cents || 0;
    ui.paid = 0;
    $("difference-confirm").checked = false;
    const set = (id, value) => { if (value && !$(id).value.trim()) $(id).value = value; };
    set("admin-evidence-ref", data.bill_no);
    set("admin-hand-tag", data.hand_tag);
    set("admin-room", data.room);
    set("admin-technician", data.technician);
    set("admin-payment-label", data.payment_label);
    set("admin-note", data.note);
    const total = totalOf(cartLines());
    ui.scanMismatch = Boolean(data.total_cents && data.total_cents !== total);
    $("scan-difference").hidden = !ui.scanMismatch;
    if (data.total_cents > total) $("ticket-total").value = (data.total_cents / 100).toFixed(2);
    const parts = ["照片已上传。入账后将自动核对项目和钟类。"];
    if (data.items_summary) parts.push("识别明细：" + data.items_summary + "。");
    if (data.total_cents) parts.push("票面合计 " + money(data.total_cents) + (data.total_cents === total ? "，与本单一致" : "，与本单 " + money(total) + " 不一致"));
    if (data.warnings?.length) parts.push("注意：" + data.warnings.join("；"));
    $("admin-scan-status").classList.toggle("mismatch", ui.scanMismatch);
    status(parts.join(" "));
  } catch (err) {
    if (sameUpload()) status(err.message || "识别失败，请手工填写");
  } finally {
    if (sameUpload()) $("admin-receipt-scan").disabled = false;
  }
}
function pickReceipt(orderKey, done) {
  const { user, tab, revision, historySeq } = ui;
  const current = () => user === ui.user && tab === ui.tab && revision === ui.revision &&
    (done ? historySeq === ui.historySeq : orderKey === ui.order);
  const input = document.createElement("input");
  input.type = "file";
  input.accept = "image/jpeg,image/png,image/webp";
  input.addEventListener("change", async () => {
    const file = input.files?.[0];
    if (!file || !current()) return;
    if (file.size > 8 * 1024 * 1024) {
      if ($("retake-dialog").open) $("retake-reason").textContent = "照片超过 8 MB，请选择更小的图片。";
      return notify("小票照片不能超过 8 MB");
    }
    dismissRetake();
    const form = new FormData();
    form.append("receipt", file);
    form.append("key", orderKey);
    notify("正在上传小票并核对项目、钟类和产品…");
    try {
      const response = await fetch("/card/api/receipts/scan", {
        method: "POST", credentials: "same-origin",
        headers: { "X-Card-CSRF": ui.csrf }, body: form,
      });
      const data = await response.json().catch(() => ({ error: "上传失败" }));
      if (!current()) {
        // A slow scan can finish after the same order has been posted.
        const banner = $("receipt").firstElementChild;
        if (done || user !== ui.user || ui.tab !== "sale" || banner?.dataset.orderKey !== orderKey) return;
        done = () => openTab("history", Number(banner.dataset.postedId));
      }
      if (!response.ok || data.error) throw new Error(data.error || "上传失败");
      if (done) refreshCounts();
      if (data.retake_reason) {
        notify("请重拍门店结账单。" + data.retake_reason);
        promptRetake(data, () => pickReceipt(orderKey, done), done);
        return;
      }
      notify(data.unavailable ? scanUnavailable(data) : data.matched ? data.entry_notice || "已自动核对，票面明细已记入统计。" :
        data.issue || data.warnings?.[0] || "小票已上传，结账后自动核对。");
      if (done) done(data);
    } catch (err) {
      if (current()) notify(err.message || "小票上传失败");
    }
  });
  input.click();
}
async function submitAdminManual() {
  if (!["admin", "cashier"].includes(ui.user?.role) || !ui.member || !ui.cart.size || ui.busy || ui.sending) return;
  const lines = cartLines();
  const total = totalOf(lines);
  const ref = $("admin-evidence-ref").value.trim();
  const reason = $("admin-reason").value.trim();
  const meta = {
    bill_no: ref,
    hand_tag: $("admin-hand-tag").value.trim(),
    room: $("admin-room").value.trim(),
    technician: $("admin-technician").value.trim(),
    payment_label: $("admin-payment-label").value.trim(),
    note: $("admin-note").value.trim(),
  };
  const status = (message) => {
    $("admin-manual-status").textContent = message;
    $("admin-manual-status").hidden = !message;
    if (message) {
      $("admin-manual-status").scrollIntoView({ block: "nearest" });
      notify(message);
    }
  };
  const funding = ui.member.balance > 0 ? "principal" : "gift";
  const available = funding === "principal" ? ui.member.balance : ui.member.gift_balance;
  if (!giftReady() || pending()) return status("请先核对扣款来源、差额和上笔结果。");
  if (ref.length < 2 || !$("ticket-store").value.trim()) return status("请填写服务门店及结账单号。");
  if (reason.length < 2 || reason.length > 240) return status("请填写核销说明。");
  if ($("admin-receipt-scan").disabled) return status("小票上传中，请稍候。");
  if ($("admin-receipt-file").files.length && ui.scanned !== ui.order)
    return status("照片尚未上传，请点击「重新识别」或重新选择照片。");
  let ticket;
  try { ticket = ticketData(total).ticket; } catch (err) { return status(err.message); }
  if (ui.scanTotal && ticket.total !== ui.scanTotal && !$("difference-confirm").checked) {
    $("scan-difference").hidden = false;
    return status("票面实收与本单不一致，请核对整票金额、分扣或折免并说明原因。");
  }
  const source = funding === "principal" ? "主卡本金" : "赠送金";
  const charge = Math.min(total, available);
  if (!window.confirm("卡尾号 " + ui.member.tail + " · " + ref + "，确认从" + source + "扣减 " + money(charge) +
      (total > charge ? "，另收 " + money(total - charge) : "") + "？")) return;
  ui.order = ui.order || crypto.randomUUID();
  const owner = pendingKey(), user = ui.user;
  const order = {manual: true, key: ui.order, ref: ui.member.ref, tail: ui.member.tail};
  sessionStorage.setItem(owner, JSON.stringify(order));
  ui.busy = true;
  $("admin-manual-submit").disabled = true;
  $("admin-manual-submit").textContent = "正在核销…";
  status("正在核销，请稍候…");
  try {
    const receipt = await api("manual-debits", {
      card: ui.number, items: lines, before: available, expected_total: charge, funding,
      ...giftFunding(total), ticket, key: order.key, evidence_type: "signed_receipt",
      evidence_ref: ref, reason, meta, verified: true,
    });
    finishPending(owner, order, {receipt});
    notify();
    recentRecords();
  } catch (err) {
    if (user !== ui.user) return;
    if (err.status >= 400 && err.status < 500) {
      sessionStorage.removeItem(owner);
      status(err.message);
    } else {
      $("admin-manual").close();
      resetSale(true);
      $("pending-banner").hidden = false;
      inlineStatus("pending-message", "扣款结果待核对，请查询原单，勿重新开单。");
      notify("正在核对上笔结果，请勿重复收银。");
      try { await recoverReceipt(); } catch { notify("网络中断，请恢复网络后核对上笔结果。"); }
    }
  } finally {
    ui.busy = false;
    $("admin-manual-submit").textContent = "确认无验证码结算";
    updatePayment();
  }
}
async function debit() {
  if (!ui.quote || locked() || $("sale-layout").hidden || $("charge").disabled) return;
  const owner = pendingKey(),
    lines = cartLines(),
    current = ui.member;
  const uncertain = pending();
  const p = uncertain || {
    key: ui.order,
    ref: current.ref,
    tail: current.tail,
    selection: ui.number,
    items: lines,
    quote: ui.quote,
    funding: giftFunding(ui.quote.total),
  };
  if (
    p.key !== ui.order ||
    p.quote.before !== ui.quote.before ||
    p.ref !== current.ref ||
    JSON.stringify(p.funding || {}) !== JSON.stringify(giftFunding(ui.quote.total)) ||
    JSON.stringify(p.items) !== JSON.stringify(lines)
  ) {
    await recoverReceipt();
    return;
  }
  sessionStorage.setItem(owner, JSON.stringify(p));
  ui.busy = true;
  saleStatus("正在确认扣款…");
  updatePayment();
  try {
    const r = await api("debits", {
      card: ui.number,
      items: lines,
      before: p.quote.before,
      ...p.funding,
      ...p.quote.context,
      key: p.key,
      verified: true,
      ...(current.pin_ready ? { pin: $("sms-code").value } : { challenge: ui.challenge, code: $("sms-code").value }),
    });
    sessionStorage.removeItem(owner);
    receiptView(r);
  } catch (err) {
    if (err.status === 422 || err.status === 429) {
      if (!uncertain) sessionStorage.removeItem(owner);
      $("sms-code").value = "";
      $("recover").hidden = !uncertain;
      $("close-order").hidden = !uncertain;
      if (err.code === "SMS_UNUSABLE") expireProof(err.message);
      else $("sms-code").focus();
    } else if (err.code === "ORDER_CLOSED") {
      await recoverReceipt();
      return;
    } else if ([400, 403, 404, 409].includes(err.status)) {
      if (!uncertain) sessionStorage.removeItem(owner);
      resetProof();
      $("recover").hidden = !uncertain;
      $("close-order").hidden = !uncertain;
    } else {
      $("recover").hidden = false;
      $("close-order").hidden = false;
      saleStatus("扣款结果待确认，请查询本笔结果。");
      return;
    }
    saleStatus(err.message);
  } finally {
    if (current.pin_ready) $("sms-code").value = "";
    ui.busy = false;
    updatePayment();
  }
}
function locked() {
  return ui.busy || ui.sending || ui.submitting;
}
function changedItems() {
  if (!ui.correction) return false;
  const lines = ui.correction.effective_items;
  return (
    lines.length !== ui.changeLines.size ||
    lines.some((line) => {
      const next = ui.changeLines.get(lineKey(line));
      return !next || next.qty !== line.qty || next.extra !== line.extra ||
        next.named_qty !== line.named_qty || next.selected_qty !== line.selected_qty || next.waived_fen !== line.waived_fen || next.kind !== line.kind || next.units !== line.units ||
        (line.sku === customSku && (next.amount_fen !== line.price || next.description !== line.description));
    })
  );
}
function reviewDraft() {
  if (ui.tab === "manual")
    return Array.from($("manual").querySelectorAll("textarea,input:checked")).some(
      (field) => field.checked || field.value.trim(),
    );
  return (
    ui.tab === "requests" &&
    Array.from($("request-rows").querySelectorAll("textarea,input")).some(
      (field) => field.value.trim() || Number(field.dataset.expires || 0) > Date.now(),
    )
  );
}
function hasDraft() {
  return (
    Boolean(ui.correction && (changedItems() || $("change-reason").value.trim())) ||
    reviewDraft() || claimDirty ||
    Boolean(ui.cart.size && !pending())
  );
}
window.addEventListener("beforeunload", (event) => {
  if (ui.user && hasDraft()) {
    event.preventDefault();
    event.returnValue = "";
  }
});
function renderHandover(data) {
  const box = $("shift-report");
  box.replaceChildren();
  $("shift-date").value = data.day;
  $("shift-date").max = localDay();
  const url = "/card/api/admin/handover?day=" + data.day;
  $("shift-export").href = url + "&format=csv";
  $("shift-print").href = url + "&format=print";
  for (const row of [data.total, ...data.stores]) {
    const section = el("div", undefined, "handover-line");
    const label = row.payment ? "服务 " + row.store + " · 付款 " + row.payment : row.store;
    section.append(el("strong", label + "　净扣 " + money(row.net)),
      el("div", row.sales + " 单 · 扣款 " + row.count + " 笔 · 待补票 " + row.pending + " 笔"),
      el("div", "本金净扣 " + money(row.principal) + " · 赠送金净扣 " + money(row.gift)),
      el("div", "已退回 " + money(row.refunds) + " · 另收 " + money(row.outside) + " · 折免 " + money(row.waived)));
    box.append(section);
  }
  for (const credit of data.returns) {
    const label = credit.created.slice(11, 16) + " 退回" + (credit.funding === "gift" ? "赠送金 " : "本金 ") +
      money(credit.amount) + " · " + credit.sale_day + " 原单 " + credit.debit_id;
    box.append(button(label, () => openTab("history", credit.debit_id), "quiet"));
  }
  for (const message of data.warnings || []) box.append(el("p", message, "attention"));
  box.append(el("p", "当前全店待更正 " + data.changes + " 笔", "muted"));
}
on("shift-date", "change", async () => {
  const day = $("shift-date").value;
  if (!day) return;
  $("shift-report").textContent = "正在加载交班表…";
  $("shift-export").removeAttribute("href");
  $("shift-print").removeAttribute("href");
  const data = await api("admin/handover?day=" + day);
  if ($("shift-date").value === day && ui.user?.role === "admin") renderHandover(data);
});
async function loadOverview() {
  const stats = $("overview-stats"), recent = $("overview-recent");
  stats.textContent = "正在加载…";
  recent.textContent = "";
  try {
    const data = await api("admin/overview");
    renderHandover(data.daily);
    $("overview-date").textContent = data.date + " · 全店";
    const cards = [
      ["今日净扣", data.today_count + " 笔", money(data.today_amount), "history"],
      ["小票待补", data.pending_receipts + " 笔",
        data.overdue_receipts ? "超 24 小时 " + data.overdue_receipts + " 笔" : "需要补传小票", "pending"],
      ["会员认领", data.pending_claims + " 条", "待处理", "manual"],
      ["更正申请", data.pending_requests + " 条", "待审核", "requests"],
    ];
    stats.replaceChildren();
    for (const [label, value, hint, target] of cards) {
      const card = el("button", undefined, "overview-card");
      card.type = "button";
      if (target === "pending" && data.pending_receipts > 0) card.classList.add("receipt-missing");
      card.append(el("span", label), el("strong", value), el("small", hint));
      card.addEventListener("click", () => {
        if (target === "pending") {
          openTab("history", null, "pending");
        } else {
          openTab(target);
        }
      });
      stats.append(card);
    }
    recent.replaceChildren();
    if (!data.recent.length) recent.append(el("p", "今天还没有扣款记录。", "muted"));
    for (const r of data.recent) {
      const row = el("div", undefined, "overview-recent-row");
      row.append(
        el("strong", money(r.amount) + " · 卡尾号 " + r.tail),
        el("span", r.at.slice(0, 16).replace("T", " ") + " · " + r.verification),
        r.parent ? el("span", "随原单") : r.net === 0 ? el("span", "已全退") :
          !r.has_receipt_image ? el("span", "小票待补", "record-pending receipt-missing") :
          r.reviewed ? el("span", r.automatic ? "AI 已核对" : "票面已复核", "record-verified") :
          el("span", "已上传 · 待核对", "record-pending"),
        button("查看记录", () => openTab("history", r.id), "quiet"),
      );
      recent.append(row);
    }
  } catch (err) {
    stats.textContent = err.message;
    recent.textContent = "";
  }
}
async function openTab(id, focusId = null, filter = "") {
  if (locked()) return;
  if (ui.correction) {
    if (
      (changedItems() || $("change-reason").value.trim()) &&
      !window.confirm("离开会放弃未提交的更正，确定离开？")
    )
      return;
  }
  if (reviewDraft() && !window.confirm("离开会清除未提交的审核意见和验证码，确定离开？")) return;
  if (ui.tab === "sms-log") clearSmsLog();
  ui.tab = id;
  if (id !== "sale") {
    clearClaimSecrets();
    $("sms-code").value = "";
  }
  ui.focusId = focusId;
  if (id === "history") {
    ui.historyQuery = "";
    setReceiptFilter(filter === "mine" ? "pending" : filter);
    ui.historyRange = "";
    ui.historySource = "";
    ui.historyStore = "";
    ui.historyStaff = filter === "mine" && ui.user.role === "admin" ? ui.user.username : "";
    $("history-range").value = "";
    $("history-source").value = "";
    $("history-store").value = "";
    $("history-staff").value = ui.historyStaff;
    $("history-query").value = focusId || "";
  }
  if (focusId && id === "manual") ui.manualPending = false;
  if (focusId && id === "requests") ui.pendingOnly = false;
  $("manual-outcome").replaceChildren();
  ui.historySeq++;
  ui.requestsSeq++;
  ui.manualSeq++;
  clearTimeout(ui.lookupTimer);
  ui.lookupSeq++;
  for (const tab of workspaceTabs) {
    $(tab).hidden = tab !== id;
    $("tab-" + tab).setAttribute("aria-current", tab === id ? "page" : "false");
  }
  if (id === "overview") await loadOverview();
  $("correction").hidden = true;
  ui.correction = null;
  refreshCounts();
  if (id === "sale" && !ui.member) {
    $("card-no").focus({ preventScroll: true });
    recentRecords();
  }
  if (id === "history") await historyPage(false);
  if (id === "sms-log") await openSmsLog();
  if (id === "manual") {
    $("legacy-manual").open = Boolean(focusId);
    await Promise.all([loadClaims(), manualPage(false)]);
  }
  if (id === "requests") await requestsPage(false);
  return true;
}

function showReceiptReminder({missing, threshold}) {
  const banner = $("receipt-reminder");
  banner.hidden = !missing;
  banner.classList.toggle("urgent", missing > threshold);
  $("receipt-reminder-text").textContent = "你有 " + missing + " 张小票待补" +
    (missing > threshold ? "，已超过 " + threshold + " 张，请尽快补传。" : "");
}
on("receipt-reminder-open", "click", () => openTab("history", null, "mine"));

async function refreshCounts() {
  const seq = ++ui.countSeq,
    user = ui.user;
  if (!user) return;
  function label(id, name, count) {
    $(id).querySelector("span").textContent = count ? name + "（" + count + "）" : name;
    $(id).title = count === undefined ? "进入查看申请" : "待处理 " + count + " 笔";
  }
  try {
    const counts = await api("pending-counts?receipts=1");
    if (seq !== ui.countSeq || ui.user !== user) return;
    if (counts.receipts) showReceiptReminder(counts.receipts);
    label("tab-manual", "会员认领", counts.claims);
    label("tab-requests", "更正申请", counts.requests);
  } catch {
    if (seq === ui.countSeq && ui.user === user) {
      label("tab-manual", "会员认领");
      label("tab-requests", "更正申请");
    }
  }
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden || !ui.user) return;
  refreshCounts();
  if (ui.tab === "sale" && !ui.member) recentRecords();
});

async function recentRecords() {
  const seq = ++ui.recentSeq,
    user = ui.user,
    box = $("recent-rows");
  if (!user || ui.tab !== "sale") return;
  box.textContent = "正在加载…";
  try {
    const data = await api("history?recent=1");
    if (seq !== ui.recentSeq || ui.user !== user) return;
    box.replaceChildren();
    for (const r of data.items) {
      const row = el("div", undefined, "member-receipt");
      row.append(
        el("strong", (r.parent ? "补扣 " : "扣款 ") + money(r.amount), "recent-amount"),
        el("small", "扣后 " + money(r.after), "recent-after"),
        el("span", r.items.map(lineText).join("、"), "recent-items"),
        el(
          "small",
          "收银单 " + r.id + " · 卡尾号 " + r.tail + " · " + r.at.slice(0, 16).replace("T", " "),
          "recent-order",
        ),
        el("small", r.verification + " · " + (r.gift ? "本卡赠送金" : "主卡本金"), "recent-source"),
        button("查看记录", () => openTab("history", r.id), "quiet"),
      );
      if (r.manual) {
        const meta = r.manual_meta || {};
        row.append(el("small", "凭证 " + (meta.bill_no || r.manual.evidence_ref) +
          (meta.hand_tag ? " · 手牌 " + meta.hand_tag : "") +
          (meta.room ? " · 房间 " + meta.room : "") +
          " · " + r.manual.reason));
      }
      box.append(row);
    }
    if (!data.items.length) box.append(el("p", "暂无扣款记录", "recent-empty muted"));
  } catch (err) {
    if (seq === ui.recentSeq && ui.user === user)
      box.replaceChildren(el("p", err.message), button("重新加载最近记录", recentRecords));
  }
}
function button(text, fn, cls = "soft") {
  const b = el("button", text, cls);
  b.type = "button";
  b.addEventListener("click", async () => {
    b.disabled = true;
    try {
      notify();
      await fn();
    } catch (err) {
      notify(err.message);
    } finally {
      b.disabled = false;
    }
  });
  return b;
}
function receiptFigure(url) {
  const link = el("a", undefined, "receipt-preview");
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener";
  const placeholder = el("span", "小票加载中…", "receipt-loading");
  const image = el("img");
  image.alt = "原始小票";
  image.loading = "eager";
  image.addEventListener("load", () => placeholder.remove());
  image.addEventListener("error", () => {
    placeholder.textContent = "小票加载失败，点此查看原图";
  });
  image.src = url;
  if (image.complete && image.naturalWidth) placeholder.remove();
  link.append(placeholder, image);
  return link;
}
function receiptPrintLink(id) {
  const link = el("a", "打印小票", "report-link");
  link.href = "/card/api/receipts/" + id + "/print";
  link.target = "_blank";
  link.rel = "noopener";
  return link;
}
function details(title, lines, expanded = false) {
  const d = el("details");
  d.open = expanded;
  d.append(el("summary", title));
  if (!lines.length) d.append(el("div", "整单误记，申请核查全部已扣金额。"));
  for (const l of lines) d.append(el("div", lineText(l) + "　" + money(l.subtotal)));
  return d;
}
async function readList(prefix, path, append, current) {
  const rows = $(prefix + "-rows"),
    more = $(prefix + "-more"),
    retry = $(prefix + "-retry");
  if (!append) rows.replaceChildren();
  more.hidden = true;
  more.disabled = true;
  retry.hidden = true;
  inlineStatus(prefix + "-status", "正在加载…");
  try {
    const data = await api(path);
    if (!current() || !ui.user) return null;
    inlineStatus(prefix + "-status");
    return data;
  } catch (err) {
    if (current() && ui.user) {
      inlineStatus(prefix + "-status", err.message);
      retry.dataset.append = String(append);
      retry.hidden = false;
    }
    return null;
  } finally {
    if (current()) more.disabled = false;
  }
}
function receiptDetails(ticket) {
  const box = el("details", undefined, "matched-ticket");
  box.append(el("summary", "小票识别明细"), el("strong", ticket.source + (ticket.bill ? " · " + ticket.bill : "")));
  const info = [ticket.payment, ticket.room && "房间 " + ticket.room, ticket.hand_tag && "手牌 " + ticket.hand_tag].filter(Boolean);
  if (info.length) box.append(el("small", info.join(" · ")));
  if (ticket.ids.length > 1) box.append(el("p", "关联收银单 " + ticket.ids.join("、")));
  for (const line of ticket.lines) {
    const parts = [line.name + (line.minutes ? " " + line.minutes + " 分钟" : "")];
    if (line.bill) parts.unshift("票号 " + line.bill);
    if (line.technician) parts.push("技师 " + line.technician);
    if (line.kind === "product") parts.push(line.quantity + " 件");
    for (const [field, title] of [["queued", "排钟"], ["named", "点钟"], ["selected", "选钟"], ["extra", "加钟"]]) {
      if (line[field]) parts.push(title + " " + line[field] + (field === "extra" ? " 次" : " 份"));
    }
    if (line.waived) parts.push("餐券折免 " + money(line.waived));
    parts.push("实收 " + money(line.amount));
    box.append(el("div", parts.join(" · ")));
  }
  if (ticket.note) box.append(el("p", ticket.note, "muted"));
  return box;
}
// A preview or a card copy must never contribute to the store receipt total.
function receiptAmounts(debit) {
  const insight = debit.receipt_insight;
  if (!insight?.current || insight.shared || insight.conflict || debit.parent) return null;
  const stores = (insight.papers || []).filter(p => p.kind === "store" && !p.preview);
  const net = debit.amount + (debit.supplements ?? 0) - (debit.refund_amount ?? 0);
  const outside = debit.external_paid ?? 0;
  const reviewed = insight.reviewed_extra ?? 0;
  if (!stores.length || ![net, outside, reviewed].every(Number.isSafeInteger) ||
      !stores.every(p => !p.total_discrepancy && Number.isSafeInteger(p.line_paid_sum))) return null;
  const paid = stores.reduce((sum, p) => sum + p.line_paid_sum, 0);
  const difference = paid - (net + outside + reviewed);
  const gap = Math.abs(difference);
  const label = difference < 0 ? "票面少于登记" : difference > 0 ? "票面多于登记" :
    insight.funding_issue ? "合计差额" : "金额一致";
  return { net, outside, reviewed, paid, gap, label };
}

function paperPayments(paper, current) {
  const payments = el("section", undefined, "paper-tenders");
  payments.append(el("h3", "付款构成"));
  const parts = paper.tenders;
  // Discounts, unknown amounts and split receipts are not trustworthy proportions.
  if (current && !paper.preview && !paper.total_discrepancy && parts.length === 2 &&
      parts.every(t => Number.isSafeInteger(t.amount) && t.amount > 0) &&
      parts[0].amount + parts[1].amount === paper.line_paid_sum) {
    const bar = el("progress");
    bar.max = paper.line_paid_sum;
    bar.value = parts[0].amount;
    bar.setAttribute("aria-hidden", "true");
    payments.append(bar);
    payments.classList.add("balanced");
  }
  for (const t of parts) {
    const item = el("div");
    item.append(el("span", t.label), el("b", t.amount == null ? "未读清" : money(t.amount)));
    payments.append(item);
  }
  return payments;
}

function insightDetails(debit, amounts) {
  const insight = debit.receipt_insight;
  const fields = insight.fields || [];
  const papers = insight.papers || [];
  const unmatched = fields.filter(f => f.status !== "match");
  const storePapers = papers.filter(p => p.kind === "store");
  const box = el("details", undefined, "receipt-insight");
  const summary = el("summary", "票面核对");
  if (papers.length) summary.append(el("span", papers.length + " 张", "paper-count"));
  const conflicts = unmatched.filter(f => f.status === "diff").length;
  if (conflicts) summary.append(el("span", conflicts + " 项不一致", "record-pending"));
  box.append(summary);
  const comparison = el("div", undefined, "ticket-comparison");
  const documents = el("div", undefined, "ticket-documents");
  const audit = el("aside", undefined, "ticket-audit");
  comparison.append(documents);
  box.append(comparison);
  if (storePapers.length === 1 && storePapers[0].tenders?.length)
    audit.append(paperPayments(storePapers[0], insight.current));
  if (amounts) {
    const { paid, net, outside, reviewed, label, gap } = amounts;
    const totals = el("div", undefined, "comparison-amounts");
    const entries = [["票面逐行实收", paid], ["本单净扣", net]];
    if (outside) entries.push(["登记另收", outside]);
    if (reviewed) entries.push(["复核补记另收", reviewed]);
    entries.push([label, gap]);
    for (const [label, value] of entries) {
      const part = el("div");
      part.append(el("span", label), el("b", money(value)));
      totals.append(part);
    }
    if (gap) totals.classList.add("has-gap");
    audit.append(totals);
  }
  for (const p of papers) {
    if (p.kind === "card") {
      const card = el("div", undefined, "insight-card");
      const meta = [
        p.local_id && "收银单号 " + p.local_id,
        p.tail && "原卡尾号 " + p.tail,
        p.card_paid != null && "实际扣款 " + money(p.card_paid),
        p.bill && "结账单号 " + p.bill,
        p.hand_tag && "手牌 " + p.hand_tag,
        p.room && "房间 " + p.room,
        p.technician_text && "技师 " + p.technician_text,
        p.payment_label && "付款门店 " + p.payment_label,
        p.day,
      ].filter(Boolean).join(" · ");
      card.append(el("strong", p.title));
      if (meta) card.append(el("div", meta, "insight-meta"));
      documents.append(card);
      continue;
    }
    const paper = el("section", undefined, "insight-paper");
    const title = el("h3", p.title);
    if (p.line_paid_sum != null) title.append(el("span", "逐行实收 " + money(p.line_paid_sum)));
    else if (p.paid != null) title.append(el("span", "票面合计 " + money(p.paid)));
    paper.append(title);
    const meta = [p.day, p.room && "房间 " + p.room, p.hand_tag && "手牌 " + p.hand_tag,
      p.technician_text && "技师 " + p.technician_text].filter(Boolean).join(" · ");
    if (meta) paper.append(el("div", meta, "insight-meta"));
    if (storePapers.length !== 1 && p.tenders?.length) paper.append(paperPayments(p));
    if (p.lines?.length) {
      const table = el("table", undefined, "paper-items");
      table.setAttribute("aria-label", p.title);
      const header = table.createTHead().insertRow();
      for (const label of ["项目", "技师", "钟类 / 数量", "实收"]) header.append(el("th", label));
      const body = table.createTBody();
      for (const line of p.lines) {
        const row = body.insertRow();
        const name = row.insertCell();
        name.append(el("span", line.name));
        if (line.minutes) name.append(el("small", line.minutes + " 分钟"));
        row.insertCell().textContent = line.tech || "—";
        const kind = { 排: "排钟", 点: "点钟", 选: "选钟", 加: "加钟" }[line.mode];
        const mode = kind || (line.mode === "商品" ? "" : line.mode);
        const unit = kind ? (line.mode === "加" ? "次" : "份") : "件";
        row.insertCell().textContent = (mode ? mode + " " : "") + (line.qty ?? 1) + " " + unit;
        const amount = row.insertCell();
        amount.append(el("span", line.paid == null ? "未读清" : money(line.paid)));
        if (line.due != null && line.paid != null && line.due > line.paid)
          amount.append(el("small", "折免 " + money(line.due - line.paid)));
      }
      paper.append(table);
    }
    if (p.total_note) paper.append(el("div", p.total_note, "insight-note"));
    documents.append(paper);
  }
  if (fields.length) {
    const wrap = el("details", undefined, "insight-fields");
    wrap.open = conflicts > 0;
    const heading = el("summary", "查看核对明细");
    if (fields.length > unmatched.length)
      heading.append(el("span", (fields.length - unmatched.length) + " 项一致"));
    wrap.append(heading);
    for (const f of [...unmatched, ...fields.filter(f => f.status === "match")]) {
      const row = el("div", undefined, "insight-field");
      const value = el("div");
      if (f.status === "match") value.textContent = f.ticket;
      else if (f.status === "ticket_only") value.append(el("b", "原单未填"), el("span", "票面 " + f.ticket));
      else if (f.status === "record_only") value.append(el("b", "票面未载"), el("span", "原单 " + f.recorded));
      else value.append(el("b", "不一致"), el("span", "票面 " + f.ticket), el("span", "原单 " + f.recorded));
      if (f.note) value.append(el("small", f.note));
      row.append(el("span", f.label), value);
      wrap.append(row);
    }
    if (unmatched.length && !conflicts) {
      const missing = unmatched.filter(f => f.status === "record_only").map(f => f.label);
      if (missing.length) audit.append(el("p", "票面未载：" + missing.join("、"), "ticket-warning"));
    }
    audit.append(wrap);
  }
  if (audit.childElementCount) comparison.append(audit);
  if (insight.note) box.append(el("p", insight.note, "insight-note muted"));
  return box;
}
function debitBalances(debit) {
  const balances = el("div", undefined, "debit-balances");
  balances.append(el("strong", money(debit.effective_amount ?? debit.amount), "debit-amount"), el("span", "扣后 " + money(debit.after)));
  if (!debit.parent && (debit.supplements || debit.refund_amount))
    balances.append(el("b", "更正后 " + money(debit.settled_after)));
  return balances;
}
function showConsumption(data, stores) {
  const store = $("history-store");
  store.replaceChildren(new Option("全部付款门店", ""));
  for (const name of stores) store.add(new Option(name, "name:" + name));
  store.add(new Option("未登记门店", "missing"));
  store.value = ui.historyStore;
  const totals = $("consumption-totals"), box = $("consumption-rows");
  totals.replaceChildren();
  box.replaceChildren();
  const t = data.totals;
  $("consumption-scope").textContent = data.orders + " 张有效原单 · 项目和产品合计 " + money(t.amount);
  if (data.partial) $("consumption-scope").append(" · 仅筛中部分分扣，按本笔明细统计。清除筛选可查看整票。");
  if (t.outside) $("consumption-scope").append("（含其他实付 " + money(t.outside) + "）");
  if (t.waived) $("consumption-scope").append(" · 餐券折免 " + money(t.waived) + "，未计入实收");
  const hasClocks = t.queued + t.named + t.selected > 0;
  const metrics = [["服务", t.services + " 份"], ["排钟", hasClocks ? t.queued + " 份" : "—"],
    ["点钟", hasClocks ? t.named + " 份" : "—"],
    ["加钟", t.extra + " 次"], ["产品", t.products + " 件"]];
  if (t.selected) metrics.splice(3, 0, ["选钟", t.selected + " 份"]);
  if (t.unrecorded) metrics.push(["钟类未记录", t.unrecorded + " 份"]);
  if (t.unclassified) metrics.push(["未分类", t.unclassified + " 行"]);
  for (const [name, value] of metrics) {
    const metric = el("div");
    metric.append(el("small", name), el("strong", value));
    totals.append(metric);
  }
  for (const [kind, title, unit] of [["service", "服务项目", "份"], ["product", "产品", "件"], ["unknown", "未分类", "行"]]) {
    const rows = data.rows.filter((row) => row.kind === kind);
    if (!rows.length) continue;
    const wrap = el("div", undefined, "item-table-wrap");
    const table = el("table");
    table.setAttribute("aria-label", title);
    const header = table.createTHead().insertRow();
    const headings = [title, "会员卡", "单数", "数量"];
    if (kind === "service") {
      headings.push("排钟", "点钟");
      if (t.selected) headings.push("选钟");
      headings.push("未记录", "加钟", "加钟金额");
    }
    if (kind === "product") headings.push("餐券折免");
    headings.push("金额合计");
    for (const heading of headings) header.append(el("th", heading));
    const body = table.createTBody();
    for (const row of rows) {
      const tr = body.insertRow();
      const name = row.minutes ? row.name + " " + row.minutes + "分钟" : row.name;
      const fields = [name, row.members, row.orders, row.quantity + " " + unit];
      if (kind === "service") {
        const known = row.queued + row.named + row.selected > 0;
        fields.push(known ? row.queued : "—", known ? row.named : "—");
        if (t.selected) fields.push(known ? row.selected : "—");
        fields.push(row.unrecorded, row.extra + " 次", money(row.extra_amount));
      }
      if (kind === "product") fields.push(money(row.waived));
      fields.push(money(row.amount));
      for (const value of fields) tr.append(el("td", value));
    }
    wrap.append(table);
    box.append(wrap);
  }
  if (!data.rows.length) box.append(el("p", "当前筛选下没有已生效的原单项目。", "muted"));
  $("consumption").hidden = false;
}
function receiptUploadButton(order, label) {
  return button(label, () => pickReceipt(order.request_key, () => historyPage(false)), "quiet receipt-upload");
}
async function historyPage(append) {
  const seq = ++ui.historySeq,
    query = new URLSearchParams();
  if (ui.focusId) query.set("id", ui.focusId);
  else if (ui.historyQuery) query.set("q", ui.historyQuery);
  else $("history-query").value = "";
  if (ui.receiptFilter) query.set("receipt", ui.receiptFilter);
  if (ui.historyRange) query.set("range", ui.historyRange);
  if (ui.historySource) query.set("source", ui.historySource);
  if (ui.historyStaff) query.set("staff", ui.historyStaff);
  if (ui.historyStore) query.set("store", ui.historyStore);
  $("history-reset").hidden = !query.size;
  if (!append) {
    $("consumption").hidden = true;
    $("history-overview").hidden = true;
    $("history-summary").hidden = true;
  }
  const filter = query.size ? "?" + query : "";
  $("history-export").href = "/card/api/history/export" + filter;
  $("item-export").href = "/card/api/history/items/export" + filter;
  $("history-print").href = "/card/api/history/print" + filter;
  if (append) query.set("before", ui.historyBefore);
  const box = $("history-rows");
  const r = await readList("history", "history?" + query, append, () => seq === ui.historySeq);
  if (!r) return;
  if (r.consumption) showConsumption(r.consumption, r.payment_stores);
  const summary = $("history-summary");
  const overview = $("history-overview");
  if (r.summary) {
    summary.textContent = "当前 " + r.summary.count + " 笔 · 原扣合计 " + money(r.summary.amount + r.summary.refunds) + " · 净扣 " + money(r.summary.amount) + " · 已退回 " + money(r.summary.refunds) +
      " · 待补小票 " + r.summary.pending_receipts + " 笔";
    if (r.warnings?.length) summary.textContent += " · " + r.warnings.join(" ");
    summary.hidden = false;
    $("history-members").textContent = r.summary.members ?? 0;
    $("history-principal-debit").textContent = money(r.summary.principal_debit || 0);
    $("history-gift-debit").textContent = money(r.summary.gift_debit || 0);
    for (const key of ["principal", "gift"]) {
      const balance = r.summary["remaining_" + key];
      $("history-" + key + "-remaining").textContent = Number.isSafeInteger(balance) ? money(balance) : "—";
    }
    overview.hidden = false;
  } else {
    summary.hidden = true;
    overview.hidden = true;
  }
  if (!r.items.length && !append)
    box.append(
      el(
        "p",
        ui.historyQuery || ui.focusId
          ? "未找到这笔扣款记录，请核对收银单号或卡尾号。"
          : "暂无扣款记录",
        "muted",
      ),
    );
  for (const x of r.items) {
    const row = el("article", undefined, "record");
    row.dataset.receiptId = x.id;
    const lines = details(x.parent ? "获批的完整项目清单" : x.receipt_review ? "查看收银时原始记录" : "原始项目明细", x.items);
    lines.open = false;
    const actions = el("div", undefined, "record-actions");
    const heading = el("div", undefined, "debit-heading");
    const identity = el("div", undefined, "debit-identity");
    identity.append(el("strong", (x.parent ? "补扣单 " : "收银单 ") + x.id));
    const status = el("div", undefined, "ticket-state");
    if (x.has_receipt_image) actions.append(receiptFigure(x.receipt_image_url));
    const print = receiptPrintLink(x.id);
    actions.append(print);
    if (!x.parent && x.net === 0) {
      status.append(el("span", "已全退", "muted"));
      if (x.has_receipt_image) {
        const link = el("a", "查看原图", "report-link");
        link.href = x.receipt_image_url; link.target = "_blank"; link.rel = "noopener";
        actions.append(link);
      }
    } else if (x.parent && !x.has_receipt_image) {
      status.append(el("span", "小票随原单", "muted"));
    } else if (x.has_receipt_image) {
      const link = el("a", "查看原图", "report-link");
      link.href = x.receipt_image_url; link.target = "_blank"; link.rel = "noopener";
      const ticket = x.receipt_review;
      const checked = x.reviewed || (ticket && !ticket.partial);
      const label = checked ? (ticket?.automatic && !ticket.partial ? "AI 已核对" : "票面已复核") :
        ticket?.partial ? "部分已匹配" : "待核对";
      status.append(el("span", label, checked ? "record-verified" : "record-pending"));
      actions.append(link);
      if (!checked && !x.parent)
        actions.append(receiptUploadButton(x, "重新上传小票"));
      if (x.check_token && !checked)
        actions.append(button("核对完成", async () => {
          if (!window.confirm("已核对原票、卡尾号、金额和项目？此操作仅标记复核状态。")) return;
          await api("receipts/check", {debit_id: x.id, signature: x.check_token});
          await historyPage(false);
        }, "soft"));
    } else {
      actions.append(receiptUploadButton(x, "补传小票"));
      status.append(el("span", "小票待补", "record-pending receipt-missing"));
    }
    const order = el("div", undefined, "debit-order");
    order.append(identity, el("time", x.at.slice(0, 16).replace("T", " ")));
    const card = el("div", undefined, "debit-card");
    card.append(el("strong", "卡尾号 " + x.tail), el("span", x.gift ? "本卡赠送金" : "主卡本金"));
    const smsLog = el("details", undefined, "order-messages");
    const sms = debitSmsRecords(x, smsLog);
    const verify = el("div", undefined, "debit-verification");
    if (sms) verify.append(sms);
    else verify.append(el("span", "核验方式"), el("strong", x.verification));
    const amounts = x.net === 0 ? null : receiptAmounts(x);
    const papers = x.receipt_insight?.papers || [];
    const previewOnly = papers.some(p => p.preview) && !papers.some(p => p.kind === "store" && !p.preview);
    const sub = previewOnly ? "缺正式小票" : amounts?.gap ? amounts.label + " " + money(amounts.gap) :
      x.receipt_insight?.funding_issue ? "付款构成待核对" :
      amounts?.outside || amounts?.reviewed ? "组合支付 · 金额一致" :
      papers.length ? papers.length + " 张小票" : "";
    if (sub) status.append(el("small", sub));
    const toggle = el("button", undefined, "order-toggle");
    toggle.type = "button";
    toggle.setAttribute("aria-label", "展开或收起收银单 " + x.id);
    toggle.setAttribute("aria-expanded", "false");
    heading.append(order, card, verify, status, debitBalances(x), toggle);
    const meta = el("div", undefined, "debit-meta");
    meta.append(el("span", "扣前 " + money(x.before)), el("span", "核验：" + x.verification));
    if (x.parent) meta.append(el("span", "对应原单 " + x.parent));
    if (x.ticket?.store) {
      meta.append(el("span", "服务门店 " + x.ticket.store));
      if (x.ticket.payment_store) meta.append(el("span", "付款门店 " + x.ticket.payment_store));
      if (x.ticket.bill) meta.append(el("span", "结账单 " + x.ticket.bill));
      meta.append(el("span", "营业日 " + x.ticket.business_day));
    }
    lines.insertBefore(meta, lines.children[1]);
    row.append(heading);
    if (x.gift || x.external_paid) row.append(el("small", fundingText(x), "muted"));
    const panels = el("div", undefined, "debit-panels");
    const issue = x.net !== 0 && (x.receipt_issue || x.receipt_insight?.funding_issue);
    if (issue) row.append(el("p", issue, "attention"));
    if (amounts?.reviewed) row.append(el("small", "复核补记另收 " + money(amounts.reviewed), "muted"));
    if (x.receipt_review?.entry_notice) row.append(el("p", x.receipt_review.entry_notice, "attention"));
    if (x.net !== 0 && x.receipt_insight?.current && !issue) {
      const differences = (x.receipt_insight.fields || []).filter(f => f.status === "diff")
        .map(f => f.label + "（小票 " + f.ticket + "，原单 " + f.recorded + "）");
      if (differences.length) row.append(el("p", "请核对" + differences.join("、"), "attention"));
    }
    if (x.receipt_review) panels.append(receiptDetails(x.receipt_review));
    if (x.receipt_insight) panels.append(insightDetails(x, amounts));
    panels.append(lines);
    row.append(panels);
    if (x.refund_amount)
      row.append(el("p", "已退回卡内 " + money(x.refund_amount) + "，原扣款单保留。", "attention"));
    if (!x.parent && (x.refund_amount || x.supplements))
      row.append(el("strong", "原扣 " + money(x.amount) + " · 补扣 " + money(x.supplements) + " · 原单净扣 " + money(x.net)));
    if (x.changes?.length) {
      const movements = el("details");
      movements.append(el("summary", "本单补扣与退回 · " + x.changes.length + " 笔"));
      for (const change of x.changes) {
        const verb = change.supplement ? " 补扣单 " + change.supplement + " · 补扣 " : " 退回 ";
        movements.append(el("p", change.at.slice(0, 19).replace("T", " ") + verb + money(Math.abs(change.delta))));
      }
      row.append(movements);
    }
    if (x.parent && x.returned)
      row.append(el("small", "原补扣 " + money(x.amount) + " · 其中已退回 " + money(x.returned)));
    if (x.manual_source === "receipt") {
      const meta = x.manual_meta || {};
      const parts = [
        meta.bill_no ? "结账单号 " + meta.bill_no : "",
        meta.hand_tag ? "手牌 " + meta.hand_tag.replace(/[+,，]/g, "、") : "",
        meta.room ? "房间 " + meta.room : "",
        meta.technician ? "技师 " + meta.technician.replace(/\+/g, "/") : "",
        meta.payment_label ? "付款门店 " + meta.payment_label : "",
      ].filter(Boolean);
      lines.append(el("p", "原记录填写 · 经办 " + x.manual_operator + (parts.length ? "　" + parts.join("　") : "") +
        (meta.note ? "　备注：" + meta.note : "") + "　说明：" + x.manual_reason, "muted"));
    }
    if (JSON.stringify(x.items) !== JSON.stringify(x.effective_items)) {
      const effective = details("更正后项目", x.effective_items);
      effective.open = true;
      row.append(effective);
    }
    if (x.manual_id && x.manual_source !== "receipt")
      row.append(button("查看人工核验 " + x.manual_id, () => openTab("manual", x.manual_id)));
    if (x.last_request_id)
      row.append(
        button(
          x.pending_request_id
            ? "更正申请 " + x.pending_request_id + " 待审核"
            : "查看更正结果 " + x.last_request_id,
          () => openTab("requests", x.last_request_id),
        ),
      );
    const ticket = x.ticket || {};
    const bill = ticket.bill || x.receipt_insight?.papers?.find(p => p.kind === "store" && p.bill)?.bill;
    const cardPaper = x.receipt_insight?.papers?.find(p => p.kind === "card");
    const context = [ticket.store, bill && "结账单 " + bill,
      cardPaper?.card_paid != null && cardPaper.card_paid !== x.amount && "小票卡扣 " + money(cardPaper.card_paid),
      "经手 " + x.staff].filter(Boolean);
    lines.append(el("small", context.join("　"), "order-context"));
    if (smsLog.childElementCount) panels.append(smsLog);
    if (!x.parent && !x.pending_request_id && ui.user.role === "admin") {
      if (x.assignment) order.append(el("small", "接手人 " + x.assignment.username));
      panels.append(assignmentForm(x));
    }
    panels.append(actions);
    panels.id = "order-details-" + x.id;
    toggle.setAttribute("aria-controls", panels.id);
    const primary = panels.querySelector("details");
    panels.hidden = true;
    const updateExpanded = () => {
      const expanded = !!panels.querySelector(":scope > details[open]");
      if (panels.contains(document.activeElement) && !expanded) toggle.focus({preventScroll: true});
      panels.hidden = !expanded;
      toggle.setAttribute("aria-expanded", String(expanded));
    };
    panels.addEventListener("toggle", updateExpanded, true);
    heading.addEventListener("click", event => {
      if (!toggle.contains(event.target) && event.target.closest("button,a,details,summary")) return;
      if (!toggle.contains(event.target) && window.getSelection()?.toString()) return;
      const open = panels.querySelector(":scope > details[open]");
      if (open) open.open = false;
      else primary.open = true;
      updateExpanded();
    });
    for (const panel of panels.querySelectorAll(":scope > details"))
      panel.name = "order-panel-" + x.id;
    if (!x.pending_request_id && !x.parent && x.can_request_change)
      actions.append(
        button(
          "申请更正",
          () => {
            startChange(x);
          },
          "quiet request-change",
        ),
      );
    box.append(row);
    ui.historyBefore = x.id;
  }
  $("history-more").hidden = !r.more;
}
function projectComparison(request) {
  const pair = el("div", undefined, "project-comparison");
  pair.append(
    details("申请前生效项目", request.previous_items, request.status === "pending"),
    details("申请项目", request.proposed, request.status === "pending"),
  );
  return pair;
}
function assignmentForm(receipt, recovery = false) {
  const label = recovery && receipt.assignment ? "接手人 " + receipt.assignment.username + " · 重新指派" :
    recovery ? "变更换绑受理人" : receipt.assignment ? "重新指派" : "指派接手";
  const form = el("details"), heading = el("summary", label);
  const select = el("select"), reason = el("input"), feedback = el("p");
  select.setAttribute("aria-label", "接手收银员");
  reason.setAttribute("aria-label", "指派原因");
  reason.placeholder = "指派原因，例如原经手人已离岗";
  reason.maxLength = 240;
  const save = button("确认指派", async () => {
    if (locked() || !select.value) return;
    ui.submitting = true;
    try {
      const data = { cashier_id: Number(select.value), expected: recovery ? receipt.recovery_cashier : receipt.assignment?.cashier_id || 0, reason: reason.value.trim() };
      if (recovery) {
        await api("claims/transfer", { ...data, id: receipt.id });
        await loadClaims();
      } else {
        await api("assign", { ...data, debit_id: receipt.id });
        await historyPage(false);
      }
      notify("已指派给所选收银员。");
    } catch (err) { feedback.textContent = err.message; }
    finally { ui.submitting = false; }
  }, "soft");
  form.append(heading, select, reason, save, feedback);
  form.addEventListener("toggle", async () => {
    if (!form.open || select.options.length) return;
    try {
      const result = await api("cashiers");
      select.add(new Option("选择在职收银员", ""));
      for (const employee of result.items)
        if (recovery || employee.username !== receipt.staff) select.add(new Option(employee.username, employee.id));
    } catch (err) { feedback.textContent = err.message; }
  });
  return form;
}
function startChange(receipt) {
  ui.correction = receipt;
  ui.changeKey = crypto.randomUUID();
  ui.changeLines = new Map(
    receipt.effective_items.map((l) => [lineKey(l), storedSelection(l)]),
  );
  $("history").hidden = true;
  $("correction").hidden = false;
  $("correction-title").textContent = "更正收银单 " + receipt.id;
  $("change-origin").textContent =
    "卡尾号 " +
    receipt.tail +
    "　·　已扣合计 " +
    money(receipt.effective_items.reduce((sum, line) => sum + line.subtotal, 0));
  $("change-reason").value = "";
  inlineStatus("change-status");
  const select = $("change-add-sku");
  select.replaceChildren(new Option("选择要补录的项目", ""));
  for (const s of ui.menu)
    select.add(new Option(s.sku === customSku ? s.name : s.name + " · " + s.minutes + "分钟　" + money(s.price), s.sku));
  drawChange();
  $("correction").scrollIntoView({ block: "start" });
}
function adjustChange(key, field, step) {
  if (locked()) return;
  const state = { ...(ui.changeLines.get(key) || { sku: key, qty: 0, extra: 0 }) };
  const next = Math.min(99, Math.max(0, state[field] + step));
  if (field === "qty" && next !== state.qty) { delete state.named_qty; delete state.selected_qty; }
  state[field] = next;
  if (state.qty) ui.changeLines.set(key, state);
  else ui.changeLines.delete(key);
  drawChange();
}
function proposedLines() {
  return Array.from(ui.changeLines.values());
}
function drawChange() {
  if (!ui.correction) return;
  const lines = proposedLines(),
    total = totalOf(lines),
    delta = total - ui.correction.effective_items.reduce((sum, line) => sum + line.subtotal, 0);
  const box = $("change-menu"),
    focus = document.activeElement?.dataset.control;
  box.replaceChildren(
    ...lines.map((l) =>
      editableLine(
        ui.menu.find((s) => s.sku === l.sku),
        l,
        adjustChange,
        true,
      ),
    ),
  );
  if (!lines.length) box.append(el("p", "已移除全部项目。可作为整单误记提交管理员核查。", "muted"));
  const next = Array.from(box.querySelectorAll("[data-control]")).find(
    (b) => b.dataset.control === focus,
  );
  if (next && !next.disabled) next.focus({ preventScroll: true });
  $("change-totals").replaceChildren(
    el("strong", "更正后合计 " + money(total)),
    el(
      "span",
      delta > 0
        ? "需补扣 " + money(delta)
        : delta < 0
          ? "比已扣少 " + money(-delta) + "，批准后差额退回卡内"
          : "金额不变",
    ),
  );
  $("send-change").disabled =
    !changedItems() || $("change-reason").value.trim().length < 2 || ui.submitting;
}
const stateText = {
  pending: "待处理",
  approved: "已批准",
  rejected: "已驳回",
  recorded: "已登记核查结果",
  withdrawn: "已撤回",
};
async function requestsPage(append, target = null) {
  const seq = target ? ui.requestsSeq : ++ui.requestsSeq,
    qp = new URLSearchParams();
  $("pending-only").setAttribute("aria-pressed", String(ui.pendingOnly));
  $("all-requests").setAttribute("aria-pressed", String(!ui.pendingOnly));
  if (ui.pendingOnly) qp.set("pending", "1");
  if (append) qp.set("before", ui.requestBefore);
  if (target) qp.set("id", target.dataset.requestId);
  else if (ui.focusId) qp.set("id", ui.focusId);
  const box = $("request-rows");
  const r = target
    ? await api("requests?" + qp)
    : await readList("request", "requests?" + qp, append, () => seq === ui.requestsSeq);
  if (!r || seq !== ui.requestsSeq || (target && !target.isConnected)) return;
  if (!target && !append) {
    const list = $("assigned-receipts");
    list.replaceChildren();
    if (r.assigned?.length) list.append(el("h2", "指派给我的原单"));
    for (const item of r.assigned || [])
      list.append(button("办理原单 " + item.debit_id + " · " + item.reason, () => openTab("history", item.debit_id), "soft"));
  }
  if (target && !r.items.length) {
    target.remove();
    if (box.querySelector("article")) return;
    if (!$("request-more").hidden) return requestsPage(true);
  }
  if (!r.items.length && !box.querySelector("article"))
    box.append(el("p", ui.pendingOnly ? "没有待处理的申请。" : "暂无更正申请", "muted"));
  for (const x of r.items) {
    const row = el("article", undefined, "record"),
      delta = x.proposed_total - x.previous_total;
    row.dataset.requestId = x.id;
    row.append(
      el("strong", "申请 " + x.id + " · " + stateText[x.status]),
      el(
        "small",
        "原单 " +
          x.debit_id +
          "　" +
          x.username +
          "　" +
          x.created.slice(0, 16).replace("T", " ") +
          "　卡尾号 " +
          x.tail,
      ),
      el("div", "申请原因　" + x.reason),
      el("div", (x.gift_note ? "原单已付 " : "已扣 ") + money(x.previous_total) + "　申请更正为 " + money(x.proposed_total)),
      el(
        "strong",
        delta > 0
          ? "补扣差额 " + money(delta)
          : delta < 0
            ? "申请金额减少 " + money(-delta)
            : "金额不变",
        "change-delta",
      ),
      projectComparison(x),
      button("查看原单 " + x.debit_id, () => openTab("history", x.debit_id), "quiet"),
    );
    if (x.note) row.append(el("div", "处理意见　" + x.note));
    if (x.decided)
      row.append(
        el(
          "small",
          "处理人 " +
            x.reviewer_name +
            "　" +
            x.decided.slice(0, 16).replace("T", " ") +
            (x.extra_debit ? "　补扣单 " + x.extra_debit : ""),
        ),
      );
    if (x.extra_debit)
      row.append(button("查看补扣记录 " + x.extra_debit, () => openTab("history", x.extra_debit)));
    if (ui.user.role === "cashier" && x.status === "pending") {
      row.append(
        el("p", "等待管理员审核。", "muted"),
        button(
          "撤回更正申请",
          async () => {
            if (locked() || !window.confirm("撤回这份待审核的更正申请？原扣款记录将保留。")) return;
            ui.submitting = true;
            try {
              await api("requests/withdraw", { id: x.id });
              refreshCounts();
              notify("更正申请 " + x.id + " 已撤回。");
            } finally {
              ui.submitting = false;
              await requestsPage(false, row);
            }
          },
          "quiet",
        ),
      );
    }
    if (ui.user.role === "admin" && x.status === "pending") {
      const label = el("label", "审核意见", "review-note"),
        note = el("textarea");
      note.maxLength = 240;
      label.append(note);
      row.append(label);
      const act = el("div", undefined, "actions");
      const feedback = el("p", undefined, "review-feedback");
      feedback.setAttribute("role", "status");
      let challenge = "";
      const code = el("input");
      const informed = el("input");
      if (delta > 0 && x.gift_note) {
        informed.type = "checkbox";
        const label = el("label", undefined, "manual-check");
        label.append(informed, "本卡赠送金 · 店长知悉本次补扣");
        row.append(label);
      }
      if (delta > 0 && !x.sms_ready && !x.pin_ready)
        row.append(
          el(
            "p",
            "本卡还没有可用的消费凭据。可先办理会员认领，再刷新申请，也可登记核查结果或驳回。",
            "attention",
          ),
        );
      if (delta > 0 && x.sms_ready) {
        const codeLabel = el("label", "补扣短信验证码");
        code.type = "text";
        code.inputMode = "numeric";
        code.autocomplete = "one-time-code";
        code.maxLength = 6;
        code.placeholder = "请顾客本人输入六位验证码";
        codeLabel.append(code);
        const send = el("button", "发送补扣验证码", "soft");
        send.type = "button";
        send.addEventListener("click", async () => {
          if (locked()) return;
          ui.submitting = true;
          send.disabled = true;
          try {
            const result = await api("review-code", { id: x.id, ...(x.gift_note ? { manager_informed: informed.checked } : {}) });
            challenge = result.challenge;
            code.dataset.expires = String(Date.now() + result.ttl * 1000);
            code.value = "";
            feedback.textContent =
              "本次补扣 " +
              money(result.amount) +
              "，余额从 " +
              money(result.before) +
              " 到 " +
              money(result.after) +
              "。验证码已发至尾号 " +
              result.phone_tail +
              "，5 分钟内有效。";
            code.focus();
            const end = Date.now() + result.resend_after * 1000;
            const tick = () => {
              if (!send.isConnected) return;
              const seconds = Math.max(0, Math.ceil((end - Date.now()) / 1000));
              send.disabled = seconds > 0;
              send.textContent = seconds ? "重新发送（" + seconds + " 秒）" : "重新发送验证码";
              if (seconds) setTimeout(tick, 1000);
            };
            tick();
          } catch (err) {
            feedback.textContent = err.message;
            send.disabled = false;
          } finally {
            ui.submitting = false;
          }
        });
        row.append(send, codeLabel);
      }
      if (delta > 0 && x.pin_ready) {
        const pinLabel = el("label", "顾客本人确认补扣 " + money(delta) + "，请输入消费密码");
        code.type = "password";
        code.inputMode = "numeric";
        code.autocomplete = "off";
        code.maxLength = 6;
        pinLabel.append(code);
        row.append(pinLabel);
      }
      const decide = (decision) => async () => {
        if (locked()) return;
        if (note.value.trim().length < 2) {
          feedback.textContent = "请填写审核意见（至少两个字）。";
          note.focus();
          return;
        }
        if (
          decision === "approve" &&
          delta > 0 &&
          ((!x.pin_ready && (!challenge || Number(code.dataset.expires) <= Date.now())) ||
            !/^[0-9]{6}$/.test(code.value))
        ) {
          feedback.textContent = x.pin_ready ? "请顾客本人输入六位消费密码。" : "请先获取并填写本次补扣的六位验证码。";
          code.focus();
          return;
        }
        const payload = { id: x.id, decision, note: note.value.trim() };
        if (x.gift_note && decision === "approve" && delta > 0) payload.manager_informed = informed.checked;
        if (decision === "approve" && delta > 0)
          Object.assign(payload, x.pin_ready ? { pin: code.value } : { challenge, code: code.value });
        if (x.pin_ready) code.value = "";
        ui.submitting = true;
        try {
          await api("review", payload);
          refreshCounts();
        } catch (err) {
          feedback.textContent = err.message;
          if (err.status === 422) {
            code.value = "";
            if (err.code === "SMS_UNUSABLE") {
              challenge = "";
              delete code.dataset.expires;
            }
            code.focus();
          }
          if (!err.status || err.status >= 500) {
            act.inert = true;
            feedback.textContent = "审核结果待确认，请重新核对申请状态。";
          }
          if (!err.status || err.status >= 500 || err.status === 409)
            feedback.append(button("重新核对申请状态", () => requestsPage(false, row)));
          return;
        } finally {
          ui.submitting = false;
        }
        act.inert = true;
        try {
          await requestsPage(false, row);
        } catch (err) {
          feedback.textContent = "处理已提交，最新状态暂未加载。";
          feedback.append(button("重新核对申请状态", () => requestsPage(false, row)));
          return;
        }
        notify(
          "申请 " +
            x.id +
            " 已处理" +
            (decision === "approve" && delta > 0 ? "，已补扣 " + money(delta) : decision === "approve" && delta < 0 ? "，已退回 " + money(-delta) : "") +
            "。",
        );
        $("notice").append(button("查看处理结果", () => openTab("requests", x.id)));
      };
      if (delta === 0 || delta < 0 || (delta > 0 && (x.sms_ready || x.pin_ready)))
        act.append(
          button(
            delta > 0 ? "批准并补扣 " + money(delta) : delta < 0 ? "批准并退回 " + money(-delta) : "批准更正",
            decide("approve"),
            "primary",
          ),
        );
      act.append(
        button("登记核查结果", decide("record")),
        button("驳回", decide("reject"), "quiet"),
      );
      row.append(feedback, act);
    }
    if (target) target.replaceWith(row);
    else {
      box.append(row);
      ui.requestBefore = x.id;
    }
  }
  if (!target) $("request-more").hidden = !r.more;
}
async function signIn(user) {
  ui.user = user;
  ui.csrf = user.csrf;
  try {
    ui.menu = (await api("catalog")).items;
  } catch (err) {
    if (ui.user === user) {
      $("retry-session").hidden = false;
      inlineStatus("login-status", "账号已登录，项目暂未加载。请重新加载工作台。");
    }
    return;
  }
  if (ui.user !== user) return;
  $("retry-session").hidden = true;
  $("login-screen").hidden = true;
  $("workspace").hidden = false;
  $("account").hidden = false;
  $("account-name").textContent =
    user.username + " · " + (user.role === "admin" ? "管理员" : "收银员");
  $("tab-sale").querySelector("span").textContent = user.role === "admin" ? "查会员" : "收银";
  try { ui.recent = JSON.parse(localStorage.getItem("card-recent:" + user.username) || "[]").slice(0, 6); }
  catch { ui.recent = []; }
  $("tab-overview").hidden = user.role !== "admin";
  $("tab-manual").hidden = user.role !== "admin";
  $("tab-requests").hidden = user.role !== "admin";
  resetSale();
  const cashier = user.role === "cashier";
  $("request-filters").hidden = false;
  $("manual-start").hidden = !cashier;
  $("request-start").hidden = !cashier;
  $("history-claims").hidden = !cashier;
  $("history-requests").hidden = !cashier;
  $("manual-guide").textContent = cashier
    ? "首次认领后，顾客可用本人短信或消费密码确认每笔消费。"
    : "核对有疑问的认领并填写处理意见。认领本身不会扣款。";
  $("request-guide").textContent = cashier
    ? "从本人经手的扣款记录发起更正，可在这里跟进处理结果。"
    : "逐单核对项目和差额。补扣须由顾客本人确认。";
  ui.manualPending = false;
  ui.claimsPending = !cashier;
  ui.pendingOnly = !cashier;
  await openTab(user.role === "admin" ? "overview" : "sale");
  if (pending()) {
    if (user.role === "admin") await openTab("sale");
    const p = pending();
    if (p) {
      $("pending-banner").hidden = false;
      inlineStatus("pending-message", "上笔卡尾号 " + p.tail + " 的扣款结果待确认。");
      let r;
      try {
        r = await api("my-receipt/" + p.key);
      } catch (err) {
        if (ui.user === user) inlineStatus("pending-message", err.message + " 请查询上笔结果。");
        return;
      }
      if (ui.user !== user) return;
      if (finishPending(pendingKey(), p, r)) return;
      if (p.manual) return;
      if (p.selection?.startsWith("ref:")) await selectMember(p.selection, ++ui.lookupSeq);
      else if (p.selection) {
        $("card-no").value = p.selection;
        await searchCards();
      } else notify("上一笔扣款结果待确认，请先查询卡尾号 " + p.tail + "。");
    }
  }
}
on("login", "submit", async () => {
  const submit = $("login").querySelector("button[type=submit]");
  if (submit.disabled) return;
  submit.disabled = true;
  submit.textContent = "登录中…";
  inlineStatus("login-status");
  try {
    const user = await api("login", {
      username: $("username").value.trim(),
      password: $("password").value,
    });
    sessionChannel?.postMessage("changed");
    $("password").value = "";
    concealPasswords();
    await signIn(user);
  } catch (err) {
    inlineStatus("login-status", err.message);
    $("password").focus();
    $("password").select();
  } finally {
    submit.disabled = false;
    submit.textContent = "登录";
  }
});
on("logout", "click", async () => {
  if (locked() || (hasDraft() && !window.confirm("退出会清除尚未提交的内容，确定退出？"))) return;
  await api("logout", {});
  sessionChannel?.postMessage("changed");
  signedOut();
});
on("show-password", "click", () => {
  if (locked() || !$("password-panel").hidden) return;
  ui.passwordReturn = ui.correction ? "correction" : ui.tab;
  $(ui.passwordReturn).hidden = true;
  $("workspace-nav").hidden = true;
  inlineStatus("password-status");
  $("password-panel").hidden = false;
  $("old-pass").focus();
});
on("cancel-password", "click", () => {
  if (locked()) return;
  $("password-form").reset();
  concealPasswords();
  $("password-panel").hidden = true;
  $("workspace-nav").hidden = false;
  $(ui.passwordReturn || ui.tab).hidden = false;
  $("show-password").focus();
});
on("password-form", "submit", async () => {
  const submit = $("password-form").querySelector("button[type=submit]");
  if (submit.disabled || locked()) return;
  if ($("new-pass").value !== $("confirm-pass").value) {
    inlineStatus("password-status", "两次新密码不一致，请重新输入。");
    $("confirm-pass").focus();
    return;
  }
  if (hasDraft() && !window.confirm("改密后需要重新登录，尚未提交的内容会清除。确定保存？")) return;
  ui.submitting = true;
  submit.disabled = true;
  try {
    await api("password", { current: $("old-pass").value, new: $("new-pass").value });
  } catch (err) {
    inlineStatus("password-status", err.message);
    return;
  } finally {
    ui.submitting = false;
    submit.disabled = false;
  }
  signedOut();
  notify("已修改密码，请重新登录");
  sessionChannel?.postMessage("changed");
  $("username").focus();
});
for (const b of document.querySelectorAll(".password-toggle")) {
  b.addEventListener("click", () => {
    const field = $(b.dataset.field),
      reveal = field.type === "password";
    field.type = reveal ? "text" : "password";
    b.textContent = reveal ? "隐藏" : "显示";
    b.setAttribute("aria-pressed", String(reveal));
    b.setAttribute(
      "aria-label",
      b.textContent + (b.dataset.field === "password" ? "登录密码" : "新密码"),
    );
  });
}
on("lookup", "submit", () => searchCards());
on("start-sale", "click", startSale);
on("view-profile", "click", () => refreshProfile());
on("refresh-member", "click", () => refreshProfile());
on("recheck-phone", "click", () => refreshProfile(true));
on("more-member-receipts", "click", moreMemberReceipts);
on("profile-recover", "click", recoverReceipt);
for (const id of ["profile-close", "close-order", "pending-close"]) on(id, "click", closePending);
on("pending-recover", "click", recoverReceipt);
$("card-no").addEventListener("input", () => {
  clearTimeout(ui.lookupTimer);
  ui.lookupSeq++;
  $("matches").replaceChildren();
  $("receipt").replaceChildren();
  notify();
  if (/^(?:[0-9]{4}|[0-9]{11})$/.test($("card-no").value.trim()))
    ui.lookupTimer = setTimeout(() => searchCards(true).catch((err) => notify(err.message)), 400);
});
on("switch-card", "click", async () => {
  if (locked()) return;
  if (pending()) {
    await recoverReceipt();
    if (pending()) notify("请先核对上一笔扣款结果，或结束未入账单，再返回查会员。");
    return;
  }
  if ((ui.cart.size || claimDirty) && !window.confirm("返回查会员会清空当前会员的未提交内容。确定返回？")) return;
  resetSale(true);
  $("lookup").scrollIntoView({ block: "nearest" });
});
for (const tab of document.querySelectorAll("button[data-group]")) {
  tab.addEventListener("click", () => {
    ui.group = tab.dataset.group;
    drawMenu();
  });
}
on("mobile-cart", "click", () => menuView("checkout"));
on("back-menu", "click", () => menuView("menu"));
for (const id of ["gift-informed", "gift-other"])
  on(id, "change", () => {
    if (!canEditCart()) return;
    resetProof();
    drawBasket();
  });
on("send-code", "click", sendSaleCode);
on("checkout-upload-receipt", "click", () => {
  if (!ui.member || !ui.cart.size) return;
  ui.order = ui.order || crypto.randomUUID();
  pickReceipt(ui.order);
});
on("admin-manual-open", "click", () => {
  moveTicket(true);
  if (!$("admin-manual").open) $("admin-manual").showModal();
  $("admin-evidence-ref").focus();
});
$("admin-manual").addEventListener("close", () => moveTicket(false));
$("admin-receipt-file").addEventListener("change", () => {
  dismissRetake();
  ui.scanned = null;
  $("admin-receipt-scan").disabled = false;
  inlineStatus("admin-scan-status");
  if ($("admin-receipt-file").files.length) scanReceipt();
});
$("ticket-fields").addEventListener("input", (event) => {
  if (event.target.id !== "ticket-total") {
    ui.paid = 0;
    inlineStatus("ticket-status");
  }
  $("difference-confirm").checked = false;
  if (event.target.id === "ticket-store" && ui.user) {
    try { localStorage.setItem("card-store:" + ui.user.username, event.target.value.trim()); } catch {}
  }
  if (ui.quote || ui.challenge) {
    expireProof("票面信息已变，请重新确认。");
    ui.quote = null;
    updatePayment();
  }
});
on("ticket-check", "click", async () => {
  const ticket = {store: $("ticket-store").value.trim(), number: $("admin-evidence-ref").value.trim(), day: $("ticket-day").value};
  if (!ticket.store || !ticket.number) return inlineStatus("ticket-status", "请先填写服务门店和单号。");
  const rev = ui.revision;
  try {
    const data = await api("ticket-status", {ticket});
    if (rev !== ui.revision || ticket.number !== $("admin-evidence-ref").value.trim() ||
        ticket.store !== $("ticket-store").value.trim() || ticket.day !== $("ticket-day").value) return;
    ui.paid = data.paid;
    if (data.total) $("ticket-total").value = (data.total / 100).toFixed(2);
    if (ui.quote) { expireProof("分扣信息已更新，请重新确认。"); ui.quote = null; updatePayment(); }
    inlineStatus("ticket-status", data.total ? "已结 " + money(data.paid) + " · 待结 " + money(data.total - data.paid) :
      "尚未登记。首次分扣请填写整票实收，本单只选本次结算的项目。");
    const status = $("ticket-status");
    if (data.outside) status.append("（含另收 " + money(data.outside) + "）");
    if (data.total && data.paid === data.total) status.append(" · 整票已结清，请勿重复收银。");
    for (const id of data.receipts || []) {
      const link = receiptPrintLink(id);
      link.textContent = "查看原回执 " + id;
      status.append(" ", link);
    }
  } catch (err) { if (rev === ui.revision) inlineStatus("ticket-status", err.message); }
});
on("admin-manual-close", "click", () => $("admin-manual").close());
$("admin-manual").addEventListener("click", (event) => {
  if (event.target === $("admin-manual")) $("admin-manual").close();
});
on("admin-manual-submit", "click", submitAdminManual);
on("admin-receipt-scan", "click", scanReceipt);
$("sms-code").addEventListener("input", updatePayment);
on("confirmation", "submit", debit);
on("recover", "click", recoverReceipt);
workspaceTabs.forEach((id) =>
  on("tab-" + id, "click", () => openTab(id)),
);
on("overview-refresh", "click", loadOverview);
on("overview-sale", "click", () => openTab("sale"));
on("overview-history", "click", () => openTab("history"));
on("overview-claims", "click", () => openTab("manual"));
on("overview-requests", "click", () => openTab("requests"));
on("history-jump", "click", () => {
  $("history-rows").focus({preventScroll: true});
  $("history-rows").scrollIntoView({block: "start"});
});
on("history-claims", "click", () => openTab("manual"));
on("history-requests", "click", () => openTab("requests"));
on("history-search", "submit", () => {
  ui.focusId = null;
  setReceiptFilter("");
  ui.historyQuery = $("history-query").value.trim();
  return historyPage(false);
});
function setReceiptFilter(value) {
  ui.receiptFilter = value;
  $("history-pending-receipt").setAttribute("aria-pressed", String(value === "pending"));
  $("history-unreviewed").setAttribute("aria-pressed", String(value === "unreviewed"));
}
for (const [id, filter] of [["history-pending-receipt", "pending"], ["history-unreviewed", "unreviewed"]])
  on(id, "click", () => {
    ui.focusId = null;
    setReceiptFilter(ui.receiptFilter === filter ? "" : filter);
    return historyPage(false);
  });
for (const [id, key] of [["history-range", "historyRange"], ["history-source", "historySource"], ["history-store", "historyStore"]])
  on(id, "change", () => {
    ui[key] = $(id).value;
    ui.focusId = null;
    return historyPage(false);
  });
$("history-staff").addEventListener("change", () => {
  ui.historyStaff = $("history-staff").value.trim();
  ui.focusId = null;
  historyPage(false);
});
on("history-reset", "click", () => {
  ui.focusId = null;
  $("history-query").value = "";
  ui.historyQuery = "";
  setReceiptFilter("");
  ui.historyRange = "";
  ui.historySource = "";
  ui.historyStore = "";
  ui.historyStaff = "";
  $("history-range").value = "";
  $("history-source").value = "";
  $("history-store").value = "";
  $("history-staff").value = "";
  $("history-reset").hidden = true;
  $("history-query").focus();
  return historyPage(false);
});
on("history-more", "click", () => historyPage(true));
on("recent-all", "click", () => openTab("history"));
on("request-start", "click", () => openTab("history"));
on("request-refresh", "click", () => {
  if (!locked() && (!reviewDraft() || window.confirm("刷新会清除未提交的意见，继续？")))
    return requestsPage(false);
});
on("history-retry", "click", () => historyPage($("history-retry").dataset.append === "true"));
on("request-more", "click", () => requestsPage(true));
on("request-retry", "click", () => requestsPage($("request-retry").dataset.append === "true"));
for (const id of ["pending-only", "all-requests"])
  on(id, "click", () => {
    if (locked() || (!ui.focusId && ui.pendingOnly === (id === "pending-only"))) return;
    if (reviewDraft() && !window.confirm("切换列表会清除未提交的审核内容，确定切换？")) return;
    ui.pendingOnly = id === "pending-only";
    ui.focusId = null;
    return requestsPage(false);
  });
on("cancel-change", "click", () => openTab("history"));
$("custom-description").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.isComposing) {
    event.preventDefault();
    $("custom-amount").focus();
  }
});
on("custom-project", "click", () => openCustomAmount(false));
on("custom-cancel", "click", () => $("custom-dialog").close());
on("change-add", "click", () => {
  const select = $("change-add-sku");
  if (!select.value) {
    select.focus();
    return;
  }
  if (select.value === customSku) openCustomAmount(true);
  else adjustChange(select.value, "qty", 1);
  select.value = "";
});
$("change-reason").addEventListener("input", () => {
  $("send-change").disabled =
    !changedItems() || $("change-reason").value.trim().length < 2 || ui.submitting;
});
on("send-change", "click", async () => {
  if (!ui.correction || locked() || $("send-change").disabled) return;
  ui.submitting = true;
  $("send-change").disabled = true;
  let result;
  try {
    result = await api("requests", {
      key: ui.changeKey,
      debit_id: ui.correction.id,
      base_revision: ui.correction.revision,
      reason: $("change-reason").value,
      items: proposedLines(),
    });
  } catch (err) {
    inlineStatus(
      "change-status",
      err.message + (!err.status || err.status >= 500 ? " 请到更正申请核对提交结果。" : ""),
    );
    if (!err.status || err.status >= 500 || err.status === 409) {
      const id = ui.correction?.id;
      if (id) $("change-status").append(button("查看原单及申请状态", () => openTab("history", id)));
    }
    $("send-change").disabled = false;
    return;
  } finally {
    ui.submitting = false;
  }
  ui.correction = null;
  await openTab("requests", result.id);
  notify("更正申请 " + result.id + " · " + stateText[result.status]);
});
async function restoreSession() {
  $("retry-session").disabled = true;
  try {
    await signIn(await api("session"));
  } catch (err) {
    if (err.status === 401) $("username").focus({ preventScroll: true });
    else {
      inlineStatus("login-status", err.message);
      $("retry-session").hidden = false;
    }
  } finally {
    $("retry-session").disabled = false;
  }
}
on("retry-session", "click", restoreSession);
document.addEventListener("DOMContentLoaded", restoreSession, { once: true });
