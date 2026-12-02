"""Starts the TravelPoll API.

Run with: python app.py   (then open http://localhost:8080/api/health)
"""

import os

from travelpoll import create_app

PORT = int(os.environ.get("PORT", 8080))

app = create_app()

if __name__ == "__main__":
    print(f"TravelPoll API: http://localhost:{PORT}/api")
    app.run(port=PORT)
