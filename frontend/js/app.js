// TravelPoll web app: a hash router over the views. Every screen talks to the REST API in /api.
import { api, session, whenSignedOut } from "./api.js";
import { avatar, esc, toast } from "./ui.js";
import { renderSignIn } from "./views/signin.js";
import { renderTrips } from "./views/trips.js";
import { renderTrip } from "./views/trip.js";
import { renderInvite } from "./views/invite.js";

const app = document.getElementById("app");

/** #/trips/3/polls -> ["trips", "3", "polls"] */
const routeParts = () => location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);

export function go(path) {
  if (location.hash === `#${path}`) route();
  else location.hash = path;
}

function renderAccount() {
  const user = session.user;
  const el = document.getElementById("account");
  if (!session.token || !user) {
    el.innerHTML = "";
    return;
  }
  el.innerHTML = `<span class="who">${avatar(`${user.first_name} ${user.last_name}`, `user-${user.user_id}`)}<span>${esc(user.first_name)} ${esc(user.last_name)}</span></span>
    <button class="btn ghost small" id="sign-out">Sign out</button>`;
  el.querySelector("#sign-out").addEventListener("click", async () => {
    try {
      await api.del("/sessions/current");
    } catch {
      /* already signed out */
    }
    session.clear();
    toast("Signed out.");
    go("/signin");
  });
}

async function route() {
  const [page, ...rest] = routeParts();
  renderAccount();
  window.scrollTo(0, 0);

  // An invitation link must survive the sign-in step.
  if (!session.token) {
    if (page === "invite") sessionStorage.setItem("travelpoll.afterSignIn", location.hash);
    return renderSignIn(app, () => {
      const next = sessionStorage.getItem("travelpoll.afterSignIn");
      sessionStorage.removeItem("travelpoll.afterSignIn");
      go(next ? next.slice(1) : "/trips");
    });
  }
  if (page === "trips" && rest[0]) return renderTrip(app, Number(rest[0]), rest[1] || "overview");
  if (page === "invite") return renderInvite(app, rest);
  if (page === "signin") return go("/trips");
  return renderTrips(app);
}

whenSignedOut(() => {
  toast("Your session ended. Please sign in again.", "error");
  route();
});

window.addEventListener("hashchange", route);
route();
