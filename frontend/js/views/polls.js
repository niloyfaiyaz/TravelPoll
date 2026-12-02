// Polls tab, laid out like Rallly: one row per option with a bar, the leader highlighted, turnout,
// and (for the Organizer) who voted for what. The Organizer creates, opens and closes Polls and
// confirms the winner; everyone votes once per Poll and can change it while it is Open.
import { api } from "../api.js";
import { attempt, avatarStack, badge, confirmDialog, dialog, emptyState, esc, icon, money, toast } from "../ui.js";
import { OPTION_ICONS, OPTION_TYPES } from "./options.js";

const TONE = { Draft: "soft", Open: "warning", Closed: "neutral" };
const STATUS_LABEL = { Draft: "Draft", Open: "Voting open", Closed: "Closed" };

async function pollCard(poll, ctx, optionsById) {
  const results = poll.final_result || poll.live_results;
  const multiple = poll.voting_method === "Multiple Choice";
  const [myVote, allVotes] = await Promise.all([
    poll.my_vote_id ? api.get(`/polls/${poll.poll_id}/votes/${poll.my_vote_id}`).then((r) => r.data).catch(() => null) : null,
    ctx.isOrganizer && poll.status !== "Draft" ? api.get(`/polls/${poll.poll_id}/votes`).then((r) => r.data).catch(() => []) : [],
  ]);
  const chosen = new Set(myVote?.selected_trip_option_ids ?? []);
  const votesFor = new Map((results?.tally ?? []).map((r) => [r.trip_option_id, r.votes]));
  const max = Math.max(1, ...votesFor.values());
  const winners = new Set(results?.winning_option_ids ?? []);
  const confirmed = new Set(results?.confirmed_option_ids ?? []);
  const votersFor = (id) => allVotes.filter((v) => v.selected_trip_option_ids.includes(id)).map((v) => ctx.memberOf(v.trip_member_id)).filter(Boolean);

  const eligible = ctx.members.filter((m) => m.user_id !== null).length;
  const turnout = `<div class="turnout">${icon("people", 16)} <span><strong>${poll.vote_count}</strong> of ${eligible} voted</span>
    <div class="bar"><span style="width:${eligible ? (poll.vote_count / eligible) * 100 : 0}%;background:var(--brand)"></span></div>
    ${myVote ? badge("✓ You voted", "success") : poll.status === "Open" ? badge("Your vote needed", "coral") : ""}</div>`;

  const voting = poll.status === "Open";
  const rows = poll.trip_option_ids.map((id) => {
    const o = optionsById.get(id);
    const n = votesFor.get(id) ?? 0;
    const isWinner = poll.status === "Closed" && winners.has(id);
    const isLeading = poll.status === "Open" && results && winners.has(id) && n > 0;
    const tag = confirmed.has(id) ? badge("Confirmed", "success") : isWinner ? badge(results.is_tie ? "Tied" : "Winner", "accent") : isLeading ? badge(results.is_tie ? "Tied" : "Leading", "accent") : "";
    const voters = votersFor(id);
    const lead = voting
      ? `<input type="${multiple ? "checkbox" : "radio"}" name="choice" value="${id}" ${chosen.has(id) ? "checked" : ""}>`
      : `<span class="plan-icon">${OPTION_ICONS[o?.option_type] ?? "•"}</span>`;
    const tagName = voting ? "label" : "div";
    return `<${tagName} class="poll-row ${isWinner || confirmed.has(id) ? "winner" : isLeading ? "leading" : ""}">
      ${lead}
      <span class="poll-row-main">
        <span class="poll-row-title">${esc(o?.name ?? `Option ${id}`)} <small>${o?.cost != null ? money(o.cost) : ""}</small> ${tag}</span>
        ${results ? `<span class="bar"><span style="width:${(n / max) * 100}%"></span></span>` : ""}
      </span>
      <span class="poll-row-end">${voters.length ? avatarStack(voters, 4) : ""}${results ? `<span class="votes-num">${n}</span>` : ""}</span>
    </${tagName}>`;
  }).join("");

  let notes = "";
  if (voting && !results) notes += `<p class="muted small-text">Results stay hidden until the Organizer closes the poll, so nobody is swayed by early votes.</p>`;

  const actions = [];
  if (voting) actions.push(`<button class="btn primary small" type="submit">${myVote ? "Update my vote" : "Submit vote"}</button>`);
  if (ctx.isOrganizer && poll.status === "Draft") {
    actions.push(`<button type="button" class="btn primary small" data-status="Open" data-poll="${poll.poll_id}">Open for voting</button>`, `<button type="button" class="btn ghost danger-text small" data-delete="${poll.poll_id}">Delete draft</button>`);
  }
  if (ctx.isOrganizer && voting) actions.push(`<button type="button" class="btn ghost small" data-status="Closed" data-poll="${poll.poll_id}">Close poll</button>`);
  if (poll.status === "Closed" && results) {
    const decided = confirmed.size;
    if (ctx.isOrganizer) {
      const canConfirmMore = !decided || multiple;
      for (const id of results.winning_option_ids) {
        const o = optionsById.get(id);
        if (canConfirmMore && o && o.status === "Proposed") actions.push(`<button type="button" class="btn primary small" data-confirm="${id}">${icon("check", 15)} Confirm ${esc(o.name)}</button>`);
      }
      if (results.is_tie && !decided) notes += `<p class="notice">It's a tie. As Organizer, pick which one to confirm.</p>`;
    } else if (!decided && results.winning_option_ids.length) {
      notes += `<p class="muted small-text">Waiting for the Organizer to confirm the result.</p>`;
    }
    if (!results.winning_option_ids.length) notes += `<p class="muted small-text">No votes were cast, so there's no winner.</p>`;
  }

  const head = `<div class="poll-head">
      <div><h3>${esc(poll.poll_title)}</h3><p class="muted small-text">${OPTION_ICONS[poll.decision_category] ?? ""} ${esc(poll.decision_category)} · ${multiple ? "Pick as many as you like" : "Pick one"}</p></div>
      ${badge(STATUS_LABEL[poll.status], TONE[poll.status])}
    </div>`;
  const inner = `${head}${poll.status !== "Draft" ? turnout : `<p class="muted small-text">Only you can see this draft. Open it when the options are ready.</p>`}
    <div class="poll-rows">${rows}</div>${notes}
    ${actions.length ? `<div class="actions left">${actions.join("")}</div>` : ""}`;
  return voting ? `<form class="card poll" data-vote="${poll.poll_id}">${inner}</form>` : `<div class="card poll">${inner}</div>`;
}

export async function renderPolls(panel, ctx) {
  const t = ctx.trip;
  const [polls, options] = await Promise.all([
    attempt(() => api.get(`/polls?trip_id=${t.trip_id}&sort_by=created_at&sort_order=desc&limit=50`)),
    attempt(() => api.get(`/tripoptions?trip_id=${t.trip_id}&limit=100`)),
  ]);
  if (!polls || !options) return;
  const optionsById = new Map(options.data.map((o) => [o.option_id, o]));
  // Open polls first: they're the ones that need people's attention.
  const order = { Open: 0, Draft: 1, Closed: 2 };
  const sorted = [...polls.data].sort((a, b) => order[a.status] - order[b.status]);
  const cards = await Promise.all(sorted.map((p) => pollCard(p, ctx, optionsById)));
  const proposedCount = options.data.filter((o) => o.status === "Proposed").length;

  panel.innerHTML = `
    <div class="section-head">
      <div><h2>Polls</h2><p class="muted">Vote on the options. The Organizer closes each poll and confirms the winner.</p></div>
      ${ctx.isOrganizer ? `<button class="btn primary small" id="new-poll">${icon("plus", 15)} New poll</button>` : ""}
    </div>
    ${cards.length ? `<div class="stack-list">${cards.join("")}</div>`
      : emptyState("No polls yet",
          ctx.isOrganizer ? (proposedCount ? `You have ${proposedCount} proposed ${proposedCount === 1 ? "option" : "options"}. Put them to a vote.` : "Propose a few options first, then let the group vote.") : "The Organizer hasn't started a poll yet.",
          { iconName: "polls", action: ctx.isOrganizer ? (proposedCount ? `<button class="btn primary" id="new-poll-empty">${icon("plus", 15)} Create a poll</button>` : `<a class="btn primary" href="#/trips/${t.trip_id}/options">Go to options</a>`) : "" })}`;

  const refresh = () => renderPolls(panel, ctx);

  panel.querySelectorAll("#new-poll, #new-poll-empty").forEach((btn) => btn.addEventListener("click", () => {
    const proposed = options.data.filter((o) => o.status === "Proposed");
    const el = dialog(`<form class="modal-body stack"><h2>New poll</h2>
        <label>Question<input name="poll_title" required placeholder="Where should we stay?"></label>
        <label>Category<select name="decision_category" id="category">${OPTION_TYPES.map((x) => `<option>${x}</option>`).join("")}</select></label>
        <fieldset><legend>Options to vote on</legend><div id="choices" class="choices"></div></fieldset>
        <div class="row">
          <label>Voting<select name="voting_method"><option value="Single Choice">Pick one</option><option value="Multiple Choice">Pick several</option></select></label>
          <label>Show results<select name="result_visibility_rule"><option value="After Close">After it closes</option><option value="Always">While voting</option></select></label>
        </div>
        <div class="actions"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary" type="submit">Create draft</button></div></form>`,
      async (v) => {
        const ids = (v.option_ids ?? []).map(Number);
        const res = await attempt(() => api.post("/polls", {
          trip_id: t.trip_id, poll_title: v.poll_title, decision_category: v.decision_category,
          trip_option_ids: ids, voting_method: v.voting_method, result_visibility_rule: v.result_visibility_rule,
        }), "Draft poll created. Open it when you're ready.");
        if (!res) return false;
        refresh();
      });
    const select = el.querySelector("#category");
    // Start on the category that actually has proposed options.
    const firstWithOptions = OPTION_TYPES.find((c) => proposed.some((o) => o.option_type === c));
    if (firstWithOptions) select.value = firstWithOptions;
    const fill = () => {
      const category = select.value;
      const fits = proposed.filter((o) => o.option_type === category);
      el.querySelector("#choices").innerHTML = fits.length
        ? fits.map((o) => `<label class="choice"><input type="checkbox" name="option_ids" value="${o.option_id}" checked><span><strong>${esc(o.name)}</strong><small>${money(o.cost)}</small></span></label>`).join("")
        : `<p class="muted small-text">No proposed ${category.toLowerCase()} options yet. Propose some in the Options tab first.</p>`;
    };
    select.addEventListener("change", fill);
    fill();
  }));

  panel.querySelectorAll("[data-vote]").forEach((form) => form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const pollId = Number(form.dataset.vote);
    const poll = polls.data.find((p) => p.poll_id === pollId);
    const selected = [...form.querySelectorAll("input[name=choice]:checked")].map((i) => Number(i.value));
    if (!selected.length) return toast("Pick at least one option first.", "error");
    const body = { selected_trip_option_ids: selected };
    const res = poll.my_vote_id
      ? await attempt(() => api.patch(`/polls/${pollId}/votes/${poll.my_vote_id}`, body), "Vote updated.")
      : await attempt(() => api.post(`/polls/${pollId}/votes`, body), "Vote recorded.");
    if (res) refresh();
  }));

  panel.querySelectorAll("[data-status]").forEach((b) => b.addEventListener("click", async () => {
    if (b.dataset.status === "Closed" && !(await confirmDialog("Close this poll? Voting ends and the result becomes final.", "Close poll"))) return;
    const res = await attempt(() => api.patch(`/polls/${b.dataset.poll}`, { status: b.dataset.status }), b.dataset.status === "Open" ? "Poll is open for voting." : "Poll closed.");
    if (res) refresh();
  }));

  panel.querySelectorAll("[data-delete]").forEach((b) => b.addEventListener("click", async () => {
    if (!(await confirmDialog("Delete this draft poll?", "Delete"))) return;
    if (await attempt(() => api.del(`/polls/${b.dataset.delete}`), "Poll deleted.") !== undefined) refresh();
  }));

  panel.querySelectorAll("[data-confirm]").forEach((b) => b.addEventListener("click", async () => {
    const res = await attempt(() => api.patch(`/tripoptions/${b.dataset.confirm}`, { status: "Confirmed" }), "Confirmed. It's now part of the plan.");
    if (res) refresh();
  }));
}

