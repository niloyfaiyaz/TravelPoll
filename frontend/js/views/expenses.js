// Expenses tab, laid out like Splitwise: your balance up top ("you owe" in red, "you're owed" in
// green), a short who-pays-whom list, then each Expense with what it means for you.
// Anyone records an Expense; the Organizer edits or deletes; a member marks their own share paid
// (the Organizer, anyone's).
import { api, query } from "../api.js";
import { attempt, avatar, badge, confirmDialog, dialog, emptyState, esc, icon, money, pager } from "../ui.js";

const PAGE_SIZE = 10;
const cents = (n) => Math.round(n * 100);

/** Net position per member from unpaid shares: positive = others owe them, negative = they owe. */
function netBalances(expenses) {
  const net = new Map();
  const add = (id, c) => net.set(id, (net.get(id) ?? 0) + c);
  for (const e of expenses) {
    for (const s of e.splits) {
      if (s.payment_status === "Paid" || s.trip_member_id === e.paid_by) continue;
      add(s.trip_member_id, -cents(s.amount_owed));
      add(e.paid_by, cents(s.amount_owed));
    }
  }
  return net;
}

/**
 * The fewest payments that settle everyone up: repeatedly match the person who owes the most
 * with the person owed the most (the "simplify debts" idea Splitwise popularised).
 */
function settleUp(net) {
  const debtors = [...net].filter(([, c]) => c < 0).map(([id, c]) => ({ id, c: -c })).sort((a, b) => b.c - a.c);
  const creditors = [...net].filter(([, c]) => c > 0).map(([id, c]) => ({ id, c })).sort((a, b) => b.c - a.c);
  const payments = [];
  let i = 0, j = 0;
  while (i < debtors.length && j < creditors.length) {
    const amount = Math.min(debtors[i].c, creditors[j].c);
    payments.push({ from: debtors[i].id, to: creditors[j].id, amount: amount / 100 });
    debtors[i].c -= amount;
    creditors[j].c -= amount;
    if (!debtors[i].c) i++;
    if (!creditors[j].c) j++;
  }
  return payments;
}

function dateChip(iso) {
  const d = new Date(`${iso}T00:00:00`);
  return `<span class="date-chip"><span class="m">${d.toLocaleDateString(undefined, { month: "short" })}</span><span class="d">${d.getDate()}</span></span>`;
}

/** What this Expense means for me: "you lent $x" if I paid, "you owe $y" if I have an unpaid share. */
function myLine(e, ctx) {
  const me = ctx.me.trip_member_id;
  if (e.paid_by === me) {
    const lent = e.splits.filter((s) => s.trip_member_id !== me).reduce((sum, s) => sum + s.amount_owed, 0);
    return lent ? `<span class="you-lent">you lent ${money(lent)}</span>` : `<span class="muted small-text">just you</span>`;
  }
  const mine = e.splits.find((s) => s.trip_member_id === me);
  if (!mine) return `<span class="muted small-text">not involved</span>`;
  return mine.payment_status === "Paid" ? `<span class="muted small-text">you paid ${money(mine.amount_owed)}</span>` : `<span class="you-owe">you owe ${money(mine.amount_owed)}</span>`;
}

function expenseRow(e, ctx) {
  const canPay = (s) => ctx.isOrganizer || s.trip_member_id === ctx.me.trip_member_id;
  const payer = e.paid_by === ctx.me.trip_member_id ? "You" : ctx.nameOf(e.paid_by);
  const unpaid = e.splits.filter((s) => s.trip_member_id !== e.paid_by && s.payment_status !== "Paid").length;
  return `<details class="card expense">
    <summary>
      ${dateChip(e.date)}
      <span><span class="expense-title">${esc(e.description)}</span><br>
        <span class="expense-sub">${esc(payer)} paid ${money(e.amount)} · split ${e.split_method === "Equal" ? `equally ${e.splits.length} ways` : "by custom amounts"}${unpaid ? "" : " · all settled"}</span></span>
      <span class="expense-amount">${myLine(e, ctx)}</span>
    </summary>
    <div class="expense-body">
      <table class="splits"><tbody>${e.splits.map((s) => {
        const isPayer = s.trip_member_id === e.paid_by;
        const name = ctx.nameOf(s.trip_member_id) + (s.trip_member_id === ctx.me.trip_member_id ? " (you)" : "");
        return `<tr>
          <td><span class="person-cell">${avatar(ctx.nameOf(s.trip_member_id), s.trip_member_id, "small")}${esc(name)}</span></td>
          <td class="right">${money(s.amount_owed)}</td>
          <td>${isPayer ? badge("Paid the bill", "soft") : badge(s.payment_status, s.payment_status === "Paid" ? "success" : "warning")}</td>
          <td class="right">${!isPayer && canPay(s) ? `<button class="btn ghost small" data-expense="${e.expense_id}" data-split="${s.expense_split_id}" data-next="${s.payment_status === "Paid" ? "Unpaid" : "Paid"}">${s.payment_status === "Paid" ? "Undo" : "Mark paid"}</button>` : ""}</td>
        </tr>`;
      }).join("")}</tbody></table>
      ${ctx.isOrganizer ? `<div class="actions left"><button class="btn ghost small" data-edit="${e.expense_id}">Edit</button><button class="btn ghost danger-text small" data-delete="${e.expense_id}">Delete</button></div>` : ""}
    </div>
  </details>`;
}

function expenseForm(ctx, e = null) {
  const members = ctx.members;
  const share = new Map((e?.splits ?? []).map((s) => [s.trip_member_id, s.amount_owed]));
  const inSplit = (id) => !e || share.has(id);
  return `
    <label>What was it for?<input name="description" required value="${esc(e?.description ?? "")}" placeholder="Dinner at Ichiran"></label>
    <div class="row">
      <label>Amount ($)<input name="amount" type="number" min="0.01" step="0.01" required value="${e?.amount ?? ""}"></label>
      <label>Date<input name="date" type="date" required value="${e?.date ?? ctx.trip.start_date}"></label>
    </div>
    <label>Paid by<select name="paid_by">${members.map((m) => `<option value="${m.trip_member_id}" ${(e ? e.paid_by : ctx.me.trip_member_id) === m.trip_member_id ? "selected" : ""}>${esc(m.name)}${m.trip_member_id === ctx.me.trip_member_id ? " (you)" : ""}</option>`).join("")}</select></label>
    <label>Split<select name="split_method" id="split-method"><option value="Equal">Equally</option><option value="Custom" ${e?.split_method === "Custom" ? "selected" : ""}>Custom amounts</option></select></label>
    <fieldset id="equal-fields"><legend>Split between</legend><div class="choices">
      ${members.map((m) => `<label class="choice"><input type="checkbox" name="split_member_ids" value="${m.trip_member_id}" ${inSplit(m.trip_member_id) ? "checked" : ""}>${avatar(m.name, m.trip_member_id, "small")}<span><strong>${esc(m.name)}</strong></span></label>`).join("")}
    </div></fieldset>
    <fieldset id="custom-fields" hidden><legend>Each person's share ($)</legend>
      ${members.map((m) => `<label class="inline-amount"><span>${esc(m.name)}</span><input name="share_${m.trip_member_id}" type="number" min="0" step="0.01" placeholder="0.00" value="${e?.split_method === "Custom" ? share.get(m.trip_member_id) ?? "" : ""}"></label>`).join("")}
      <p class="muted small-text">The shares must add up exactly to the amount.</p>
    </fieldset>`;
}

function wireSplitToggle(el) {
  const toggle = () => {
    const custom = el.querySelector("#split-method").value === "Custom";
    el.querySelector("#equal-fields").hidden = custom;
    el.querySelector("#custom-fields").hidden = !custom;
  };
  el.querySelector("#split-method").addEventListener("change", toggle);
  toggle();
}

function expenseBody(v, ctx) {
  const body = { description: v.description, amount: Number(v.amount), paid_by: Number(v.paid_by), date: v.date, split_method: v.split_method };
  if (v.split_method === "Equal") body.split_member_ids = v.split_member_ids.map(Number);
  else {
    body.custom_allocations = ctx.members
      .map((m) => ({ trip_member_id: m.trip_member_id, amount: Number(v[`share_${m.trip_member_id}`] || 0) }))
      .filter((a) => a.amount > 0);
  }
  return body;
}

/** The split as the form would send it, built from an Expense's current Splits. */
function currentSplit(e) {
  return e.split_method === "Equal"
    ? { split_method: "Equal", split_member_ids: e.splits.map((s) => s.trip_member_id) }
    : { split_method: "Custom", custom_allocations: e.splits.map((s) => ({ trip_member_id: s.trip_member_id, amount: s.amount_owed })) };
}

/** A comparable form of a split: method plus who pays what, in member order. */
function splitKey(b) {
  const parts = b.split_method === "Equal"
    ? [...b.split_member_ids].sort((x, y) => x - y)
    : [...b.custom_allocations].sort((x, y) => x.trip_member_id - y.trip_member_id).map((a) => [a.trip_member_id, a.amount]);
  return [b.split_method, parts];
}

const detailed = (list) => Promise.all(list.map((e) => api.get(`/expenses/${e.expense_id}`).then((r) => r.data)));

export async function renderExpenses(panel, ctx, offset = 0) {
  const t = ctx.trip;
  const res = await attempt(() => api.get("/expenses" + query({ trip_id: t.trip_id, sort_by: "date", sort_order: "desc", limit: PAGE_SIZE, offset })));
  if (!res) return;
  // The list is compact; each Expense's splits come from its own URL. Balances need every Expense.
  const expenses = await detailed(res.data);
  const all = offset === 0 && res.total_count <= PAGE_SIZE ? expenses : await api.get(`/expenses?trip_id=${t.trip_id}&limit=100`).then((r) => detailed(r.data));
  const total = all.reduce((s, e) => s + e.amount, 0);
  const net = netBalances(all);
  const myNet = (net.get(ctx.me.trip_member_id) ?? 0) / 100;
  // Gross amounts, matching the "you owe / you lent" lines on each expense. Settle up nets them.
  const me = ctx.me.trip_member_id;
  let myOwes = 0, myOwed = 0;
  for (const e of all) {
    for (const s of e.splits) {
      if (s.payment_status === "Paid" || s.trip_member_id === e.paid_by) continue;
      if (s.trip_member_id === me) myOwes += cents(s.amount_owed);
      if (e.paid_by === me) myOwed += cents(s.amount_owed);
    }
  }
  myOwes /= 100;
  myOwed /= 100;
  const netNote = myOwes && myOwed ? `Net: ${myNet >= 0 ? `you get back ${money(myNet)}` : `you pay ${money(-myNet)}`} (see Settle up)` : "";
  const payments = settleUp(net);
  const person = (id) => `${avatar(ctx.nameOf(id), id, "small")}<span>${id === ctx.me.trip_member_id ? "<strong>You</strong>" : esc(ctx.nameOf(id))}</span>`;

  panel.innerHTML = `
    <div class="section-head">
      <div><h2>Expenses</h2><p class="muted">Every shared cost, split to the cent.</p></div>
      <button class="btn primary small" id="add-expense">${icon("plus", 15)} Add an expense</button>
    </div>
    ${all.length ? `
    <div class="balance-cards">
      <div class="balance-card"><div class="label">Group spend</div><div class="value">${money(total)}</div><div class="muted small-text">${all.length} ${all.length === 1 ? "expense" : "expenses"}</div></div>
      <div class="balance-card ${myOwes ? "owe" : ""}"><div class="label">You owe</div><div class="value">${money(myOwes)}</div><div class="muted small-text">${myOwes ? netNote || "Mark your share paid once you've paid" : "You're all square"}</div></div>
      <div class="balance-card ${myOwed ? "owed" : ""}"><div class="label">You're owed</div><div class="value">${money(myOwed)}</div><div class="muted small-text">${myOwed ? "Others still owe you for what you paid" : "Nobody owes you"}</div></div>
    </div>` : ""}
    <div class="two-col wide-left">
      <div>${expenses.length ? expenses.map((e) => expenseRow(e, ctx)).join("")
        : emptyState("No expenses yet", "Record a shared cost and it's split automatically. Everyone sees what they owe.", { iconName: "expenses", action: `<button class="btn primary" id="add-expense-empty">${icon("plus", 15)} Add the first expense</button>` })}${pager(res, "page")}</div>
      <div class="stack">
        <div class="card">
          <h3>Settle up</h3>
          ${payments.length ? `<p class="muted small-text">The fewest payments that clear every unpaid share.</p>
            <ul class="settle-list">${payments.map((p) => `<li>${person(p.from)}<span class="settle-arrow">${icon("arrow", 15)}</span>${person(p.to)}<span class="amount">${money(p.amount)}</span></li>`).join("")}</ul>`
            : `<p class="muted">${all.length ? "Everyone is settled up. 🎉" : "Nothing to settle yet."}</p>`}
        </div>
        <div class="card">
          <h3>Balances</h3>
          ${ctx.members.map((m) => {
            const c = net.get(m.trip_member_id) ?? 0;
            return `<div class="person-balance">${avatar(m.name, m.trip_member_id, "small")}<span>${esc(m.name)}</span>
              <span class="amt ${c < 0 ? "owes" : c > 0 ? "owed" : "muted"}">${c < 0 ? `owes ${money(-c / 100)}` : c > 0 ? `gets back ${money(c / 100)}` : "settled"}</span></div>`;
          }).join("")}
        </div>
      </div>
    </div>`;

  const refresh = (o = offset) => renderExpenses(panel, ctx, o);
  panel.querySelectorAll("[data-action=page]").forEach((b) => b.addEventListener("click", () => refresh(Number(b.dataset.offset))));

  panel.querySelectorAll("#add-expense, #add-expense-empty").forEach((btn) => btn.addEventListener("click", () => {
    const el = dialog(`<form class="modal-body stack"><h2>Add an expense</h2>${expenseForm(ctx)}
        <div class="actions"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary" type="submit">Add</button></div></form>`,
      async (v) => {
        const created = await attempt(() => api.post("/expenses", { trip_id: t.trip_id, ...expenseBody(v, ctx) }), "Expense added and split.");
        if (!created) return false;
        refresh(0);
      });
    wireSplitToggle(el);
  }));

  panel.querySelectorAll("[data-edit]").forEach((b) => b.addEventListener("click", () => {
    const e = expenses.find((x) => x.expense_id === Number(b.dataset.edit));
    const el = dialog(`<form class="modal-body stack"><h2>Edit expense</h2>
        <p class="notice">Changing the amount, payer or split recalculates everyone's share. That's blocked once anyone has paid.</p>${expenseForm(ctx, e)}
        <div class="actions"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary" type="submit">Save</button></div></form>`,
      async (v) => {
        const body = expenseBody(v, ctx);
        // Send the split only if it changed, so a description fix still works after someone has paid.
        const sameSplit = JSON.stringify(splitKey(body)) === JSON.stringify(splitKey(currentSplit(e)));
        if (sameSplit && body.amount === e.amount && body.paid_by === e.paid_by) {
          for (const k of ["amount", "paid_by", "split_method", "split_member_ids", "custom_allocations"]) delete body[k];
        }
        const res2 = await attempt(() => api.patch(`/expenses/${e.expense_id}`, body), "Expense updated.");
        if (!res2) return false;
        refresh();
      });
    wireSplitToggle(el);
  }));

  panel.querySelectorAll("[data-delete]").forEach((b) => b.addEventListener("click", async () => {
    if (!(await confirmDialog("Delete this expense?", "Delete"))) return;
    if (await attempt(() => api.del(`/expenses/${b.dataset.delete}`), "Expense deleted.") !== undefined) refresh(0);
  }));

  panel.querySelectorAll("[data-split]").forEach((b) => b.addEventListener("click", async () => {
    const res2 = await attempt(() => api.patch(`/expenses/${b.dataset.expense}/splits/${b.dataset.split}`, { payment_status: b.dataset.next }), b.dataset.next === "Paid" ? "Marked as paid." : "Marked as unpaid.");
    if (res2) refresh();
  }));
}
