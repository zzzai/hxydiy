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
  ui.csrf = "";
  ui.correction = null;
  ui.menu = [];
  ui.lookupSeq++;
  ui.revision++;
  ui.member = null;
  ui.number = "";
  ui.quote = null;
  ["account", "workspace", "confirmation", "menu-panel", "correction", "password-panel"].forEach(
    (id) => ($(id).hidden = true),
  );
  $("password-form").reset();
  ["history-rows", "request-rows", "change-menu", "matches", "member", "receipt", "sale-menu", "basket"].forEach(
    (id) => $(id).replaceChildren(),
  );
  $("card-no").value = "";
  $("sms-code").value = "";
  ui.challenge = "";
  ui.order = "";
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
function itemsOf(id) {
  return Array.from($(id).querySelectorAll(".item"))
    .map((row) => ({
      sku: row.dataset.sku,
      qty: Number(row.querySelector(".qty").value),
      extra: Number(row.querySelector(".extra")?.value || 0),
    }))
    .filter((x) => x.qty > 0);
}
function renderMenu(id, selected = [], changed = () => {}) {
  const box = $(id);
  box.replaceChildren();
  for (const group of [true, false]) {
    box.append(el("h3", group ? "主项 · 可加钟" : "小项"));
    for (const s of ui.menu.filter((s) => Boolean(s.extra_price) === group)) {
      const current = selected.find((x) => x.sku === s.sku) || { qty: 0, extra: 0 };
      const row = el("div", undefined, "item");
      row.dataset.sku = s.sku;
      const title = el("div");
      title.append(
        el("strong", s.name + " · " + s.minutes + " 分钟"),
        el("small", money(s.price) + (group ? " · 加钟 " + money(s.extra_price) + "/30分钟" : "")),
      );
      row.append(title);
      const quantity = (name, cls, value) => {
        const label = el("label", name),
          n = el("input");
        n.type = "number";
        n.min = "0";
        n.max = "99";
        n.step = "1";
        n.inputMode = "numeric";
        n.value = value;
        n.className = cls;
        n.setAttribute("aria-label", s.name + s.minutes + "分钟 " + name);
        label.append(n);
        row.append(label);
        return n;
      };
      const qty = quantity("份数", "qty", current.qty);
      const extra = group ? quantity("加钟总次数", "extra", current.extra) : null;
      if (extra) extra.disabled = !current.qty;
      row.addEventListener("input", () => {
        if (extra) {
          extra.disabled = Number(qty.value) < 1;
          if (extra.disabled) extra.value = 0;
        }
        changed();
      });
      box.append(row);
    }
  }
}
function lineText(l) {
  return l.name + " " + l.minutes + "分钟 × " + l.qty + (l.extra ? "，加钟 " + l.extra + " 次" : "");
}
function basket() {
  const items = itemsOf("sale-menu");
  const b = $("basket");
  b.replaceChildren();
  let total = 0;
  for (const line of items) {
    const s = ui.menu.find((x) => x.sku === line.sku),
      amount = s.price * line.qty + s.extra_price * line.extra;
    total += amount;
    b.append(el("div", lineText({ ...s, ...line }) + "　" + money(amount), "basket-line"));
  }
  if (!items.length) b.append(el("p", "请选择本次消费的项目", "muted"));
  $("sum").textContent = money(total);
  $("preview").disabled = !items.length || !ui.member || ui.busy;
}
function invalidate() {
  ui.revision++;
  ui.quote = null;
  ui.order = "";
  ui.challenge = "";
  ui.sending = false;
  $("sms-code").value = "";
  $("confirmation").hidden = true;
  $("verify").checked = false;
  $("charge").disabled = true;
  basket();
}
function showMember(c) {
  const box = el("div", undefined, "member-info");
  box.append(
    el("strong", "尊享主卡 · 尾号 " + c.tail),
    el("div", "持卡人 " + c.holder + (c.phone_tail ? "　手机尾号 " + c.phone_tail : "")),
    el("div", "可扣余额 " + money(c.balance), "amount"),
  );
  if (c.expiry) box.append(el("small", "到期日 " + c.expiry));
  if (!c.sms_ready) box.append(el("p", "原店资料缺少已核实的完整手机号。可查询余额，补齐留号后才能扣款。", "muted"));
  $("member").replaceChildren(box);
}
function renderQuote(q, order) {
  ui.quote = q;
  ui.sending = false;
  ui.order = order || crypto.randomUUID();
  ui.challenge = "";
  $("sms-code").value = "";
  $("sms-instruction").textContent = ui.member.sms_ready
    ? "核对本次金额后，向持卡人原留手机尾号 " + ui.member.phone_tail + " 发送验证码。"
    : "此卡尚未核实完整手机号，暂时无法扣款。";
  $("send-code").disabled = !q.sufficient || !ui.member.sms_ready;
  $("sms-code").disabled = !ui.member.sms_ready || !q.sufficient;
  $("quote-detail").replaceChildren(
    el("strong", "待扣 " + money(q.total)),
    el("div", "当前余额 " + money(q.before)),
    el("div", q.sufficient ? "扣后余额 " + money(q.after) : "余额不足，本单无法扣款"),
  );
  $("verify").checked = false;
  $("charge").disabled = true;
  $("confirmation").hidden = false;
}
function receiptView(r) {
  const box = el("div", undefined, "success");
  box.append(
    el("strong", "扣款成功 · 单号 " + r.id),
    el("div", "本次扣款 " + money(r.amount)),
    el("div", "扣后余额 " + money(r.after)),
    el("small", r.at + "　" + r.staff),
  );
  $("receipt").replaceChildren(box);
  $("matches").replaceChildren();
  $("card-no").value = "";
  ui.member = null;
  ui.number = "";
  ui.lookupSeq++;
  $("member").replaceChildren();
  $("menu-panel").hidden = true;
  $("sale-menu").replaceChildren();
  invalidate();
}
async function loadMember() {
  if (ui.busy) return;
  const query = $("card-no").value.trim();
  const seq = ++ui.lookupSeq;
  ui.number = "";
  ui.member = null;
  $("matches").replaceChildren();
  $("member").replaceChildren();
  $("menu-panel").hidden = true;
  $("sale-menu").replaceChildren();
  invalidate();
  const { matches, suffix_only } = await api("search", { query });
  if (seq !== ui.lookupSeq) return;
  if (!matches.length) {
    notify("未找到匹配的主卡。原店只留尾号的卡，可输入手机后四位或完整原卡号查询。");
    return;
  }
  if (matches.length === 1 && !suffix_only) return selectMember(matches[0].selection, seq);
  const box = $("matches");
  const prefix = suffix_only ? "完整手机号未登记，按后四位查到 " : "查到 ";
  box.append(el("p", prefix + matches.length + " 张卡，请与顾客核对持卡人和卡尾号。"));
  for (const m of matches) {
    const label = m.holder + " · 卡尾号 " + m.tail + " · 手机尾号 " + (m.phone_tail || "未登记");
    const identical = matches.filter((x) => x.holder === m.holder && x.tail === m.tail && x.phone_tail === m.phone_tail).length > 1;
    const choice = button(identical ? label + "（请改用完整卡号）" : label, () => selectMember(m.selection, ++ui.lookupSeq));
    choice.disabled = identical;
    box.append(choice);
  }
}
async function selectMember(number, seq) {
  const c = await api("lookup", { card: number });
  if (seq !== ui.lookupSeq) return;
  const p = pending();
  if (p && p.ref !== c.ref)
    throw new Error("上一笔扣款结果待确认，请先输入尾号 " + p.tail + " 的原卡号。");
  ui.number = number;
  ui.member = c;
  $("matches").replaceChildren();
  showMember(c);
  if (ui.user.role === "admin") return;
  $("receipt").replaceChildren();
  $("menu-panel").hidden = false;
  renderMenu("sale-menu", p?.items || [], invalidate);
  invalidate();
  if (p) {
    const recovered = await api("my-receipt/" + p.key);
    if (recovered.receipt) {
      sessionStorage.removeItem(pendingKey());
      receiptView(recovered.receipt);
      return;
    }
    if (p.quote.before !== c.balance) {
      sessionStorage.removeItem(pendingKey());
      notify("余额已变动，请重新预览本次项目。");
      return;
    }
    renderQuote(p.quote, p.key);
    notify("已恢复原单号，请重新获取本次消费的验证码。");
  }
}
function updateCharge() {
  $("charge").disabled = ui.busy || !ui.quote?.sufficient || !ui.challenge ||
    !/^[0-9]{6}$/.test($("sms-code").value) || !$("verify").checked;
}
async function sendSaleCode() {
  if (!ui.quote?.sufficient || !ui.member?.sms_ready || ui.sending || ui.busy) return;
  const rev = ui.revision;
  ui.sending = true;
  $("send-code").disabled = true;
  try {
    const result = await api("debit-code", {
      card: ui.number, items: itemsOf("sale-menu"), before: ui.quote.before, key: ui.order,
    });
    if (rev !== ui.revision) return;
    ui.challenge = result.challenge;
    $("sms-code").value = "";
    $("sms-instruction").textContent = "已发送至尾号 " + result.phone_tail + "，5 分钟内有效。60 秒后可重发。";
    $("sms-code").focus();
    updateCharge();
  } finally {
    if (rev === ui.revision) {
      ui.sending = false;
      $("send-code").disabled = false;
    }
  }
}
async function debit() {
  if (!ui.quote || $("charge").disabled) return;
  const q = ui.quote;
  const p = pending() || {
    key: ui.order,
    ref: ui.member.ref,
    tail: ui.member.tail,
    items: itemsOf("sale-menu"),
    quote: q,
  };
  if (
    p.ref !== ui.member.ref ||
    p.quote.before !== q.before ||
    JSON.stringify(p.items) !== JSON.stringify(itemsOf("sale-menu"))
  ) {
    throw new Error("有一笔待确认扣款，请重新查询原卡恢复该笔项目。");
  }
  sessionStorage.setItem(pendingKey(), JSON.stringify(p));
  ui.busy = true;
  $("charge").disabled = true;
  $("preview").disabled = true;
  const ownerKey = pendingKey(),
    retryNumber = ui.number;
  try {
    const r = await api("debits", {
      card: retryNumber,
      items: p.items,
      before: p.quote.before,
      key: p.key,
      verified: true,
      challenge: ui.challenge,
      code: $("sms-code").value,
    });
    sessionStorage.removeItem(ownerKey);
    receiptView(r);
  } catch (err) {
    if (err.status === 422) {
      sessionStorage.removeItem(ownerKey);
      $("sms-code").value = "";
    }
    if ([400, 404, 409].includes(err.status)) {
      sessionStorage.removeItem(ownerKey);
      invalidate();
    }
    throw err;
  } finally {
    ui.busy = false;
    updateCharge();
    basket();
  }
}
async function openTab(id) {
  for (const tab of ["sale", "history", "requests"]) {
    $(tab).hidden = tab !== id;
    $("tab-" + tab).setAttribute("aria-current", tab === id ? "page" : "false");
  }
  $("correction").hidden = true;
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
  const r = await api("history" + (append ? "?before=" + ui.historyBefore : "")),
    box = $("history-rows");
  if (!append) box.replaceChildren();
  if (!r.items.length && !append) box.append(el("p", "暂无扣款流水", "muted"));
  for (const x of r.items) {
    const row = el("article", undefined, "record");
    row.append(
      el("strong", (x.parent ? "补扣单 " : "收银单 ") + x.id + "　" + money(x.amount)),
      el("small", x.at + "　经手 " + x.staff + "　卡尾号 " + x.tail),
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
            ui.correction = x;
            $("history").hidden = true;
            $("correction").hidden = false;
            $("correction-title").textContent = "更正收银单 " + x.id;
            $("change-reason").value = "";
            renderMenu("change-menu", x.effective_items);
          },
          "quiet",
        ),
      );
    box.append(row);
    ui.historyBefore = x.id;
  }
  $("history-more").hidden = !r.more;
}
const stateText = {
  pending: "待处理",
  approved: "已批准",
  rejected: "已驳回",
  recorded: "已登记核查结果",
};
async function requestsPage(append) {
  const qp = new URLSearchParams();
  if (ui.user.role === "admin" && ui.pendingOnly) qp.set("pending", "1");
  if (append) qp.set("before", ui.requestBefore);
  const r = await api("requests?" + qp),
    box = $("request-rows");
  if (!append) box.replaceChildren();
  if (!append && !r.items.length) box.append(el("p", "暂无申请", "muted"));
  for (const x of r.items) {
    const row = el("article", undefined, "record"),
      delta = x.proposed_total - x.previous_total;
    row.append(
      el("strong", "申请 " + x.id + " · " + stateText[x.status]),
      el("small", "原单 " + x.debit_id + "　" + x.username + "　" + x.created + "　卡尾号 " + x.tail),
      el("div", "申请原因　" + x.reason),
      el("div", "已扣 " + money(x.previous_total) + "　申请更正为 " + money(x.proposed_total)),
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
      let challenge = "";
      const code = el("input");
      if (delta > 0) {
        const codeLabel = el("label", "补扣短信验证码");
        code.type = "text";
        code.inputMode = "numeric";
        code.autocomplete = "off";
        code.maxLength = 6;
        codeLabel.append(code);
        row.append(button("发送补扣验证码", async () => {
          const result = await api("review-code", {id: x.id});
          challenge = result.challenge;
          code.value = "";
          notify("补扣验证码已发至原留手机尾号 " + result.phone_tail + "，5 分钟内有效。");
          code.focus();
        }), codeLabel);
      }
      const decide = (decision) => async () => {
        if (note.value.trim().length < 2) throw new Error("请填写审核意见");
        if (decision === "approve" && delta > 0 && (!challenge || !/^[0-9]{6}$/.test(code.value)))
          throw new Error("请先获取并填写本次补扣的六位验证码");
        if (
          decision === "approve" &&
          delta > 0 &&
          !window.confirm("确认按原单补扣 " + money(delta) + "？")
        )
          return;
        const payload = { id: x.id, decision, note: note.value.trim() };
        if (decision === "approve" && delta > 0) Object.assign(payload, {challenge, code: code.value});
        await api("review", payload);
        await requestsPage(false);
        notify("审核结果已记录");
      };
      if (delta >= 0)
        act.append(
          button(delta ? "批准并补扣 " + money(delta) : "批准更正", decide("approve"), "primary"),
        );
      else row.append(el("p", "申请金额低于已扣金额，可登记核查结果。系统余额只支持扣减。", "muted"));
      act.append(button("登记核查结果", decide("record")), button("驳回", decide("reject"), "quiet"));
      row.append(act);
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
  $("account-name").textContent = user.username + " · " + (user.role === "admin" ? "管理员" : "收银员");
  $("tab-sale").textContent = user.role === "admin" ? "查余额" : "收银";
  $("checkout").hidden = user.role !== "cashier";
  $("request-filters").hidden = user.role !== "admin";
  ui.pendingOnly = true;
  await openTab(user.role === "admin" ? "requests" : "sale");
  if (user.role === "cashier") {
    basket();
    const p = pending();
    if (p) {
      const r = await api("my-receipt/" + p.key);
      if (r.receipt) {
        sessionStorage.removeItem(pendingKey());
        receiptView(r.receipt);
      } else notify("有一笔待确认扣款，请输入尾号 " + p.tail + " 的原卡号恢复。");
    }
  }
}
on("login", "submit", async () => {
  const user = await api("login", {
    username: $("username").value.trim(),
    password: $("password").value,
  });
  $("password").value = "";
  await signIn(user);
});
on("logout", "click", async () => {
  if (ui.busy) return;
  await api("logout", {});
  signedOut();
});
on("show-password", "click", () => {
  $("password-panel").hidden = false;
  $("old-pass").focus();
});
on("cancel-password", "click", () => {
  $("password-form").reset();
  $("password-panel").hidden = true;
});
on("password-form", "submit", async () => {
  await api("password", { current: $("old-pass").value, new: $("new-pass").value });
  signedOut();
  notify("已修改密码，请重新登录");
});
on("lookup", "submit", loadMember);
$("card-no").addEventListener("input", () => {
  ui.lookupSeq++;
  ui.member = null;
  ui.number = "";
  $("member").replaceChildren();
  $("matches").replaceChildren();
  $("sale-menu").replaceChildren();
  $("menu-panel").hidden = true;
  invalidate();
});
on("preview", "click", async () => {
  if (!ui.member || ui.busy) return;
  const rev = ++ui.revision;
  const q = await api("quote", { card: ui.number, items: itemsOf("sale-menu") });
  if (rev === ui.revision) renderQuote(q);
});
$("verify").addEventListener("change", updateCharge);
$("sms-code").addEventListener("input", updateCharge);
on("send-code", "click", sendSaleCode);
on("charge", "click", debit);
["sale", "history", "requests"].forEach((id) => on("tab-" + id, "click", () => openTab(id)));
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
on("send-change", "click", async () => {
  if (!ui.correction) return;
  await api("requests", {
    debit_id: ui.correction.id,
    reason: $("change-reason").value,
    items: itemsOf("change-menu"),
  });
  ui.correction = null;
  await openTab("requests");
  notify("更正申请已提交");
});
api("session")
  .then(signIn)
  .catch((err) => {
    if (err.status !== 401) notify(err.message);
  });
