// Options tab: Trip Options the group compares, as cards next to a map (like Wanderlog / TREK).
// Anyone proposes; the proposer edits their own Proposed option; the Organizer edits anything,
// deletes, and confirms Poll winners (Polls tab).
import { api, query } from "../api.js";
import { attempt, avatar, badge, confirmDialog, dateTime, dialog, emptyState, esc, icon, money, pager } from "../ui.js";
import { geocode, renderOptionsMap } from "../map.js";

export const OPTION_TYPES = ["Accommodation", "Activity", "Restaurant", "Transportation"];
export const OPTION_ICONS = { Accommodation: "🏨", Activity: "🎟️", Restaurant: "🍜", Transportation: "🚆" };
const BAND = { Accommodation: "#0e7c86", Activity: "#e0704f", Restaurant: "#c2851a", Transportation: "#3b5ba9" };
const PAGE_SIZE = 8;

const hasPin = (o) => o.location?.latitude != null && o.location?.longitude != null;

function optionCard(o, ctx) {
  const mine = o.added_by === ctx.me.trip_member_id;
  const canEdit = ctx.isOrganizer || (mine && o.status === "Proposed");
  const when = o.start_datetime ? `${dateTime(o.start_datetime)}${o.end_datetime ? ` – ${dateTime(o.end_datetime)}` : ""}` : "";
  const by = mine ? "you" : ctx.nameOf(o.added_by);
  return `<article class="card option ${o.status === "Confirmed" ? "confirmed" : ""}" data-option="${o.option_id}">
    <div class="option-band" style="background:${o.status === "Confirmed" ? "var(--success)" : BAND[o.option_type]}"></div>
    <div class="option-body">
      <div class="option-top">
        <span class="option-type">${OPTION_ICONS[o.option_type]} ${esc(o.option_type)}</span>
        ${badge(o.status, o.status === "Confirmed" ? "success" : "neutral")}
      </div>
      <h3>${esc(o.name)}</h3>
      <div class="option-price">${o.cost != null ? money(o.cost) : `<span class="muted small-text">No price yet</span>`}</div>
      ${o.description ? `<p class="small-text">${esc(o.description)}</p>` : ""}
      <dl class="facts">
        ${o.capacity ? `<dt>Fits</dt><dd>${o.capacity} ${o.capacity === 1 ? "person" : "people"}${o.capacity < ctx.members.length ? ` <span class="owes">· group is ${ctx.members.length}</span>` : ""}</dd>` : ""}
        ${when ? `<dt>When</dt><dd>${esc(when)}</dd>` : ""}
        ${o.location?.address ? `<dt>Where</dt><dd>${esc(o.location.address)}</dd>` : ""}
      </dl>
      <span class="person-cell small-text muted">${avatar(by === "you" ? ctx.me.name : by, o.added_by, "small")} Proposed by ${esc(by)}</span>
      <div class="actions left">
        ${hasPin(o) ? `<button class="locate-link" data-locate="${o.option_id}">${icon("map", 15)} Show on map</button>` : ""}
        ${o.external_link ? `<a class="btn ghost small" href="${esc(o.external_link)}" target="_blank" rel="noopener">Listing ↗</a>` : ""}
        ${canEdit ? `<button class="btn ghost small" data-edit="${o.option_id}">Edit</button>` : ""}
        ${ctx.isOrganizer ? `<button class="btn ghost danger-text small" data-delete="${o.option_id}">Delete</button>` : ""}
      </div>
    </div>
  </article>`;
}

function optionForm(o) {
  const loc = o?.location ?? {};
  return `
    ${o ? "" : `<label>Type<select name="option_type" required>${OPTION_TYPES.map((t) => `<option>${t}</option>`).join("")}</select></label>`}
    <label>Name<input name="name" required value="${esc(o?.name ?? "")}" placeholder="Shinjuku Family Hotel"></label>
    <label>Description <span class="optional">optional</span><textarea name="description" rows="2">${esc(o?.description ?? "")}</textarea></label>
    <div class="row">
      <label>Cost ($)<input name="cost" type="number" min="0" step="0.01" value="${o?.cost ?? ""}"></label>
      <label>Fits how many people<input name="capacity" type="number" min="1" step="1" value="${o?.capacity ?? ""}"></label>
    </div>
    <div class="row">
      <label>Starts<input name="start_datetime" type="datetime-local" value="${o?.start_datetime ?? ""}"></label>
      <label>Ends<input name="end_datetime" type="datetime-local" value="${o?.end_datetime ?? ""}"></label>
    </div>
    <label>Address
      <span class="locate-row"><input name="address" value="${esc(loc.address ?? "")}" placeholder="3-38-1 Shinjuku, Tokyo"><button type="button" class="btn ghost small" id="find-on-map">${icon("pin", 15)} Find on map</button></span>
    </label>
    <input type="hidden" name="latitude" value="${loc.latitude ?? ""}"><input type="hidden" name="longitude" value="${loc.longitude ?? ""}">
    <span class="locate-result" id="locate-result">${loc.latitude != null ? "✓ Pinned on the map" : ""}</span>
    <label>Link<input name="external_link" type="url" placeholder="https://" value="${esc(o?.external_link ?? "")}"></label>`;
}

/** "Find on map": looks the address up on OpenStreetMap and keeps the coordinates in the form. */
function wireLocate(el) {
  const form = el.querySelector("form");
  const out = el.querySelector("#locate-result");
  form.address.addEventListener("input", () => {
    form.latitude.value = "";
    form.longitude.value = "";
    out.textContent = "";
  });
  el.querySelector("#find-on-map").addEventListener("click", async () => {
    const address = form.address.value.trim();
    if (!address) return (out.textContent = "Type an address first.");
    out.textContent = "Searching…";
    const hit = await geocode(address).catch(() => null);
    if (!hit) {
      out.innerHTML = `<span class="owes">Couldn't find that address. It will be saved without a map pin.</span>`;
      return;
    }
    form.latitude.value = hit.latitude;
    form.longitude.value = hit.longitude;
    out.textContent = `✓ Found: ${hit.label}`;
  });
}

function optionBody(v, creating) {
  let location = null;
  if (v.address || v.latitude) {
    location = {};
    if (v.address) location.address = v.address;
    if (v.latitude && v.longitude) Object.assign(location, { latitude: Number(v.latitude), longitude: Number(v.longitude) });
  }
  const body = {
    name: v.name,
    description: v.description || null,
    cost: v.cost === "" ? null : Number(v.cost),
    capacity: v.capacity === "" ? null : Number(v.capacity),
    start_datetime: v.start_datetime || null,
    end_datetime: v.end_datetime || null,
    location,
    external_link: v.external_link || null,
  };
  if (creating) {
    body.option_type = v.option_type;
    for (const k of Object.keys(body)) if (body[k] === null) delete body[k];
  }
  return body;
}

export async function renderOptions(panel, ctx, state = { option_type: "", status: "", sort_by: "created_at", offset: 0 }) {
  const t = ctx.trip;
  const sortOrder = state.sort_by === "created_at" ? "desc" : "asc";
  const res = await attempt(() => api.get("/tripoptions" + query({ trip_id: t.trip_id, option_type: state.option_type, status: state.status, sort_by: state.sort_by, sort_order: sortOrder, limit: PAGE_SIZE, offset: state.offset })));
  if (!res) return;
  const pinned = res.data.filter(hasPin);
  const filtered = state.option_type || state.status;

  panel.innerHTML = `
    <div class="section-head">
      <div><h2>Options</h2><p class="muted">Places to stay, things to do, where to eat and how to get around. Put the best ones to a vote.</p></div>
      <button class="btn primary small" id="add-option">${icon("plus", 15)} Propose an option</button>
    </div>
    <div class="filters">
      <label>Type<select data-filter="option_type"><option value="">All types</option>${OPTION_TYPES.map((x) => `<option ${x === state.option_type ? "selected" : ""}>${x}</option>`).join("")}</select></label>
      <label>Status<select data-filter="status"><option value="">Any status</option>${["Proposed", "Confirmed"].map((x) => `<option ${x === state.status ? "selected" : ""}>${x}</option>`).join("")}</select></label>
      <label>Sort<select data-filter="sort_by">${[["created_at", "Newest first"], ["cost", "Cheapest first"], ["name", "Name"]].map(([v, l]) => `<option value="${v}" ${v === state.sort_by ? "selected" : ""}>${l}</option>`).join("")}</select></label>
    </div>
    ${res.data.length ? `
      <div class="options-layout ${pinned.length ? "" : "no-map"}">
        <div><div class="option-list">${res.data.map((o) => optionCard(o, ctx)).join("")}</div>${pager(res, "page")}</div>
        ${pinned.length ? `<div class="sticky"><div class="options-map" id="options-map"></div><p class="muted small-text">${pinned.length} of ${res.data.length} on this page have a map pin.</p></div>` : ""}
      </div>`
    : emptyState(filtered ? "Nothing matches these filters" : "No options yet",
        filtered ? "Try another type or status." : "Propose a hotel, an activity, a restaurant or transport. Add an address to see it on the map.",
        { iconName: "options", action: filtered ? "" : `<button class="btn primary" id="add-option-empty">${icon("plus", 15)} Propose the first option</button>` })}`;

  const rerender = (changes) => renderOptions(panel, ctx, { ...state, ...changes });
  panel.querySelectorAll("[data-filter]").forEach((s) => s.addEventListener("change", () => rerender({ [s.dataset.filter]: s.value, offset: 0 })));
  panel.querySelectorAll("[data-action=page]").forEach((b) => b.addEventListener("click", () => rerender({ offset: Number(b.dataset.offset) })));

  const mapEl = panel.querySelector("#options-map");
  const map = mapEl
    ? await renderOptionsMap(mapEl, res.data, (o) => `<strong>${esc(o.name)}</strong>${esc(o.option_type)} · ${money(o.cost)}${o.status === "Confirmed" ? " · Confirmed" : ""}`)
    : null;
  panel.querySelectorAll("[data-locate]").forEach((b) => b.addEventListener("click", () => {
    map?.focus(Number(b.dataset.locate));
    if (window.innerWidth <= 900) mapEl?.scrollIntoView({ behavior: "smooth", block: "center" });
  }));

  panel.querySelectorAll("#add-option, #add-option-empty").forEach((btn) => btn.addEventListener("click", () => {
    const el = dialog(`<form class="modal-body stack"><h2>Propose an option</h2>${optionForm(null)}
        <div class="actions"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary" type="submit">Propose</button></div></form>`,
      async (v) => {
        const res2 = await attempt(() => api.post("/tripoptions", { trip_id: t.trip_id, ...optionBody(v, true) }), "Option proposed.");
        if (!res2) return false;
        rerender({ offset: 0 });
      });
    wireLocate(el);
  }));

  panel.querySelectorAll("[data-edit]").forEach((b) => b.addEventListener("click", () => {
    const o = res.data.find((x) => x.option_id === Number(b.dataset.edit));
    const warn = o.status === "Confirmed" ? `<p class="notice">Changing cost, capacity, dates or location sends this option back to Proposed for re-confirmation.</p>` : "";
    const el = dialog(`<form class="modal-body stack"><h2>Edit option</h2>${warn}${optionForm(o)}
        <div class="actions"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary" type="submit">Save</button></div></form>`,
      async (v) => {
        const res2 = await attempt(() => api.patch(`/tripoptions/${o.option_id}`, optionBody(v, false)), "Option updated.");
        if (!res2) return false;
        rerender({});
      });
    wireLocate(el);
  }));

  panel.querySelectorAll("[data-delete]").forEach((b) => b.addEventListener("click", async () => {
    const o = res.data.find((x) => x.option_id === Number(b.dataset.delete));
    if (!(await confirmDialog(`Delete "${o.name}"?`, "Delete"))) return;
    if (await attempt(() => api.del(`/tripoptions/${o.option_id}`), "Option deleted.") !== undefined) rerender({ offset: 0 });
  }));
}
