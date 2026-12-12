"""Tests for the Flask API (uses a stand-in embedder, so no model download is needed)."""
import io
import json
import unittest

from server import create_app, parse_settings
from tests.helpers import HashingStandIn

ORIGINAL = ("Solar power converts sunlight directly into electricity using photovoltaic cells. "
            "Wind turbines capture kinetic energy from moving air and turn it into electrical power. "
            "Batteries store surplus electricity for later use. "
            "Governments are investing heavily in energy research programmes.")
SUSPECT = ("Solar power converts sunlight directly into electricity using photovoltaic cells. "
           "Wind turbines capture kinetic energy from moving air and turn it into electrical power. "
           "The library opened a new reading room for children last spring. "
           "Volunteers organise story hours every Saturday morning.")


def upload(text, name):
    return (io.BytesIO(text.encode()), name)


class TestServer(unittest.TestCase):
    def setUp(self):
        embedder = HashingStandIn()
        self.client = create_app(lambda: embedder).test_client()

    def post(self, original=ORIGINAL, suspect=SUSPECT, settings=None, names=("o.txt", "s.txt")):
        data = {"original": upload(original, names[0]), "suspect": upload(suspect, names[1])}
        if settings is not None:
            data["settings"] = json.dumps(settings)
        return self.client.post("/api/compare", data=data, content_type="multipart/form-data")

    def test_root_and_config(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["status"], "ok")          # API only: no web page is served
        self.assertEqual(self.client.get("/static/js/app.js").status_code, 404)
        cfg = self.client.get("/api/config").get_json()
        self.assertIn("pdf", cfg["extensions"])
        self.assertEqual(cfg["defaults"]["paraphrase_threshold"], 0.8)
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")

    def test_cors_allows_only_listed_origins(self):
        ok = self.client.get("/api/config", headers={"Origin": "http://localhost:3000"})
        self.assertEqual(ok.headers["Access-Control-Allow-Origin"], "http://localhost:3000")
        bad = self.client.get("/api/config", headers={"Origin": "https://evil.example"})
        self.assertNotIn("Access-Control-Allow-Origin", bad.headers)
        pre = self.client.options("/api/compare", headers={"Origin": "http://127.0.0.1:5500",
                                  "Access-Control-Request-Method": "POST"})
        self.assertEqual(pre.headers["Access-Control-Allow-Origin"], "http://127.0.0.1:5500")
        custom = create_app(lambda: None, allowed_origins=["https://my.site"]).test_client()
        self.assertEqual(custom.get("/", headers={"Origin": "https://my.site"}).headers[
            "Access-Control-Allow-Origin"], "https://my.site")

    def test_compare_returns_expected_json(self):
        r = self.post()
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual(d["summary"]["Exact matches"], 2)
        self.assertGreaterEqual(d["summary"]["Plagiarism percentage"], 50.0)
        self.assertIn(d["verdict"]["label"], {"Plagiarized", "Possibly plagiarized", "Not plagiarized"})
        self.assertEqual(len(d["sentences"]), 4)
        self.assertEqual(d["names"], {"original": "o.txt", "suspect": "s.txt"})
        self.assertTrue(d["plain_summary"] and d["glossary"] and d["verdict"]["next_steps"])

    def test_settings_change_verdict(self):
        d = self.post(settings={"plagiarized_pct": 90, "review_pct": 80}).get_json()
        self.assertEqual(d["verdict"]["label"], "Not plagiarized")

    def test_downloads(self):
        rid = self.post().get_json()["id"]
        pdf = self.client.get(f"/api/report/{rid}/report.pdf")
        self.assertEqual((pdf.status_code, pdf.mimetype), (200, "application/pdf"))
        self.assertTrue(pdf.data.startswith(b"%PDF"))
        csv = self.client.get(f"/api/report/{rid}/report.csv")
        self.assertIn(b"SENTENCE MATCHES", csv.data)
        self.assertIn(b"Cosine similarity", self.client.get(f"/api/report/{rid}/sentences.csv").data)
        self.assertEqual(self.client.get(f"/api/report/{rid}/evil.exe").status_code, 404)
        self.assertEqual(self.client.get("/api/report/unknown/report.pdf").status_code, 404)

    def test_errors(self):
        # missing file
        r = self.client.post("/api/compare", data={"original": upload(ORIGINAL, "o.txt")},
                             content_type="multipart/form-data")
        self.assertEqual(r.status_code, 400)
        # legacy / unknown types
        self.assertIn("docx", self.post(names=("a.doc", "b.txt")).get_json()["error"])
        self.assertEqual(self.post(names=("a.exe", "b.txt")).status_code, 400)
        # empty text
        self.assertEqual(self.post(original="   ").status_code, 400)
        # bad settings
        for bad in ({"paraphrase_threshold": "high"}, {"min_words": 0}, {"similar_threshold": 0.9,
                    "paraphrase_threshold": 0.5}, {"plagiarized_pct": 500}):
            self.assertEqual(self.post(settings=bad).status_code, 400, bad)
        r = self.client.post("/api/compare", data={"original": upload(ORIGINAL, "o.txt"),
                             "suspect": upload(SUSPECT, "s.txt"), "settings": "{not json"},
                             content_type="multipart/form-data")
        self.assertEqual(r.status_code, 400)

    def test_model_failure_is_reported(self):
        def broken():
            raise RuntimeError("no internet")
        client = create_app(broken).test_client()
        r = client.post("/api/compare", data={"original": upload(ORIGINAL, "o.txt"),
                        "suspect": upload(SUSPECT, "s.txt")}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 500)
        self.assertIn("no internet", r.get_json()["error"])

    def test_parse_settings_nan(self):
        with self.assertRaises(ValueError):
            parse_settings('{"passage_threshold": NaN}')


if __name__ == "__main__":
    unittest.main()
