// "My trips": the Trips the signed-in User belongs to (paginated, soonest first), and creating one.
import { api, query, session } from "../api.js";
import { attempt, avatarStack, badge, coverStyle, dateRange, dialog, esc, icon, list, nights, pager, tripTiming } from "../ui.js";
import { go } from "../app.js";
import { applyCoverPhotos } from "../photos.js";

const PAGE_SIZE = 5;

export async function renderTrips(root, offset = 0) {
  root.innerHTML = `<p class="muted">Loading your trips…</p>`;
  const res = await attempt(() => api.get("/trips" + query({ sort_by: "start_date", sort_order: "asc", limit: PAGE_SIZE, offset })));
  if (!res) return;
  // "Who's going" on each card.
  const members = await Promise.all(res.data.map((t) => api.get(`/trips/${t.trip_id}/members`).then((r) => r.data).catch(() => [])));

  const first = session.user?.first_name ?? "";
  root.innerHTML = `
    <div class="page-head">
      <div><h1>${first ? `Hi ${esc(first)}, where to next?` : "My trips"}</h1><p class="muted">Trips you organize or were invited to, soonest first.</p></div>
      <button class="btn primary" id="new-trip">${icon("plus", 16)} New trip</button>
    </div>
    <div class="grid">
      ${res.data.map((t, i) => tripCard(t, members[i])).join("")}
      ${offset === 0 ? `<button class="new-trip-card" id="new-trip-tile">${icon("plus", 26)}<span>Plan a new trip</span><small class="muted">Invite people once it's created</small></button>` : ""}
    </div>
    ${pager(res, "page")}`;

  applyCoverPhotos(root);
  root.querySelectorAll("#new-trip, #new-trip-tile").forEach((b) => b.addEventListener("click", () => openCreateTrip()));
  root.querySelectorAll("[data-action=page]").forEach((b) => b.addEventListener("click", () => renderTrips(root, Number(b.dataset.offset))));
}

function tripCard(t, members) {
  const timing = tripTiming(t.start_date, t.end_date);
  const n = nights(t.start_date, t.end_date);
  return `<a class="card trip-card" href="#/trips/${t.trip_id}">
    <div class="trip-cover" style="${coverStyle(t.destination)}" data-cover="${esc(t.destination)}">
      ${badge(timing.label, "on-cover")}
      ${badge(t.my_role, "on-cover")}
      <span class="initial">${esc(t.destination.slice(0, 2))}</span>
    </div>
    <div class="trip-card-body">
      <h3>${esc(t.trip_name)}</h3>
      <span class="trip-meta">${icon("pin", 15)} ${esc(t.destination)}</span>
      <span class="trip-meta">${icon("calendar", 15)} ${dateRange(t.start_date, t.end_date)} · ${n} ${n === 1 ? "night" : "nights"}</span>
      <div class="trip-card-foot">${avatarStack(members, 5)}<span class="muted small-text">${t.member_count} ${t.member_count === 1 ? "traveller" : "travellers"}</span></div>
    </div>
  </a>`;
}

function openCreateTrip() {
  dialog(`<form class="modal-body stack">
      <h2>Plan a new trip</h2>
      <label>Where are you going?<input name="destination" required placeholder="Tokyo"></label>
      <label>Trip name<input name="trip_name" required placeholder="Tokyo Spring 2027"></label>
      <div class="row">
        <label>Start date<input name="start_date" type="date" required></label>
        <label>End date<input name="end_date" type="date" required></label>
      </div>
      <label>Description <span class="optional">optional</span><textarea name="description" rows="2" placeholder="What's the trip about?"></textarea></label>
      <details><summary>Your planning preferences <span class="optional">optional</span></summary>
        <label>Dietary restrictions<input name="dietary_restrictions" placeholder="e.g. halal, vegetarian"></label>
        <label>Allergies<input name="allergies" placeholder="e.g. peanut"></label>
      </details>
      <p class="muted small-text">You'll be the Organizer: you invite people, run polls and confirm decisions.</p>
      <div class="actions"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary" type="submit">Create trip</button></div>
    </form>`,
    async (v) => {
      const profile = {};
      if (v.dietary_restrictions) profile.dietary_restrictions = list(v.dietary_restrictions);
      if (v.allergies) profile.allergies = list(v.allergies);
      const body = { trip_name: v.trip_name, destination: v.destination, start_date: v.start_date, end_date: v.end_date };
      if (v.description) body.description = v.description;
      if (Object.keys(profile).length) body.organizer_profile = profile;
      const res = await attempt(() => api.post("/trips", body), "Trip created.");
      if (!res) return false;
      go(`/trips/${res.data.trip_id}`);
    });
}
