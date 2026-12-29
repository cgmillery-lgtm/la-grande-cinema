import sqlite3
import tempfile
import unittest
from pathlib import Path

import app as cinema_app


class CinemaApplicationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        cinema_app.DATABASE_PATH = Path(self.temp_dir.name) / "test-cinema.sqlite3"
        cinema_app.app.config.update(TESTING=True)
        cinema_app.init_db()
        cinema_app.seed_demo()
        self.client = cinema_app.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def csrf(self, client=None):
        client = client or self.client
        client.get("/inscription")
        with client.session_transaction() as session:
            return session["csrf"]

    def register(self, username="spectateur", client=None):
        client = client or self.client
        token = self.csrf(client)
        return client.post("/inscription", data={
            "csrf": token,
            "username": username,
            "password": "motdepasse123",
        })

    def first_seat_id(self):
        db = sqlite3.connect(cinema_app.DATABASE_PATH)
        try:
            return db.execute("SELECT id FROM seats ORDER BY id LIMIT 1").fetchone()[0]
        finally:
            db.close()

    def query_one(self, sql):
        db = sqlite3.connect(cinema_app.DATABASE_PATH)
        try:
            return db.execute(sql).fetchone()[0]
        finally:
            db.close()

    def test_programme_and_api_show_demo_screenings(self):
        page = self.client.get("/")
        api = self.client.get("/api/seances/")

        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Le Voyage des lucioles", page.data)
        self.assertEqual(api.status_code, 200)
        self.assertGreaterEqual(len(api.json["results"]), 1)

    def test_user_can_book_and_cancel_a_seat(self):
        self.register()
        seat_id = self.first_seat_id()
        token = self.csrf()
        response = self.client.post("/seance/1/reserver", data={
            "csrf": token,
            "seat_ids": [str(seat_id)],
        })

        self.assertEqual(response.status_code, 302)
        db = sqlite3.connect(cinema_app.DATABASE_PATH)
        try:
            reference = db.execute("SELECT reference FROM reservations").fetchone()[0]
            active_count = db.execute("SELECT COUNT(*) FROM reserved_seats WHERE active=1").fetchone()[0]
        finally:
            db.close()
        self.assertEqual(active_count, 1)
        self.assertEqual(self.client.get(f"/billet/{reference}").status_code, 200)

        self.client.post(f"/billet/{reference}", data={"csrf": self.csrf()})
        active_count = self.query_one("SELECT COUNT(*) FROM reserved_seats WHERE active=1")
        self.assertEqual(active_count, 0)

    def test_same_seat_cannot_be_confirmed_twice(self):
        first_client = self.client
        second_client = cinema_app.app.test_client()
        seat_id = self.first_seat_id()

        self.register("spectateur1", first_client)
        first_client.post("/seance/1/reserver", data={
            "csrf": self.csrf(first_client), "seat_ids": [str(seat_id)]
        })
        self.register("spectateur2", second_client)
        response = second_client.post("/seance/1/reserver", data={
            "csrf": self.csrf(second_client), "seat_ids": [str(seat_id)]
        }, follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn("vient d’être réservée".encode(), response.data)
        active_count = self.query_one("SELECT COUNT(*) FROM reserved_seats WHERE active=1")
        self.assertEqual(active_count, 1)

    def test_api_reports_available_places(self):
        response = self.client.get("/api/seances/1/places/")

        self.assertEqual(response.status_code, 200)
        self.assertGreater(response.json["available_count"], 0)
        self.assertTrue(response.json["seats"])


if __name__ == "__main__":
    unittest.main()
