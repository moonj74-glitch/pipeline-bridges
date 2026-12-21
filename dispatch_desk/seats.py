"""Who can review, how a job reaches them, and what is actually known about each route.

A route is only a claim until a real reply has come back through it. `python -m dispatch_desk seats` shows both.
Paths start at the AI TESTS folder. {lane} is the job's master box.
"""
from __future__ import annotations

import json
from pathlib import Path

BOX, PASTE = 'box', 'paste'
LANES = '07 Master Boxes'
DEFAULT = [
    dict(name='GPT', also=['chatgpt', 'codex', 'gpt codex', 'openai'], route=BOX, inbox=LANES + '/{lane}/Inbox',
         outboxes=[LANES + '/{lane}/Outbox', '01 Submissions/GPT'], wakes='When its own schedule or Jason starts it'),
    dict(name='Claude', also=['claude chat', 'claude cloud', 'claude cloud seat', 'anthropic'], route=BOX, inbox='Claude Box/Inbox',
         outboxes=['Claude Box/Outbox', '01 Submissions/Claude'], wakes='When Jason opens it. A file alone does not wake it'),
    dict(name='Muse', also=['muse wonder'], route=BOX, inbox='03 Handoffs/Inbox',
         outboxes=['03 Handoffs/Outbox', '01 Submissions/Muse'], wakes='On its own timer, by its own report'),
    dict(name='Claude Code', also=['claude code pc', 'pc claude code'], route=BOX, inbox=LANES + '/Programming/Inbox',
         outboxes=[LANES + '/Programming/Outbox'], wakes='When Jason opens it on the PC'),
    dict(name='Vibe Code', also=['vibe computer code', 'vibe', 'glm', 'vibe glm'], route=BOX, inbox=LANES + '/Programming/Inbox',
         outboxes=[LANES + '/Programming/Outbox', '01 Submissions/Vibe'], wakes='When Jason opens it on the PC'),
    dict(name='Vibe Chat', also=['mistral vibe', 'mistral'], route=PASTE, url='', outboxes=[]),
    dict(name='Perplexity', also=['sonar'], route=PASTE, url='https://www.perplexity.ai/', outboxes=['01 Submissions/Perplexity']),
    dict(name='Z.ai', also=['zai', 'z ai'], route=PASTE, url='https://chat.z.ai/', outboxes=['01 Submissions/Z.ai']),
    dict(name='Meta AI', also=['meta', 'llama'], route=PASTE, url='https://www.meta.ai/', outboxes=['01 Submissions/Meta AI']),
    dict(name='Qwen', also=['qwen chat', 'tongyi'], route=PASTE, url='https://chat.qwen.ai/', outboxes=['01 Submissions/Qwen']),
]


def load(desk: Path) -> list[dict]:
    """seats.json in the desk folder, if someone has made one, replaces the list above."""
    f = desk / 'seats.json'
    seats = json.loads(f.read_text(encoding='utf-8')) if f.is_file() else DEFAULT
    names = [s['name'].casefold() for s in seats]
    if len(set(names)) != len(names) or any(s['route'] not in (BOX, PASTE) for s in seats):
        raise ValueError('seats.json has a repeated name or an unknown route.')
    return seats


def find(seats, text: str):
    """The seat a person or a reply means. The longest matching name wins, so "Claude Code" is not "Claude"."""
    said = ' '.join(''.join(c if c.isalnum() or c == '.' else ' ' for c in text.casefold()).split())
    best = None
    for s in seats:
        for n in [s['name'], *s.get('also', [])]:
            n = n.casefold()
            if (said == n or said.startswith(n + ' ')) and (best is None or len(n) > best[0]):
                best = (len(n), s)
    return best[1] if best else None
