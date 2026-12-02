"""Fills a running TravelPoll server (test mode) with demo trips, using only the public API.

    python app.py            # in one terminal
    python seed_demo.py      # in another, then sign in as Niloy, Maya or Sam

It clears existing data first (POST /api/dev/reset, which only exists in test mode).
"""

import json
import os
import urllib.error
import urllib.request

BASE = os.environ.get("TRAVELPOLL_URL", "http://127.0.0.1:8080") + "/api"


def call(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + path, data=data, method=method, headers=headers)) as res:
            return json.loads(res.read() or b"null")
    except urllib.error.HTTPError as err:
        raise SystemExit(f"{method} {path} failed: {err.code} {err.read().decode()}") from None


def sign_in(email, name):
    return call("POST", "/sessions", {"id_token": f"dev:{email}:{name}"})["data"]["session_token"]


def join(trip_id, organizer, email, token, **profile):
    invitation = call("POST", f"/trips/{trip_id}/invitations", {"invitee_email": email}, organizer)["data"]
    call("POST", f"/trips/{trip_id}/invitations/{invitation['invitation_id']}/acceptance",
         {"invitation_token": invitation["invitation_token"], **profile}, token)


def main():
    call("POST", "/dev/reset")
    niloy = sign_in("niloy@example.com", "Niloy Sheikh")
    maya = sign_in("maya@example.com", "Maya Chen")
    sam = sign_in("sam@example.com", "Sam Lee")

    # The main demo trip: four travellers (one child), options on a map, a poll, shared costs.
    paris = call("POST", "/trips", {
        "trip_name": "Paris Spring Getaway", "destination": "Paris, France",
        "start_date": "2027-04-14", "end_date": "2027-04-20",
        "description": "A week of museums, cafés and long walks along the Seine.",
        "organizer_profile": {"dietary_restrictions": ["halal"]},
    }, niloy)["data"]
    pid = paris["trip_id"]
    join(pid, niloy, "maya@example.com", maya, dietary_restrictions=["vegetarian"])
    join(pid, niloy, "sam@example.com", sam, allergies=["peanut"])
    call("POST", f"/trips/{pid}/members", {"name": "Ayaan Sheikh", "date_of_birth": "2018-06-01"}, niloy)

    def option(token, kind, name, cost, address, lat, lon, **extra):
        body = {"trip_id": pid, "option_type": kind, "name": name, "cost": cost,
                "location": {"address": address, "latitude": lat, "longitude": lon}, **extra}
        return call("POST", "/tripoptions", body, token)["data"]["option_id"]

    marais = option(niloy, "Accommodation", "Le Marais Family Apartment", 1240, "Le Marais, Paris", 48.8590, 2.3620, capacity=4,
                    description="Two bedrooms, kitchen, ten minutes' walk to Notre-Dame.")
    latin = option(maya, "Accommodation", "Hôtel du Quartier Latin", 1380, "Latin Quarter, Paris", 48.8497, 2.3470, capacity=4)
    montmartre = option(sam, "Accommodation", "Montmartre Loft", 1090, "Montmartre, Paris", 48.8867, 2.3431, capacity=3)
    louvre = option(maya, "Activity", "Louvre Museum (timed entry)", 88, "Rue de Rivoli, Paris", 48.8606, 2.3376,
                    start_datetime="2027-04-15T09:30", end_datetime="2027-04-15T13:00")
    cruise = option(niloy, "Activity", "Seine evening cruise", 72, "Port de la Bourdonnais, Paris", 48.8600, 2.2950)
    option(sam, "Restaurant", "Breizh Café crêpes", 64, "Rue Vieille du Temple, Paris", 48.8588, 2.3610)
    call("POST", "/tripoptions", {"trip_id": pid, "option_type": "Transportation", "name": "Airport transfer (CDG)", "cost": 95,
                                  "capacity": 4, "location": {"address": "Charles de Gaulle Airport"}}, niloy)

    stay = call("POST", "/polls", {
        "trip_id": pid, "poll_title": "Where should we stay?", "decision_category": "Accommodation",
        "trip_option_ids": [marais, latin, montmartre], "voting_method": "Single Choice", "result_visibility_rule": "Always",
    }, niloy)["data"]["poll_id"]
    call("PATCH", f"/polls/{stay}", {"status": "Open"}, niloy)
    call("POST", f"/polls/{stay}/votes", {"selected_trip_option_ids": [marais]}, maya)
    call("POST", f"/polls/{stay}/votes", {"selected_trip_option_ids": [latin]}, sam)
    call("POST", f"/polls/{stay}/votes", {"selected_trip_option_ids": [marais]}, niloy)

    museum = call("POST", "/polls", {
        "trip_id": pid, "poll_title": "What should we do on day two?", "decision_category": "Activity",
        "trip_option_ids": [louvre, cruise], "voting_method": "Single Choice", "result_visibility_rule": "Always",
    }, niloy)["data"]["poll_id"]
    call("PATCH", f"/polls/{museum}", {"status": "Open"}, niloy)
    for token, choice in ((niloy, louvre), (maya, louvre), (sam, cruise)):
        call("POST", f"/polls/{museum}/votes", {"selected_trip_option_ids": [choice]}, token)
    call("PATCH", f"/polls/{museum}", {"status": "Closed"}, niloy)
    call("PATCH", f"/tripoptions/{louvre}", {"status": "Confirmed"}, niloy)

    members = {m["name"]: m["trip_member_id"] for m in call("GET", f"/trips/{pid}/members", token=niloy)["data"]}
    everyone = list(members.values())
    adults = [members["Niloy Sheikh"], members["Maya Chen"], members["Sam Lee"]]
    call("POST", "/expenses", {"trip_id": pid, "description": "Louvre tickets", "amount": 88, "paid_by": members["Maya Chen"],
                               "date": "2027-04-15", "split_method": "Equal", "split_member_ids": everyone}, maya)
    call("POST", "/expenses", {"trip_id": pid, "description": "Dinner at Le Comptoir", "amount": 186.40, "paid_by": members["Niloy Sheikh"],
                               "date": "2027-04-14", "split_method": "Equal", "split_member_ids": adults}, niloy)
    call("POST", "/expenses", {"trip_id": pid, "description": "Metro passes", "amount": 120, "paid_by": members["Sam Lee"],
                               "date": "2027-04-14", "split_method": "Custom", "custom_allocations": [
                                   {"trip_member_id": members["Niloy Sheikh"], "amount": 40},
                                   {"trip_member_id": members["Maya Chen"], "amount": 30},
                                   {"trip_member_id": members["Sam Lee"], "amount": 30},
                                   {"trip_member_id": members["Ayaan Sheikh"], "amount": 20}]}, sam)

    # A few more trips so "My trips" has something to show.
    for name, destination, start, end in [
        ("Kyoto Cherry Blossoms", "Kyoto, Japan", "2027-03-28", "2027-04-03"),
        ("Bali Family Retreat", "Bali", "2027-07-10", "2027-07-18"),
        ("NYC Thanksgiving", "New York City", "2027-11-24", "2027-11-28"),
    ]:
        trip = call("POST", "/trips", {"trip_name": name, "destination": destination, "start_date": start, "end_date": end}, niloy)["data"]
        join(trip["trip_id"], niloy, "maya@example.com", maya)

    print(f"Demo data ready: open http://localhost:8080 and sign in as Niloy (Organizer), Maya or Sam. Main trip: #/trips/{pid}")


if __name__ == "__main__":
    main()
