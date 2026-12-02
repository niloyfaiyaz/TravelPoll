// Accepting an invitation from a link: #/invite/<tripId>/<invitationId>/<token>
import { api, session } from "../api.js";
import { attempt, esc, formValues, icon, list } from "../ui.js";
import { go } from "../app.js";

export function renderInvite(root, [tripId, invitationId, token]) {
  if (!tripId || !invitationId || !token) {
    root.innerHTML = `<div class="empty"><p class="empty-title">This invitation link is incomplete.</p><a class="btn ghost" href="#/trips">Go to my trips</a></div>`;
    return;
  }
  const user = session.user;
  root.innerHTML = `
    <div class="card narrow stack invite-card">
      <div class="empty-icon">${icon("invitations", 26)}</div>
      <h1>You're invited to a trip</h1>
      <p class="muted">Join to see the plan, propose options, vote in polls and split costs with the group.</p>
      <p>You're signed in as <strong>${esc(user.email)}</strong>. The invitation only works for the email address it was sent to.</p>
      <form id="accept" class="stack">
        <details><summary>Add your planning preferences <span class="optional">optional</span></summary>
          <label>Dietary restrictions<input name="dietary_restrictions" placeholder="e.g. vegetarian"></label>
          <label>Allergies<input name="allergies" placeholder="e.g. shellfish"></label>
        </details>
        <div class="actions left"><button class="btn primary" type="submit">Join the trip</button><a class="btn ghost" href="#/trips">Not now</a></div>
      </form>
    </div>`;

  root.querySelector("#accept").addEventListener("submit", async (e) => {
    e.preventDefault();
    const v = formValues(e.target);
    const body = { invitation_token: token };
    if (v.dietary_restrictions) body.dietary_restrictions = list(v.dietary_restrictions);
    if (v.allergies) body.allergies = list(v.allergies);
    const res = await attempt(() => api.post(`/trips/${tripId}/invitations/${invitationId}/acceptance`, body), "Welcome aboard!");
    if (res) go(`/trips/${res.data.trip.trip_id}`);
  });
}
