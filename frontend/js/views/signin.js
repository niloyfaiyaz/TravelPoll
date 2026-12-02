// Sign-in: Google Sign-In when the server runs with AUTH_MODE=google, otherwise test accounts.
import { api, session } from "../api.js";
import { attempt, avatar, esc, formValues, icon } from "../ui.js";

const DEMO_ACCOUNTS = [
  { email: "niloy@example.com", name: "Niloy Sheikh", note: "Plans the trip (Organizer)" },
  { email: "maya@example.com", name: "Maya Chen", note: "Gets invited (Participant)" },
  { email: "sam@example.com", name: "Sam Lee", note: "Not in any trip yet" },
];

async function signIn(idToken, onDone) {
  const res = await attempt(() => api.post("/sessions", { id_token: idToken }));
  if (!res) return;
  session.save(res.data.session_token, res.data.user);
  onDone();
}

export async function renderSignIn(root, onDone) {
  const config = (await api.get("/health").catch(() => null))?.data || { auth_mode: "dev" };
  const google = config.auth_mode === "google" && config.google_client_id;

  root.innerHTML = `
    <section class="signin">
      <div class="signin-hero">
        <h1>Plan the trip together, not in the group chat.</h1>
        <p class="lead">Propose places to stay and things to do, vote as a group, and split every cost to the cent.</p>
        <div class="hero-features">
          <span>${icon("people", 16)} Everyone travelling, kids too</span>
          <span>${icon("polls", 16)} Group polls</span>
          <span>${icon("map", 16)} Options on a map</span>
          <span>${icon("expenses", 16)} Fair cost splits</span>
        </div>
      </div>
      <div class="card signin-card">
        <h2>Welcome to TravelPoll</h2>
        ${google ? `<p class="muted">Sign in with your Google account to see your trips.</p><div id="google-button"></div>` : `
          <p class="muted small-text">Test mode: sign in with any email. The server treats it like a verified Google account.</p>
          <form id="dev-form" class="stack">
            <label>Email<input name="email" type="email" required placeholder="you@example.com" autocomplete="email"></label>
            <label>Full name<input name="name" required placeholder="First Last" autocomplete="name"></label>
            <button class="btn primary" type="submit">Continue</button>
          </form>
          <div class="divider"><span>or try a demo account</span></div>
          <div class="demo-accounts">
            ${DEMO_ACCOUNTS.map((a) => `<button class="demo" data-email="${esc(a.email)}" data-name="${esc(a.name)}">
              ${avatar(a.name, a.email)}<span><strong>${esc(a.name)}</strong><small>${esc(a.note)}</small></span></button>`).join("")}
          </div>`}
      </div>
    </section>`;

  if (google) {
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.onload = () => {
      window.google.accounts.id.initialize({ client_id: config.google_client_id, callback: (r) => signIn(r.credential, onDone) });
      window.google.accounts.id.renderButton(root.querySelector("#google-button"), { theme: "outline", size: "large", shape: "pill", width: 300 });
    };
    document.head.appendChild(script);
    return;
  }

  root.querySelector("#dev-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const { email, name } = formValues(e.target);
    signIn(`dev:${email}:${name}`, onDone);
  });
  root.querySelectorAll(".demo").forEach((b) => b.addEventListener("click", () => signIn(`dev:${b.dataset.email}:${b.dataset.name}`, onDone)));
}
