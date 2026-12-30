"""The desk itself. One look at the folders each time it is asked; it never stays running, waits, spends or deletes.

Everything that happens to a job is its own small file in that job's log folder, and nothing in a log is ever edited.
The state of a job is worked out from those files. So two coordinators, or two computers syncing through Dropbox,
cannot overwrite each other, and a crash at any point is repaired by simply running the check again.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import socket
import tempfile
import time
import zipfile
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path, PurePosixPath, PureWindowsPath
from xml.etree import ElementTree

from . import packet, seats as seatlist
from .packet import CODE, SECRETS, sha, tidy

PLAIN = {'.txt', '.md', '.markdown', '.text'}
READABLE = PLAIN | {'.docx', '.html', '.htm', '.json', '.csv'}
MAX_FILE = 100 * 1024 * 1024
MAX_TEXT = 8 * 1024 * 1024
WATCH = '.drop-watch.json'  # what 01 Drop held at the last check, and which loose prompts made jobs
SETTLE = 20  # seconds a file must sit still, so a half-synced file is not picked up
DEFAULT_LANE = 'Master Hub'
OURS = 'Written by the Dispatch Desk. Changes made here are replaced at the next check.'
LABEL = {'queued': 'Not sent yet', 'delivered': 'In their box, not picked up yet', 'picked up': 'Working on it', 'paste': 'Needs a paste',
         'returned': 'Reply is in', 'verified': 'Reply is in and checked', 'partial': 'Reply looks cut off', 'check': 'Reply is in, please look', 'blocked': 'Cannot be sent', 'withdrawn': 'Left out'}


class Refused(ValueError):
    """Something a person has to fix or decide. The message says what."""


def now():
    return datetime.now(timezone.utc)


def stamp(t):
    return t.strftime('%Y%m%dT%H%M%S%fZ')


def when(text):
    return datetime.strptime(text, '%Y%m%dT%H%M%S%fZ').replace(tzinfo=timezone.utc)


def write_new(path: Path, data: bytes):
    """Create a file whole or not at all, and never replace one that is there. True if it is now exactly this."""
    if path.exists():
        return path.read_bytes() == data
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix='.desk-')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(temp, path)
        except FileExistsError:
            return path.read_bytes() == data
        except OSError:  # a drive with no hard links
            if path.exists():
                return path.read_bytes() == data
            if os.name != 'nt':  # POSIX rename would replace a competing writer
                raise
            os.rename(temp, path)
            return True
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp)
    return path.read_bytes() == data


def write_page(path: Path, text: str):
    """The desk's own status pages, which are rebuilt every time."""
    data = text.encode()
    if path.exists() and path.read_bytes() == data:
        return
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix='.desk-')
    with os.fdopen(fd, 'wb') as f:
        f.write(data)
    os.replace(temp, path)


def word_text(root):
    """Each paragraph of a Word file once, as it stands with its tracked changes accepted: not a moved passage again where
    it was, nor the second copy Word keeps of a text box. Tabs and line breaks part words; a hyphen that never breaks is one."""
    w = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    skip = {w + 'moveFrom', w + 'pPr', '{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback'}
    marks = {w + 'tab': '\t', w + 'br': '\n', w + 'cr': '\n', w + 'noBreakHyphen': '-'}
    paragraphs = []

    def read(element, words):
        for node in element:
            if node.tag in skip:
                continue
            if node.tag == w + 'p':
                paragraphs.append([])
                read(node, paragraphs[-1])
                continue
            words.append(node.text or '' if node.tag == w + 't' else marks.get(node.tag, ''))
            read(node, words)

    read(root, [])
    return '\n'.join(''.join(words) for words in paragraphs)


def text_of(path: Path):
    """The words in a reply, or None when this program cannot read that kind of file."""
    ext = path.suffix.lower()
    if ext not in READABLE or path.stat().st_size > MAX_TEXT:
        return None
    try:
        if ext == '.docx':
            with zipfile.ZipFile(path) as z:
                info = z.getinfo('word/document.xml')
                if info.file_size > MAX_TEXT * 4:
                    return None
                root = ElementTree.fromstring(z.read(info))
            return word_text(root)
        # Windows line endings are only evened out for reading. The stored reply keeps its exact bytes.
        return path.read_bytes().decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n')
    except (OSError, KeyError, ValueError, RecursionError, zipfile.BadZipFile, ElementTree.ParseError):
        return None


def safe_name(text, limit=60):
    text = re.sub(r'[^\w .()-]+', ' ', text)
    return re.sub(r'\s+', ' ', text).strip(' .')[:limit].strip(' .') or 'Untitled'


def codes_in(text):
    return {a or b for a, b in CODE.findall(text or '')}


# What each kind of log entry must carry, as the desk itself writes it. A synced or hand-made file that is valid JSON
# but not one of these is refused for its own job only, instead of stopping the whole check with a Python error.
ENTRY = {
    'takeover': {'previous': str, 'why': str},
    'blocked': {'seat': str, 'why': str},
    'delivered': {'seat': str, 'route': str},
    'sent again': {'seat': str, 'why': str},
    'picked up': {'seat': str, 'file': str},
    'returned': {'seat': str, 'sha256': str, 'file': str, 'found': str, 'shape': str, 'why': str, 'words': int,
                 'questions': list, 'late': bool},
    'retry': {'seat': str},
    'verified': {'seat': str, 'sha256': str, 'note': str},
    'withdrawn': {'seat': str, 'why': str},
    'closed': {'guide': str, 'replies': dict},
}


def is_receipt(f, text, job_id=None):
    """A receipt only says a reviewer has started. The file name must START with RECEIPT, and the text must not carry the
    ending line: a whole reply about, say, a "Receipt scanner" is a reply (DD-3, Round 5)."""
    if not re.match(r'[\W_]*receipt\b', f.name, re.I):
        return False
    mark = (f'END OF REVIEW {job_id}' if job_id else 'END OF REVIEW').upper()
    return mark not in '\n'.join([x for x in (text or '').splitlines() if x.strip()][-4:]).upper()


def entry_problem(e):
    """Why a log file is not a desk log entry, or None."""
    if not isinstance(e, dict):
        return 'it is not a log entry'
    for key in ('at', 'what', 'by'):
        if not isinstance(e.get(key), str):
            return f'its "{key}" is missing or not text'
    try:
        when(e['at'])
    except ValueError:
        return "its time is not in the desk's format"
    for key, kind in ENTRY.get(e['what'], {}).items():
        if not isinstance(e.get(key), kind) or (kind is int and isinstance(e.get(key), bool)):
            return f'its "{key}" is missing or the wrong kind'
    if e['what'] == 'returned':
        win, posix = PureWindowsPath(e['file']), PurePosixPath(e['file'])
        if win.is_absolute() or win.drive or win.root or posix.is_absolute() or '..' in win.parts or '..' in posix.parts:
            return 'it points outside the job folder'
        if not all(isinstance(q, str) for q in e['questions']):
            return 'its questions are not text'
    if e['what'] == 'closed' and not all(isinstance(v, list) for v in e['replies'].values()):
        return 'its list of replies is damaged'
    return None


class Job:
    def __init__(self, folder: Path):
        self.folder = folder
        raw = (folder / 'manifest.json').read_bytes()
        self.m = json.loads(raw)
        self.id = self.m['job']
        self.code = self.m['code']
        self.manifest = sha(raw)
        self.reload()

    def broken(self):
        """Why this job must not go on, or None. The first entry in the log fixed the job record's exact bytes, and
        the job's name is worked out from everything in it, so neither can be edited to send work somewhere else."""
        fixed = {e.get('manifest') for e in self.of('claimed') if e.get('manifest')}
        if fixed != {self.manifest}:
            return 'manifest.json is not the one this job started with. Put the original back, or drop the job again.'
        if not self.folder.name.startswith(self.id + ' - ') or not self.id.endswith('-' + self.code[:6].upper()):
            return 'the folder name and manifest.json do not match.'
        p = self.folder / 'PROMPT.txt'
        text = p.read_bytes() if p.is_file() else b''
        if sha(text) != self.m['packet_sha256']:
            return 'PROMPT.txt is missing or was changed after the job started. A new prompt is a new job.'
        prompt = text.decode().split('\nTHE JOB\n', 1)[1].rsplit('\n\nHOW TO ANSWER\n', 1)[0]
        if self.code != packet.fingerprint(self.m['title'], prompt, [f['sha256'] for f in self.m['files']], self.m['seats'],
                                           self.m['outside'], self.m['lane'], self.m['sources']):
            return 'the job record does not match its own prompt, reviewers and files.'
        return None

    def reload(self):
        self.events, seen = [], set()
        for f in sorted((self.folder / 'log').glob('*.json')):
            try:
                e = json.loads(f.read_text(encoding='utf-8'))
                key = json.dumps(e, sort_keys=True)
            except (OSError, ValueError):
                continue  # still syncing; the next check will read it
            if why := entry_problem(e):
                raise ValueError(f'log/{f.name} is not a desk log entry: {why}')
            if key not in seen:  # a "conflicted copy" of the same note counts once
                seen.add(key)
                self.events.append(e)
        self.events.sort(key=lambda e: (e['at'], json.dumps(e, sort_keys=True)))

    def note(self, kind, by, **more):
        e = {'at': stamp(now()), 'what': kind, 'by': by, **more}
        data = json.dumps(e, indent=1, ensure_ascii=False, sort_keys=True).encode()
        if not write_new(self.folder / 'log' / f'{e["at"]}-{kind.replace(" ", "-")}-{sha(data)[:8]}.json', data):
            raise OSError('The job log could not be written.')
        self.reload()

    def of(self, *kinds, seat=None):
        return [e for e in self.events if e['what'] in kinds and (seat is None or e.get('seat') == seat)]

    @property
    def started(self):
        return when(self.events[0]['at'])

    @property
    def due(self):
        return self.started + timedelta(hours=self.m['due_hours'])

    @property
    def closed(self):
        return bool(self.of('closed'))

    @property
    def owner(self):
        """The first claim wins on every machine. It only passes on by a release or a recorded takeover."""
        who = None
        for e in self.events:
            if e['what'] == 'claimed' and who is None:
                who = e['by']
            elif e['what'] == 'released' and e['by'] == who:
                who = None
            elif e['what'] == 'takeover' and e['previous'] == who:
                who = e['by']
        return who

    def replies(self, seat):
        """Different replies only, first to last. The same bytes twice is one reply."""
        out = {}
        for e in self.of('returned', seat=seat):
            out.setdefault(e['sha256'], e)
        return list(out.values())

    def state(self, seat):
        if self.of('withdrawn', seat=seat):
            return 'withdrawn', self.of('withdrawn', seat=seat)[-1]['why']
        got = self.replies(seat)
        if got:
            whole = [r for r in got if r['shape'] == 'whole']
            best = whole[0] if whole else got[-1]
            note = best.get('why', '')
            if len(got) > 1:
                note = (note + ' ' if note else '') + f'{len(got)} different versions were sent. All are kept.'
            twins = sorted({e['seat'] for e in self.of('returned') if e['seat'] != seat and e['sha256'] in {r['sha256'] for r in got}})
            if twins:
                return 'check', f'The same words were also filed for {", ".join(twins)}. One of them is probably misfiled.'
            ok = [v for v in self.of('verified', seat=seat) if v['sha256'] == got[-1]['sha256']]
            if ok:  # a later, different reply puts it back to unchecked
                return 'verified', (note + ' ' if note else '') + f'Checked by {ok[-1]["by"]}: {ok[-1]["note"]}'
            return {'whole': 'returned', 'cut off': 'partial'}.get(best['shape'], 'check'), note
        blocked = self.of('blocked', seat=seat)
        sent = self.of('delivered', seat=seat)
        if blocked and (not sent or blocked[-1]['at'] > sent[-1]['at']):
            return 'blocked', blocked[-1]['why']
        if self.of('picked up', seat=seat):
            return 'picked up', ''
        if sent:
            return ('paste' if sent[-1]['route'] == seatlist.PASTE else 'delivered'), ''
        return 'queued', ''

    def late(self, seat, at=None):
        return not self.closed and (at or now()) > self.due and self.state(seat)[0] in ('queued', 'delivered', 'picked up', 'paste')

    def stage(self, at=None):
        if self.closed:
            return 'CLOSED'
        if self.broken():
            return 'STOPPED'
        waiting = [s for s in self.m['seats'] if self.state(s)[0] in ('queued', 'delivered', 'picked up', 'paste')]
        if not waiting:
            return 'READY'
        return 'READY, SOME MISSING' if (at or now()) > self.due else 'WAITING'


class Desk:
    def __init__(self, folder, by, settle=SETTLE):
        self.folder = Path(folder).resolve()
        if 'onedrive' in str(self.folder).lower():
            raise Refused('The desk never works in OneDrive.')
        if not self.folder.is_dir():
            raise Refused(f'There is no desk folder at {self.folder}.')
        if not tidy(by):
            raise Refused('Say who is running the desk, for example --by Muse.')
        self.by, self.settle = tidy(by), settle
        self.drop, self.jobs_dir, self.returns = (self.folder / n for n in ('01 Drop', '02 Jobs', '03 Returns'))
        self.choices = self.folder / '04 Decisions'
        self.base = self.folder.parent
        self.seats = seatlist.load(self.folder)
        self.trouble = []
        self.settling = []

    def seat(self, name):
        s = seatlist.find(self.seats, name)
        if not s:
            raise Refused(f'"{name}" is not on the seat list.')
        return s

    @contextlib.contextmanager
    def alone(self):
        """One check at a time on this computer. Other computers are kept safe by the log design, not by this."""
        path = Path(tempfile.gettempdir()) / f'dispatch-desk-{sha(str(self.folder).encode())[:16]}.lock'
        for _ in range(2):
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                break
            except FileExistsError:
                try:
                    if time.time() - path.stat().st_mtime < 900:
                        raise Refused('Another check is running on this computer. Try again in a minute.')
                    path.unlink()  # left by a crash
                except FileNotFoundError:
                    pass
        else:
            raise Refused('Another check is running on this computer. Try again in a minute.')
        try:
            os.write(fd, f'{os.getpid()} {socket.gethostname()}'.encode())
            os.close(fd)
            yield
        finally:
            path.unlink(missing_ok=True)

    # ---------- finding things

    def jobs(self):
        out = []
        for d in sorted(self.jobs_dir.glob('JOB-*')) if self.jobs_dir.is_dir() else []:
            if not (d / 'manifest.json').exists() and any((d / 'log').glob('*.json')):
                self.trouble.append(f'{d.name}: manifest.json is missing, so this job is stopped. Restore it from Dropbox history.')
        for f in sorted(self.jobs_dir.glob('JOB-*/manifest.json')) if self.jobs_dir.is_dir() else []:
            try:
                out.append(Job(f.parent))
                if not out[-1].events:
                    out.pop()
                    self.trouble.append(f'{f.parent.name}: still arriving. It will be read at the next check.')
            except (OSError, ValueError, KeyError) as e:
                self.trouble.append(f'{f.parent.name}: this job could not be read ({e}). Nothing in it was changed.')
        return out

    def job(self, name):
        want = codes_in(name.upper()) or {name.upper()}
        hits = [j for j in self.jobs() if j.code[:6].upper() in want]
        if len(hits) != 1:
            raise Refused(f'There is no single job called "{name}".')
        return hits[0]

    def still(self, f):
        return time.time() - f.stat().st_mtime >= self.settle

    def path(self, template, job_lane):
        lane = safe_name(job_lane or DEFAULT_LANE)
        p = (self.base / template.replace('{lane}', lane)).resolve()
        if not p.is_relative_to(self.base):
            raise Refused('A box must be inside the AI TESTS folder.')
        return p

    # ---------- one check

    def check(self):
        """Take in new drops, send what has not been sent, collect replies, rebuild the pages. Safe to repeat."""
        self.trouble = []
        with self.alone():
            for d in (self.drop, self.jobs_dir, self.returns, self.choices):
                d.mkdir(exist_ok=True)
            new = self.take_in()
            jobs = self.jobs()
            for j in jobs:
                if not j.closed and j.owner == self.by:
                    self.send(j)
            got = self.collect(jobs)
            self.pages(jobs)
        return {'new': new, 'returned': got, 'trouble': list(self.trouble)}

    def groups(self, used=None, went=None):
        """Files dropped together. A folder is one drop. Loose files that share a DESK- code are one drop.
        Otherwise one prompt with files beside it is one drop, and several lone prompts are separate drops.
        Gives (name, loose, files): loose is True for a drop made of loose files around a loose prompt.
        A loose prompt that already made a job is left out, so it is never sent again with a new file (DD-6).
        So are the files that went with it, unless that prompt was changed since: then they belong to it again.
        A file whose prompt is gone is an orphan: it is never carried to an unrelated new prompt, only warned about.
        `went` names the prompt each used file went with (older records do not have it)."""
        found, loose, coded = [], [], {}
        used, went = used or {}, went or {}
        for f in sorted(self.drop.iterdir()):
            if f.name.startswith(('.', '~$')):
                continue
            if f.is_symlink():
                self.trouble.append(f'{f.name}: this is a shortcut. Please drop the real file.')
            elif f.is_dir():
                found.append((f.name, [x for x in sorted(f.rglob('*')) if x.is_file() and not x.is_symlink() and not x.name.startswith('.')]))
            elif m := re.match(r'DESK-([0-9A-F]{6})\b', f.name):
                coded.setdefault(m[1], []).append(f)
            else:
                loose.append(f)
        found = [(n, False, fs) for n, fs in found] + [(f'DESK-{c}', False, fs) for c, fs in coded.items()]
        done = [f for f in loose if self.used_file(f, used)]
        changed = {f.name for f in loose if f.suffix.lower() in PLAIN and f.name in used and f not in done}
        spent = [f for f in done if f.suffix.lower() in PLAIN]
        present = {f.name for f in loose}
        # A historical attachment is any non-prompt file the watch knows (in `used` OR in `went`),
        # whatever its current bytes. It may travel only with its own explicitly CHANGED prompt
        # (same watch identity); legacy no-went records attach only when exactly one prompt changed.
        # Anything else is blocked — never grouped with an unrelated new prompt — and warned about.
        back, blocked = [], []
        for f in loose:
            if f.suffix.lower() in PLAIN or (f.name not in used and f.name not in went):
                continue
            owner = went.get(f.name)
            if owner is not None and owner in changed:
                back.append(f)          # deliberate reuse: its own prompt was edited
            elif owner is None and f in done and len(changed) == 1:
                back.append(f)          # legacy record, unambiguous single changed prompt
            else:
                blocked.append(f)
        loose = [f for f in loose if (f not in done or f in back) and f not in blocked]
        for f in blocked:
            owner = went.get(f.name)
            if f in done and (owner is None or owner in present):
                continue  # parked quietly: unchanged historical file, prompt present or legacy
            why = (f'this went with "{owner}", which is not being re-sent'
                   if owner is not None else
                   'the record does not say which prompt this file went with')
            self.trouble.append(f'{f.name}: {why}, so it was not sent with any new prompt. '
                               'Edit that prompt in place to send it again, or put the file in a folder with its own prompt.')
        prompts = [f for f in loose if f.suffix.lower() in PLAIN]
        if spent and loose and not prompts:
            self.trouble.append(', '.join(f.name for f in loose) + ': the only prompt beside this ('
                                + ', '.join(f.name for f in spent) + ') already made a job, so it was not sent again. '
                                'Add a new prompt, or put this in a folder with its own prompt.')
        elif len(prompts) == len(loose):
            found += [(f.stem, True, [f]) for f in prompts]
        elif len(prompts) == 1:
            found.append((prompts[0].stem, True, loose))
        elif not prompts:
            self.trouble.append(', '.join(f.name for f in loose) + ': there is no prompt with this. Add a text file that says what the job is.')
        else:
            self.trouble.append('Several prompts and other files are loose in 01 Drop. Put each job in its own folder.')
        return [(n, lo, fs) for n, lo, fs in found if fs]

    # ---------- what 01 Drop looked like last time (DD-6, DD-9)

    def watch(self):
        try:
            w = json.loads((self.folder / WATCH).read_text(encoding='utf-8'))
            return {k: dict(w.get(k) or {}) for k in ('lists', 'used', 'went')}
        except (OSError, ValueError, AttributeError):
            return {'lists': {}, 'used': {}, 'went': {}}

    def used_file(self, f, used):
        """True for a loose file, unchanged, that has already gone into a job (DD-6)."""
        with contextlib.suppress(OSError):
            return f.name in used and used[f.name] == sha(f.read_bytes())
        return False

    def take_in(self):
        made = []
        have = {j.code: j for j in self.jobs()}
        w = self.watch()
        lists, used, went = {}, dict(w['used']), dict(w['went'])
        for name, loose, files in self.groups(w['used'], w['went']):
            try:
                if not all(self.still(f) for f in files):
                    continue
                # DD-9: a folder still syncing can look settled file by file, because Dropbox keeps each file's own
                # time. A drop starts only when its list of files has not changed for the settle time.
                sig = sha(json.dumps(sorted((f.relative_to(self.drop).as_posix(), f.stat().st_size, int(f.stat().st_mtime))
                                            for f in files)).encode())
                was = w['lists'].get(name)
                lists[name] = was if was and was.get('sig') == sig else {'sig': sig, 'since': time.time()}
                if time.time() - lists[name]['since'] < self.settle:
                    continue
                job = self.start(name, files, have)
                if job:
                    have[job.code] = job
                    made.append(job.id)
                if loose:  # these loose files have now made their job (or it was already there)
                    used.update((f.name, sha(f.read_bytes())) for f in files)
                    went.update((f.name, p.name) for p in files if p.suffix.lower() in PLAIN for f in files)
            except (Refused, OSError, ValueError, KeyError) as e:  # same as jobs(): one bad job never stops the check
                self.trouble.append(f'{name}: {e}')
        here = {f.name for f in self.drop.iterdir()} if self.drop.is_dir() else set()
        keep = {'lists': lists, **{k: {n: v for n, v in d.items() if n in here} for k, d in (('used', used), ('went', went))}}
        if keep != w:
            write_page(self.folder / WATCH, json.dumps(keep, indent=1, sort_keys=True) + '\n')
        return made

    def start(self, name, files, have):
        whole = {(f.parent, f.name): f for f in files}

        def again(f):  # "job (1).txt" beside the same "job.txt": the phone's files were saved twice
            first = whole.get((f.parent, re.sub(r' ?\(\d+\)$', '', f.stem) + f.suffix), f)
            return first != f and first.stat().st_size == f.stat().st_size <= MAX_FILE and first.read_bytes() == f.read_bytes()
        prompts = [f for f in files if f.suffix.lower() in PLAIN and not again(f)]
        marked = [f for f in prompts if packet.RULE in f.read_text(encoding='utf-8-sig', errors='replace')]
        named = [f for f in prompts if f.stem.lower().startswith('prompt')]
        pick = marked or named or prompts
        if len(pick) != 1:
            raise Refused('It is not clear which file is the prompt. Name it "Prompt.txt".')
        try:
            d = packet.read_drop(pick[0].read_bytes().decode('utf-8-sig'), name)
        except UnicodeDecodeError:
            raise Refused('The prompt is not plain text. Save it as a .txt file.')
        if not d['prompt']:
            raise Refused('The prompt is empty.')
        material, seen = [], set()
        listed = {safe_name(Path(x).stem, 100).casefold() + Path(x).suffix.lower() for x in d['files']}
        for f in files:
            stem = re.sub(r'^DESK-[0-9A-F]{6}\s*-?\s*', '', f.stem)
            clean = safe_name(stem, 100) + f.suffix.lower()
            # only a phone's job says which files it has; a copy it names itself is a real file
            if f == pick[0] or (marked and again(f) and (safe_name(stem, 300) + f.suffix).casefold() not in listed):
                continue
            size = f.stat().st_size
            if size > MAX_FILE or not size:
                raise Refused(f'{f.name} is ' + ('empty.' if not size else 'larger than 100 MB.'))
            if clean.casefold() in seen:
                raise Refused(f'Two files would both be called {clean}. Rename one.')
            seen.add(clean.casefold())
            data = f.read_bytes()
            if SECRETS.search(data[:MAX_TEXT].decode('utf-8', 'replace')):
                raise Refused(f'{f.name} seems to contain a password or key. It was not sent anywhere.')
            material.append(({'name': clean, 'sha256': sha(data), 'size': size}, data))
        if SECRETS.search(d['prompt']):
            raise Refused('The prompt seems to contain a password or key. It was not sent anywhere.')
        missing = [x for x in d['files'] if safe_name(Path(x).stem, 100).casefold() + Path(x).suffix.lower() not in seen]
        if missing:
            raise Refused('Waiting for ' + ', '.join(missing) + '. The job starts when every file has arrived.')
        if bad := [s for s in d['sources'] if not packet.SOURCE.fullmatch(s)]:
            raise Refused(f'"{bad[0]}" is not a frozen source. Write owner/repository and the full 40-letter commit.')
        wanted = d['reviewers'] or [s['name'] for s in self.seats if s['name'] in ('GPT', 'Claude', 'Muse')]
        chosen = list(dict.fromkeys(self.seat(n)['name'] for n in wanted))
        if d['lane'] and not (self.base / seatlist.LANES / safe_name(d['lane'])).is_dir():
            raise Refused(f'There is no master box called "{d["lane"]}".')
        lane = d['lane'] or DEFAULT_LANE
        code = packet.fingerprint(d['title'], d['prompt'], [m['sha256'] for m, _ in material], chosen, d['outside'], lane, d['sources'])
        if code in have:
            return None  # the same job dropped again
        if d['job'] and codes_in(d['job']) != {code[:6].upper()}:
            raise Refused('This drop does not match the job made on the phone. A file may be cut off. Send it again.')
        day = d['date'] if len(d['date']) == 8 else datetime.now().strftime('%Y%m%d')
        job = f'JOB-{day}-{code[:6].upper()}'
        files_info = sorted((m for m, _ in material), key=lambda m: m['name'].casefold())
        prompt = packet.compose(job, code, d['title'], d['prompt'], files_info, d['sources'])
        # No times or names of who made it, so two machines making the same job write identical files.
        manifest = {'desk': 2, 'job': job, 'code': code, 'title': d['title'], 'lane': lane, 'seats': chosen,
                    'outside': d['outside'], 'due_hours': d['due_hours'], 'files': files_info, 'packet_sha256': sha(prompt.encode()),
                    'prompt_words': packet.words(d['prompt']), 'sources': d['sources']}
        folder = self.jobs_dir / f'{job} - {safe_name(d["title"], 40)}'
        for m, data in material:
            self.put(folder / 'Material' / m['name'], data)
        self.put(folder / 'PROMPT.txt', prompt.encode())
        self.put(folder / 'PASTES.txt', self.pastes(manifest, prompt).encode())
        self.put(folder / 'manifest.json', json.dumps(manifest, indent=1, ensure_ascii=False).encode())
        (folder / 'log').mkdir(exist_ok=True)
        j = Job(folder)
        j.note('claimed', self.by, manifest=j.manifest)
        return j

    def put(self, path, data):
        if not write_new(path, data):
            raise Refused(f'{path.name} is already there with different contents. Nothing was replaced.')

    def pastes(self, m, prompt):
        out = ['Reviewers that need a paste. Everyone gets the same prompt, the whole of PROMPT.txt.', '']
        n = 0
        for name in m['seats']:
            s = self.seat(name)
            if s['route'] == seatlist.PASTE:
                n += 1
                out += [f'{n}. {name}  {s.get("url", "")}'.rstrip(), '   Paste the prompt' + (', attach the files in Material,' if m['files'] else '') + ' and send.',
                        f'   Save the whole answer in 03 Returns as: DESK-{m["code"][:6].upper()} reply - {name}.txt', '']
        if not n:
            return 'Nothing needs a paste. Every reviewer on this job has a Dropbox box.\n'
        return '\n'.join([*out, '=' * 60, prompt])

    def changed(self, j):
        """What no longer matches the job as it was frozen, or None. Checked before anything is handed to anyone."""
        if why := j.broken():
            return why
        for f in j.m['files']:
            p = j.folder / 'Material' / f['name']
            if not p.is_file() or sha(p.read_bytes()) != f['sha256']:
                return f'{f["name"]} in Material is missing or was changed after the job started.'
        return None

    def send(self, j):
        if why := self.changed(j):
            self.trouble.append(f'{j.id}: {why} Nothing more was sent.')
            return
        prompt = (j.folder / 'PROMPT.txt').read_bytes()
        for name in j.m['seats']:
            state = j.state(name)[0]
            try:
                s = self.seat(name)
                box = self.path(s['inbox'], j.m['lane']) if s['route'] == seatlist.BOX else None
            except (Refused, KeyError) as e:  # the seat list changed; only this reviewer is affected
                why = str(e) if isinstance(e, Refused) else 'The seat list has no box for them.'
                if state in ('queued', 'blocked') and j.state(name) != ('blocked', why):
                    j.note('blocked', self.by, seat=name, why=why)
                continue
            if state not in ('queued', 'delivered', 'blocked') or (state == 'blocked' and s['route'] == seatlist.PASTE):
                continue
            if s['route'] == seatlist.PASTE:
                if j.m['outside']:
                    j.note('delivered', self.by, seat=name, route=seatlist.PASTE)
                else:
                    j.note('blocked', self.by, seat=name, why='This job was not marked OK for outside reviewers.')
                continue
            target = box / f'{j.id} - {safe_name(j.m["title"], 40)} - for {name}.txt'
            why = None
            if not box.is_dir():
                why = f'Their box was not found: {box.relative_to(self.base).as_posix()}'
            else:
                try:
                    already = target.exists()
                    if not write_new(target, prompt):
                        why = 'A different file with this job\'s name is already in their box.'
                    elif state != 'delivered':
                        j.note('delivered', self.by, seat=name, route=seatlist.BOX, file=target.relative_to(self.base).as_posix())
                    elif not already:
                        j.note('sent again', self.by, seat=name, why='Their copy had gone from the box.')
                except OSError as e:
                    why = f'Their box could not be written to ({e.strerror or e}).'
            if why and j.state(name) != ('blocked', why):
                j.note('blocked', self.by, seat=name, why=why)

    # ---------- replies

    def places(self, jobs):
        """Every folder a reply could be in, with the seats that use it."""
        out = {self.returns: []}
        for j in jobs:
            for name in j.m['seats']:
                with contextlib.suppress(Refused):
                    for o in self.seat(name)['outboxes']:
                        out.setdefault(self.path(o, j.m['lane']), []).append(name)
            for name in j.m['seats']:
                out.setdefault(j.folder / name, []).append(name)  # where version 1 told reviewers to file
        return {p: list(dict.fromkeys(n)) for p, n in out.items() if p.is_dir()}

    def only_seat(self, place, jobs):
        """The one reviewer who uses this folder, going by the whole seat list and not just who was asked, or None."""
        for j in jobs:
            if place.parent == j.folder:
                return place.name
        rel, who = place.relative_to(self.base).as_posix(), set()
        for s in self.seats:
            for o in s['outboxes']:
                if re.fullmatch('[^/]+'.join(re.escape(x) for x in o.split('{lane}')), rel, re.I):
                    who.add(s['name'])
        return who.pop() if len(who) == 1 else None

    def unnamed(self, f, text, seat, place, jobs):
        """Is this a reply that names no job, in the folder of a reviewer whose reply is still wanted? It is only pointed
        out, once however often the desk is checked: guessing the job could file one reviewer's words under the wrong one."""
        if not seat or is_receipt(f, text):
            return False
        if text is None:  # a kind of file that cannot be read here; only its name can tell
            tail = re.search(r'(?:reply|review)\s*-\s*(.+)$', f.stem, re.I)
            if not tail or (seatlist.find(self.seats, tail[1]) or {}).get('name') != seat:
                return False
        elif not re.search(r'^[\W_]*(?:Reviewer[\W_]*:|END OF REVIEW\b)', text, re.I | re.M):
            return False
        written = datetime.fromtimestamp(f.stat().st_mtime, timezone.utc) + timedelta(seconds=2)  # file times are often rounded down
        return any(seat in j.m['seats'] and not j.closed and j.started <= written and (place.parent == j.folder or not place.is_relative_to(self.jobs_dir))
                   and j.state(seat)[0] in ('queued', 'delivered', 'picked up', 'paste', 'blocked', 'partial') for j in jobs)

    def collect(self, jobs):
        got, stray = [], {}
        self.settling = []
        for j in jobs:
            if not j.closed and (why := j.broken()):
                self.trouble.append(f'{j.id}: {why} Its replies are left where they are.')
        jobs = [j for j in jobs if j.closed or not j.broken()]
        by_code = {j.code[:6].upper(): j for j in jobs}
        filed = {(j.id, e['seat'], e['sha256']) for j in jobs for e in j.of('returned')}
        packets = {tidy(text_of(j.folder / 'PROMPT.txt') or '') for j in jobs} - {''}
        for place, users in self.places(jobs).items():
            mine = place == self.returns
            seat_here = None if mine else self.only_seat(place, jobs)
            for f in sorted(place.iterdir()):
                if f.name.startswith(('.', '~$')) or not f.is_file() or f.is_symlink():
                    continue
                try:
                    if f.stat().st_size > MAX_FILE:
                        continue
                    if not self.still(f):
                        self.settling.append(f)  # DD-4: a reply may be landing right now; close() waits for it
                        continue
                    text = text_of(f)
                    codes = codes_in(f.name.upper()) or codes_in((text or '')[:3000]) or codes_in((text or '')[-500:])
                    if not codes and self.unnamed(f, text, seat_here, place, jobs):
                        stray.setdefault(sha(f.read_bytes()), []).append(f.relative_to(self.base).as_posix())
                        continue
                    codes &= set(by_code) if not mine else codes
                    if not codes and not mine:
                        continue
                    if not mine and not codes_in(f.name.upper()) and not re.search(r'^[\W_]*Reviewer[\W_]*:', text or '', re.I | re.M):
                        continue  # a note that only mentions the job
                    data = f.read_bytes()
                    if text and tidy(text) in packets:
                        continue  # our own prompt, not a reply
                    if len(codes) != 1 or next(iter(codes)) not in by_code:
                        self.trouble.append(f'{f.name}: ' + ('this names more than one job.' if len(codes) > 1 else 'no job matches this reply.')
                                            + ' It is still in 03 Returns.')
                        continue
                    j = by_code[next(iter(codes))]
                    seat, doubt = self.whose(f, text, users, j)
                    if seat is None:
                        self.trouble.append(f'{f.name}: {doubt} It was left where it is.')
                        continue
                    if (j.id, seat, sha(data)) in filed:
                        continue
                    if is_receipt(f, text, j.id):
                        if not j.of('picked up', seat=seat):
                            j.note('picked up', self.by, seat=seat, file=f.name)
                        continue
                    self.file_reply(j, seat, f, data, text, doubt)
                    filed.add((j.id, seat, sha(data)))
                    got.append(f'{j.id}: {seat}')

                except OSError as e:
                    self.trouble.append(f'{f.name}: could not be read ({e.strerror or e}). It will be tried again.')
        done = {digest for _, _, digest in filed}
        self.trouble += [f'{" and ".join(names)}: this looks like a reply, but it does not say which job it answers, so it was not counted. '
                         'It was left where it is. Check which job it is for, then put a copy with that job\'s name in the file name in 03 Returns.'
                         for digest, names in stray.items() if digest not in done]
        return got

    def whose(self, f, text, users, j):
        """The reviewer named in the reply. If it does not say, the file name, then a folder only one seat uses."""
        said = re.search(r'^[\W_]*Reviewer[\W_]*:[\W_]*(.+)$', '\n'.join((text or '').splitlines()[:40]), re.I | re.M)
        inside = seatlist.find(self.seats, said[1]) if said else None
        tail = re.search(r'(?:reply|review)\s*-\s*(.+)$', f.stem, re.I)
        outside = seatlist.find(self.seats, tail[1]) if tail else None
        asked = [n for n in users if n in j.m['seats']]
        seat = inside or outside or ({'name': asked[0]} if len(asked) == 1 else None)
        if seat is None:
            return None, 'it does not say which reviewer wrote it.'
        if seat['name'] not in j.m['seats']:
            return None, f'{seat["name"]} was not asked to review {j.id}.'
        doubt = ''
        if inside and outside and inside is not outside:
            doubt = f'The reply says {inside["name"]} but the file name says {outside["name"]}.'
        elif inside and len(users) == 1 and users[0] != inside['name']:  # DD-10: e.g. Claude Code signing "Claude"
            doubt = f'The reply says {inside["name"]} but it was found in the folder {users[0]} uses.'
        return seat['name'], doubt

    def file_reply(self, j, seat, f, data, text, doubt):
        mark = f'END OF REVIEW {j.id}'
        shape, why = 'whole', doubt
        if doubt:
            shape = 'look'
        if text is None:
            shape, why = 'look', 'This kind of file cannot be read here, so nobody has checked that it is complete.'
        elif mark not in '\n'.join([x for x in text.splitlines() if x.strip()][-4:]).upper():
            shape, why = 'cut off', 'It has no ending line, so part of it may be missing.'
        home = j.folder / 'Replies' / seat
        dest = home / f.name
        n = 2
        while not write_new(dest, data):  # a different reply with the same name: keep both
            dest = home / f'{f.stem} (version {n}){f.suffix}'
            n += 1
        asks = [q.strip(' *_') for q in re.findall(r'^[\W_]*QUESTION FOR JASON[\W_]*:[ *_]*(.+)$', text or '', re.I | re.M)]
        j.note('returned', self.by, seat=seat, sha256=sha(data), file=dest.relative_to(j.folder).as_posix(), found=f.name, shape=shape,
               why=why, words=packet.words(text or ''), questions=asks, late=j.closed or now() > j.due,
               says=(m[1].strip(' *_')[:150] if (m := re.search(r'^[\W_]*Reviewer[\W_]*:(.+)$', text or '', re.I | re.M)) else ''))

    # ---------- people deciding things

    def mine(self, j):
        if j.owner != self.by:
            raise Refused(f'{j.id} belongs to {j.owner or "nobody"}. ' + ('Claim it first.' if not j.owner else 'They must release it, or you must take it over and say why.'))

    def claim(self, name):
        j = self.job(name)
        if j.owner and j.owner != self.by:
            self.mine(j)
        if not j.owner:
            j.note('claimed', self.by)
        return j

    def release(self, name):
        j = self.job(name)
        self.mine(j)
        j.note('released', self.by)
        return j

    def takeover(self, name, previous, why):
        """For an owner who has stopped. The takeover names the owner it replaces, so a stale one does nothing."""
        j = self.job(name)
        if j.owner != previous:
            raise Refused(f'{j.id} belongs to {j.owner or "nobody"}, not {previous}. Nothing changed.')
        if len(tidy(why)) < 8:
            raise Refused('Say how you know the owner has stopped. Silence alone is not enough.')
        j.note('takeover', self.by, previous=previous, why=tidy(why))
        return j

    def retry(self, name, seat):
        """Send the same packet once more. Never when a whole reply is already in."""
        j, s = self.job(name), self.seat(seat)
        self.mine(j)
        if j.closed or s['name'] not in j.m['seats']:
            raise Refused('That job is closed.' if j.closed else f'{s["name"]} is not on this job.')
        if j.state(s['name'])[0] in ('returned', 'verified'):
            raise Refused(f'{s["name"]} has already answered. Nothing was sent.')
        if why := self.changed(j):
            raise Refused(why + ' Nothing was sent.')
        if s['route'] == seatlist.PASTE and not j.m['outside']:
            raise Refused('This job was not marked OK for outside reviewers. Nothing was sent.')
        if j.state(s['name'])[0] in ('blocked', 'queued', 'withdrawn'):
            raise Refused(f'{s["name"]} has not been sent this job yet, so there is nothing to repeat. {j.state(s["name"])[1]}'.strip())
        tries = len(j.of('retry', seat=s['name']))
        if tries >= 2:
            raise Refused(f'{s["name"]} has been tried three times. Leave them out, or use another route.')
        if s['route'] == seatlist.PASTE:
            j.note('retry', self.by, seat=s['name'])
            return 'Paste the same prompt again. It is in PASTES.txt.'
        box = self.path(s['inbox'], j.m['lane'])
        self.put(box / f'{j.id} - {safe_name(j.m["title"], 40)} - for {s["name"]} - reminder {tries + 1}.txt', (j.folder / 'PROMPT.txt').read_bytes())
        j.note('retry', self.by, seat=s['name'])
        return 'The same prompt is in their box again.'

    def verify(self, name, seat, note):
        """A person has read the newest reply and confirms it is really from that reviewer and covers the job."""
        j, s = self.job(name), self.seat(seat)
        self.mine(j)
        if why := j.broken():
            raise Refused(why)
        got = j.replies(s['name'])
        if not got:
            raise Refused(f'{s["name"]} has not answered yet.')
        if j.state(s['name'])[1].startswith('The same words'):
            raise Refused(j.state(s['name'])[1])
        if len(tidy(note)) < 8:
            raise Refused('Say what you checked.')
        j.note('verified', self.by, seat=s['name'], sha256=got[-1]['sha256'], note=tidy(note))
        return j

    def leave_out(self, name, seat, why):
        j, s = self.job(name), self.seat(seat)
        self.mine(j)
        j.note('withdrawn', self.by, seat=s['name'], why=tidy(why) or 'Left out')
        return j

    def close(self, name, guide):
        """Jason has said DONE and named the Guide. Everything received goes in one file straight away."""
        g = self.seat(guide)
        if g['name'] not in ('GPT', 'Claude', 'Muse'):
            raise Refused('The Guide is GPT, Claude or Muse.')
        j = self.job(name)
        self.mine(j)
        if not j.closed and (why := j.broken()):
            raise Refused(why)
        with self.alone():
            self.collect(self.jobs())  # DD-11: every job, so another job's reply is never called "no job matches"
            j = self.job(name)
            if not j.closed and (landing := self.landing(j)):
                raise Refused(f'A reply that may be for {j.id} is still arriving ({", ".join(landing)}). Nothing was closed. '
                              f'Try again in about {max(self.settle, 1)} seconds.')
            if not j.closed:
                j.note('closed', self.by, guide=g['name'], replies={s: [r['sha256'] for r in j.replies(s)] for s in j.m['seats']})
            self.holder(j)
            self.pages(self.jobs())
        return j.folder / 'CONSOLIDATION.md'

    def landing(self, j):
        """DD-4: files still settling that name this job, or that look like a reply naming no job, in a place this job's
        replies can come to. Closing now would call that reviewer "not received" for good."""
        out, code = [], j.code[:6].upper()
        have = {e['sha256'] for e in j.of('returned')}
        for f in self.settling:
            with contextlib.suppress(OSError):
                if sha(f.read_bytes()) in have:
                    continue  # already filed: the same bytes, touched again
                text = text_of(f)
                codes = codes_in(f.name.upper()) or codes_in((text or '')[:3000]) or codes_in((text or '')[-500:])
                if code in codes or (not codes and text is not None
                                     and re.search(r'^[\W_]*(?:Reviewer[\W_]*:|END OF REVIEW\b)', text, re.I | re.M)):
                    out.append(f.name)
        return out

    def holder(self, j):
        c = j.of('closed')[0]
        inside, out = c['replies'], []
        out += [f'# {j.m["title"]}: every reply in one place', '', f'{j.id}. Guide: {c["guide"]}. Closed {local(c["at"])}.', '',
                'The replies below are word for word. Merge duplicates, keep real disagreements, and do not fill in for anyone who is missing.', '', '## Who answered', '']
        for s in j.m['seats']:
            n = len(inside.get(s, []))
            state, why = j.state(s)
            out.append(f'- {s}: ' + (f'{LABEL[state].lower()}. {why}'.rstrip() if n else f'not received. {why}'.rstrip()))
        qs = [(q, s) for s in j.m['seats'] for r in j.replies(s) if r['sha256'] in inside.get(s, []) for q in r['questions']]
        if qs:
            out += ['', '## Questions the reviewers raised for Jason', ''] + [f'- {q} ({s})' for q, s in qs]
        out += ['', '## The prompt', '', self.changed(j) or fence((j.folder / 'PROMPT.txt').read_text(encoding='utf-8'))]
        for s in j.m['seats']:
            for i, r in enumerate([r for r in j.replies(s) if r['sha256'] in inside.get(s, [])]):
                kept = j.folder / r['file']
                same_bytes = kept.is_file() and sha(kept.read_bytes()) == r['sha256']
                body = text_of(kept) if same_bytes else None
                out += ['', f'## {s}' + (f', version {i + 1}' if i else ''), '', f'File: {r["file"]}' + (f'. The reviewer says it is: {r["says"]}' if r.get('says') else ''), '',
                        fence(body) if body is not None else 'This file cannot be shown here. Open it from the folder.' if same_bytes
                        else f'This copy was changed or removed after it was filed, so it is not shown. The reply arrived as {r["found"]}.']
        write_page(j.folder / 'CONSOLIDATION.md', '\n'.join(out) + '\n')

    # ---------- decisions

    def decisions(self):
        out = []
        for f in sorted(self.choices.glob('*.json')) if self.choices.is_dir() else []:
            with contextlib.suppress(OSError, ValueError):
                out.append(json.loads(f.read_text(encoding='utf-8')))
        out.sort(key=lambda d: d['at'])
        return out

    def decide(self, question, answer, source):
        """Record what Jason said. A later answer to the same question replaces the earlier one and both stay on file."""
        if not (tidy(question) and tidy(answer) and tidy(source)):
            raise Refused('A decision needs the question, the answer, and where Jason said it.')
        d = {'at': stamp(now()), 'by': self.by, 'question': tidy(question), 'answer': tidy(answer), 'source': tidy(source)}
        data = json.dumps(d, indent=1, ensure_ascii=False).encode()
        self.choices.mkdir(exist_ok=True)
        self.put(self.choices / f'{d["at"]}-{sha(data)[:8]}.json', data)
        return d

    def questions(self, jobs):
        """Each open question once, however many reviewers asked it, and never one Jason has answered. Only the same words
        are one question: "the red cover" and "the blue cover", or "before" and "after", are alike but not the same, so
        both are shown, and a likely repeat only gets a pointer to the first."""
        answered, open_ = self.decisions(), []
        for j in jobs:
            for s in j.m['seats']:
                for r in j.replies(s):
                    for q in r['questions']:
                        if any(identical(q, d['question']) for d in answered):
                            continue  # DD-5: only the very same question counts as answered
                        hit = next((o for o in open_ if identical(q, o['question'])), None)
                        if hit is None:
                            near = next((d for d in reversed(answered) if same(q, d['question'])), None)
                            like = next((i for i, o in enumerate(open_, 1) if same(q, o['question'])), None)
                            hit = {'question': q, 'from': [], 'maybe': near, 'like': like}
                            open_.append(hit)
                        if (who := f'{s}, {j.id}') not in hit['from']:
                            hit['from'].append(who)
        return open_

    # ---------- pages to read

    def pages(self, jobs):
        for j in jobs:
            write_page(j.folder / 'STATUS.md', self.job_page(j))
        rank = {'STOPPED': 0, 'READY': 0, 'READY, SOME MISSING': 0, 'WAITING': 1, 'CLOSED': 2}
        order = sorted(jobs, key=lambda j: (rank[j.stage()], -j.started.timestamp()))
        asks = self.questions(jobs)
        out = ['# Dispatch Desk', '', f'Checked {local(stamp(now()))} by {self.by}.', '']
        todo = []
        for j in order:
            if j.stage().startswith('READY'):
                todo.append(f'**{j.m["title"]}** is ready. Say DONE and name the Guide: GPT, Claude or Muse.')
            if j.stage() == 'WAITING' and (p := [s for s in j.m['seats'] if j.state(s)[0] == 'paste']):
                todo.append(f'**{j.m["title"]}** needs a paste to {", ".join(p)}.')
        if asks:
            todo.append(f'{len(asks)} {"question needs" if len(asks) == 1 else "questions need"} your answer. See QUESTIONS AND DECISIONS.')
        out += ['## For Jason', ''] + ([f'{i}. {t}' for i, t in enumerate(todo, 1)] or ['Nothing needs you right now.'])
        if self.trouble:
            out += ['', '## Needs a coordinator', ''] + [f'- {t}' for t in dict.fromkeys(self.trouble)]
        out += ['', '## Jobs', '']
        for j in order[:40]:
            asked = [s for s in j.m['seats'] if j.state(s)[0] != 'withdrawn']
            n = sum(j.state(s)[0] in ('returned', 'verified', 'check', 'partial') for s in asked)
            out.append(f'- **{j.m["title"]}**: {j.stage().lower()}, {n} of {len(asked)} replies in. {j.id}')
        if not jobs:
            out.append('No jobs yet. Put a prompt in 01 Drop.')
        write_page(self.folder / 'DESK STATUS.md', '\n'.join([*out, '', OURS, '']))
        q = ['# Questions and decisions', '', '## Waiting for Jason', '']
        q += [f'{i}. {a["question"]}\n   Asked by {"; ".join(a["from"])}'
              + (f'\n   Maybe answered already: "{a["maybe"]["question"]}" was answered "{a["maybe"]["answer"]}". Check it is the same question.'
                 if a.get('maybe') else '')
              + (f'\n   Much like number {a["like"]}. Check whether one answer covers both.' if a.get('like') else '') for i, a in enumerate(asks, 1)] or ['Nothing is waiting.']
        q += ['', '## Decided', '']
        kept = []
        for d in reversed(self.decisions()):
            if not any(identical(d['question'], k['question']) for k in kept):  # a decision never hides a different one
                kept.append(d)
        q += [f'- {d["question"]}\n  **{d["answer"]}**\n  {local(d["at"])}. {d["source"]}' for d in kept] or ['None recorded here yet.']
        write_page(self.folder / 'QUESTIONS AND DECISIONS.md', '\n'.join([*q, '', OURS, '']))

    def job_page(self, j):
        out = [f'# {j.m["title"]}', '', f'**{j.stage()}**', '', f'{j.id}. Coordinator: {j.owner or "nobody"}.',
               f'Started {local(stamp(j.started))}. Replies wanted by {local(stamp(j.due))}.', '', '## Reviewers', '']
        for s in j.m['seats']:
            state, why = j.state(s)
            line = f'- {s}: {LABEL[state]}' + (', and it is late' if j.late(s) else '') + '.'
            out.append(line + (f' {why}' if why else ''))
            if state == 'delivered':
                with contextlib.suppress(Refused, KeyError):
                    out.append(f'  {self.seat(s)["wakes"]}.')
            out += [f'  {r["file"]} ({r["words"]} words{", after the deadline" if r["late"] else ""}{", says " + r["says"] if r.get("says") else ""})' for r in j.replies(s)]
        if j.closed:
            old = j.of('closed')[0]['replies']
            extra = [s for s in j.m['seats'] for r in j.replies(s) if r['sha256'] not in old.get(s, [])]
            if extra:
                out += ['', f'Arrived after the job closed and not in CONSOLIDATION.md: {", ".join(extra)}.']
        out += ['', '## Files', ''] + ([f'- {f["name"]}, {f["size"]:,} bytes' for f in j.m['files']] or ['Prompt only.']) + [f'- Frozen code: {s}' for s in j.m.get('sources', [])]
        return '\n'.join([*out, '', OURS, ''])

    def seat_report(self):
        """What each route is, and the last time a reply truly came back through it."""
        jobs, out = self.jobs(), []
        for s in self.seats:
            got = [e for j in jobs for e in j.of('returned', seat=s['name'])]
            box = self.path(s['inbox'], '') if s['route'] == seatlist.BOX else None
            out.append({'name': s['name'], 'route': s['route'], 'box_found': box.is_dir() if box else None,
                        'proved': local(max(e['at'] for e in got)) if got else None, 'wakes': s.get('wakes', 'When Jason pastes the prompt')})
        return out


def local(at):
    t = when(at).astimezone()
    return f'{t:%b} {t.day}, {t.hour % 12 or 12}:{t:%M %p}'


def fence(text):
    """Word for word, whatever marks the text itself uses."""
    ticks = '`' * max(3, 1 + max((len(m) for m in re.findall(r'`+', text)), default=0))
    return f'{ticks}text\n{text.rstrip()}\n{ticks}'


def identical(a, b):
    """The same words, ignoring case, punctuation and spacing. Only this hides a question as already answered."""
    return plain_words(a) == plain_words(b)


def plain_words(text):
    return re.findall(r'\w+', text.casefold())


COUNTING = set('zero one two three four five six seven eight nine ten eleven twelve first second third fourth fifth sixth '
               'seventh eighth ninth tenth eleventh twelfth last final next previous opening closing'.split())


def counting(words):
    """Numbers and number words (second, third, last...) in order: "the second verse" is not "the third verse"."""
    return [w for w in words if any(c.isdigit() for c in w) or w in COUNTING]


def same(a, b):
    """Two ways of asking one thing. Different numbers, number words or names of versions are different questions.
    DD-5 (Round 5): "second verse" and "third verse" were taken for one question."""
    x, y = plain_words(a), plain_words(b)
    if counting(x) != counting(y):
        return False
    if ('not' in x) != ('not' in y):
        return False
    return x == y or SequenceMatcher(None, x, y).ratio() >= 0.86
