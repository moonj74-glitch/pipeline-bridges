"""Every tool of the suite on one page, with buttons and boxes instead of commands.

    py -m pipeline_bridges.suite open [--no-browser] [--port 8790]

It runs on this PC only and answers no other computer. It starts tools through suite.py and never passes the word that
lets a paid command run, so nothing here can spend money. Claude, Opus 5.6 (claude-opus-5-6), 2026-12-25.
"""
import argparse
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import suite

# A box on the page: name -> (words above it, kind). Kinds: file, folder, save (a new file), text, list (one path a line).
F = dict
WINDOW, SHOW = "window", "show"  # WINDOW: the tool has its own window or page. SHOW: open the page whose path the tool prints.
# tool: [(button, arguments, boxes, how)]. {name} is what was typed. A part in a tuple is left out while its box is empty.
ACTIONS = {
    "books": [("Open Book Command Center", ["start"], F(), WINDOW)],
    "publishing-check": [
        ("Open Publishing Checker", ["--gui"], F(), WINDOW),
        ("Compare a book with its approved chapters", ["{manifest}", "{book}"],
         F(manifest=("The list of approved chapters (.json)", "file"), book=("The book (.docx .epub .odt .txt)", "file")), "")],
    "manuscript-review": [("See what is waiting", ["status"], F(), ""), ("See this month's spending", ["usage"], F(), "")],
    "archive-index": [
        ("Check the catalog", ["--check"], F(), ""), ("See what a run would cover and cost", ["--dry-run"], F(), ""),
        ("See this month's spending", ["--usage"], F(), "")],
    "recordings": [
        ("Open the recordings page", ["serve", "--db", "{db}", "--port", "8767"], F(db=("Your recordings file (.db)", "file")), WINDOW),
        ("Search every transcript", ["search", "--db", "{db}", "--q", "{words}"],
         F(db=("Your recordings file (.db)", "file"), words=("Words to find", "text")), "")],
    "transcribe": [],
    "plaud": [("See the book folders", ["--show-books"], F(), ""), ("See what a run would do and cost", ["--dry-run"], F(), ""),
              ("See this month's spending", ["--usage"], F(), "")],
    "lyric-timer": [("Time the lyrics to a song", ["--audio", "{song}", "--lyrics", "{lyrics}", "--output", "{out}", ("--stem", "{stem}"), "--run"],
                     F(song=("The song", "file"), lyrics=("The lyrics (.txt)", "file"), out=("Save the timed lyrics as (.lrc)", "save"),
                       stem=("The voice alone, if you have it (optional)", "file")), "")],
    "shotlist": [
        ("Check a shot list", ["check", "{list}"], F(list=("The shot list (.json)", "file")), ""),
        ("Make a spreadsheet of its picture prompts", ["export", "{list}"], F(list=("The shot list (.json)", "file")), ""),
        ("See what a new one would cost", ["make", "{lyrics}", "--dry-run"], F(lyrics=("The lyrics", "file")), "")],
    "draft-stills": [("See what the pictures would cost", ["--shotlist", "{list}", "--output", "{out}"],
                      F(list=("The shot list (.json)", "file"), out=("A new folder for the pictures", "save")), "")],
    "animator": [
        ("Open Moon Video Studio", ["studio-home"], F(), SHOW), ("Open the creative editors", ["creators"], F(), SHOW),
        ("Make a rough cut", ["rough-cut", "--shotlist", "{list}", "--media", "{media}", "--audio", "{song}", "--output", "{out}"],
         F(list=("The shot list (.json)", "file"), media=("The folder of pictures and clips", "folder"), song=("The song", "file"),
           out=("Save the video as (.mp4)", "save")), ""),
        ("Put lyrics on a video", ["captions", "{video}", "{srt}", "{out}"],
         F(video=("The video (.mp4)", "file"), srt=("The timed lyrics (.srt)", "file"), out=("Save the new video as (.mp4)", "save")), "")],
    "lipsync": [("Make a lip-sync shot", ["{shot}"], F(shot=("The shot folder", "folder")), "")],
    "lipsync-queue": [],
    "effects": [("Put one effect on a sound", ["{sound}", "{out}", "{effect}"],
                 F(sound=("The sound (.wav)", "file"), out=("Save the new sound as (.wav)", "save"), effect=("Effect and amount, like reverb mix=0.3", "words")), "")],
    "qc": [("Check a folder of finished videos", ["scan", "--folder", "{folder}", ("--out", "{out}")],
            F(folder=("The folder of videos", "folder"), out=("Save the note as (.md, optional)", "save")), "")],
    "local-studio": [("See if the studio is ready", ["status"], F(), ""), ("Make a title", ["title", "{words}"], F(words=("The title", "text")), "")],
    "bridges": [("Look at a song's job file", ["job", "show", "--job", "{job}"], F(job=("job.json", "file")), "")],
    "pitch-kit": [
        ("See what new one-sheets would cost", ["build", "--folder", "{lyrics}", ("--csv", "{csv}"), "--dry-run"],
         F(lyrics=("The folder of lyrics", "folder"), csv=("The catalog (.csv, optional)", "file")), ""),
        ("Make the Word files again from saved profiles", ["render", "--out", "{out}"], F(out=("The Sync Pitch Kit folder", "folder")), "")],
    "status-board": [("Make a status page", ["build", "--roots", "{notes}", "--out", "{out}"],
                      F(notes=("The folder of notes", "folder"), out=("Save the page as (.html)", "save")), "")],
    "drift": [("Find copies and dead links", ["scan", "--roots", "{one}", ("--home2", "{two}"), ("--out", "{out}")],
               F(one=("The folder to look at", "folder"), two=("A second folder to compare (optional)", "folder"), out=("Save the report as (.md, optional)", "save")), "")],
    "dispatch": [],
    "packager": [],
    "health": [("Make my health page", ["{export}"], F(export=("The Apple Health export (.zip)", "file")), "")],
    "local-ai": [("Open Jason Local AI", [], F(), WINDOW)],
    "mileage": [],
}
GROUPS = {
    "Books and papers": ["books", "publishing-check", "manuscript-review", "archive-index"],
    "Recordings": ["recordings", "plaud", "transcribe"],
    "Music videos": ["lyric-timer", "shotlist", "draft-stills", "animator", "lipsync", "lipsync-queue", "local-studio", "effects", "qc", "bridges"],
    "Songs and pitching": ["pitch-kit"],
    "Every day": ["mileage", "health", "local-ai"],
    "Keeping order": ["status-board", "drift", "dispatch", "packager"],
}
NAMES = {"books": "Book Command Center", "publishing-check": "Publishing Checker", "manuscript-review": "Manuscript Review Bot",
         "archive-index": "Archive Indexer", "recordings": "Recording Command Center", "plaud": "Plaud Sorter", "transcribe": "Tape Transcriber",
         "lyric-timer": "Lyric Timer", "shotlist": "Shot List Maker", "draft-stills": "Draft Stills", "animator": "Offline Music Animator",
         "lipsync": "Lip Sync Studio", "lipsync-queue": "Lip Sync Studio, a list of shots", "local-studio": "AAA Local Studio", "effects": "Studio Effects",
         "qc": "QC Gate", "bridges": "Pipeline Bridges", "pitch-kit": "Sync Pitch Kit", "mileage": "Mileage Log", "health": "Health Page",
         "local-ai": "Jason Local AI", "status-board": "Status Board", "drift": "Drift Checker", "dispatch": "Dispatch Desk", "packager": "Release Packager"}


SETTINGS = {"archive-index", "plaud"}  # these read config.toml from the folder they are started in


class Refused(Exception):
    """A plain sentence for the page."""


def typed(text) -> str:
    text = str(text or "").strip()
    if "\0" in text or "\n" in text:
        raise Refused("One of the boxes has a line break in it.")
    return text[1:-1] if len(text) > 1 and text[0] == text[-1] == '"' else text  # Windows copies a path with quotes


def split(text: str) -> list:
    """Words on one line, with a quoted path kept whole and backslashes left alone."""
    try:
        parts = shlex.split(text, posix=False)
    except ValueError:
        raise Refused("A quotation mark is missing its partner.") from None
    return [p[1:-1] if len(p) > 1 and p[0] == p[-1] == '"' else p for p in parts]


def arguments(tool: str, number: int, values: dict) -> tuple:
    """The tool's words for one button, the folder to show afterwards, and how it runs."""
    try:
        if number < 0:
            raise IndexError
        _label, template, boxes, how = ACTIONS[tool][number]
    except (KeyError, IndexError, TypeError):
        raise Refused("That button is not known.") from None
    got, place = {}, ""
    for name, (words, kind) in boxes.items():
        value = got[name] = typed(values.get(name))
        optional = "optional" in words
        if not value:
            if optional:
                continue
            raise Refused(f"Fill in: {words}")
        if kind in ("file", "folder", "save"):
            path = Path(value)
            if not path.is_absolute():
                raise Refused(f"{words}: use the Choose button, or type the whole path.")
            if any(part.lower().startswith("onedrive") for part in path.parts):
                raise Refused("OneDrive is not used. Pick another folder.")
            if kind == "file" and not path.is_file() or kind == "folder" and not path.is_dir():
                raise Refused(f"This was not found: {value}")
            if kind == "save" and path.exists():
                raise Refused(f"There is already something called {path.name}. Pick a new name.")
            if kind == "save" and not path.parent.is_dir():
                raise Refused(f"That folder does not exist: {path.parent}")
            place = str(path.parent if kind != "folder" else path) if kind == "save" or not place else place
        elif value.startswith("-"):
            raise Refused(f"{words}: this cannot start with a dash.")
    args = []
    for part in template:
        pieces = part if isinstance(part, tuple) else (part,)
        boxed = [m[1] for p in pieces if (m := re.fullmatch(r"\{(\w+)\}", p))]
        if isinstance(part, tuple) and not all(got[b] for b in boxed):
            continue
        for piece in pieces:
            match = re.fullmatch(r"\{(\w+)\}", piece)
            if not match:
                args.append(piece)
            elif boxes[match[1]][1] == "words":
                args += split(got[match[1]])
            else:
                args.append(got[match[1]])
    return args, place, how


class Jobs:
    KEEP = 400_000  # characters of a tool's words kept for the page

    def __init__(self):
        self.all, self.lock = {}, threading.Lock()

    def start(self, argv, env, place="", show=False, folder=None):
        env = {**env, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
        hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            run = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=hidden, cwd=folder)
        except OSError as err:
            raise Refused(f"It could not be started: {err.strerror or err}") from None
        key = secrets.token_urlsafe(9)
        job = self.all[key] = {"run": run, "text": "", "code": None, "place": place, "stopped": False, "began": time.time(), "ended": None}
        threading.Thread(target=self.read, args=(job, show), daemon=True).start()
        return key

    def read(self, job, show):
        for line in job["run"].stdout:
            with self.lock:
                job["text"] = (job["text"] + line.decode("utf-8", "replace"))[-self.KEEP:]
        code = job["run"].wait()
        if show and code == 0:
            page = Path(job["text"].strip().splitlines()[-1]) if job["text"].strip() else Path()
            if page.suffix == ".html" and page.is_file() and suite.ROOT in page.parents:
                reveal(page)
                job["text"] = "Opened in your browser."
            else:
                code, job["text"] = 1, job["text"] + "\nThe page was not found."
        job["ended"], job["code"] = time.time(), code

    def look(self, key):
        job = self.all.get(key)
        if not job:
            raise Refused("That run is gone. The Suite was started again.")
        with self.lock:
            return {"text": job["text"], "code": job["code"], "stopped": job["stopped"], "place": bool(job["place"]),
                    "seconds": round((job["ended"] or time.time()) - job["began"])}

    def stop(self, key):
        job = self.all.get(key)
        if job and job["code"] is None:
            job["stopped"] = True
            if os.name == "nt":  # the tool may have started FFmpeg or Python: end those with it, and nothing else
                subprocess.run(["taskkill", "/PID", str(job["run"].pid), "/T", "/F"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                job["run"].terminate()


def home(tool, args):
    """The folder a tool has to be started in, or None."""
    if tool not in SETTINGS or "--help" in args or "--config" in args:
        return None
    folder = suite.TOOLS[tool][0]
    if not (folder / "config.toml").is_file():
        raise Refused(f"{NAMES[tool]} has no settings file on this PC yet. It would be config.toml in {folder}.")
    return str(folder)


def reveal(path):
    if hasattr(os, "startfile"):
        os.startfile(str(path))
    else:
        webbrowser.open(Path(path).as_uri())


def window(tool, args):
    argv, env = suite.command(tool, args)
    subprocess.Popen(argv, env=env, cwd=str(suite.TOOLS[tool][0]), creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))


PICK = """import sys, tkinter as tk
from tkinter import filedialog as f
root = tk.Tk(); root.withdraw(); root.attributes('-topmost', True)
kind = sys.argv[1]
got = f.askdirectory(parent=root) if kind == 'folder' else f.asksaveasfilename(parent=root) if kind == 'save' else f.askopenfilename(parent=root)
sys.stdout.buffer.write((got or '').encode('utf-8'))"""


def pick(kind):
    if kind not in ("file", "folder", "save"):
        raise Refused("That box has nothing to choose.")
    done = subprocess.run([sys.executable, "-c", PICK, kind], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode:
        raise Refused("The chooser could not open. Type or paste the whole path instead.")
    got = done.stdout.decode("utf-8")
    return str(Path(got)) if got else ""


def catalog() -> list:
    rows = []
    for group, tools in GROUPS.items():
        rows.append({"group": group, "tools": [{
            "tool": t, "name": NAMES[t], "does": suite.TOOLS[t][2], "found": suite.found(t), "paid": suite.TOOLS[t][3] is not None,
            "link": suite.TOOLS[t][1] if suite.TOOLS[t][1].startswith("https:") else "",
            "actions": [{"label": a[0], "boxes": [{"name": n, "words": w, "kind": k} for n, (w, k) in a[2].items()]} for a in ACTIONS[t]]} for t in tools]})
    rows.append({"group": "Small checks", "tools": [{"tool": n, "name": row[2], "does": n, "found": True, "paid": False, "link": "", "check": True, "actions": []}
                                                    for n, row in suite.checks().items()]})
    return rows


class Page(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send(self, body, kind="application/json", code=200):
        data = body.encode("utf-8") if isinstance(body, str) else json.dumps(body).encode("utf-8")
        self.send_response(code)
        for key, value in (("Content-Type", f"{kind}; charset=utf-8"), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"),
                           ("X-Frame-Options", "DENY"), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                           ("Content-Security-Policy", f"default-src 'none'; style-src 'nonce-{self.server.nonce}'; script-src 'nonce-{self.server.nonce}'; connect-src 'self'; base-uri 'none'; form-action 'none'")):
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def mine(self):  # another site, or a name that only points here, gets nothing
        port = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_GET(self):
        if not self.mine():
            return self.send({"error": "Not from here."}, code=403)
        if self.path != "/":
            return self.send({"error": "There is nothing at that address."}, code=404)
        self.send(HTML.replace("%NONCE%", self.server.nonce).replace("%KEY%", self.server.key).replace("%PORT%", str(self.server.server_address[1])), "text/html")

    def do_POST(self):
        size = self.headers.get("Content-Length", "")
        if not size.isdigit() or int(size) > 100_000:
            self.close_connection = True
            return self.send({"error": "That was too long."}, code=413)
        body = self.rfile.read(int(size))
        if not self.mine() or not secrets.compare_digest(self.headers.get("X-Suite", "").encode(), self.server.key.encode()):
            return self.send({"error": "This page is from an earlier start. Load it again."}, code=403)
        try:
            ask = json.loads(body)
            if not isinstance(ask, dict):
                raise ValueError
        except ValueError:
            return self.send({"error": "That could not be read."}, code=400)
        try:
            self.send(self.answer(self.path, ask))
        except Refused as err:
            self.send({"error": str(err)}, code=400)

    def answer(self, path, ask):
        jobs, key = self.server.jobs, str(ask.get("job"))
        if path == "/tools":
            return catalog()
        if path == "/pick":
            return {"path": pick(ask.get("kind"))}
        if path == "/look":
            return jobs.look(key)
        if path == "/stop":
            jobs.stop(key)
            return {}
        if path == "/show":
            jobs.look(key)
            if jobs.all[key]["place"]:
                reveal(jobs.all[key]["place"])
            return {}
        if path == "/run":
            tool, values = ask.get("tool"), ask.get("values")
            args, place, how = arguments(tool, ask.get("action"), values if isinstance(values, dict) else {})
            if suite.spends(tool, args):
                raise Refused("This would cost money, so it was not started.")
            if how == WINDOW:
                try:
                    window(tool, args)
                except OSError as err:
                    raise Refused(f"It could not be opened: {err.strerror or err}") from None
                return {"window": True}
            argv, env = suite.command(tool, args)
            return {"job": jobs.start(argv, env, place, how == SHOW, home(tool, args))}
        if path == "/words":  # any free command, typed the way the tool's own help says
            tool, args = ask.get("tool"), split(typed(ask.get("words")))
            if suite.YES in args or "--approve-spend" in args or "--approve-test" in args:
                raise Refused("That approval is not given from this page.")
            small = suite.checks()
            if tool in small:
                folder, script, _name = small[tool]
                return {"job": jobs.start([sys.executable, "-B", str(folder / script), *(args or ["--help"])], dict(os.environ))}
            if tool not in suite.TOOLS or suite.TOOLS[tool][1].startswith("https:"):
                raise Refused("That tool is not known.")
            args = args or ["--help"]
            if suite.spends(tool, args):
                raise Refused("This would cost money, so it was not started.")
            argv, env = suite.command(tool, args)
            return {"job": jobs.start(argv, env, folder=home(tool, args))}
        raise Refused("There is nothing at that address.")


HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>The Suite</title>
<style nonce="%NONCE%">
:root{color-scheme:light}*{box-sizing:border-box}body{margin:0;font:18px/1.45 system-ui,sans-serif;background:#f3f5f1;color:#1d2a22}
main{max-width:1100px;margin:auto;padding:20px 20px 80px}h1{font-size:32px;margin:6px 0}h2{font-size:22px;margin:30px 0 10px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:12px}
.card{background:#fff;border:1px solid #ccd6cd;border-radius:14px;padding:14px}.card h3{margin:0 0 4px;font-size:19px}.card p{margin:0 0 10px;color:#48584d}
button{font:inherit;font-weight:650;min-height:46px;padding:8px 14px;border-radius:10px;border:2px solid #22563c;background:#fff;color:#22563c;cursor:pointer;text-align:left}
button.main{background:#22563c;color:#fff}button:focus-visible,input:focus-visible,a:focus-visible{outline:4px solid #e79a1b;outline-offset:2px}button:disabled{opacity:.5}
.card button{display:block;width:100%;margin-top:8px}.card .more{border-color:transparent;font-weight:500;text-decoration:underline;min-height:40px}
.card p.miss{color:#9a2a1c;font-weight:600}dialog{width:min(760px,94vw);max-height:92vh;overflow:auto;border:0;border-radius:16px;padding:22px;color:inherit}dialog::backdrop{background:#0008}
.t{margin-top:0}label{display:block;font-weight:650;margin:14px 0 4px}.pair{display:flex;gap:8px}input{font:inherit;width:100%;min-height:46px;padding:8px 10px;border:2px solid #7d9184;border-radius:10px}
pre{background:#15211a;color:#e8f2ea;border-radius:10px;padding:12px;white-space:pre-wrap;overflow-wrap:anywhere;max-height:44vh;overflow:auto;font:15px/1.45 Consolas,monospace}
.row{display:flex;gap:10px;flex-wrap:wrap;margin-top:16px}.bad{color:#9a2a1c;font-weight:650}.good{color:#1d6b3f;font-weight:650}[hidden]{display:none!important}a{color:#22563c;font-weight:650}
</style></head><body><main><h1>The Suite</h1><p>Every tool in one place. Nothing here can spend money. Leave the small black window open while you use this page.</p>
<p id="top" class="bad" role="alert"></p><label for="find">Find a tool</label><input id="find" autocomplete="off"><div id="all"></div></main>
<dialog id="d" aria-labelledby="dt"><h2 id="dt" class="t"></h2><p id="dp"></p><form id="f"><div id="boxes"></div><p id="err" class="bad" role="alert"></p><div class="row"><button class="main" id="go">Start</button><button type="button" id="x">Close</button></div></form>
<div id="res" hidden><p id="st" role="status"></p><pre id="out" tabindex="0"></pre><div class="row"><button id="stop">Stop</button><button id="show">Show the folder</button></div></div></dialog>
<script nonce="%NONCE%">
const KEY='%KEY%',$=i=>document.getElementById(i),el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e};
let now=null,job=null,timer=0;const mem='suite-boxes-';
async function ask(path,body={}){let r;try{r=await fetch(path,{method:'POST',headers:{'X-Suite':KEY},body:JSON.stringify(body)})}catch{throw Error('The Suite is not running. Start it again with "Open the Suite".')}const j=await r.json();if(!r.ok)throw Error(j.error||'Something went wrong.');return j}
const keep=(k,v)=>{try{v===undefined?0:localStorage.setItem(mem+k,v);return localStorage.getItem(mem+k)||''}catch{return''}};
function card(t){const c=el('div','card');c.dataset.words=(t.name+' '+t.does+' '+t.actions.map(a=>a.label).join(' ')).toLowerCase();c.append(el('h3','',t.name),el('p','',t.check?'Small check '+t.tool:t.does[0].toUpperCase()+t.does.slice(1)));
 if(!t.found){c.append(el('p','miss','Not found on this PC.'));return c}
 if(t.link){const a=el('a','','Open the '+t.name);a.href=t.link;a.target='_blank';a.rel='noopener';c.append(a);return c}
 t.actions.forEach((a,i)=>{const b=el('button',i?'':'main',a.label);b.onclick=()=>open(t,a,i);c.append(b)});
 const m=el('button',t.actions.length?'more':'main',t.actions.length?'Everything else it can do':'Use this tool');m.onclick=()=>open(t,null,-1);c.append(m);return c}
function open(t,a,i){now={t,a,i};job=null;clearTimeout(timer);$('dt').textContent=a?a.label:t.name;$('dp').textContent=a?t.name:'';$('err').textContent='';$('res').hidden=true;$('boxes').replaceChildren();
 const boxes=a?a.boxes:[{name:'words',words:'Its own words. Leave this empty to read its help.',kind:'text'}];
 for(const b of boxes){const l=el('label','',b.words),p=el('div','pair'),n=el('input');n.id='b-'+b.name;l.htmlFor=n.id;n.autocomplete='off';n.spellcheck=false;n.value=b.kind==='save'||!a?'':keep(b.name+b.kind);p.append(n);
  if(['file','folder','save'].includes(b.kind)){const c=el('button','','Choose');c.type='button';c.onclick=async()=>{c.disabled=true;try{const r=await ask('/pick',{kind:b.kind});if(r.path)n.value=r.path}catch(e){$('err').textContent=e.message}c.disabled=false};p.append(c)}
  $('boxes').append(l,p)}
 $('go').disabled=false;if(!$('d').open)$('d').showModal();if(a&&!boxes.length)run()}
async function run(){$('err').textContent='';$('go').disabled=true;const v={};document.querySelectorAll('#boxes input').forEach(n=>v[n.id.slice(2)]=n.value);
 try{const r=now.a?await ask('/run',{tool:now.t.tool,action:now.i,values:v}):await ask('/words',{tool:now.t.tool,words:v.words});
  if(now.a)now.a.boxes.forEach(b=>{if(b.kind!=='save')keep(b.name+b.kind,v[b.name])});
  if(r.window){$('res').hidden=false;$('out').hidden=$('stop').hidden=$('show').hidden=true;$('st').className='good';$('st').textContent=now.t.name+' is opening in its own window.';$('go').disabled=false;return}
  job=r.job;$('res').hidden=false;$('out').hidden=false;look()}catch(e){$('err').textContent=e.message;$('go').disabled=false}}
async function look(){const mine=job;try{const r=await ask('/look',{job});if(mine!==job)return;const o=$('out'),end=o.scrollTop+o.clientHeight>o.scrollHeight-30;o.textContent=r.text||'...';if(end)o.scrollTop=o.scrollHeight;
  const on=r.code===null;$('stop').hidden=!on;$('show').hidden=on||!r.place;$('st').className=on?'':r.code===0?'good':'bad';
  $('st').textContent=on?`Working, ${r.seconds} seconds`:r.stopped?'Stopped.':r.code===0?'Finished.':r.code===1?'It finished and has something to tell you. Read below.':'It did not finish. The reason is below.';
  if(on)timer=setTimeout(look,700);else $('go').disabled=false}catch(e){$('err').textContent=e.message;$('go').disabled=false}}
$('f').onsubmit=e=>{e.preventDefault();if(!$('go').disabled)run()};$('x').onclick=()=>$('d').close();$('stop').onclick=()=>ask('/stop',{job});$('show').onclick=()=>ask('/show',{job}).catch(e=>$('err').textContent=e.message);
$('d').addEventListener('close',()=>{job=null;clearTimeout(timer)});
$('find').oninput=()=>{const q=$('find').value.toLowerCase().split(/\s+/).filter(Boolean);document.querySelectorAll('.card').forEach(c=>c.hidden=!q.every(w=>c.dataset.words.includes(w)));document.querySelectorAll('#all section').forEach(s=>s.hidden=!s.querySelector('.card:not([hidden])'))};
ask('/tools').then(g=>g.forEach(x=>{if(!x.tools.length)return;const s=el('section'),r=el('div','grid');s.append(el('h2','',x.group));x.tools.forEach(t=>r.append(card(t)));s.append(r);$('all').append(s)})).catch(e=>$('top').textContent=e.message);
</script></body></html>"""


def serve(port=8790):
    server = ThreadingHTTPServer(("127.0.0.1", port), Page)
    server.key, server.nonce, server.jobs = secrets.token_urlsafe(24), secrets.token_urlsafe(12), Jobs()
    return server


def main(argv=None) -> int:
    words = argparse.ArgumentParser(prog="suite open", description="Every tool on one page, on this PC only.")
    words.add_argument("--port", type=int, default=8790)
    words.add_argument("--no-browser", action="store_true", help="start the page and open nothing")
    a = words.parse_args(argv)
    address = f"http://127.0.0.1:{a.port}/"
    try:
        server = serve(a.port)
    except OSError:
        print(f"The Suite may already be open at {address}. If not, close the program that uses port {a.port}.", file=sys.stderr)
        if not a.no_browser:
            webbrowser.open(address)
        return 1
    print(f"The Suite is open at {address}\nLeave this window open while you use it. Close it to end.", flush=True)
    if not a.no_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for key in list(server.jobs.all):
            server.jobs.stop(key)
        server.server_close()
    return 0
