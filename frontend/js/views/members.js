// People tab: Trip Members. Organizers add non-user members, change roles and remove people;
// everyone edits their own planning preferences. Other members' personal details stay hidden.
import { api } from "../api.js";
import { attempt, avatar, badge, confirmDialog, date, dialog, esc, icon, list } from "../ui.js";

const joinList = (xs) => (xs?.length ? xs.join(", ") : "");

function memberCard(m, ctx) {
  const isMe = m.trip_member_id === ctx.me.trip_member_id;
  const tags = [
    m.role ? badge(m.role, m.role === "Organizer" ? "accent" : "neutral") : badge("No account", "soft"),
    isMe ? badge("You", "success") : "",
  ].join(" ");
  let facts;
  if (m.restricted_fields) {
    facts = `<div class="locked">🔒 Personal details are visible to the Organizer only.</div>`;
  } else {
    const rows = [
      m.date_of_birth && ["Born", date(m.date_of_birth)],
      m.dietary_restrictions?.length && ["Diet", joinList(m.dietary_restrictions)],
      m.allergies?.length && ["Allergies", joinList(m.allergies)],
      m.accessibility_needs?.length && ["Access", joinList(m.accessibility_needs)],
      m.trip_preferences?.budget_preference && ["Budget", m.trip_preferences.budget_preference],
      m.trip_preferences?.activity_preferences?.length && ["Likes", joinList(m.trip_preferences.activity_preferences)],
    ].filter(Boolean);
    facts = rows.length
      ? `<dl class="facts">${rows.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>`
      : `<p class="muted small-text">${isMe ? "Add your diet, allergies and preferences so the group can plan around them." : "No planning details yet."}</p>`;
  }

  const actions = [];
  if (isMe || (ctx.isOrganizer && m.user_id === null)) actions.push(`<button class="btn ghost small" data-edit="${m.trip_member_id}">${isMe ? "Edit my details" : "Edit details"}</button>`);
  if (ctx.isOrganizer && m.user_id !== null && !isMe) {
    const next = m.role === "Organizer" ? "Participant" : "Organizer";
    actions.push(`<button class="btn ghost small" data-role="${m.trip_member_id}" data-next="${next}">Make ${next}</button>`);
  }
  if (ctx.isOrganizer && !isMe) actions.push(`<button class="btn ghost danger-text small" data-remove="${m.trip_member_id}">Remove</button>`);

  return `<div class="card member">
    <div class="member-head">${avatar(m.name, m.trip_member_id, "big")}<div><h3>${esc(m.name)}</h3><div>${tags}</div></div></div>
    ${facts}
    ${actions.length ? `<div class="actions left">${actions.join("")}</div>` : ""}
  </div>`;
}

function detailsForm(m, { withName }) {
  const p = m?.trip_preferences ?? {};
  return `
    ${withName ? `<label>Name<input name="name" required value="${esc(m?.name ?? "")}"></label>` : ""}
    <label>Date of birth <span class="optional">helps with age limits</span><input name="date_of_birth" type="date" value="${m?.date_of_birth ?? ""}"></label>
    <label>Dietary restrictions <span class="optional">comma-separated</span><input name="dietary_restrictions" value="${esc(joinList(m?.dietary_restrictions))}" placeholder="e.g. vegetarian"></label>
    <label>Allergies<input name="allergies" value="${esc(joinList(m?.allergies))}" placeholder="e.g. peanut"></label>
    <label>Accessibility needs<input name="accessibility_needs" value="${esc(joinList(m?.accessibility_needs))}" placeholder="e.g. step-free access"></label>
    <div class="row">
      <label>Budget<select name="budget_preference"><option value="">—</option>${["Low", "Medium", "High"].map((b) => `<option ${p.budget_preference === b ? "selected" : ""}>${b}</option>`).join("")}</select></label>
      <label>Activities they like<input name="activity_preferences" value="${esc(joinList(p.activity_preferences))}" placeholder="e.g. temples, food"></label>
    </div>`;
}

function detailsBody(v, withName) {
  const prefs = {};
  if (v.budget_preference) prefs.budget_preference = v.budget_preference;
  if (v.activity_preferences) prefs.activity_preferences = list(v.activity_preferences);
  const body = {
    date_of_birth: v.date_of_birth || null,
    dietary_restrictions: list(v.dietary_restrictions),
    allergies: list(v.allergies),
    accessibility_needs: list(v.accessibility_needs),
    trip_preferences: Object.keys(prefs).length ? prefs : null,
  };
  if (withName) body.name = v.name;
  return body;
}

export async function renderMembers(panel, ctx) {
  const t = ctx.trip;
  const kids = ctx.members.filter((m) => m.user_id === null).length;
  panel.innerHTML = `
    <div class="section-head">
      <div><h2>Who's going</h2><p class="muted">${ctx.members.length} ${ctx.members.length === 1 ? "traveller" : "travellers"}${kids ? `, including ${kids} without an account` : ""}. Everyone counts toward headcount and room sizes.</p></div>
      ${ctx.isOrganizer ? `<div class="actions"><a class="btn ghost small" href="#/trips/${t.trip_id}/invitations">${icon("invitations", 15)} Invite people</a><button class="btn primary small" id="add-member">${icon("plus", 15)} Add a child or dependent</button></div>` : ""}
    </div>
    <div class="grid">${ctx.members.map((m) => memberCard(m, ctx)).join("")}</div>`;

  panel.querySelector("#add-member")?.addEventListener("click", () =>
    dialog(`<form class="modal-body stack"><h2>Add someone without an account</h2>
        <p class="muted small-text">For kids or anyone travelling who won't sign in. They count toward headcount but can't vote.</p>
        ${detailsForm(null, { withName: true })}
        <div class="actions"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary" type="submit">Add</button></div></form>`,
      async (v) => {
        const res = await attempt(() => api.post(`/trips/${t.trip_id}/members`, detailsBody(v, true)), `${v.name} added.`);
        if (!res) return false;
        ctx.reload();
      }));

  panel.querySelectorAll("[data-edit]").forEach((b) => b.addEventListener("click", () => {
    const m = ctx.members.find((x) => x.trip_member_id === Number(b.dataset.edit));
    const withName = m.user_id === null;
    dialog(`<form class="modal-body stack"><h2>${m.trip_member_id === ctx.me.trip_member_id ? "Your planning details" : esc(m.name)}</h2>${detailsForm(m, { withName })}
        <div class="actions"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary" type="submit">Save</button></div></form>`,
      async (v) => {
        const res = await attempt(() => api.patch(`/trips/${t.trip_id}/members/${m.trip_member_id}`, detailsBody(v, withName)), "Saved.");
        if (!res) return false;
        ctx.reload();
      });
  }));

  panel.querySelectorAll("[data-role]").forEach((b) => b.addEventListener("click", async () => {
    const res = await attempt(() => api.patch(`/trips/${t.trip_id}/members/${b.dataset.role}`, { role: b.dataset.next }), "Role updated.");
    if (res) ctx.reload();
  }));

  panel.querySelectorAll("[data-remove]").forEach((b) => b.addEventListener("click", async () => {
    const m = ctx.members.find((x) => x.trip_member_id === Number(b.dataset.remove));
    if (!(await confirmDialog(`Remove ${m.name} from this trip?`, "Remove"))) return;
    if (await attempt(() => api.del(`/trips/${t.trip_id}/members/${m.trip_member_id}`), `${m.name} removed.`) !== undefined) ctx.reload();
  }));
}
