import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402

# Invented songs and numbers. Never put real figures in this repository.
GOOD = {
    "title": "Test page", "as_of": "2030-01-02", "made": "January 2, 2030", "places": ["YouTube", "TikTok"],
    "places_read": "Read by a test",
    "songs": [
        {"name": "Paper <Boat>", "places": {"YouTube": {"state": "up", "links": {"Open": "https://example.com/a?b=1&c=2"}}, "TikTok": {"state": "missing"}},
         "numbers": [{"what": "YouTube views", "value": 1234, "when": "Jan 1", "source": "Test"}]},
        {"name": "Tin Kettle", "places": {"YouTube": {"state": "missing"}, "TikTok": {"state": "not checked"}}}],
    "streams": [{"name": "Singles", "source": "Test", "when": "December", "total": 7, "by": {"A": 5, "B": 2}}],
    "sales": [{"date": "2030-01-01", "what": "Paper Boat", "where": "a shop", "amount": 3.5}], "sales_missing": ["Book sales."],
    "next": [{"date": "2030-01-01", "items": ["already past"]}, {"date": "2030-01-03", "items": ["still to come"]}], "waiting": [],
    "down": [{"date": "2029-12-31", "what": "One old copy", "where": "YouTube", "how": "Private", "why": "Replaced", "list": {"Tin Kettle": 1}}]}


class Page(unittest.TestCase):
    def setUp(self):
        self.d = copy.deepcopy(GOOD)

    def refused(self, words):
        with self.assertRaises(build.BadData) as c:
            build.build(self.d)
        self.assertIn(words, str(c.exception))

    def test_page(self):
        p = build.build(self.d)
        self.assertNotIn("{{", p)
        self.assertIn("1,234", p)
        self.assertIn("$3.50", p)
        self.assertIn("1 of 2", p)
        self.assertIn("still to come", p)
        self.assertNotIn("already past", p)

    def test_words_cannot_become_code(self):
        p = build.build(self.d)
        self.assertIn("Paper &lt;Boat&gt;", p)
        self.assertNotIn("<Boat>", p)

    def test_unread_is_said_and_never_zero(self):
        p = build.build(self.d)
        part = p[p.index('data-n="tin kettle"'):p.index("Also being counted")]
        self.assertIn("No plays or views read", part)
        self.assertIn("Not checked yet", part)
        self.assertNotIn("<b>0</b>", part)

    def test_streams_must_add_up(self):
        self.d["streams"][0]["total"] = 8
        self.refused("add up to 7")

    def test_same_song_twice(self):
        self.d["songs"][1]["name"] = "PAPER <BOAT>"
        self.refused("Listed twice")

    def test_every_place_needs_an_answer(self):
        del self.d["songs"][0]["places"]["TikTok"]
        self.refused("every place")

    def test_up_needs_a_safe_link(self):
        self.d["songs"][0]["places"]["YouTube"]["links"] = {"Open": "javascript:alert(1)"}
        self.refused("safe link")
        self.d["songs"][0]["places"]["YouTube"]["links"] = {}
        self.refused("needs a link")

    def test_bad_numbers(self):
        for v in (-1, 2.5, "12", True, None):
            self.d["songs"][0]["numbers"][0]["value"] = v
            self.refused("whole number")

    def test_a_number_needs_its_date_and_source(self):
        self.d["songs"][0]["numbers"][0]["when"] = ""
        self.refused("say when")

    def test_bad_date(self):
        self.d["next"][0]["date"] = "Jan 5"
        self.refused("not a date")

    def test_youtube_on_the_page(self):
        link = "https://youtu.be/abcdefghijk"
        self.d["songs"][0]["places"]["YouTube"]["links"] = {"Open": link}
        y = {"read": "2030-01-09", "links": {link: {"open": False, "day": "2030-01-03"}}, "videos": [
            {"id": "a", "title": "New <one> {{COUNT}}", "published": "2030-01-08", "kind": "short", "days": {"2030-01-08": 3, "2030-01-09": 10}},
            {"id": "b", "title": "Old one", "published": "2020-01-01", "days": {"2030-01-09": 999}}]}
        p = build.build(self.d, y, build.dt.date(2030, 1, 9))
        for words in ("New &lt;one&gt; {{COUNT}}", "+7 since January 8", "could not be shown on January 3", "Paper &lt;Boat&gt;: 1, checked January 3", "by hand on January 2, 7 days ago", "Nobody has filled this in yet"):
            self.assertIn(words, p)
        self.assertNotIn("Old one", p)
        self.assertNotIn("still to come", p)
        self.d["needs"] = ["Say yes or no"]
        self.assertIn("<li>Say yes or no</li>", build.build(self.d, y, build.dt.date(2030, 1, 9)))
        y["videos"][0]["days"]["2030-01-09"] = -1
        with self.assertRaises(build.BadData):
            build.build(self.d, y, build.dt.date(2030, 1, 9))

    def test_bad_file_leaves_the_old_page(self):
        with tempfile.TemporaryDirectory() as t:
            data, page = os.path.join(t, "d.json"), os.path.join(t, "p.html")
            self.d["streams"][0]["total"] = 8
            for name, text in ((page, "old"), (data, json.dumps(self.d))):
                with open(name, "w", encoding="utf-8") as f:
                    f.write(text)
            r = subprocess.run([sys.executable, os.path.join(HERE, "build.py"), data, page], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("was not made", r.stdout)
            with open(page, encoding="utf-8") as f:
                self.assertEqual(f.read(), "old")


if __name__ == "__main__":
    unittest.main()
