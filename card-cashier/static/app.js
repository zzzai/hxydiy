"use strict";
const $ = (id) => document.getElementById(id);
const money = (n) => "¥" + (n / 100).toFixed(2);
const ui = {
  user: null,
  csrf: "",
  menu: [],
  member: null,
  number: "",
  quote: null,
  order: "",
  challenge: "",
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
  historySeq: 0,
  requestsSeq: 0,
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
  const opts = {
    credentials: "same-origin",
    cache: "no-store",
    headers: { Accept: "application/json" },
  };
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
    throw new Error("网络中断，请恢复连接后重试。待确认的扣款会使用同一单号。");
  }
  const result = await response.json().catch(() => ({ error: "暂时无法确认结果，请稍后重试" }));
  if (!response.ok || result.error) {
    if (response.status === 401 && path !== "login") signedOut();
    const err = new Error(result.error || "请求失败");
    err.status = response.status;
    throw err;
  }
  return result;
}
function signedOut() {
  ui.user = null;
  resetSale();
  ui.csrf = "";
  ui.correction = null;
  ui.changeLines.clear();
  ui.menu = [];
  ui.sending = false;
  ui.busy = false;
  ui.historySeq++;
  ui.requestsSeq++;
  ui.historyQuery = "";
  for (const id of ["account", "workspace", "correction", "password-panel"]) $(id).hidden = true;
  for (const id of ["history-rows", "request-rows", "change-menu", "receipt"])
    $(id).replaceChildren();
  $("password-form").reset();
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
function pending() {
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
function lineText(l) {
  return (
    l.name + " " + l.minutes + "分钟 × " + l.qty + (l.extra ? "，加钟 " + l.extra + " 次" : "")
  );
}
function cartLines() {
  return ui.menu
    .filter((s) => ui.cart.has(s.sku))
    .map((s) => ({ sku: s.sku, ...ui.cart.get(s.sku) }));
}
function totalOf(lines) {
  return lines.reduce((sum, line) => {
    const service = ui.menu.find((s) => s.sku === line.sku);
    return sum + line.qty * service.price + line.extra * service.extra_price;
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
  $("sms-code").value = "";
  $("confirmation").hidden = true;
  $("recover").hidden = true;
  saleStatus();
}
function resetSale(focus = false) {
  clearTimeout(ui.lookupTimer);
  clearInterval(ui.tick);
  ui.lookupSeq++;
  ui.member = null;
  ui.number = "";
  ui.resendAt = 0;
  ui.cart.clear();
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
  if (focus) $("card-no").focus({ preventScroll: true });
}
function showMember() {
  const c = ui.member,
    box = $("member");
  const heading = el("div", undefined, "member-identity");
  const identifiers = el("div", undefined, "member-identifiers");
  identifiers.append(
    el("small", "卡尾号 " + c.tail),
    el("small", "手机尾号 " + (c.phone_tail || "未登记")),
  );
  heading.append(el("strong", c.name || c.holder), identifiers);
  const amount = el("div", undefined, "member-balance");
  amount.append(el("span", "本店可扣余额"), el("strong", money(c.balance)));
  box.replaceChildren(heading, amount);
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
function showProfile() {
  const c = ui.member;
  $("sale-layout").hidden = true;
  $("view-profile").hidden = true;
  $("member-profile").hidden = false;
  $("start-sale").hidden = ui.user.role !== "cashier" || Boolean(c.checkout_blocked);
  $("start-sale").textContent = ui.cart.size ? "继续本单收银" : "为该会员收银";
  const unresolved = Boolean(pending());
  $("profile-recover").hidden = !unresolved;
  inlineStatus(
    "profile-status",
    [c.checkout_blocked, unresolved ? "上一笔收银结果待确认，请先核对。" : ""]
      .filter(Boolean)
      .join(" "),
  );
  const groups = $("profile-fields");
  groups.replaceChildren(
    profileGroup("本店账本", [
      ["主卡类型", "尊享主卡"],
      ["转入本金", money(c.opening)],
      ["本店已扣", money(c.spent)],
      ["扣款笔数", String(c.debit_count)],
      ["短信验证", c.sms_ready ? "可发送至尾号 " + c.phone_tail : "待核实完整手机号"],
    ]),
  );
  if (c.groups.length) {
    groups.append(
      el(
        "p",
        "以下为原店转出时的资料。赠送金不计入本店可扣余额，消费按项目原价结算。",
        "profile-note",
      ),
    );
    for (const group of c.groups) groups.append(profileGroup(group.title, group.fields));
  } else {
    groups.append(el("p", "原店会员资料尚未导入。", "attention"));
  }
  drawMemberReceipts(c.history);
  $("profile-title").focus({ preventScroll: true });
  $("selected-card").scrollIntoView({ block: "nearest" });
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
    if (effective !== original) row.append(el("span", "更正后项目：" + effective));
    row.append(el("small", "扣后余额 " + money(r.after)));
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
    ui.member.checkout_blocked ||
    ui.sending ||
    ui.busy
  )
    return;
  $("member-profile").hidden = true;
  $("view-profile").hidden = false;
  $("sale-layout").hidden = false;
  menuView("menu");
  drawMenu();
  drawBasket();
  $("menu-panel").querySelector("button").focus({ preventScroll: true });
}
function updateMenu() {
  for (const choice of $("sale-menu").querySelectorAll("button[data-sku]")) {
    const qty = ui.cart.get(choice.dataset.sku)?.qty || 0;
    choice.classList.toggle("chosen", qty > 0);
    choice.lastChild.textContent = qty ? "已选 " + qty : "＋";
  }
}
function drawMenu() {
  const box = $("sale-menu");
  box.replaceChildren();
  for (const tab of document.querySelectorAll("button[data-group]"))
    tab.setAttribute("aria-pressed", String(tab.dataset.group === ui.group));
  for (const group of ["main", "small"]) {
    if (ui.group !== "all" && group !== ui.group) continue;
    box.append(el("h3", group === "main" ? "主项" : "小项"));
    const grid = el("div", undefined, "service-grid");
    for (const s of ui.menu.filter((item) => Boolean(item.extra_price) === (group === "main"))) {
      const pick = el("button", undefined, "service-pick");
      pick.type = "button";
      pick.dataset.sku = s.sku;
      pick.setAttribute("aria-label", "添加" + s.name + s.minutes + "分钟");
      pick.append(
        el("strong", s.name),
        el("small", s.minutes + " 分钟"),
        el("span", money(s.price), "unit-price"),
        el("span", "＋", "pick-mark"),
      );
      pick.addEventListener("click", () => changeLine(s.sku, "qty", 1));
      grid.append(pick);
    }
    box.append(grid);
  }
  updateMenu();
}
function changeLine(sku, field, step) {
  if (ui.busy || ui.sending) return;
  if (pending()) {
    saleStatus("请先确认上一笔扣款结果。");
    $("recover").hidden = false;
    return;
  }
  const data = { ...(ui.cart.get(sku) || { qty: 0, extra: 0 }) };
  const next = data[field] + step;
  if (next < 0 || next > 99) return;
  data[field] = next;
  if (data.qty) ui.cart.set(sku, data);
  else ui.cart.delete(sku);
  const hadCode = Boolean(ui.challenge);
  resetProof();
  updateMenu();
  drawBasket();
  if (hadCode) saleStatus("消费项目已变更，请重新获取本单验证码。");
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
function editableLine(s, l, adjust) {
  const row = el("div", undefined, "cart-row");
  const head = el("div", undefined, "stat");
  head.append(
    el("strong", s.name + " · " + s.minutes + "分钟"),
    el("b", money(s.price * l.qty + s.extra_price * l.extra)),
  );
  const quantity = el("div", undefined, "cart-control");
  quantity.append(el("small", "份数"), stepper(s, "qty", l.qty, adjust));
  row.append(head, quantity);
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
  if (!lines.length) box.append(el("p", "点选项目即可加入本单。", "muted"));
  $("totals").hidden = !lines.length;
  $("sum").textContent = money(total);
  const remaining = ui.member.balance - total;
  $("after").textContent = remaining >= 0 ? money(remaining) : "—";
  $("shortfall").textContent = remaining < 0 ? "余额不足，还差 " + money(-remaining) : "";
  $("shortfall").hidden = remaining >= 0;
  $("payment").hidden = remaining < 0;
  const qty = lines.reduce((n, l) => n + l.qty, 0);
  $("mobile-cart").hidden = !qty;
  $("mobile-total").textContent = qty + " 份　" + money(total);
  $("charge").textContent = "确认扣款 " + money(total);
  if (focus) {
    const next = Array.from(box.querySelectorAll("[data-control]")).find(
      (b) => b.dataset.control === focus,
    );
    if (next && !next.disabled) next.focus({ preventScroll: true });
  }
  updatePayment();
}
function updatePayment() {
  const wait = Math.max(0, Math.ceil((ui.resendAt - Date.now()) / 1000));
  const send = $("send-code");
  if (!wait) clearInterval(ui.tick);
  send.textContent = ui.sending
    ? "正在发送…"
    : wait
      ? "重新发送（" + wait + " 秒）"
      : ui.challenge
        ? "重新发送验证码"
        : "发送验证码";
  send.disabled = ui.sending || ui.busy || wait > 0 || !ui.cart.size;
  send.className = ui.challenge ? "quiet resend" : "primary wide";
  $("charge").disabled =
    ui.busy || ui.sending || !ui.challenge || !/^[0-9]{6}$/.test($("sms-code").value);
  $("switch-card").disabled = ui.busy || ui.sending;
  $("view-profile").disabled = ui.busy || ui.sending;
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
    if (seq === ui.lookupSeq && ui.user) notify(err.message);
    return;
  }
  if (seq !== ui.lookupSeq || !ui.user) return;
  const order = pending();
  if (order && order.ref !== c.ref) {
    notify("上一笔结果待确认，请先查询卡尾号 " + order.tail + "。");
    return;
  }
  ui.member = c;
  ui.number = selection;
  $("receipt").replaceChildren();
  $("matches").replaceChildren();
  $("lookup-panel").hidden = true;
  $("selected-card").hidden = false;
  $("switch-card").textContent = "查其他会员";
  showMember();
  ui.cart = new Map((order?.items || []).map((l) => [l.sku, { qty: l.qty, extra: l.extra }]));
  resetProof();
  if (order) {
    ui.order = order.key;
    $("recover").hidden = false;
  }
  $("sms-instruction").textContent = "验证码将发至原留手机尾号 " + c.phone_tail;
  showProfile();
  if (order) await recoverReceipt();
}
function receiptView(r) {
  resetSale(true);
  const box = el("div", undefined, "receipt-banner");
  box.append(
    el("strong", "已扣款 " + money(r.amount)),
    el("span", "卡尾号 " + r.tail + "　·　余额 " + money(r.after)),
    el("small", "收银单 " + r.id),
  );
  $("receipt").replaceChildren(box);
}
async function recoverReceipt() {
  const order = pending();
  if (!order) return;
  const owner = pendingKey();
  const result = await api("my-receipt/" + order.key);
  if (!ui.user || owner !== pendingKey()) return;
  if (result.receipt) {
    sessionStorage.removeItem(owner);
    receiptView(result.receipt);
    return;
  }
  if (ui.member && ui.member.ref === order.ref) {
    const card = await api("member", { card: ui.number });
    if (!ui.user || owner !== pendingKey() || ui.member?.ref !== card.ref) return;
    if (card.balance !== order.quote.before) {
      // The balance only decreases. Once it has changed the old order can no longer be charged.
      const latest = await api("my-receipt/" + order.key);
      if (!ui.user || owner !== pendingKey()) return;
      sessionStorage.removeItem(owner);
      if (latest.receipt) {
        receiptView(latest.receipt);
        return;
      }
      ui.member = card;
      resetProof();
      showMember();
      if (!$("member-profile").hidden || card.checkout_blocked) showProfile();
      drawBasket();
      saleStatus("原单未扣款，余额已更新。请核对金额后重新结账。");
      return;
    }
  }
  ui.order = order.key;
  if (!$("member-profile").hidden)
    inlineStatus(
      "profile-status",
      [ui.member?.checkout_blocked, "上一笔尚未扣款，请在原单继续核对。"].filter(Boolean).join(" "),
    );
  saleStatus("暂未查到成功流水，请在原单继续短信验证。");
}
async function sendSaleCode() {
  if (
    ui.busy ||
    ui.sending ||
    $("sale-layout").hidden ||
    !ui.member?.sms_ready ||
    $("send-code").disabled
  )
    return;
  const lines = cartLines(),
    selection = ui.number,
    rev = ui.revision;
  ui.sending = true;
  saleStatus();
  updatePayment();
  try {
    const q = await api("quote", { card: selection, items: lines });
    if (rev !== ui.revision || !ui.user) return;
    const order = pending();
    if (order && (order.quote.before !== q.before || order.ref !== ui.member.ref)) {
      await recoverReceipt();
      if (ui.member && pending()) saleStatus("余额已变动，请先在扣款流水核对原单。");
      return;
    }
    if (q.total !== totalOf(lines) || q.before !== ui.member.balance) {
      const current = await api("member", { card: selection });
      if (rev !== ui.revision || !ui.user) return;
      ui.member = current;
      showMember();
      if (current.checkout_blocked) showProfile();
      drawBasket();
      saleStatus("金额或余额已更新，请核对后再次发送验证码。");
      return;
    }
    if (!q.sufficient) {
      saleStatus("余额不足，请调整消费项目。");
      return;
    }
    ui.order = order?.key || ui.order || crypto.randomUUID();
    const sent = await api("debit-code", {
      card: selection,
      items: lines,
      before: q.before,
      key: ui.order,
    });
    if (rev !== ui.revision || !ui.user) return;
    ui.quote = q;
    ui.challenge = sent.challenge;
    ui.resendAt = Date.now() + sent.resend_after * 1000;
    $("sms-instruction").textContent = "验证码已发至尾号 " + sent.phone_tail + "，5 分钟内有效。";
    $("confirmation").hidden = false;
    $("sms-code").value = "";
    $("sms-code").focus();
    clearInterval(ui.tick);
    ui.tick = setInterval(updatePayment, 1000);
  } catch (err) {
    if (rev === ui.revision) saleStatus(err.message);
  } finally {
    if (rev === ui.revision) {
      ui.sending = false;
      updatePayment();
    }
  }
}
async function debit() {
  if (!ui.quote || ui.busy || $("sale-layout").hidden || $("charge").disabled) return;
  const owner = pendingKey(),
    lines = cartLines(),
    current = ui.member;
  const p = pending() || {
    key: ui.order,
    ref: current.ref,
    tail: current.tail,
    selection: ui.number,
    items: lines,
    quote: ui.quote,
  };
  if (
    p.key !== ui.order ||
    p.quote.before !== ui.quote.before ||
    p.ref !== current.ref ||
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
      key: p.key,
      verified: true,
      challenge: ui.challenge,
      code: $("sms-code").value,
    });
    sessionStorage.removeItem(owner);
    receiptView(r);
  } catch (err) {
    if (err.status === 422) {
      sessionStorage.removeItem(owner);
      $("sms-code").value = "";
      $("sms-code").focus();
    } else if ([400, 403, 404, 409].includes(err.status)) {
      sessionStorage.removeItem(owner);
      resetProof();
    } else {
      $("recover").hidden = false;
    }
    saleStatus(err.message);
  } finally {
    ui.busy = false;
    updatePayment();
  }
}
async function openTab(id) {
  if (ui.busy || ui.sending) return;
  if (ui.correction) {
    const original = ui.correction.effective_items;
    const edited =
      original.length !== ui.changeLines.size ||
      original.some((line) => {
        const next = ui.changeLines.get(line.sku);
        return !next || next.qty !== line.qty || next.extra !== line.extra;
      });
    if (
      (edited || $("change-reason").value.trim()) &&
      !window.confirm("离开会放弃未提交的更正，确定离开？")
    )
      return;
  }
  ui.tab = id;
  ui.historySeq++;
  ui.requestsSeq++;
  clearTimeout(ui.lookupTimer);
  ui.lookupSeq++;
  for (const tab of ["sale", "history", "requests"]) {
    $(tab).hidden = tab !== id;
    $("tab-" + tab).setAttribute("aria-current", tab === id ? "page" : "false");
  }
  $("correction").hidden = true;
  ui.correction = null;
  if (id === "sale" && !ui.member) $("card-no").focus({ preventScroll: true });
  if (id === "history") await historyPage(false);
  if (id === "requests") await requestsPage(false);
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
function details(title, lines) {
  const d = el("details");
  d.append(el("summary", title));
  for (const l of lines) d.append(el("div", lineText(l) + "　" + money(l.subtotal)));
  return d;
}
async function historyPage(append) {
  const seq = ++ui.historySeq,
    query = new URLSearchParams();
  if (ui.historyQuery) query.set("q", ui.historyQuery);
  if (append) query.set("before", ui.historyBefore);
  const box = $("history-rows");
  $("history-more").disabled = true;
  let r;
  try {
    r = await api("history?" + query);
  } finally {
    if (seq === ui.historySeq) $("history-more").disabled = false;
  }
  if (seq !== ui.historySeq || !ui.user) return;
  if (!append) box.replaceChildren();
  if (!r.items.length && !append)
    box.append(
      el(
        "p",
        ui.historyQuery ? "未找到这笔流水，请核对收银单号或卡尾号。" : "暂无扣款流水",
        "muted",
      ),
    );
  for (const x of r.items) {
    const row = el("article", undefined, "record");
    row.append(
      el("strong", (x.parent ? "补扣单 " : "收银单 ") + x.id + "　" + money(x.amount)),
      el(
        "small",
        x.at.slice(0, 16).replace("T", " ") +
          "　经手 " +
          x.staff +
          "　卡尾号 " +
          x.tail +
          (x.parent ? "　对应原单 " + x.parent : ""),
      ),
      el("div", "扣前 " + money(x.before) + "　扣后 " + money(x.after)),
      details(x.parent ? "获批的完整项目清单" : "原始项目明细", x.items),
    );
    if (JSON.stringify(x.items) !== JSON.stringify(x.effective_items))
      row.append(details("更正后项目", x.effective_items));
    if (!x.parent && ui.user.role === "cashier")
      row.append(
        button(
          "申请更正",
          () => {
            startChange(x);
          },
          "quiet",
        ),
      );
    box.append(row);
    ui.historyBefore = x.id;
  }
  $("history-more").hidden = !r.more;
}
function startChange(receipt) {
  ui.correction = receipt;
  ui.changeLines = new Map(
    receipt.effective_items.map((l) => [l.sku, { qty: l.qty, extra: l.extra }]),
  );
  $("history").hidden = true;
  $("correction").hidden = false;
  $("correction-title").textContent = "更正收银单 " + receipt.id;
  $("change-origin").textContent =
    "卡尾号 " + receipt.tail + "　·　已扣合计 " + money(totalOf(receipt.effective_items));
  $("change-reason").value = "";
  inlineStatus("change-status");
  const select = $("change-add-sku");
  select.replaceChildren(new Option("选择要补录的项目", ""));
  for (const s of ui.menu)
    select.add(new Option(s.name + " · " + s.minutes + "分钟　" + money(s.price), s.sku));
  drawChange();
  $("correction").scrollIntoView({ block: "start" });
}
function adjustChange(sku, field, step) {
  const state = { ...(ui.changeLines.get(sku) || { qty: 0, extra: 0 }) };
  state[field] = Math.min(99, Math.max(0, state[field] + step));
  if (state.qty) ui.changeLines.set(sku, state);
  else ui.changeLines.delete(sku);
  drawChange();
}
function proposedLines() {
  return Array.from(ui.changeLines, ([sku, line]) => ({ sku, ...line }));
}
function drawChange() {
  if (!ui.correction) return;
  const lines = proposedLines(),
    total = totalOf(lines),
    delta = total - totalOf(ui.correction.effective_items);
  const box = $("change-menu"),
    focus = document.activeElement?.dataset.control;
  box.replaceChildren(
    ...lines.map((l) =>
      editableLine(
        ui.menu.find((s) => s.sku === l.sku),
        l,
        adjustChange,
      ),
    ),
  );
  if (!lines.length) box.append(el("p", "请添加更正后的消费项目。", "muted"));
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
          ? "比已扣少 " + money(-delta) + "，提交管理员核查"
          : "金额不变",
    ),
  );
  $("send-change").disabled = !lines.length || $("change-reason").value.trim().length < 2;
}
const stateText = {
  pending: "待处理",
  approved: "已批准",
  rejected: "已驳回",
  recorded: "已登记核查结果",
};
async function requestsPage(append) {
  const seq = ++ui.requestsSeq,
    qp = new URLSearchParams();
  $("pending-only").setAttribute("aria-pressed", String(ui.pendingOnly));
  $("all-requests").setAttribute("aria-pressed", String(!ui.pendingOnly));
  if (ui.user.role === "admin" && ui.pendingOnly) qp.set("pending", "1");
  if (append) qp.set("before", ui.requestBefore);
  const r = await api("requests?" + qp),
    box = $("request-rows");
  if (seq !== ui.requestsSeq || !ui.user) return;
  if (!append) box.replaceChildren();
  if (!append && !r.items.length)
    box.append(
      el(
        "p",
        ui.user.role === "admin" && ui.pendingOnly ? "没有待处理的申请。" : "暂无更正申请",
        "muted",
      ),
    );
  for (const x of r.items) {
    const row = el("article", undefined, "record"),
      delta = x.proposed_total - x.previous_total;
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
      el("div", "已扣 " + money(x.previous_total) + "　申请更正为 " + money(x.proposed_total)),
      el(
        "strong",
        delta > 0
          ? "补扣差额 " + money(delta)
          : delta < 0
            ? "申请金额减少 " + money(-delta)
            : "金额不变",
        "change-delta",
      ),
      details("原单项目", x.original),
      details("申请项目", x.proposed),
    );
    if (x.note) row.append(el("div", "处理意见　" + x.note));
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
      if (delta > 0) {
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
          send.disabled = true;
          try {
            const result = await api("review-code", { id: x.id });
            challenge = result.challenge;
            code.value = "";
            feedback.textContent = "已发至尾号 " + result.phone_tail + "，5 分钟内有效。";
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
          }
        });
        row.append(send, codeLabel);
      }
      const decide = (decision) => async () => {
        if (note.value.trim().length < 2) {
          feedback.textContent = "请填写审核意见（至少两个字）。";
          note.focus();
          return;
        }
        if (decision === "approve" && delta > 0 && (!challenge || !/^[0-9]{6}$/.test(code.value))) {
          feedback.textContent = "请先获取并填写本次补扣的六位验证码。";
          code.focus();
          return;
        }
        const payload = { id: x.id, decision, note: note.value.trim() };
        if (decision === "approve" && delta > 0)
          Object.assign(payload, { challenge, code: code.value });
        try {
          await api("review", payload);
        } catch (err) {
          feedback.textContent = err.message;
          if (err.status === 422) {
            code.value = "";
            code.focus();
          }
          return;
        }
        await requestsPage(false);
        notify(
          "申请 " +
            x.id +
            " 已处理" +
            (decision === "approve" && delta > 0 ? "，已补扣 " + money(delta) : "") +
            "。",
        );
      };
      if (delta >= 0)
        act.append(
          button(delta ? "批准并补扣 " + money(delta) : "批准更正", decide("approve"), "primary"),
        );
      else
        row.append(el("p", "申请金额低于已扣金额，可登记核查结果。系统余额只支持扣减。", "muted"));
      act.append(
        button("登记核查结果", decide("record")),
        button("驳回", decide("reject"), "quiet"),
      );
      row.append(feedback, act);
    }
    box.append(row);
    ui.requestBefore = x.id;
  }
  $("request-more").hidden = !r.more;
}
async function signIn(user) {
  ui.user = user;
  ui.csrf = user.csrf;
  ui.menu = (await api("catalog")).items;
  $("login-screen").hidden = true;
  $("workspace").hidden = false;
  $("account").hidden = false;
  $("account-name").textContent =
    user.username + " · " + (user.role === "admin" ? "管理员" : "收银员");
  $("tab-sale").textContent = user.role === "admin" ? "查余额" : "收银";
  resetSale();
  $("request-filters").hidden = user.role !== "admin";
  ui.pendingOnly = true;
  await openTab(user.role === "admin" ? "requests" : "sale");
  if (user.role === "cashier") {
    const p = pending();
    if (p) {
      const r = await api("my-receipt/" + p.key);
      if (r.receipt) {
        sessionStorage.removeItem(pendingKey());
        receiptView(r.receipt);
      } else if (p.selection?.startsWith("ref:")) await selectMember(p.selection, ++ui.lookupSeq);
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
  if (ui.busy || ui.sending) return;
  await api("logout", {});
  signedOut();
});
on("show-password", "click", () => {
  if (ui.busy || ui.sending || !$("password-panel").hidden) return;
  ui.passwordReturn = ui.correction ? "correction" : ui.tab;
  $(ui.passwordReturn).hidden = true;
  $("workspace-nav").hidden = true;
  inlineStatus("password-status");
  $("password-panel").hidden = false;
  $("old-pass").focus();
});
on("cancel-password", "click", () => {
  $("password-form").reset();
  concealPasswords();
  $("password-panel").hidden = true;
  $("workspace-nav").hidden = false;
  $(ui.passwordReturn || ui.tab).hidden = false;
  $("show-password").focus();
});
on("password-form", "submit", async () => {
  const submit = $("password-form").querySelector("button[type=submit]");
  if (submit.disabled) return;
  submit.disabled = true;
  try {
    await api("password", { current: $("old-pass").value, new: $("new-pass").value });
  } catch (err) {
    inlineStatus("password-status", err.message);
    return;
  } finally {
    submit.disabled = false;
  }
  signedOut();
  notify("已修改密码，请重新登录");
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
on("view-profile", "click", showProfile);
on("more-member-receipts", "click", moreMemberReceipts);
on("profile-recover", "click", recoverReceipt);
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
  if (ui.busy || ui.sending) return;
  if (pending()) {
    await recoverReceipt();
    return;
  }
  if (ui.cart.size && !window.confirm("换卡会清空本单选择的项目，确定换卡？")) return;
  resetSale(true);
});
for (const tab of document.querySelectorAll("button[data-group]")) {
  tab.addEventListener("click", () => {
    ui.group = tab.dataset.group;
    drawMenu();
  });
}
on("mobile-cart", "click", () => menuView("checkout"));
on("back-menu", "click", () => menuView("menu"));
on("send-code", "click", sendSaleCode);
$("sms-code").addEventListener("input", updatePayment);
on("confirmation", "submit", debit);
on("recover", "click", recoverReceipt);
["sale", "history", "requests"].forEach((id) => on("tab-" + id, "click", () => openTab(id)));
on("history-search", "submit", () => {
  ui.historyQuery = $("history-query").value.trim();
  $("history-reset").hidden = !ui.historyQuery;
  return historyPage(false);
});
on("history-reset", "click", () => {
  $("history-query").value = "";
  ui.historyQuery = "";
  $("history-reset").hidden = true;
  $("history-query").focus();
  return historyPage(false);
});
on("history-more", "click", () => historyPage(true));
on("request-more", "click", () => requestsPage(true));
on("pending-only", "click", () => {
  ui.pendingOnly = true;
  return requestsPage(false);
});
on("all-requests", "click", () => {
  ui.pendingOnly = false;
  return requestsPage(false);
});
on("cancel-change", "click", () => openTab("history"));
on("change-add", "click", () => {
  const select = $("change-add-sku");
  if (!select.value) {
    select.focus();
    return;
  }
  adjustChange(select.value, "qty", 1);
  select.value = "";
});
$("change-reason").addEventListener("input", () => {
  $("send-change").disabled = !ui.changeLines.size || $("change-reason").value.trim().length < 2;
});
on("send-change", "click", async () => {
  if (!ui.correction || $("send-change").disabled) return;
  $("send-change").disabled = true;
  try {
    await api("requests", {
      debit_id: ui.correction.id,
      reason: $("change-reason").value,
      items: proposedLines(),
    });
  } catch (err) {
    inlineStatus("change-status", err.message);
    $("send-change").disabled = false;
    return;
  }
  ui.correction = null;
  await openTab("requests");
  notify("更正申请已提交");
});
api("session")
  .then(signIn)
  .catch((err) => {
    if (err.status !== 401) notify(err.message);
    else $("username").focus({ preventScroll: true });
  });
