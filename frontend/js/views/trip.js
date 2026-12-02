// One Trip: a cover header, tabs for each part of the planning, and the Overview tab.
import { api } from "../api.js";
import { attempt, avatarStack, badge, confirmDialog, coverStyle, dateRange, dialog, esc, icon, money, nights, tripTiming } from "../ui.js";
import { go } from "../app.js";
import { applyCoverPhotos } from "../photos.js";
import { renderMembers } from "./members.js";
import { renderInvitations } from "./invitations.js";
import { OPTION_ICONS, renderOptions } from "./options.js";
import { renderPolls } from "./polls.js";
import { renderExpenses } from "./expenses.js";

const TABS = [
  { id: "overview", label: "Overview", icon: "overview" },
  { id: "members", label: "People", icon: "people" },
  { id: "options", label: "Options", icon: "options" },
  { id: "polls", label: "Polls", icon: "polls" },
  { id: "expenses", label: "Expenses", icon: "expenses" },
  { id: "invitations", label: "Invitations", icon: "invitations", organizerOnly: true },
];

/** Loads what every tab needs: the Trip (with my role) and its members. */
async function loadContext(tripId) {
  const [trip, members] = await Promise.all([api.get(`/trips/${tripId}`), api.get(`/trips/${tripId}/members`)]);
  const byId = new Map(members.data.map((m) => [m.trip_member_id, m]));
  return {
    trip: trip.data,
    members: members.data,
    me: byId.get(trip.data.my_trip_member_id),
    isOrganizer: trip.data.my_role === "Organizer",
    nameOf: (id) => byId.get(id)?.name ?? "Former member",
    memberOf: (id) => byId.get(id),
  };
}

export async function renderTrip(root, tripId, tab) {
  root.innerHTML = `<p class="muted">Loading trip…</p>`;
  let ctx;
  try {
    ctx = await loadContext(tripId);
  } catch (err) {
    root.innerHTML = `<div class="empty narrow"><p class="empty-title">${err.status === 404 ? "Trip not found" : "Could not load this trip"}</p>
      <p class="muted">${err.status === 404 ? "It may have been deleted, or you're not a member of it." : esc(err.message)}</p>
      <a class="btn ghost" href="#/trips">Back to my trips</a></div>`;
    return;
  }
  const tabs = TABS.filter((t) => !t.organizerOnly || ctx.isOrganizer);
  if (!tabs.some((t) => t.id === tab)) tab = "overview";
  const t = ctx.trip;
  const timing = tripTiming(t.start_date, t.end_date);
  const n = nights(t.start_date, t.end_date);

  root.innerHTML = `
    <a class="back" href="#/trips">← My trips</a>
    <header class="trip-hero" style="${coverStyle(t.destination)}" data-cover="${esc(t.destination)}" data-credit>
      <span class="initial">${esc(t.destination.slice(0, 2))}</span>
      <div class="hero-top">
        <div>
          <h1>${esc(t.trip_name)}</h1>
          <div class="hero-meta">
            <span>${icon("pin", 16)} ${esc(t.destination)}</span>
            <span>${icon("calendar", 16)} ${dateRange(t.start_date, t.end_date)} · ${n} ${n === 1 ? "night" : "nights"}</span>
          </div>
        </div>
        ${badge(timing.label, "on-cover")}
      </div>
      <div class="hero-foot">
        <span class="hero-meta">${avatarStack(ctx.members, 6)} <span>${ctx.members.length} ${ctx.members.length === 1 ? "traveller" : "travellers"}</span></span>
        ${badge(t.my_role === "Organizer" ? "You're the Organizer" : "You're a Participant", "on-cover")}
      </div>
    </header>
    <nav class="tabs" aria-label="Trip sections">${tabs.map((x) => `<a href="#/trips/${t.trip_id}/${x.id}" class="${x.id === tab ? "active" : ""}">${icon(x.icon, 16)}${x.label}</a>`).join("")}</nav>
    <section id="tab"></section>`;

  applyCoverPhotos(root);
  const panel = root.querySelector("#tab");
  ctx.reload = () => renderTrip(root, tripId, tab);
  const views = { overview: renderOverview, members: renderMembers, invitations: renderInvitations, options: renderOptions, polls: renderPolls, expenses: renderExpenses };
  await views[tab](panel, ctx);
}

async function renderOverview(panel, ctx) {
  const t = ctx.trip;
  const base = `#/trips/${t.trip_id}`;
  const [options, polls, expenses] = await Promise.all([
    api.get(`/tripoptions?trip_id=${t.trip_id}&limit=100`),
    api.get(`/polls?trip_id=${t.trip_id}&limit=100`),
    api.get(`/expenses?trip_id=${t.trip_id}&limit=100`),
  ]).catch(() => [{ data: [] }, { data: [] }, { data: [] }]);
  const confirmed = options.data.filter((o) => o.status === "Confirmed");
  const openPolls = polls.data.filter((p) => p.status === "Open");
  const spent = expenses.data.reduce((s, e) => s + e.amount, 0);
  const registered = ctx.members.filter((m) => m.user_id !== null).length;

  // The planning journey from the spec: invite, propose, decide, confirm, split costs.
  const steps = [
    { done: registered > 1, title: "Invite your travel companions", hint: "Everyone who joins can propose and vote.", href: ctx.isOrganizer ? `${base}/invitations` : `${base}/members`, cta: ctx.isOrganizer ? "Invite" : "See people" },
    { done: options.data.length > 0, title: "Propose places and activities", hint: "Hotels, things to do, restaurants, transport.", href: `${base}/options`, cta: "Add options" },
    { done: polls.data.some((p) => p.status !== "Draft"), title: "Vote on the options", hint: "A poll settles it without a long group chat.", href: `${base}/polls`, cta: ctx.isOrganizer ? "Start a poll" : "Go to polls" },
    { done: confirmed.length > 0, title: "Confirm the winners", hint: "Confirmed options become the plan.", href: `${base}/polls`, cta: "Review results" },
    { done: expenses.data.length > 0, title: "Track shared costs", hint: "Split costs and see who owes what.", href: `${base}/expenses`, cta: "Add an expense" },
  ];
  const doneCount = steps.filter((s) => s.done).length;

  panel.innerHTML = `
    <div class="stats">
      <a class="stat" href="${base}/members"><span class="stat-label">${icon("people", 16)} Travellers</span><span class="stat-num">${ctx.members.length}</span></a>
      <a class="stat" href="${base}/options"><span class="stat-label">${icon("options", 16)} Options</span><span class="stat-num">${options.total_count ?? options.data.length}</span><span class="small-text">${confirmed.length} confirmed</span></a>
      <a class="stat" href="${base}/polls"><span class="stat-label">${icon("polls", 16)} Open polls</span><span class="stat-num">${openPolls.length}</span><span class="small-text">${openPolls.length ? "Waiting for votes" : "None right now"}</span></a>
      <a class="stat" href="${base}/expenses"><span class="stat-label">${icon("expenses", 16)} Spent so far</span><span class="stat-num">${money(spent)}</span></a>
    </div>
    <div class="two-col">
      <div class="card progress-card">
        <h3>Trip planning progress</h3>
        <p class="muted small-text">${doneCount} of ${steps.length} steps done${doneCount === steps.length ? " — you're all set!" : ""}</p>
        <div class="progress-bar"><span style="width:${(doneCount / steps.length) * 100}%"></span></div>
        <ol class="steps">${steps.map((s, i) => `<li class="step ${s.done ? "done" : ""}">
          <span class="step-dot">${s.done ? icon("check", 14) : i + 1}</span>
          <span class="step-text"><strong>${s.title}</strong><span class="muted small-text">${s.hint}</span></span>
          ${s.done ? "" : `<a href="${s.href}">${s.cta} ${icon("arrow", 14)}</a>`}
        </li>`).join("")}</ol>
      </div>
      <div class="stack">
        <div class="card">
          <h3>The plan so far</h3>
          ${confirmed.length ? `<ul class="plan-list">${confirmed.map((o) => `<li><span class="plan-icon">${OPTION_ICONS[o.option_type]}</span>
              <span><strong>${esc(o.name)}</strong><br><span class="muted small-text">${esc(o.option_type)}${o.cost != null ? ` · ${money(o.cost)}` : ""}</span></span></li>`).join("")}</ul>`
            : `<p class="muted">Nothing confirmed yet. Winning options from your polls show up here.</p>`}
        </div>
        <div class="card">
          <h3>About this trip</h3>
          <p>${t.description ? esc(t.description) : `<span class="muted">No description yet.</span>`}</p>
          ${ctx.isOrganizer ? `<div class="actions left"><button class="btn ghost small" id="edit-trip">Edit details</button><button class="btn ghost danger-text small" id="delete-trip">Delete trip</button></div>` : ""}
        </div>
      </div>
    </div>`;

  panel.querySelector("#edit-trip")?.addEventListener("click", () =>
    dialog(`<form class="modal-body stack">
        <h2>Edit trip</h2>
        <label>Trip name<input name="trip_name" required value="${esc(t.trip_name)}"></label>
        <label>Destination<input name="destination" required value="${esc(t.destination)}"></label>
        <div class="row">
          <label>Start date<input name="start_date" type="date" required value="${t.start_date}"></label>
          <label>End date<input name="end_date" type="date" required value="${t.end_date}"></label>
        </div>
        <label>Description<textarea name="description" rows="3">${esc(t.description ?? "")}</textarea></label>
        <div class="actions"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary" type="submit">Save</button></div>
      </form>`,
      async (v) => {
        const res = await attempt(() => api.patch(`/trips/${t.trip_id}`, { ...v, description: v.description || null }), "Trip updated.");
        if (!res) return false;
        ctx.reload();
      }));

  panel.querySelector("#delete-trip")?.addEventListener("click", async () => {
    if (!(await confirmDialog(`Delete "${t.trip_name}"? Everyone in it will lose access.`, "Delete trip"))) return;
    if (await attempt(() => api.del(`/trips/${t.trip_id}`), "Trip deleted.") !== undefined) go("/trips");
  });
}
