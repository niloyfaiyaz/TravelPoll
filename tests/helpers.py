"""Shared test setup: signed-in users and a Trip with an Organizer, a Participant and a child."""


class User:
    """A signed-in test user. Every request carries their session token."""

    def __init__(self, client, email, name):
        res = client.post("/api/sessions", json={"id_token": f"dev:{email}:{name}"})
        assert res.status_code == 201, res.json
        self.client = client
        self.token = res.json["data"]["session_token"]
        self.user_id = res.json["data"]["user"]["user_id"]
        self.email = email

    def _send(self, method, url, json=None):
        return self.client.open(url, method=method, json=json, headers={"Authorization": f"Bearer {self.token}"})

    def get(self, url):
        return self._send("GET", url)

    def post(self, url, json=None):
        return self._send("POST", url, json)

    def patch(self, url, json=None):
        return self._send("PATCH", url, json)

    def put(self, url, json=None):
        return self._send("PUT", url, json)

    def delete(self, url):
        return self._send("DELETE", url)


def sign_in(client):
    """Niloy (will organize), Maya (will be invited) and Sam (never joins)."""
    return (
        User(client, "niloy@example.com", "Niloy Sheikh"),
        User(client, "maya@example.com", "Maya Chen"),
        User(client, "sam@example.com", "Sam Lee"),
    )


TRIP = {"trip_name": "Tokyo Spring 2027", "destination": "Tokyo", "start_date": "2027-03-10", "end_date": "2027-03-14"}


def make_trip(client):
    """
    Niloy creates a Trip (Organizer), invites Maya who accepts (Participant), and adds a non-user
    child. Sam is signed in but not a member. Returns the users and the IDs.
    """
    niloy, maya, sam = sign_in(client)
    trip = niloy.post("/api/trips", json=TRIP).json["data"]
    trip_id = trip["trip_id"]
    invitation = niloy.post(f"/api/trips/{trip_id}/invitations", json={"invitee_email": maya.email}).json["data"]
    accepted = maya.post(
        f"/api/trips/{trip_id}/invitations/{invitation['invitation_id']}/acceptance",
        json={"invitation_token": invitation["invitation_token"]},
    ).json["data"]
    child = niloy.post(f"/api/trips/{trip_id}/members", json={"name": "Mia Sheikh"}).json["data"]
    return {
        "niloy": niloy, "maya": maya, "sam": sam,
        "trip_id": trip_id,
        "organizer": trip["my_trip_member_id"],
        "participant": accepted["trip_member"]["trip_member_id"],
        "child": child["trip_member_id"],
    }


def add_option(user, trip, **extra):
    body = {"trip_id": trip["trip_id"], "option_type": "Accommodation", "name": "Hotel", "cost": 200, "capacity": 4}
    body.update(extra)
    return user.post("/api/tripoptions", json=body)
