"""One page for songs, videos, sales, what is next and what came down.

    python build.py DATA.json PAGE.html [YOUTUBE.json]

Reads one plain data file, checks it, writes one page that opens anywhere.
No internet, no sign-in, no AI. A number nobody has read is left out of the
data and the page says so; it is never written as 0.
YOUTUBE.json is made by youtube.py. Without it the page has the hand-filled numbers only.
"""
import datetime as dt
import html
import json
import re
import sys

STATES = ("up", "missing", "not checked")


class BadData(Exception):
    pass


def e(x):
    return html.escape(str(x), quote=True)


def day(text, what="date"):
    try:
        return dt.date.fromisoformat(text)
    except (TypeError, ValueError):
        raise BadData("%s is not a date like 2026-12-29: %r" % (what, text))


def show_day(d, week=False):
    return d.strftime("%A, " if week else "") + d.strftime("%B ") + str(d.day)


def count(value, where):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise BadData("%s must be a whole number, 0 or more: %r" % (where, value))
    return value


def link(url, words):
    if not str(url).startswith("https://"):
        raise BadData("Not a safe link: %r" % url)
    return '<a href="%s" target="_blank" rel="noopener">%s</a>' % (e(url), e(words))


def check(d):
    day(d["as_of"], "as_of")
    seen = set()
    for s in d["songs"] + d.get("older", []):
        if s["name"].lower() in seen:
            raise BadData("Listed twice: " + s["name"])
        seen.add(s["name"].lower())
        for n in s.get("numbers", []):
            count(n["value"], s["name"] + ", " + n["what"])
            if not n.get("when") or not n.get("source"):
                raise BadData("%s, %s: say when it was read and where" % (s["name"], n["what"]))
    for s in d["songs"]:
        if set(s["places"]) != set(d["places"]):
            raise BadData(s["name"] + ": every place needs an answer")
        for p, v in s["places"].items():
            if v["state"] not in STATES:
                raise BadData("%s, %s: %r is not one of %s" % (s["name"], p, v["state"], ", ".join(STATES)))
            if v["state"] == "up" and not v.get("links"):
                raise BadData("%s, %s: it is up, so it needs a link" % (s["name"], p))
    for r in d["streams"]:
        total = sum(count(v, r["name"] + ", " + k) for k, v in r["by"].items())
        if total != count(r["total"], r["name"]):
            raise BadData("%s: the services add up to %d, not %d" % (r["name"], total, r["total"]))
    for x in d["sales"]:
        day(x["date"], "sale date")
        if isinstance(x["amount"], bool) or not isinstance(x["amount"], (int, float)):
            raise BadData("Sale amount must be a number: %r" % x["amount"])
    for x in d["next"] + d["down"]:
        day(x["date"])
    return d


def number(n):
    return '<div class="num"><b>%s</b><span>%s<i>%s, %s</i></span></div>' % (
        format(n["value"], ","), e(n["what"]), e(n["source"]), e(n["when"]))


def song(s, places, shut):
    marks, rows, up, open_ = [], [], 0, []
    for p in places:
        v = s["places"][p]
        cls = {"up": "yes", "missing": "no", "not checked": "un"}[v["state"]]
        up += v["state"] == "up"
        if v["state"] == "missing":
            open_.append(p)
        marks.append('<i class="%s"></i>' % cls)
        what = " ".join(link(u, w + (" (could not be shown on %s)" % shut[u] if u in shut else "")) for w, u in v["links"].items()) if v["state"] == "up" else (
            "Not up yet" if v["state"] == "missing" else "Not checked yet")
        rows.append('<div class="place %s"><span>%s</span><span>%s</span></div>' % (cls, e(p), what))
    nums = "".join(number(n) for n in s.get("numbers", [])) or '<p class="quiet">No plays or views read for this one yet.</p>'
    note = '<p class="note">%s</p>' % e(s["note"]) if s.get("note") else ""
    return ('<details class="song" data-n="%s" data-gap="%d" data-num="%d"><summary><span class="nm">%s</span>'
            '<span class="dots" role="img" aria-label="Up in %d of %d places">%s</span></summary>'
            '<div class="in">%s%s<div class="places">%s</div></div></details>') % (
        e(s["name"].lower()), bool(open_), bool(s.get("numbers")), e(s["name"]), up, len(places),
        "".join(marks), note, nums, "".join(rows))


def bars(r):
    most = max(list(r["by"].values()) + [1])
    out = []
    for k, v in sorted(r["by"].items(), key=lambda x: -x[1]):
        out.append('<div class="bar"><span>%s</span><span class="t"><i style="width:%.1f%%"></i></span><b>%s</b></div>'
                   % (e(k), 100.0 * v / most, format(v, ",")))
    return ('<div class="card"><h3>%s</h3><p class="big">%s <small>streams</small></p><p class="quiet">%s. Read from %s.</p>%s</div>'
            % (e(r["name"]), format(r["total"], ","), e(r["when"]), e(r["source"]), "".join(out)))


def tube(y, today):
    """The list rows of the newest videos, the newest one in words, and the links that no longer open."""
    def row(v):
        days = sorted(v["days"].items())
        gained = ", %+d since %s" % (days[-1][1] - days[-2][1], show_day(day(days[-2][0]))) if len(days) > 1 else ""
        return '<li><span>%s<i>%sput up %s%s%s</i></span><b>%s</b></li>' % (
            e(v["title"]), "Short, " if v.get("kind") == "short" else "", e(show_day(day(v["published"]))), e(gained),
            "" if days[-1][0] == y["read"] else ". Last read " + e(show_day(day(days[-1][0]))), format(days[-1][1], ","))
    for v in y["videos"]:
        day(v["published"])
        if not v["days"]:
            raise BadData("No reading for " + v["title"])
        for k, n in v["days"].items():
            day(k), count(n, v["title"])
    new = sorted((v for v in y["videos"] if (today - day(v["published"])).days <= 30), key=lambda v: v["published"], reverse=True)
    shut = {u: show_day(day(x["day"])) for u, x in y["links"].items() if x["open"] is False}
    return "".join(map(row, new)), len(new), shut


def build(d, y=None, today=None):
    check(d)
    filled, today = day(d["as_of"]), today or day(d["as_of"])
    fresh, fresh_n, shut = tube(y, today) if y else ("", 0, {})
    places, songs = d["places"], sorted(d["songs"], key=lambda s: s["name"].lower())
    cover = []
    for p in places:
        c = {k: sum(s["places"][p]["state"] == k for s in songs) for k in STATES}
        extra = " (%d not checked)" % c["not checked"] if c["not checked"] else ""
        cover.append('<div class="bar"><span>%s</span><span class="t"><i style="width:%.1f%%"></i></span><b>%d of %d</b><em>%s</em></div>'
                     % (e(p), 100.0 * c["up"] / max(1, len(songs)), c["up"], len(songs), e(extra.strip())))
    views = [(n["value"], s["name"], n) for s in d.get("older", []) + songs for n in s.get("numbers", []) if "views" in n["what"].lower()]
    views.sort(key=lambda x: (-x[0], x[1]))
    coming = [x for x in d["next"] if day(x["date"]) >= today]
    coming.sort(key=lambda x: x["date"])
    sale = max(d["sales"], key=lambda x: x["date"]) if d["sales"] else None

    broken = ["%s: %d, checked %s" % (s["name"], len(x), ", ".join(sorted(set(x)))) for s in songs
              for x in [[shut[u] for u in s["places"].get("YouTube", {}).get("links", {}).values() if u in shut]] if x]
    needs = d.get("needs")
    glance = ['<div class="card first"><h3>What needs you</h3>%s</div>' % (
        "<ul>%s</ul>" % "".join("<li>%s</li>" % e(x) for x in needs) if needs else '<p class="quiet">%s</p>' % ("Nobody has filled this in yet." if needs is None else "Nothing right now."))]
    if y:
        glance.append('<div class="card"><h3>YouTube, read by itself on %s</h3><p class="big">%d <small>or more new in the last 30 days</small></p>%s</div>' % (
            e(show_day(day(y["read"]))), fresh_n, '<p class="quiet">Links YouTube would not show: %s. Claude looks at each one first; you do not have to.</p>' % e(", ".join(broken)) if broken else ""))
    if (today - filled).days > 2:
        glance.append('<div class="card"><p class="quiet">Everything else on this page was filled in by hand on %s, %d days ago.</p></div>' % (
            e(show_day(filled)), (today - filled).days))
    if coming:
        glance.append('<div class="card"><h3>Next up: %s</h3><ul>%s</ul></div>' % (
            e(show_day(day(coming[0]["date"]), True)), "".join("<li>%s</li>" % e(i) for i in coming[0]["items"])))
    glance += [bars(r) for r in d["streams"]]
    if sale:
        glance.append('<div class="card"><h3>Newest sale</h3><p class="big">$%s</p><p class="quiet">%s, %s. %s</p></div>' % (
            format(sale["amount"], ",.2f"), e(sale["what"]), e(show_day(day(sale["date"]))), e(sale["where"])))

    top = "".join('<li><span>%s<i>%s, %s</i></span><b>%s</b></li>' % (e(name), e(n["what"]), e(n["when"]), format(v, ","))
                  for v, name, n in views if v)
    older = "".join('<div class="card"><h3>%s</h3>%s%s</div>' % (
        e(s["name"]), "".join(number(n) for n in s["numbers"]), '<p class="quiet">%s</p>' % e(s["note"]) if s.get("note") else "")
        for s in d.get("older", []))
    sales = "".join('<li><span>%s<i>%s. %s %s</i></span><b>$%s</b></li>' % (
        e(x["what"]), e(show_day(day(x["date"]))), e(x["where"]) + ".", e(x.get("note", "")), format(x["amount"], ",.2f"))
        for x in sorted(d["sales"], key=lambda x: x["date"], reverse=True))
    nxt = "".join('<div class="day"><h3>%s</h3><ul>%s</ul></div>' % (
        e(show_day(day(x["date"]), True)), "".join("<li>%s</li>" % e(i) for i in x["items"])) for x in coming)
    down = "".join('<div class="day"><h3>%s</h3><p>%s</p><p class="quiet">%s. %s. %s.</p>%s</div>' % (
        e(show_day(day(x["date"]))), e(x["what"]), e(x["where"]), e(x["how"]), e(x["why"]),
        "<details><summary>See which songs</summary><p class=\"quiet\">%s</p></details>" % e(
            ", ".join("%s (%d)" % kv for kv in x["list"].items())) if x.get("list") else "")
        for x in sorted(d["down"], key=lambda x: x["date"], reverse=True))
    tabs = [("glance", "Now"), ("songs", "Songs"), ("videos", "Videos"), ("sales", "Sales"), ("next", "What's next"), ("down", "Taken down")]
    nav = "".join('<button type="button" data-go="%s">%s</button>' % (i, e(w)) for i, w in tabs)
    put = {
        "TITLE": e(d["title"]), "MADE": e("%s (YouTube) and %s (everything else)" % (show_day(day(y["read"])), show_day(filled)) if y else d["made"]), "NAV": nav, "GLANCE": "".join(glance), "COVER": "".join(cover),
        "PLACES_READ": e(d["places_read"]), "KEY": ", ".join(e(p) for p in places),
        "SONGS": "".join(song(s, places, shut) for s in songs), "OLDER": older, "TOP": top, "SALES": sales,
        "SALES_MISSING": "".join("<li>%s</li>" % e(x) for x in d["sales_missing"]), "NEXT": nxt,
        "WAITING": "".join("<li>%s</li>" % e(x) for x in d["waiting"]), "NEXT_NOTE": e(d.get("next_note", "")),
        "DOWN": down, "FRESH": '<h3 class="gap">New on YouTube, last 30 days, with views</h3><ul class="list">%s</ul>' % fresh if fresh else "", "COUNT": str(len(songs)),
    }
    return re.sub(r"{{([A-Z_]+)}}", lambda m: put[m.group(1)], PAGE)


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{{TITLE}}</title>
<style>
:root{--bg:#f4f1ea;--card:#fff;--ink:#23201b;--soft:#6a6358;--line:#ddd6c8;--go:#2f6f5e;--no:#b5482f;--tint:#e3ede8}
@media (prefers-color-scheme:dark){:root{--bg:#191714;--card:#24211c;--ink:#f1ece2;--soft:#b0a797;--line:#3b362e;--go:#7cc4ad;--no:#e88a70;--tint:#26352f}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.45 -apple-system,"Segoe UI",Roboto,sans-serif;-webkit-text-size-adjust:100%}
main,header{max-width:680px;margin:0 auto;padding:0 16px}
header{padding-top:20px}
h1{font:600 26px/1.2 Georgia,serif;margin:0;text-wrap:balance}
header p{margin:4px 0 12px;color:var(--soft);font-size:15px}
nav{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:1px solid var(--line)}
nav div{max-width:680px;margin:0 auto;padding:8px 16px;display:flex;gap:8px;overflow-x:auto;scrollbar-width:none}
nav div::-webkit-scrollbar{display:none}
button{font:inherit;font-size:16px;color:var(--ink);background:var(--card);border:1px solid var(--line);border-radius:22px;padding:0 15px;min-height:44px;white-space:nowrap}
button[aria-pressed=true],button.on{background:var(--go);color:var(--bg);border-color:var(--go)}
section{scroll-margin-top:66px;padding-top:26px}
h2{font:600 22px/1.2 Georgia,serif;margin:0 0 10px}
h3{font-size:17px;margin:0 0 4px}h3.gap{margin:22px 0 8px}
.card,.day,.list{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:0 0 12px}
.first{background:var(--tint)}
.big{font-size:32px;font-weight:650;margin:0;font-variant-numeric:tabular-nums;line-height:1.2}
.big small{font-size:16px;font-weight:400}
.quiet,.note{color:var(--soft);font-size:15px;margin:2px 0 8px}
.note{color:var(--ink)}
p{margin:0 0 6px}
ul{margin:6px 0 0;padding-left:20px}li{margin:0 0 6px}
.bar{display:grid;grid-template-columns:112px 1fr auto;gap:10px;align-items:center;font-size:15px;margin:8px 0}
.bar .t{height:9px;border-radius:5px;background:var(--line);overflow:hidden}.bar .t i{display:block;height:100%;background:var(--go)}
.bar b{font-variant-numeric:tabular-nums}.bar em{grid-column:2/4;font-style:normal;color:var(--soft);font-size:14px;margin-top:-6px}.bar em:empty{display:none}
.list{list-style:none;padding:4px 16px}.list li{display:flex;justify-content:space-between;gap:14px;align-items:baseline;padding:10px 0;margin:0;border-bottom:1px solid var(--line)}.list li:last-child{border:0}
.list b{font-variant-numeric:tabular-nums;white-space:nowrap}
.list i,.num i{display:block;font-style:normal;color:var(--soft);font-size:14px}
.tools{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px}
input{flex:1 1 100%;font:inherit;min-height:46px;padding:0 14px;border:1px solid var(--line);border-radius:10px;background:var(--card);color:var(--ink)}
.song{background:var(--card);border:1px solid var(--line);border-radius:12px;margin:0 0 8px}
summary{cursor:pointer;min-height:44px;display:flex;align-items:center}
.day summary{color:var(--go);text-decoration:underline}
.song summary{list-style:none;justify-content:space-between;gap:12px;padding:10px 16px;min-height:52px}
.song summary::-webkit-details-marker{display:none}
.nm{font-weight:600}
.dots{display:flex;gap:5px;flex:none}.dots i,.k i{width:12px;height:12px;border-radius:50%;border:2px solid var(--go);display:inline-block}
.yes{background:var(--go)}.dots .no,.k .no{border-color:var(--no);background:none}.dots .un,.k .un{border:2px dotted var(--soft)}
.k{color:var(--soft);font-size:15px;margin:0 0 10px}.k i{vertical-align:-1px;margin:0 2px 0 8px}.k i:first-child{margin-left:0}
.in{padding:2px 16px 14px;border-top:1px solid var(--line)}.in>.note{margin-top:10px}
.num{display:flex;gap:12px;align-items:baseline;padding:7px 0}.num b{min-width:74px;text-align:right;font-size:20px;font-variant-numeric:tabular-nums}
.places{border-top:1px solid var(--line);margin-top:8px}
.place{display:flex;justify-content:space-between;align-items:center;gap:12px;min-height:44px;border-bottom:1px solid var(--line);background:none}.place:last-child{border:0}
.place.no span:last-child{color:var(--no)}.place.un span:last-child{color:var(--soft)}
a{color:var(--go);display:inline-block;padding:10px 0 10px 12px}
footer{color:var(--soft);font-size:14px;padding:22px 0 40px}
:focus-visible{outline:3px solid var(--go);outline-offset:2px}
[hidden]{display:none!important}
</style></head><body>
<header><h1>{{TITLE}}</h1><p>Updated {{MADE}}</p></header>
<nav aria-label="Parts of the page"><div>{{NAV}}</div></nav>
<main>
<section id="glance"><h2>Now</h2>{{GLANCE}}</section>
<section id="songs"><h2>Songs</h2>
<p class="k"><i class="yes"></i>up <i class="no"></i>not up yet <i class="un"></i>not checked<br>Dots, left to right: {{KEY}}. Tap a song for its numbers and links.</p>
<div class="tools"><input type="search" id="q" placeholder="Find a song" aria-label="Find a song">
<button type="button" data-f="all" aria-pressed="true">All {{COUNT}}</button><button type="button" data-f="gap" aria-pressed="false">Missing somewhere</button><button type="button" data-f="num" aria-pressed="false">Has numbers</button></div>
<div id="list">{{SONGS}}</div><p class="quiet" id="none" hidden>No song matches.</p>
<h3 class="gap">Also being counted</h3>{{OLDER}}</section>
<section id="videos"><h2>Videos</h2>{{FRESH}}
<div class="card"><h3>Your {{COUNT}} finished songs: where the videos are up</h3>{{COVER}}<p class="quiet">{{PLACES_READ}}.</p></div>
<h3 class="gap">Views read so far</h3><ul class="list">{{TOP}}</ul>
<p class="quiet">Only the songs in the first tracking week have been read. The rest have views nobody has read yet.</p></section>
<section id="sales"><h2>Sales</h2><ul class="list">{{SALES}}</ul>
<div class="card"><h3>Not on this page yet</h3><ul>{{SALES_MISSING}}</ul></div></section>
<section id="next"><h2>What's next</h2>{{NEXT}}
<div class="card"><h3>Waiting, no day yet</h3><ul>{{WAITING}}</ul></div><p class="quiet">{{NEXT_NOTE}}</p></section>
<section id="down"><h2>Taken down</h2>{{DOWN}}</section>
<footer>Each number shows where it was read and when. Album streams and single streams come from two companies that count differently, so they are not added together.</footer>
</main>
<script>
(function(){
var q=document.getElementById('q'),f='all',songs=[].slice.call(document.querySelectorAll('.song')),none=document.getElementById('none');
function show(){var w=q.value.trim().toLowerCase(),n=0;songs.forEach(function(s){var ok=s.dataset.n.indexOf(w)>=0&&(f==='all'||s.dataset[f]==='1');s.hidden=!ok;if(ok)n++});none.hidden=n>0}
q.addEventListener('input',show);
[].forEach.call(document.querySelectorAll('[data-f]'),function(b){b.addEventListener('click',function(){f=b.dataset.f;[].forEach.call(document.querySelectorAll('[data-f]'),function(x){x.setAttribute('aria-pressed',x===b)});show()})});
[].forEach.call(document.querySelectorAll('[data-go]'),function(b){b.addEventListener('click',function(){document.getElementById(b.dataset.go).scrollIntoView()})});
})();
</script></body></html>
"""


def main(argv):
    if len(argv) not in (3, 4):
        print(__doc__)
        return 2
    try:
        with open(argv[1], encoding="utf-8") as f:
            d, y = json.load(f), None
        if len(argv) == 4:
            with open(argv[3], encoding="utf-8") as f:
                y = json.load(f)
        page = build(d, y, dt.date.today())
    except (BadData, KeyError, ValueError, OSError) as x:
        print("The page was not made. " + ("Missing in the data: %s" % x if isinstance(x, KeyError) else str(x)))
        return 1
    with open(argv[2], "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    print("Made " + argv[2])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
