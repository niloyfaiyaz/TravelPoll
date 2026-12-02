// Small rendering helpers shared by every view.

/** Escapes text for safe use inside HTML. */
export function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

let toastTimer;
/** Shows a short message at the bottom of the screen. */
export function toast(message, kind = "info") {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.className = `toast show ${kind}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.className = "toast"), 4200);
}

/** Runs an async action, reporting API errors as a toast. Returns the action's result or undefined. */
export async function attempt(action, success) {
  try {
    const result = await action();
    if (success) toast(success, "success");
    return result;
  } catch (err) {
    const detail = Array.isArray(err.details) ? " " + err.details.map((d) => `${d.field ?? d.trip_option_id}: ${d.issue}`).join("; ") : "";
    toast(err.message + detail, "error");
    return undefined;
  }
}

export const money = (n) => (n === null || n === undefined ? "—" : `$${Number(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);

export function date(iso, withYear = true) {
  if (!iso) return "—";
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric", ...(withYear ? { year: "numeric" } : {}) });
}

export function dateTime(local) {
  if (!local) return "";
  return new Date(local).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

/** "Mar 10 – 14, 2027" style range. */
export function dateRange(start, end) {
  const s = new Date(`${start}T00:00:00`);
  const e = new Date(`${end}T00:00:00`);
  const sameYear = s.getFullYear() === e.getFullYear();
  return `${date(start, !sameYear)} – ${date(end)}`;
}

/** Where the trip is in time: { label, tone } for a status pill. */
export function tripTiming(start, end) {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const s = new Date(`${start}T00:00:00`);
  const e = new Date(`${end}T00:00:00`);
  const days = Math.round((s - today) / 86400000);
  if (today > e) return { label: "Trip ended", tone: "soft" };
  if (today >= s) return { label: "Happening now", tone: "success" };
  if (days === 1) return { label: "Starts tomorrow", tone: "accent" };
  return { label: `Starts in ${days.toLocaleString()} days`, tone: "accent" };
}

export const nights = (start, end) => Math.round((new Date(end) - new Date(start)) / 86400000);

/** "a, b , c" -> ["a", "b", "c"] */
export const list = (text) => text.split(",").map((s) => s.trim()).filter(Boolean);

/** Reads a form into an object of trimmed strings (checkboxes come back as arrays of values). */
export function formValues(form) {
  const values = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    if (el.type === "checkbox") {
      values[el.name] ??= [];
      if (el.checked) values[el.name].push(el.value);
    } else if (el.type === "radio") {
      if (el.checked) values[el.name] = el.value;
    } else {
      values[el.name] = el.value.trim();
    }
  }
  return values;
}

export const badge = (text, tone = "neutral") => `<span class="badge ${tone}">${esc(text)}</span>`;

// People ---------------------------------------------------------------------

const AVATAR_COLORS = ["#0e7c86", "#e0704f", "#6d5bd0", "#2f9e6e", "#c2851a", "#d0487a", "#3b82c4", "#7a8b2f"];

/** A coloured initial. The colour comes from the name, so a person looks the same on every trip. */
export function avatar(name, _seed, size = "") {
  const key = String(name ?? "").trim().toLowerCase();
  let hash = 0;
  for (const ch of key) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  const color = AVATAR_COLORS[hash % AVATAR_COLORS.length];
  return `<span class="avatar ${size}" style="--avatar:${color}" title="${esc(name)}">${esc((name || "?").trim()[0] || "?")}</span>`;
}

/** Overlapping avatars, e.g. for "who's going". */
export function avatarStack(people, max = 5) {
  const shown = people.slice(0, max).map((p) => avatar(p.name, p.trip_member_id ?? p.name, "small")).join("");
  const more = people.length > max ? `<span class="avatar small more">+${people.length - max}</span>` : "";
  return `<span class="avatar-stack">${shown}${more}</span>`;
}

// Covers -----------------------------------------------------------------------

const COVERS = [
  ["#0e7c86", "#5cc6c0"], // lagoon
  ["#e0704f", "#f4b26a"], // sunset
  ["#2f6f4f", "#8cc084"], // forest
  ["#3b5ba9", "#8fb1e8"], // harbour
  ["#b5487a", "#f2a3b8"], // blossom
  ["#a8662a", "#e8c07a"], // desert
];

/** A destination-specific gradient for a trip's cover. */
export function coverStyle(destination) {
  let hash = 0;
  for (const ch of String(destination)) hash = (hash * 33 + ch.charCodeAt(0)) >>> 0;
  const [a, b] = COVERS[hash % COVERS.length];
  return `background: radial-gradient(circle at 85% 20%, ${b}cc, transparent 55%), linear-gradient(135deg, ${a}, ${b});`;
}

// Icons (24px line icons) -------------------------------------------------------

const ICONS = {
  overview: '<path d="M3 12l9-8 9 8"/><path d="M5 10v10h14V10"/>',
  people: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.6 3.4-5.5 6.5-5.5s5.7 1.9 6.5 5.5"/><circle cx="17" cy="9" r="2.5"/><path d="M16.5 14.6c2.5.2 4.3 1.9 5 5.4"/>',
  options: '<path d="M12 21s-7-6.2-7-11.5a7 7 0 0114 0C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
  polls: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  expenses: '<rect x="2.5" y="5" width="19" height="14" rx="2.5"/><path d="M2.5 10h19M7 15h3"/>',
  invitations: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/>',
  calendar: '<rect x="3" y="4.5" width="18" height="16" rx="2.5"/><path d="M3 9.5h18M8 3v3M16 3v3"/>',
  pin: '<path d="M12 21s-7-6.2-7-11.5a7 7 0 0114 0C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  map: '<path d="M9 4L3 6.5v13.5L9 17.5l6 2.5 6-2.5V4l-6 2.5z"/><path d="M9 4v13.5M15 6.5V20"/>',
};

export const icon = (name, size = 18) =>
  `<svg class="icon" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] ?? ""}</svg>`;

/** An empty state that tells people what goes here and gives them the next step. */
export function emptyState(title, hint = "", { iconName = "", action = "" } = {}) {
  return `<div class="empty">
    ${iconName ? `<div class="empty-icon">${icon(iconName, 26)}</div>` : ""}
    <p class="empty-title">${esc(title)}</p>
    ${hint ? `<p class="muted">${esc(hint)}</p>` : ""}
    ${action}
  </div>`;
}

/** Previous / next buttons for an API page ({ limit, offset, total_count }). */
export function pager(page, action) {
  if (!page || page.total_count <= page.limit) return "";
  const from = page.offset + 1;
  const to = Math.min(page.offset + page.limit, page.total_count);
  return `<div class="pager">
    <button class="btn ghost small" data-action="${action}" data-offset="${Math.max(0, page.offset - page.limit)}" ${page.offset === 0 ? "disabled" : ""}>← Previous</button>
    <span class="muted">${from}–${to} of ${page.total_count}</span>
    <button class="btn ghost small" data-action="${action}" data-offset="${page.offset + page.limit}" ${to >= page.total_count ? "disabled" : ""}>Next →</button>
  </div>`;
}

/** Opens a dialog with the given inner HTML. onSubmit(values, form) returns false to keep it open. */
export function dialog(html, onSubmit) {
  const el = document.createElement("dialog");
  el.className = "modal";
  el.innerHTML = html;
  document.body.appendChild(el);
  el.addEventListener("close", () => el.remove());
  el.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => el.close()));
  const form = el.querySelector("form");
  if (form && onSubmit) {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const button = form.querySelector("[type=submit]");
      button.disabled = true;
      const done = await onSubmit(formValues(form), form);
      button.disabled = false;
      if (done !== false) el.close();
    });
  }
  el.showModal();
  el.querySelector("input:not([type=hidden]), select, textarea")?.focus();
  return el;
}

export function confirmDialog(message, confirmLabel = "Confirm") {
  return new Promise((resolve) => {
    const el = dialog(`<form method="dialog" class="modal-body">
      <p>${esc(message)}</p>
      <div class="actions"><button class="btn ghost" value="no" data-close type="button">Cancel</button><button class="btn danger" value="yes">${esc(confirmLabel)}</button></div>
    </form>`);
    el.addEventListener("close", () => resolve(el.returnValue === "yes"));
  });
}
