"""Jason's Tools: one window for every tool in the suite. Pick a tool, choose the files, press the button.

It starts everything through suite.py, so the same money guard applies: a paid button asks Jason first.
Results go in a new folder each time and nothing is overwritten. Claude Code PC seat (claude-opus-5-6).
"""
import ctypes
import json
import os
import queue
import re
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from datetime import datetime
from pathlib import Path, PureWindowsPath
from tkinter import filedialog, messagebox, ttk

from . import suite

RESULTS = suite.HOME / "Documents" / "Jason's Tools Results"
SHARED = suite.HOME / "Dropbox" / "AAA - Music Videos" / "AI TESTS"
SONGS = suite.HOME / "Documents" / "Jason's Songs Page"
PLAUD = suite.HOME / "Plaud Recordings"
EFFECTS = ["reverb", "eq warmer", "eq brighter", "eq clearer voice", "compressor", "loudness-maximizer", "gate", "delay", "chorus", "flanger", "phaser", "tremolo",
           "vibrato", "drive", "bass-enhancer", "harmonic-maximizer", "sonic-maximizer"]
# The equalizer changes nothing until it is told what to do, so it has three ready settings.
MEANS = {"eq warmer": ["eq", "lowGainDb=4", "highGainDb=-2"], "eq brighter": ["eq", "lowGainDb=-1", "highGainDb=4"],
         "eq clearer voice": ["eq", "lowGainDb=-4", "midFreqHz=3000", "midGainDb=3"]}
SWITCH = {"Is it on?": ["status"], "Turn it on": ["on"], "Turn it off": ["off"]}
LYRICS, SOUND, WAV = "*.txt *.docx *.md *.lrc", "*.wav *.mp3 *.m4a *.flac", "*.wav"

# Fields: (name, label, kind, filter or choices or the usual answer). Kinds: file, folder, text, choice. "?" after a name = may be empty.
# Words in {} are filled from the fields; {out} is a new results folder; saves = where a tool puts its own. A list inside is left out when its field is empty.
# start = a program with its own window or page. go = a free run. paid = the same tool, after a yes.
CHECKS = ["P28 e-book note links", "P30 e-book accessibility", "P29 store listing", "P24 leftover labels in a manuscript",
          "P25 Bible quotes in a manuscript", "P26 quotes that may need permission", "P33 fonts",
          "P23 fake-motion flags in notes", "P31 release codes", "P13 prompt labels", "P14 filing"]

CATCH = {"Only show me": [], "Copy them": ["--run"]}
HEARD = {"One voice or instrument alone": [], "A finished song with a band": ["--band"]}

TOOLS = [
    ("RECORDINGS", [
        dict(tool="recordings", title="Plaud recordings", does="Your Plaud recordings and their text, in a page. Search, name the speakers, save as Word.",
             start=["serve", "--db", str(PLAUD / "plaud.db"), "--port", "8767"], page="http://127.0.0.1:8767/", port=8767),
        dict(title="Plaud transcripts folder", does="The text of each new Plaud recording. It fills up by itself while the PC is on.",
             folder=SHARED / "18 Plaud Transcripts"),
        dict(tool="plaud-switch", title="Is Plaud on?", does="Plaud brings in new recordings by itself, with no window. See if it is on, or turn it on or off.",
             fields=[("do", "What to do", "choice", list(SWITCH))], go=["{do}"], means=SWITCH),
        dict(tool="transcribe", title="Turn one recording into text", does="Any sound file to a written draft. Runs on this PC.",
             fields=[("audio", "The recording", "file", SOUND)],
             go=["--audio", "{audio}", "--output", "{out}\\Transcript", "--run"]),
        dict(tool="plaud", title="Sort Plaud recordings into books", does="Suggests which book each recording belongs to.",
             go=["--dry-run"], paid=[]),
    ]),
    ("MAKING A VIDEO", [
        dict(tool="shotlist", title="Shot list from lyrics", does="Lyrics to a timed shot list. The free check shows the cost first.",
             fields=[("lyrics", "The lyrics", "file", LYRICS), ("audio?", "The song, for its length", "file", SOUND)],
             go=["make", "{lyrics}", ["--audio", "{audio}"], "--out", "{out}", "--dry-run"],
             paid=["make", "{lyrics}", ["--audio", "{audio}"], "--out", "{out}"]),
        dict(tool="lyric-timer", title="Time the lyrics to the song", does="Finds when each line is sung. Check the lines it marks as unsure.",
             fields=[("audio", "The song", "file", SOUND), ("lyrics", "The lyrics", "file", "*.txt")],
             go=["--audio", "{audio}", "--lyrics", "{lyrics}", "--output", "{out}\\Timed lyrics.lrc", "--run"]),
        dict(tool="draft-stills", title="Draft pictures from a shot list", does="One picture for each shot. The free check shows what it would make.",
             fields=[("shots", "The shot list", "file", "*.json")],
             go=["--shotlist", "{shots}", "--output", "{out}\\Pictures"],
             paid=["--shotlist", "{shots}", "--output", "{out}\\Pictures", "--run"]),
        dict(tool="animator", title="Rough cut", does="Shot list, pictures and song to a first video with camera moves.",
             fields=[("shots", "The shot list", "file", "*.json"), ("media", "The folder of pictures", "folder", ""), ("song", "The song", "file", SOUND)],
             go=["rough-cut", "--shotlist", "{shots}", "--media", "{media}", "--audio", "{song}", "--output", "{out}\\Rough cut.mp4"]),
        dict(tool="lipsync", title="Cartoon lip sync", does="A shot folder with the character, mouths, song and lyrics, to a short video. The video is saved in that folder.",
             fields=[("shot", "The shot folder", "folder", "")], go=["{shot}"], saves="{shot}\\output"),
        dict(tool="lipsync-queue", title="Check a list of lip-sync shots", does="Looks over a queue file before anything is made.",
             fields=[("queue", "The queue file", "file", "*.json")], go=["{queue}", "--dry-run"]),
        dict(tool="song-catcher", title="Notes, tab and chords from a sound", does="A tune or a song to a tab, chords, sheet music and MIDI. A first draft to correct.",
             fields=[("sound", "The sound file", "file", SOUND), ("kind", "What it is", "choice", list(HEARD))],
             go=["{sound}", "{out}\\Song Catcher", "{kind}"], means=HEARD),
        dict(tool="effects", title="Sound effect", does="Puts one effect on a WAV file and saves a new one.",
             fields=[("sound", "The WAV file", "file", WAV), ("effect", "The effect", "choice", EFFECTS)],
             go=["{sound}", "{out}\\With {effect}.wav", "{effect}"], means=MEANS),
        dict(tool="local-studio", title="Title card", does="A four second silent title for a video, up to 28 letters.",
             fields=[("words", "The words", "text", "")], go=["title", "{words}"], names_folder=True, saves=str(suite.HOME / "Creative Tools" / "AAA Local Studio 02")),
        dict(tool="bridges", title="Look at a song's job file", does="Shows where one song stands in the video steps.",
             fields=[("job", "The job file", "file", "*.json")], go=["job", "show", "--job", "{job}"]),
        dict(tool="clip-catcher", title="Put new clips in their song folder", does="Copies clips from Downloads under the right names, using the clip lists. It never moves or replaces anything.",
             fields=[("lists", "The folder with the clip lists", "folder", str(SHARED / "07 Master Boxes" / "Music Video" / "Inbox")),
                     ("do", "What to do", "choice", list(CATCH))],
             go=["--lists", "{lists}", "{do}"], means=CATCH),
        dict(tool="qc", title="Check finished videos", does="Looks for silence, bad loudness and damage. It changes nothing.",
             fields=[("videos", "The folder of videos", "folder", "")],
             go=["scan", "--folder", "{videos}", "--out", "{out}\\Video check.md"]),
    ]),
    ("BOOKS AND PAPERS", [
        dict(tool="book-command-center", title="Book Command Center", does="Every book, its files and its state.",
             start=["serve"], port=8765),
        dict(tool="memoir-archive", title="Memoir Archive", does="Search the memoir papers and write down memories.", start_file="MemoirArchive.exe"),
        dict(tool="publishing-check", title="Publishing Checker", does="Compares the approved chapters with the finished book file.", start=["--gui"]),
        dict(tool="manuscript-review", title="Manuscript reviews", does="Shows what is waiting and what this month cost. A review costs money.",
             go=["status"], paid=["run"]),
        dict(tool="archive-index", title="Catalog old papers", does="The free check lists the papers and the cost.", go=["--dry-run"], paid=[]),
    ]),
    ("MUSIC BUSINESS", [
        dict(tool="songs-page", title="My songs, videos and sales", does="One page: what needs you, new videos and their views, sales, what is next. It reads YouTube first.",
             go=[str(SHARED / "19 Master Tracking" / "One Page - Data.json"), str(SONGS), "--channel", "UCQMBiMfV985B-wdi9WZorxw"], saves=str(SONGS)),
        dict(tool="pitch-kit", title="Licensing one-sheets", does="Draft one-sheets from your lyrics. Drafts only, nothing is sent.",
             fields=[("lyrics", "The folder of lyrics", "folder", "")],
             go=["build", "--folder", "{lyrics}", "--out", "{out}", "--dry-run"], paid=["build", "--folder", "{lyrics}", "--out", "{out}"]),
    ]),
    ("EVERYDAY", [
        dict(tool="local-ai", title="Local AI", does="A private AI that runs on this PC.", start_file="Start Jason Local AI.cmd"),
        dict(tool="mileage-log", title="Mileage log", does="Miles driven. Made for the phone.", page=suite.TOOLS["mileage-log"][1]),
        dict(tool="health", title="Health page", does="An Apple Health export to one page. It stays on this PC.",
             fields=[("export", "The export from the iPhone", "file", "*.zip *.xml")], go=["{export}", "--out", "{out}\\Health page.html"]),
        dict(tool="status-board", title="Status board", does="One page from the notes and results in a folder.",
             fields=[("notes", "The folder", "folder", str(SHARED))], go=["build", "--roots", "{notes}", "--out", "{out}\\Status board.html"]),
        dict(tool="check", title="Small checks", does="Eleven quick checks that need only a file or a folder. They read, and change nothing.",
             fields=[("check", "Which check", "choice", CHECKS), ("look", "The file (or type a folder)", "file", "*.*")],
             go=["{check}", "{look}"]),
        dict(tool="drift", title="Find copies and dead links", does="Lists files that are the same and notes that point nowhere. It changes nothing.",
             fields=[("look", "The folder", "folder", "")], go=["scan", "--roots", "{look}", "--out", "{out}\\Copies and links.md"]),
        dict(tool="dispatch-desk", title="Dispatch Desk", does="One prompt to several AIs. This shows each reviewer and how a job reaches them.",
             go=["--desk", str(SHARED / "09 Dispatch Desk"), "--by", "Claude", "seats"]),
    ]),
]


def fill(template, values: dict) -> list:
    """The tool's own words, with Jason's choices filled in. A list inside is left out when its choice is empty."""
    words = []
    for part in template:
        if isinstance(part, list):
            filled = fill(part, values)
            words += filled if all(filled) else []
        else:
            words.append(re.sub(r"\{(\w+)\}", lambda m: values.get(m[1], m[0]), part))
    return words


def meant(words: list, means: dict) -> list:
    """A ready setting from a list of choices, put into the tool's own words."""
    return [w for word in words for w in means.get(word, [word])]


def ending(code: int, words: str, stopped: bool) -> str:
    """What to tell Jason when a tool ends. A crash and a tool with something to report both end with code 1."""
    if stopped:
        return "Stopped. Anything it had begun may be unfinished."
    if code == 0:
        return "Finished."
    if code == 1 and "Traceback (most recent call last)" not in words:
        return "It has ended. Read what it says below: it found something, or it could not do it."
    return f"It did not work (code {code}). The reason is at the end of what it says below."


def not_made(job: dict, out) -> str:
    """The file a tool was told to make, when it is not there. Ending well is not the same as having made it."""
    for part in job.get("go", []):
        m = re.fullmatch(r"\{out\}\\([^\\]+\.\w+)", part) if isinstance(part, str) else None
        if m and not (out and any(p.stat().st_size for p in Path(out).glob(re.sub(r"\{\w+\}", "*", m[1])))):
            return re.sub(r"\{\w+\}", "…", m[1])
    return ""


def reply(words: str) -> dict:
    """What a tool says about itself on its last line, when that is JSON."""
    try:
        last = json.loads(words.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {}
    return last if isinstance(last, dict) else {}


def missing(fields, values: dict) -> list:
    return [label for name, label, _kind, _more in fields if not name.endswith("?") and not values[name]]


def results_folder(title: str) -> Path:
    base = RESULTS / f"{datetime.now():%Y-%m-%d %H.%M} {title}"
    folder, n = base, 2
    while folder.exists():
        folder, n = base.with_name(f"{base.name} ({n})"), n + 1
    folder.mkdir(parents=True)
    return folder


def line(tool: str, args: list, paid: bool = False) -> list:
    python = sys.executable.replace("pythonw.exe", "python.exe")
    return [python, "-m", "pipeline_bridges.suite", tool, *([suite.YES] if paid else []), *args]


def begin(argv: list, **more) -> subprocess.Popen:
    root = str(Path(__file__).resolve().parent.parent)
    env = dict(os.environ, PYTHONPATH=root, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    return subprocess.Popen(argv, env=env, cwd=suite.HOME, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **more)


def answering(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def open_program(job: dict) -> str:
    """Start a tool that has its own window or page. Returns what to tell Jason."""
    if "folder" in job:
        os.startfile(job["folder"])
        return "The folder is open."
    if "start_file" in job:
        folder = suite.TOOLS[job["tool"]][0]
        os.startfile(folder / job["start_file"], cwd=str(folder))
        return "Starting. It has its own window, which can take a few seconds."
    if "start" in job and not ("page" in job and answering(job["port"])):
        child = begin(line(job["tool"], job["start"]), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60 if "port" in job else 4):
            if child.poll() not in (None, 0):
                return f"It did not start (code {child.returncode})."
            if "port" in job and answering(job["port"]):
                break
            time.sleep(.5)
        else:
            if "port" in job:
                return "It is taking too long to start. Try again in a minute."
    if "page" in job:
        if not webbrowser.open(job["page"]):
            return "Could not open the page in your browser."
    if "page" in job or "port" in job:
        return "It is open in your browser."
    return "Starting. It has its own window."


class Window:
    def __init__(self, root: tk.Tk):
        self.root, self.child, self.job, self.out, self.stopped = root, None, None, None, False
        self.todo = queue.Queue()  # only the window's own thread may touch the window
        root.after(50, self.catch_up)
        root.title("Jason's Tools")
        z = self.zoom = root.winfo_fpixels("1i") / 96  # Windows' own zoom, 1.5 on Jason's laptop
        root.geometry(f"{min(int(1180 * z), root.winfo_screenwidth() - 80)}x{min(int(960 * z), root.winfo_screenheight() - 140)}+40+20")
        root.minsize(int(860 * z), int(480 * z))
        style = ttk.Style(root)
        style.configure(".", font=("Segoe UI", 12))
        style.configure("Treeview", font=("Segoe UI", 12), rowheight=int(26 * z))
        style.configure("Big.TLabel", font=("Segoe UI", 18, "bold"))
        style.configure("Go.TButton", font=("Segoe UI", 13, "bold"), padding=8)
        left = ttk.Frame(root)
        left.pack(side="left", fill="y", padx=(12, 6), pady=12)
        self.tree = ttk.Treeview(left, show="tree", selectmode="browse")
        self.tree.column("#0", width=int(340 * z))
        bar = ttk.Scrollbar(left, command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.tree.pack(fill="y", expand=True)
        self.jobs = {}
        for group, jobs in TOOLS:
            top = self.tree.insert("", "end", text=group, open=True)
            for job in jobs:
                self.jobs[self.tree.insert(top, "end", text=job["title"])] = job
        self.tree.bind("<<TreeviewSelect>>", self.show)
        self.right = ttk.Frame(root)
        self.right.pack(side="left", fill="both", expand=True, padx=12, pady=12)
        ttk.Label(self.right, text="Jason's Tools", style="Big.TLabel").pack(anchor="w")
        ttk.Label(self.right, text="Pick a tool on the left.").pack(anchor="w", pady=8)
        root.protocol("WM_DELETE_WINDOW", self.close)

    def catch_up(self):
        while not self.todo.empty():
            action, *words = self.todo.get()
            action(*words)
        self.root.after(50, self.catch_up)

    def show(self, _event=None):
        job = self.jobs.get((self.tree.selection() or ("",))[0])
        if not job or job is self.job:
            return
        if self.child:
            messagebox.showinfo("Still working", "Wait for this tool to finish, or press Stop.")
            return
        self.job, self.out, self.inputs = job, None, {}
        for old in self.right.winfo_children():
            old.destroy()
        ttk.Label(self.right, text=job["title"], style="Big.TLabel").pack(anchor="w")
        ttk.Label(self.right, text=job["does"], wraplength=int(700 * self.zoom)).pack(anchor="w", pady=(4, 14))
        for name, label, kind, more in job.get("fields", []):
            self.field(name, label, kind, more)
        row = ttk.Frame(self.right)
        row.pack(anchor="w", pady=10)
        self.buttons = []
        if "go" in job:
            self.button(row, "Free check" if "paid" in job else "Start", lambda: self.go(job["go"], False))
            if "paid" in job:
                self.button(row, "Do it (costs money)", lambda: self.go(job["paid"], True))
            self.stop = ttk.Button(row, text="Stop", command=self.halt, state="disabled")
            self.stop.pack(side="left", padx=6)
            self.results = ttk.Button(row, text="See results", command=lambda: os.startfile(self.out), state="disabled")
            self.results.pack(side="left", padx=6)
        else:
            self.button(row, "Open", self.open)
        self.state = ttk.Label(self.right, text="", wraplength=int(700 * self.zoom), font=("Segoe UI", 12, "bold"))
        self.state.pack(anchor="w", pady=(4, 8))
        if "go" in job:
            box = ttk.Frame(self.right)
            box.pack(fill="both", expand=True)
            self.text = tk.Text(box, wrap="word", font=("Consolas", 11), state="disabled", height=8)
            bar = ttk.Scrollbar(box, command=self.text.yview)
            self.text.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
            self.text.pack(fill="both", expand=True)

    def button(self, row, words, action):
        b = ttk.Button(row, text=words, style="Go.TButton", command=action)
        b.pack(side="left", padx=(0, 6))
        self.buttons.append(b)

    def field(self, name, label, kind, more):
        ttk.Label(self.right, text=label + (" (you can leave this empty)" if name.endswith("?") else "")).pack(anchor="w")
        row = ttk.Frame(self.right)
        row.pack(fill="x", pady=(2, 10))
        value = self.inputs[name] = tk.StringVar(value=more[0] if kind == "choice" else more if kind == "folder" else "")
        if kind == "choice":
            ttk.Combobox(row, textvariable=value, values=more, state="readonly", font=("Segoe UI", 12)).pack(side="left")
            return
        ttk.Entry(row, textvariable=value, font=("Segoe UI", 12)).pack(side="left", fill="x", expand=True)
        if kind != "text":
            pick = (lambda: filedialog.askdirectory()) if kind == "folder" else (
                lambda: filedialog.askopenfilename(filetypes=[(label, more), ("Every file", "*.*")]))
            ttk.Button(row, text="Choose…", command=lambda: value.set(os.path.normpath(p) if (p := pick()) else value.get())).pack(side="left", padx=6)

    def open(self):
        job, state = self.job, self.state
        state["text"] = "Starting…"

        def work():
            try:
                words = open_program(job)
            except OSError as e:
                words = f"It did not start: {e}"
            self.todo.put((lambda: state.winfo_exists() and state.configure(text=words),))
        threading.Thread(target=work, daemon=True).start()

    def go(self, template, paid):
        words = {f[0] for f in self.job.get("fields", []) if f[2] == "text"}  # a pasted path loses its quotes, words keep theirs
        values = {n: v.get().strip() if n in words else v.get().strip().strip('"') for n, v in self.inputs.items()}
        lack = missing(self.job.get("fields", []), values)
        if lack:
            self.state["text"] = "Still needed: " + ", ".join(lack)
            return
        if paid and not messagebox.askyesno("This costs money", f"{self.job['title']} will use your paid AI account.\n\n"
                                            "Run the free check first to see the cost.\n\nDo it now?", default="no", icon="warning"):
            return
        for name, _, kind, _ in self.job.get("fields", []):
            if kind in ("file", "folder") and values[name] and not PureWindowsPath(values[name]).is_absolute():
                values[name] = os.path.abspath(values[name])
        values = {n.rstrip("?"): v for n, v in values.items()}
        self.out = None
        self.results["state"] = "disabled"
        if any("{out}" in str(part) for part in template):
            self.out = results_folder(self.job["title"])
            values["out"] = str(self.out)
        elif "saves" in self.job:
            self.out = Path(fill([self.job["saves"]], values)[0])
        self.write("", clear=True)
        self.state["text"] = "Working…"
        for b in self.buttons:
            b["state"] = "disabled"
        self.stop["state"] = "normal"
        self.stopped = False
        try:
            self.child = begin(line(self.job["tool"], meant(fill(template, values), self.job.get("means", {})), paid), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        except OSError as exc:
            for button in self.buttons:
                button["state"] = "normal"
            self.stop["state"] = "disabled"
            self.state["text"] = f"It did not start: {exc}"
            return
        threading.Thread(target=self.listen, args=(self.child,), daemon=True).start()

    def listen(self, child):
        for words in child.stdout:
            self.todo.put((self.write, words))
        self.todo.put((lambda code: self.finished(code), child.wait()))

    def finished(self, code):
        self.child = None
        for b in self.buttons:
            b["state"] = "normal"
        self.stop["state"] = "disabled"
        if self.job.get("tool") == "song-catcher" and code == 0 and not self.stopped:
            if not self.out or not any(p.is_file() for p in (self.out / "Song Catcher").rglob("*")):
                self.results["state"] = "disabled"
                self.state["text"] = "Song Catcher exited without producing any files."
                return
        words = self.text.get("1.0", "end")
        told = reply(words) if "saves" in self.job else {}
        if isinstance(told.get("folder"), str):
            self.out = Path(told["folder"])
        elif self.job.get("names_folder"):  # the studio names its own new folder; without that there is nothing new to see
            self.out = None
        nothing = told.get("ok") is False or self.job.get("names_folder") and not self.out
        if code == 0 and not self.stopped and nothing:
            self.results["state"] = "disabled"
            self.state["text"] = "It ended without making anything. Read what it says below."
            return
        if "saves" in self.job and (code != 0 or self.stopped):
            self.results["state"] = "disabled"
        elif self.out and self.out.is_dir() and any(self.out.iterdir()):
            self.results["state"] = "normal"
        lacking = not_made(self.job, self.out) if code == 0 and not self.stopped else ""
        self.state["text"] = f"It ended, but “{lacking}” was not made. Read what it says below." if lacking else ending(code, words, self.stopped)

    def write(self, words, clear=False):
        self.text["state"] = "normal"
        if clear:
            self.text.delete("1.0", "end")
        self.text.insert("end", words)
        self.text.see("end")
        self.text["state"] = "disabled"

    def halt(self):  # the tool runs under the launcher, so stop both
        if self.child:
            self.stopped = True
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.child.pid)], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def close(self):
        if self.child and not messagebox.askyesno("Still working", "A tool is still working. Stop it and close?", default="no"):
            return
        self.halt()
        self.root.destroy()


def run() -> int:
    if sys.platform == "win32":
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp letters
    root = tk.Tk()
    Window(root)
    root.mainloop()
    return 0
