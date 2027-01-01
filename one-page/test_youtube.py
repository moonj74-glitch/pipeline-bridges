import json
import os
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import youtube  # noqa: E402

CH = "UC" + "x" * 22
A, B, C = "a" * 11, "b" * 11, "c" * 11
DATA = {"songs": [{"name": "Tin Kettle", "places": {"YouTube": {"links": {n: "https://youtu.be/" + n for n in ("good", "gone", "slow")}}}}]}


def xml(*videos):
    return ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/">'
            + "".join('<entry><yt:videoId>%s</yt:videoId><title>%s</title><published>2030-01-01T09:00:00+00:00</published><media:group><media:community>'
                      '<media:statistics views="%s"/></media:community></media:group></entry>' % v for v in videos) + "</feed>").encode()


def web(views, down=()):
    def get(url):
        for start, text in (("UULF", xml((A, "Boat &amp; Oar", views))), ("UUSH", xml((B, "Short", 1))), ("UULP", xml((A, "Boat &amp; Oar", views), (C, "Old", 50)))):
            if start in url:
                if start in down:
                    raise urllib.error.URLError("no")
                return text
        if "gone" in url:
            raise urllib.error.HTTPError(url, 401, "no", None, None)
        if "slow" in url:
            raise TimeoutError()
        return b"{}"
    return get


class YouTube(unittest.TestCase):
    def test_two_days(self):
        one = youtube.read(DATA, {}, CH, "2030-01-01", web(5))
        two = youtube.read(DATA, json.loads(json.dumps(one)), CH, "2030-01-02", web(9, down=("UUSH",)))
        v = {x["id"]: x for x in two["videos"]}
        self.assertEqual(v[A]["days"], {"2030-01-01": 5, "2030-01-02": 9})
        self.assertEqual((v[A]["title"], v[A]["kind"]), ("Boat & Oar", "video"))
        self.assertEqual(v[B]["days"], {"2030-01-01": 1})  # not read: the old number keeps its old day
        self.assertEqual(two["missed"], ["short"])
        self.assertEqual([two["links"]["https://youtu.be/" + n]["open"] for n in ("good", "gone", "slow")], [True, False, None])

    def test_a_broken_entry_never_replaces_a_good_one(self):
        good = xml((A, "Boat", 5))
        for bad in (xml((A, "Boat", 9)).replace(b"2030-01-01T", b"not-a-date"), xml((A, "Boat", "many")), xml((A, "", 9)), xml(("", "Boat", 9)), xml((A, "Boat", -1)), b"<html/>", b"<feed"):
            one = youtube.read({"songs": []}, {}, CH, "2030-01-01", lambda u: good)
            self.assertIsNone(youtube.read({"songs": []}, one, CH, "2030-01-02", lambda u: bad))
            mixed = youtube.read({"songs": []}, one, CH, "2030-01-02", lambda u: bad if "UULF" in u else xml((C, "Old", 50)))
            self.assertEqual({v["id"]: v["days"] for v in mixed["videos"]}, {A: {"2030-01-01": 5}, C: {"2030-01-02": 50}})
            self.assertIn("video", mixed["missed"])

    def test_no_answer_keeps_what_was_known(self):
        old = {"links": {"https://youtu.be/slow": {"open": True, "day": "2030-01-01"}}}
        self.assertEqual(youtube.read(DATA, old, CH, "2030-01-02", web(5))["links"]["https://youtu.be/slow"], {"open": True, "day": "2030-01-01"})

    def test_one_step_with_and_without_internet(self):
        import show
        from test_build import GOOD
        with tempfile.TemporaryDirectory() as t, mock.patch.object(show.webbrowser, "open") as opened:
            data, folder = os.path.join(t, "d.json"), os.path.join(t, "My page")
            with open(data, "w", encoding="utf-8") as f:
                json.dump(GOOD, f)
            for get, words in ((mock.Mock(side_effect=urllib.error.URLError("no")), "What needs you"), (web(7), "read by itself"), (mock.Mock(side_effect=urllib.error.URLError("no")), "read by itself")):
                with mock.patch.object(youtube.read, "__defaults__", (get,)):
                    self.assertEqual(show.main([data, folder, "--channel", CH]), 0)
                with open(os.path.join(folder, "Songs, videos and sales.html"), encoding="utf-8") as f:
                    self.assertIn(words, f.read())
            self.assertEqual(opened.call_count, 3)
            self.assertTrue(opened.call_args[0][0].startswith("file:"))

    def test_the_button_says_when_it_did_not_work(self):
        import show
        from test_build import GOOD
        with tempfile.TemporaryDirectory() as t, mock.patch.object(youtube.read, "__defaults__", (web(7),)):
            data, folder = os.path.join(t, "d.json"), os.path.join(t, "My page")
            page = os.path.join(folder, "Songs, videos and sales.html")
            with open(data, "w", encoding="utf-8") as f:
                json.dump(GOOD, f)
            with mock.patch.object(show.webbrowser, "open", return_value=True) as opened:
                self.assertEqual(show.main([data, folder, "--channel", "nonsense"]), 2)
                self.assertFalse(opened.called or os.path.exists(page))
            with mock.patch.object(show.webbrowser, "open", return_value=False), mock.patch("builtins.print") as said:
                self.assertEqual(show.main([data, folder, "--channel", CH]), 1)
            self.assertTrue(os.path.exists(page))
            self.assertIn("no browser opened it", said.call_args[0][0])

    def test_no_internet_leaves_the_old_file(self):
        with tempfile.TemporaryDirectory() as t:
            data, out = os.path.join(t, "d.json"), os.path.join(t, "y.json")
            for name, text in ((data, json.dumps(DATA)), (out, '{"videos": []}')):
                with open(name, "w", encoding="utf-8") as f:
                    f.write(text)
            with mock.patch.object(youtube.read, "__defaults__", (mock.Mock(side_effect=urllib.error.URLError("no")),)):
                self.assertEqual(youtube.main([data, out, "--channel", CH]), 1)
            with open(out, encoding="utf-8") as f:
                self.assertEqual(f.read(), '{"videos": []}')
            self.assertEqual(youtube.main([data, out, "--channel", "nonsense"]), 2)


if __name__ == "__main__":
    unittest.main()
