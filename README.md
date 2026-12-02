# TravelPoll

**Plan the trip together, not in the group chat.** TravelPoll is a group trip planner: everyone
proposes places to stay and things to do, the group votes, the Organizer confirms the winners, and
shared costs are split to the cent.

It's a REST API (Python, Flask) designed from a written API specification, with JWT sessions,
role-based access control, and a web app built entirely on that public API.

![My trips: trip cards with destination photos, countdowns and who's going](screenshots/trips.jpg)

## Features

| | |
|---|---|
| **Trips and people** | Create a trip, invite people by link, add kids or dependents who don't have accounts. Each person records diet, allergies and accessibility needs; only the Organizer sees other people's details. |
| **Options on a map** | Propose hotels, activities, restaurants and transport. Options sit next to an OpenStreetMap map, and **Find on map** turns an address into a pin. |
| **Group polls** | One row per option with a vote bar, a *Leading* badge and turnout ("3 of 3 voted"). The Organizer closes the poll and confirms the winner, breaking ties. |
| **Shared expenses** | Equal or custom splits, "you owe / you're owed" totals, and a **Settle up** list with the fewest payments that clear every debt. |
| **Planning progress** | The trip overview shows a checklist (invite → propose → vote → confirm → split costs) worked out from the trip's own data. |

| Trip overview | Group polls |
|---|---|
| ![Overview with a planning checklist](screenshots/overview.jpg) | ![Poll rows with vote bars and voters](screenshots/polls.jpg) |

| Options and map | Expenses and settle up |
|---|---|
| ![Option cards next to a map of Paris](screenshots/options.jpg) | ![Balances and simplified payments](screenshots/expenses.jpg) |

## Architecture

```mermaid
flowchart LR
    Browser["Web app<br/>(frontend/, vanilla JS)"] -- "JSON + Bearer JWT" --> API
    Postman["Postman / any client"] -- "JSON + Bearer JWT" --> API
    subgraph Server["Flask server"]
        API["/api routes<br/>(one blueprint per resource)"] --> Auth["auth.py<br/>JWT check, roles"]
        API --> Store[("In-memory store")]
    end
    Browser -. "destination photos" .-> Wiki["Wikipedia / Wikivoyage"]
    Browser -. "map tiles, geocoding" .-> OSM["OpenStreetMap"]
    Auth -. "verify ID token (google mode)" .-> Google["Google Sign-In"]
```

- **One API, two clients.** The web app has no private endpoints. It calls the same `/api` with the
  same token as Postman or the tests, so every access rule is enforced in one place.
- **Sign-in:** `POST /api/sessions` takes an identity token (a Google ID token, or a test token in
  dev mode), finds or creates the User and returns a signed **JWT** (HS256, 24 hours). Logout
  revokes the token's ID, so a logged-out token stops working immediately.
- **Access control:** 401 when not signed in, **404** when you're not a member of the trip (so trip
  IDs can't be probed), **403** when your role doesn't allow the action.
- **Data rules from the spec:** money is stored in integer cents, records are soft-deleted, a poll
  needs at least two options to open, a confirmed option goes back to *Proposed* if its cost or
  dates change, and an expense's split can't change once anyone has paid.

## Run it locally

Requires Python 3.10 or later.

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Then, in a second terminal, load demo data (a Paris trip with four travellers, options, polls and
expenses, plus three more trips):

```bash
python seed_demo.py
```

Open http://localhost:8080 and sign in with one click as **Niloy** (Organizer), **Maya** or **Sam**
(Participants) to see the app from each role.

### Sign-in modes

| `AUTH_MODE` | What `POST /api/sessions` accepts |
|---|---|
| `dev` (default) | A test token `dev:<email>:<First Last>`, so the API can be tried without Google |
| `google` | A real Google ID token, verified with Google's `google-auth` library; the web app shows a Google button |

```bash
AUTH_MODE=google GOOGLE_CLIENT_ID=<id>.apps.googleusercontent.com JWT_SECRET=<long random string> python app.py
```

## API at a glance

All responses use one envelope: `{ "success": true, "httpStatusCode": 200, "data": ... }`, or
`{ "success": false, "errorCode", "errorMessage", "httpStatusCode", "details"? }` for errors. Lists
are paginated with `limit`, `offset`, `sort_by` and `sort_order`.

| Resource | URLs |
|---|---|
| Sessions | `POST /sessions`, `DELETE /sessions/current` |
| Trips | `/trips`, `/trips/:id` |
| Members | `/trips/:id/members[/:memberId]` |
| Invitations | `/trips/:id/invitations[/:invitationId]`, `POST .../acceptance` |
| Trip options | `/tripoptions[/:id]` |
| Polls and votes | `/polls[/:id]`, `/polls/:id/votes[/:voteId]` |
| Expenses and splits | `/expenses[/:id]`, `/expenses/:id/splits[/:splitId]` |

<details>
<summary>Who can do what</summary>

| URI | Organizer | Participant | Notes |
|---|---|---|---|
| `POST /trips` | ✓ | ✓ | Any signed-in User; they become the Organizer |
| `GET /trips`, `GET /trips/:id` | ✓ | ✓ | Lists show only your Trips |
| `PATCH`, `DELETE /trips/:id` | ✓ | 403 | |
| `POST /trips/:id/members` | ✓ | 403 | Adds members without accounts |
| `GET .../members[/:id]` | ✓ | ✓ | Participants don't see other members' personal fields |
| `PATCH .../members/:id` | ✓ | Own record | |
| `DELETE .../members/:id` | ✓ | 403 | The last Organizer can't be removed |
| `.../invitations` | ✓ | 403 | Acceptance needs the token and the invited email |
| `POST /tripoptions`, `GET /tripoptions[/:id]` | ✓ | ✓ | |
| `PATCH /tripoptions/:id` | ✓ | Own Proposed option | Only the Organizer confirms |
| `DELETE /tripoptions/:id` | ✓ | 403 | |
| `POST /polls`, `PATCH`, `DELETE /polls/:id` | ✓ | 403 | |
| `GET /polls[/:id]` | ✓ | ✓ | Live counts follow the poll's visibility rule |
| `POST /polls/:id/votes`, `PATCH .../votes/:id` | ✓ | ✓ | One vote per member, changeable while open |
| `GET /polls/:id/votes` | All votes | Own vote | |
| `POST /expenses`, `GET /expenses[/:id]` | ✓ | ✓ | |
| `PATCH`, `DELETE /expenses/:id` | ✓ | 403 | |
| `PATCH /expenses/:id/splits/:id` | ✓ | Own share | Payment status only |

Operations outside the spec (such as `PUT`) return **405** with an `Allow` header.
</details>

## Design decisions

Before building the web app, I studied open-source and popular travel and group-decision tools and
borrowed what works:

| Pattern | Taken from |
|---|---|
| Trip covers with a destination photo, countdown and traveller avatars | [TREK](https://github.com/mauriceboe/TREK), Wanderlog |
| Options listed beside a map (Leaflet + OpenStreetMap) | Wanderlog, TREK |
| Poll rows with bars, a leader badge, turnout and voter avatars | [Rallly](https://github.com/lukevella/rallly) |
| "You owe / you're owed" and simplified who-pays-whom | Splitwise |
| Empty states that say what to do next; a planning checklist | SaaS onboarding research |
| Warm light background, one brand colour, green = confirmed, red = owed | Travel app UI guides |

Destination photos come from Wikipedia's free API (falling back to Wikivoyage), so no API key is
needed. Maps and diagrams are skipped, results are cached in the browser, and a colour gradient
shows if no photo is found.

## Tests

```bash
pytest
```

35 API tests sign in as an Organizer, a Participant and a non-member and check auth (forged,
tampered, expired and logged-out tokens), access control, validation, pagination and the money and
voting rules.

## Project structure

| Path | What it holds |
|---|---|
| `app.py` | Starts the server |
| `seed_demo.py` | Loads demo data through the public API |
| `travelpoll/__init__.py` | Creates the Flask app, serves the web app, checks the session before every API request |
| `travelpoll/auth.py` | Google token check, JWT sessions, trip-member authorization |
| `travelpoll/routes/` | One blueprint per resource |
| `travelpoll/store.py` | In-memory data |
| `travelpoll/validation.py`, `responses.py`, `errors.py` | Request checks, response envelope and pagination, errors |
| `frontend/` | The web app: `index.html`, `styles.css`, `js/` (one file per screen in `js/views/`) |
| `tests/` | API tests |

## What's next

- A database (the store is in memory and resets on restart)
- Day-by-day itineraries built from confirmed options
- Sending invitation emails (the API returns the invitation link for now)

---

Built as the course project for *Architecture for Product Managers* (49-787) at Carnegie Mellon
University: the API was specified first, then implemented and tested against that specification.
