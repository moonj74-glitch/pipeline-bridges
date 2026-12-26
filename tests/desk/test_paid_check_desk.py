"""The Dispatch Desk repairs from the code check of December 26. Made-up jobs only. Claude (claude-opus-5-6), 2026-12-26."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from dispatch_desk import packet
from dispatch_desk.cli import main
from test_desk import open_desk, root  # noqa: F401  (root is a fixture)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent


def test_the_same_phone_job_saved_twice_is_one_job(root):  # noqa: F811
    d = open_desk(root)
    code = packet.fingerprint('Moon', 'Check it.', [packet.sha(b'sound')], ['GPT'], False, 'Programming', [])
    tag = f'DESK-{code[:6].upper()}'
    text = f'Title: Moon\nReviewers: GPT\nLane: Programming\nFiles: song.wav\nJob: JOB-20261226-{code[:6].upper()}\n--- PROMPT ---\nCheck it.\n'
    for n in ('', ' (1)', ' (2)'):
        (d.drop / f'{tag} job{n}.txt').write_text(text, encoding='utf-8')
        (d.drop / f'{tag} - song{n}.wav').write_bytes(b'sound')
    r = d.check()
    assert len(r['new']) == 1 and not r['trouble']
    assert [f['name'] for f in d.jobs()[0].m['files']] == ['song.wav']
    assert d.check() == {'new': [], 'returned': [], 'trouble': []}


def test_a_different_file_with_a_number_is_kept(root):  # noqa: F811
    d = open_desk(root)
    folder = d.drop / 'Two takes'
    folder.mkdir()
    (folder / 'Prompt.txt').write_text('Which take?', encoding='utf-8')
    (folder / 'take.wav').write_bytes(b'one')
    (folder / 'take (1).wav').write_bytes(b'two')
    d.check()
    assert len(d.jobs()[0].m['files']) == 2


def test_two_takes_with_the_same_sound_are_both_kept(root):  # noqa: F811
    d = open_desk(root)
    folder = d.drop / 'Same takes'
    folder.mkdir()
    (folder / 'Prompt.txt').write_text('Are these the same?', encoding='utf-8')
    for name in 'take.wav', 'take (1).wav':
        (folder / name).write_bytes(b'one')
    d.check()
    assert len(d.jobs()[0].m['files']) == 2


def test_a_long_name_saved_twice_is_one_file(root):  # noqa: F811
    d = open_desk(root)
    name = 'n' * 100 + '.wav'
    code = packet.fingerprint('Moon', 'Check it.', [packet.sha(b'sound')], ['GPT'], False, 'Programming', [])
    tag = f'DESK-{code[:6].upper()}'
    (d.drop / f'{tag} job.txt').write_text(f'Title: Moon\nReviewers: GPT\nLane: Programming\nFiles: {name}\nJob: JOB-20261226-{code[:6].upper()}\n--- PROMPT ---\nCheck it.\n', encoding='utf-8')
    for n in '', ' (1)':
        (d.drop / f"{tag} - {'n' * 100}{n}.wav").write_bytes(b'sound')
    r = d.check()
    assert len(r['new']) == 1 and not r['trouble']


def test_two_named_files_with_the_same_contents_both_arrive(root):  # noqa: F811
    d = open_desk(root)
    names = ['a.txt', 'a (1).txt']
    code = packet.fingerprint('Moon', 'Check it.', [packet.sha(b'same')] * 2, ['GPT'], False, 'Programming', [])
    tag = f'DESK-{code[:6].upper()}'
    (d.drop / f'{tag} job.txt').write_text('Title: Moon\nReviewers: GPT\nLane: Programming\nFiles: ' + ' | '.join(names)
                                           + f'\nJob: JOB-20261226-{code[:6].upper()}\n--- PROMPT ---\nCheck it.\n', encoding='utf-8')
    for n in names:
        (d.drop / f'{tag} - {n}').write_bytes(b'same')
    r = d.check()
    assert len(r['new']) == 1 and not r['trouble']
    assert sorted(f['name'] for f in d.jobs()[0].m['files']) == sorted(names)


def test_a_changed_loose_prompt_takes_back_only_its_own_files(root):  # noqa: F811
    d = open_desk(root)
    for prompt, name in (('A', 'song.wav'), ('B', 'photo.png')):
        (d.drop / f'{prompt}.txt').write_text(f'Job {prompt}.', encoding='utf-8')
        (d.drop / name).write_bytes(name.encode())
        assert len(d.check()['new']) == 1
    for prompt, name in (('A', 'song.wav'), ('B', 'photo.png')):
        (d.drop / f'{prompt}.txt').write_text(f'Job {prompt}, again.', encoding='utf-8')
        r = d.check()
        assert not r['trouble'] and [f['name'] for f in next(j for j in d.jobs() if j.id == r['new'][0]).m['files']] == [name]


def test_ordinary_words_are_not_a_key_and_a_key_still_is():
    for words in ('see the risk-assessment-and-mitigation-plan', 'the desk-status-and-decisions-page'):
        assert not packet.SECRETS.search(words)
    key = 'sk-ant-' + 'a' * 30
    for words in (key, f'key={key}', f'MY_{key}', f'"{key}"', f'line\n{key}'):
        assert packet.SECRETS.search(words), words


def test_the_files_of_a_finished_loose_job_do_not_join_the_next_one(root):  # noqa: F811
    d = open_desk(root)
    (d.drop / 'A.txt').write_text('Hear the song.', encoding='utf-8')
    (d.drop / 'song.wav').write_bytes(b'sound')
    assert len(d.check()['new']) == 1
    assert d.check() == {'new': [], 'returned': [], 'trouble': []}
    (d.drop / 'B.txt').write_text('A job with no files.', encoding='utf-8')
    r = d.check()
    assert len(r['new']) == 1 and not r['trouble']
    assert next(j for j in d.jobs() if j.id == r['new'][0]).m['files'] == []
    (d.drop / 'B.txt').unlink()
    (d.drop / 'A.txt').write_text('Hear the song again.', encoding='utf-8')  # a changed prompt still has its file
    r = d.check()
    assert [f['name'] for f in next(j for j in d.jobs() if j.id == r['new'][0]).m['files']] == ['song.wav']


@pytest.mark.parametrize('new', ['C.txt', 'A.txt'])
def test_a_new_prompt_gets_the_file_whose_old_prompt_is_gone(root, new):  # noqa: F811
    d = open_desk(root)
    (d.drop / 'A.txt').write_text('Hear the song.', encoding='utf-8')
    (d.drop / 'song.wav').write_bytes(b'sound')
    assert len(d.check()['new']) == 1
    (d.drop / 'A.txt').unlink()
    assert d.check() == {'new': [], 'returned': [], 'trouble': []}
    (d.drop / new).write_text('Now find the beat.', encoding='utf-8')
    r = d.check()
    assert [f['name'] for f in next(j for j in d.jobs() if j.id == r['new'][0]).m['files']] == ['song.wav']


@pytest.mark.parametrize('seats, words', [('[{"name": "GPT", "route": "box"}, {"name": "GPT", "route": "box"}]', 'repeated name'),
                                          ('[{"name": "GPT"}]', "seats.json has a reviewer with no 'route'"), ('{oops', ''), ('[1]', 'a list of reviewers'), ('[{"name": 5, "route": "box"}]', 'a list of reviewers')])
def test_a_mistake_in_the_seat_list_is_said_in_a_sentence(root, seats, words, capsys):  # noqa: F811
    d = open_desk(root)
    (d.folder / 'seats.json').write_text(seats, encoding='utf-8')
    assert main(['--desk', str(d.folder), '--by', 'Muse', 'seats']) == 2
    said = capsys.readouterr().err
    assert said.startswith('Not done.') and words in said


@pytest.mark.skipif(not (shutil.which('node') and os.environ.get('NODE_PATH')), reason='needs Node and Playwright')
def test_the_phone_page_repairs():
    done = subprocess.run(['node', str(HERE / 'phone_repairs.cjs')], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=180)
    assert done.returncode == 0, done.stdout + done.stderr
