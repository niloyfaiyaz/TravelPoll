// Invitations tab (Organizer only): invite by email, copy the invitation link, revoke.
import { api, query } from "../api.js";
import { attempt, avatar, badge, confirmDialog, date, dialog, emptyState, esc, icon } from "../ui.js";

const TONE = { Pending: "warning", Accepted: "success", Expired: "soft", Revoked: "soft" };

export const inviteLink = (tripId, invitationId, token) =>
  `${location.origin}/#/invite/${tripId}/${invitationId}/${encodeURIComponent(token)}`;

export async function renderInvitations(panel, ctx, status = "") {
  const t = ctx.trip;
  const res = await attempt(() => api.get(`/trips/${t.trip_id}/invitations` + query({ status })));
  if (!res) return;

  panel.innerHTML = `
    <div class="section-head">
      <div><h2>Invitations</h2><p class="muted">Only you can see this. People join by opening their link and signing in with the invited email.</p></div>
      <button class="btn primary small" id="invite">${icon("plus", 15)} Invite someone</button>
    </div>
    <div class="filters">
        <label>Status<select id="status-filter"><option value="">All</option>${["Pending", "Accepted", "Expired", "Revoked"].map((s) => `<option ${s === status ? "selected" : ""}>${s}</option>`).join("")}</select></label>
    </div>
    ${res.data.length ? `<div class="table-card card"><table>
      <thead><tr><th>Email</th><th>Status</th><th>Sent</th><th>Expires</th><th></th></tr></thead>
      <tbody>${res.data.map((i) => `<tr>
        <td><span class="person-cell">${avatar(i.invitee_email, i.invitee_email, "small")}${esc(i.invitee_email)}</span></td>
        <td>${badge(i.status, TONE[i.status])}</td>
        <td>${date(i.created_at)}</td>
        <td>${i.status === "Pending" ? date(i.expires_at) : "—"}</td>
        <td class="right">${i.status === "Pending" ? `<button class="btn ghost danger-text small" data-revoke="${i.invitation_id}">Revoke</button>` : ""}</td>
      </tr>`).join("")}</tbody></table></div>` : emptyState(status ? `No ${status.toLowerCase()} invitations` : "No invitations yet", "Invite people by email; they join after signing in with that address.", { iconName: "invitations", action: status ? "" : `<button class="btn primary" id="invite-empty">${icon("plus", 15)} Send the first invitation</button>` })}`;

  panel.querySelector("#status-filter").addEventListener("change", (e) => renderInvitations(panel, ctx, e.target.value));

  panel.querySelectorAll("#invite, #invite-empty").forEach((btn) => btn.addEventListener("click", () =>
    dialog(`<form class="modal-body stack"><h2>Invite to ${esc(t.trip_name)}</h2>
        <label>Email address<input name="invitee_email" type="email" required placeholder="friend@example.com"></label>
        <p class="muted small-text">They must sign in with this email to accept. The invitation expires in 7 days.</p>
        <div class="actions"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary" type="submit">Create invitation</button></div></form>`,
      async (v) => {
        const created = await attempt(() => api.post(`/trips/${t.trip_id}/invitations`, v));
        if (!created) return false;
        showLink(created.data, t, () => renderInvitations(panel, ctx, status));
      })));

  panel.querySelectorAll("[data-revoke]").forEach((b) => b.addEventListener("click", async () => {
    if (!(await confirmDialog("Revoke this invitation? The link will stop working.", "Revoke"))) return;
    if (await attempt(() => api.del(`/trips/${t.trip_id}/invitations/${b.dataset.revoke}`), "Invitation revoked.") !== undefined) renderInvitations(panel, ctx, status);
  }));
}

function showLink(invitation, trip, onClose) {
  const link = inviteLink(trip.trip_id, invitation.invitation_id, invitation.invitation_token);
  const el = dialog(`<div class="modal-body stack">
      <h2>Invitation created</h2>
      <p>Send this link to <strong>${esc(invitation.invitee_email)}</strong>. Email sending isn't set up yet, so copy it from here.</p>
      <div class="copy-row"><input readonly value="${esc(link)}" id="invite-link"><button class="btn primary small" id="copy">Copy</button></div>
      <div class="actions"><button class="btn ghost" data-close>Done</button></div>
    </div>`);
  el.querySelector("#copy").addEventListener("click", async () => {
    el.querySelector("#invite-link").select();
    await navigator.clipboard?.writeText(link).catch(() => {});
    el.querySelector("#copy").textContent = "Copied";
  });
  el.addEventListener("close", onClose);
}
