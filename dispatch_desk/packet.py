"""What a job is, and the one identical prompt every reviewer gets.

desk-page/index.html does the same sums in the browser. tests/desk/test_page_parity.py keeps them equal.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata

RULE = '--- PROMPT ---'
HEADERS = {'title', 'date', 'lane', 'reviewers', 'outside reviewers', 'due', 'files', 'job'}
SOURCE = re.compile(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+ [0-9a-f]{40}(?: [0-9a-f]{64})?')
SECRETS = re.compile(r'(?:^|[^A-Za-z0-9])sk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|AKIA[0-9A-Z]{16}'
                     r'|xox[abprs]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----')
CODE = re.compile(r'JOB-\d{8}-([0-9A-F]{6})(?![0-9A-F])|DESK-([0-9A-F]{6})(?![0-9A-F])')


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def tidy(text: str) -> str:
    return unicodedata.normalize('NFC', text.replace('\ufeff', '').replace('\r\n', '\n').replace('\r', '\n')).strip()


def fingerprint(title: str, prompt: str, file_hashes, seats, outside: bool, lane: str, sources=()) -> str:
    """The same job always gives the same answer, on any machine. Who it goes to, whether it may leave Jason's own
    boxes, and which master box it belongs to are part of the job, so changing one of those is a new job."""
    return sha('\n'.join(['desk2', tidy(title), tidy(prompt), *sorted(file_hashes), *(['sources', *sources] if sources else []),
                          'to', *sorted(seats), 'outside ' + ('yes' if outside else 'no'), 'lane ' + lane]).encode())


def read_drop(text: str, name: str) -> dict:
    """A drop is either plain words, or a few 'Name: value' lines above a rule and the prompt below it."""
    text = tidy(text)
    head, rule, body = (text + '\n').partition('\n' + RULE + '\n')
    fields, sources = {}, []
    if rule:
        for line in head.splitlines():
            key, colon, value = line.partition(':')
            if colon and key.strip().lower() == 'source':  # one frozen commit on each line
                sources.append(' '.join(value.split()))
                continue
            if colon and key.strip().lower() in HEADERS:
                fields[key.strip().lower()] = value.strip()
    else:
        body = text
    names = [x.strip() for x in re.split(r'[,;]', fields.get('reviewers', '')) if x.strip()]
    return {'title': tidy(fields.get('title') or name)[:120], 'prompt': tidy(body), 'lane': fields.get('lane', ''),
            'reviewers': names, 'outside': fields.get('outside reviewers', '').lower() in ('yes', 'y', 'ok'),
            'due_hours': hours(fields.get('due', '')), 'date': re.sub(r'\D', '', fields.get('date', ''))[:8],
            'files': [x.strip() for x in fields.get('files', '').split('|') if x.strip()], 'job': fields.get('job', ''),
            'sources': list(dict.fromkeys(sources))}


def hours(text: str) -> float:
    m = re.match(r'\s*(\d+(?:\.\d+)?)\s*(m|h|d)?', text.lower())
    if not m:
        return 4.0
    return min(24 * 14, max(0.25, float(m[1]) * {'m': 1 / 60, 'd': 24}.get(m[2] or 'h', 1)))


def words(text: str) -> int:
    return len(text.split())


def compose(job: str, code: str, title: str, prompt: str, files, sources=()) -> str:
    """files: list of {name, sha256, size}. The words are identical for every reviewer."""
    material = '\n'.join(f'- {f["name"]} ({f["size"]} bytes, check {f["sha256"][:12]})' for f in files) or '- None. The prompt is the whole job.'
    if files:  # DD-7 (Round 5): say where the files are, not only their names
        material += f'\nIn Dropbox they are in AI TESTS/09 Dispatch Desk/02 Jobs, in the folder whose name starts with {job}, inside Material.'
    if sources:
        material += '\n\nFROZEN CODE. Review these exact commits, not whatever is newest:\n' + '\n'.join(f'- {s}' for s in sources)
    return f'''DISPATCH DESK JOB {job}
Title: {title}
Prompt check: {code[:12]} / {words(prompt)} words

Every reviewer gets this same text. Work alone. Do not look at other reviewers' answers for this job.

MATERIAL
{material}
If any of it did not reach you, say which, and review only what you have.

THE JOB
{prompt}

HOW TO ANSWER
Start your answer with these two lines, filled in:
Job: {job}
Reviewer: your AI name, then the exact model if you know it
Say plainly what you did not check. Do not claim a test you did not run.
If Jason has to decide something, put it on its own line that starts with QUESTION FOR JASON:
End your answer with this line, so we can tell nothing was cut off:
END OF REVIEW {job}
If you can write to Dropbox, save the answer as one text file in your usual Outbox or in the Dispatch Desk folder 03 Returns, with {job} in the file name. Otherwise answer here in one message.
'''


def drop_text(d: dict, job: str) -> str:
    """The file the phone page puts in 01 Drop."""
    return '\n'.join(['DISPATCH DESK DROP 1', f'Job: {job}', f'Title: {d["title"]}', f'Date: {d["date"]}', f'Lane: {d["lane"]}',
                      'Reviewers: ' + ', '.join(d['reviewers']), 'Outside reviewers: ' + ('yes' if d['outside'] else 'no'),
                      f'Due: {d["due_hours"]:g} hours', 'Files: ' + ' | '.join(d['files']), RULE, d['prompt'], ''])
