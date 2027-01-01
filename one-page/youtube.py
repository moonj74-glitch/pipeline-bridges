"""Reads Jason's public YouTube numbers for the one page. No key, no sign-in, no cost.

    python youtube.py DATA.json YOUTUBE.json --channel UC...

YouTube's public feeds give the views of the newest 15 videos, the newest 15 Shorts and the
15 most watched. Its public link check tells whether each YouTube link in DATA.json can still be shown; a "no" can also mean that only embedding is off.
Each number is kept with its day. What cannot be read keeps its old number and its old day.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

NS = {"a": "http://www.w3.org/2005/Atom", "m": "http://search.yahoo.com/mrss/", "y": "http://www.youtube.com/xml/schemas/2015"}
FEEDS = {"video": "UULF", "short": "UUSH", "most watched": "UULP"}
DAYS = 60


def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "one-page"}), timeout=20) as r:
        return r.read(5_000_000)


def feed(text):
    out = []
    for x in ET.fromstring(text).findall("a:entry", NS):
        views = x.find(".//m:statistics", NS)
        try:  # an entry that is not whole is left out, so it can never replace a good one
            new = {"id": x.findtext("y:videoId", "", NS), "title": x.findtext("a:title", "", NS).strip(),
                   "published": dt.date.fromisoformat(x.findtext("a:published", "", NS)[:10]).isoformat(), "views": int(views.get("views"))}
        except (AttributeError, TypeError, ValueError):
            continue
        if re.fullmatch(r"[\w-]{11}", new["id"]) and new["title"] and new["views"] >= 0:
            out.append(new)
    return out


def opens(url, get):
    """True, False, or None when YouTube gave no clear answer."""
    try:
        get("https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(url, safe=""))
        return True
    except urllib.error.HTTPError as x:
        return False if x.code in (401, 403, 404) else None
    except OSError:
        return None


def read(data, old, channel, today, get=fetch):
    videos, missed = {v["id"]: v for v in old.get("videos", [])}, []
    for kind, start in FEEDS.items():
        try:
            found = feed(get("https://www.youtube.com/feeds/videos.xml?playlist_id=" + start + channel[2:]))
        except (OSError, ET.ParseError):
            found = []
        if not found:
            missed.append(kind)
        for f in found:
            v = videos.setdefault(f["id"], {"id": f["id"], "days": {}})
            v.update(title=f["title"], published=f["published"])
            if kind != "most watched":
                v["kind"] = kind
            v["days"][today] = f["views"]
            v["days"] = dict(sorted(v["days"].items())[-DAYS:])
    if len(missed) == len(FEEDS):
        return None
    links = {}
    for s in data["songs"]:
        for url in s["places"].get("YouTube", {}).get("links", {}).values():
            if urllib.parse.urlsplit(url).hostname in ("www.youtube.com", "youtube.com", "m.youtube.com", "youtu.be"):
                ok = opens(url, get)
                links[url] = {"open": ok, "day": today} if ok is not None else old.get("links", {}).get(url, {"open": None, "day": today})
    return {"read": today, "missed": missed, "videos": list(videos.values()), "links": links}


def main(argv):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("data"); p.add_argument("out"); p.add_argument("--channel", required=True)
    a = p.parse_args(argv)
    if not re.fullmatch(r"UC[\w-]{22}", a.channel):
        print("That is not a YouTube channel id. It starts with UC and has 24 characters.")
        return 2
    try:
        with open(a.data, encoding="utf-8") as f:
            data = json.load(f)
        old = {}
        if os.path.exists(a.out):
            with open(a.out, encoding="utf-8") as f:
                old = json.load(f)
        new = read(data, old, a.channel, dt.date.today().isoformat())
    except (OSError, ValueError, KeyError) as x:
        print("Nothing was changed. " + str(x))
        return 1
    if new is None:
        print("YouTube could not be read. The old numbers stay.")
        return 1
    with open(a.out + ".new", "w", encoding="utf-8", newline="\n") as f:
        json.dump(new, f, ensure_ascii=False, indent=1)
    os.replace(a.out + ".new", a.out)
    shut = sum(v["open"] is False for v in new["links"].values())
    print("%d videos, %d links checked, %d could not be shown.%s" % (len(new["videos"]), len(new["links"]), shut,
          " Not read: " + ", ".join(new["missed"]) + "." if new["missed"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
