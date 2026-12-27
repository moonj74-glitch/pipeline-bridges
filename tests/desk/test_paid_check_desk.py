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
def test_a_new_prompt_does_not_get_the_file_whose_old_prompt_is_gone(root, new):  # noqa: F811
    # PRG-VIBE-20261227-01: an orphan attachment (its prompt was removed) must never be carried to an
    # unrelated new prompt; the new prompt is built alone and the orphan gets an actionable warning.
    # Exception: if the SAME prompt name returns changed, that is deliberate reuse and it reclaims its file.
    d = open_desk(root)
    (d.drop / 'A.txt').write_text('Hear the song.', encoding='utf-8')
    (d.drop / 'song.wav').write_bytes(b'sound')
    assert len(d.check()['new']) == 1
    (d.drop / 'A.txt').unlink()
    r = d.check()
    assert r['new'] == [] and any('song.wav' in t and 'not sent' in t for t in r['trouble']), r
    (d.drop / new).write_text('Now find the beat.', encoding='utf-8')
    r = d.check()
    assert len(r['new']) == 1, r
    # Even the same prompt name re-added after deletion is ambiguous ownership: the watch no longer
    # records it as used, so the old attachment fail-closed stays out (deliberate reuse = editing the
    # prompt while it stays in the drop, covered by test_the_files_of_a_finished_loose_job...).
    files = [f['name'] for f in next(j for j in d.jobs() if j.id == r['new'][0]).m['files']]
    assert files == [], 'a re-added prompt must not silently reclaim the old attachment'
    if new != 'A.txt':
        assert any('song.wav' in t and 'not sent' in t for t in r['trouble']), r['trouble']


def test_a_modified_orphan_is_not_carried_to_a_new_prompt(root):  # noqa: F811
    # The went mapping survives a byte edit; used_file() no longer matches, but the file is still
    # a known orphan and must not join the new prompt.
    d = open_desk(root)
    (d.drop / 'A.txt').write_text('Hear the song.', encoding='utf-8')
    (d.drop / 'song.wav').write_bytes(b'sound')
    assert len(d.check()['new']) == 1
    (d.drop / 'A.txt').unlink()
    (d.drop / 'song.wav').write_bytes(b'edited sound')
    (d.drop / 'C.txt').write_text('Now find the beat.', encoding='utf-8')
    r = d.check()
    assert len(r['new']) == 1, r
    assert next(j for j in d.jobs() if j.id == r['new'][0]).m['files'] == []
    assert any('song.wav' in t and 'not sent' in t for t in r['trouble']), r['trouble']


def test_an_old_record_without_went_fails_closed(root):  # noqa: F811
    # Historical watch entries have no `went` mapping: without explicit association the used file
    # must not join a brand-new unrelated prompt.
    d = open_desk(root)
    (d.drop / 'A.txt').write_text('Hear the song.', encoding='utf-8')
    (d.drop / 'song.wav').write_bytes(b'sound')
    assert len(d.check()['new']) == 1
    w = json.loads((d.folder / '.drop-watch.json').read_text(encoding='utf-8'))
    w['went'] = {}
    (d.folder / '.drop-watch.json').write_text(json.dumps(w), encoding='utf-8')
    (d.drop / 'A.txt').unlink()
    (d.drop / 'C.txt').write_text('Now find the beat.', encoding='utf-8')
    r = d.check()
    assert len(r['new']) == 1, r
    assert next(j for j in d.jobs() if j.id == r['new'][0]).m['files'] == [], 'no went mapping -> fail closed'


def test_an_edited_historical_attachment_stays_with_its_unchanged_prompt(root):  # noqa: F811
    # Follow-up case 1: old prompt still present unchanged, its attachment edited, new unrelated
    # prompt added -> the edited historical file must NOT join the new prompt; warn instead.
    d = open_desk(root)
    (d.drop / 'A.txt').write_text('Hear the song.', encoding='utf-8')
    (d.drop / 'song.wav').write_bytes(b'sound')
    assert len(d.check()['new']) == 1
    (d.drop / 'song.wav').write_bytes(b'edited')
    (d.drop / 'B.txt').write_text('Now find the beat.', encoding='utf-8')
    r = d.check()
    assert len(r['new']) == 1, r
    assert next(j for j in d.jobs() if j.id == r['new'][0]).m['files'] == []
    assert any('song.wav' in t and 'not sent' in t for t in r['trouble']), r['trouble']


def test_a_legacy_edited_attachment_without_went_fails_closed(root):  # noqa: F811
    # Follow-up case 2: legacy watch has the original digest in `used` but no `went` mapping;
    # an edited historical file must not leak to a new prompt either.
    d = open_desk(root)
    (d.drop / 'A.txt').write_text('Hear the song.', encoding='utf-8')
    (d.drop / 'song.wav').write_bytes(b'sound')
    assert len(d.check()['new']) == 1
    w = json.loads((d.folder / '.drop-watch.json').read_text(encoding='utf-8'))
    w['went'] = {}
    (d.folder / '.drop-watch.json').write_text(json.dumps(w), encoding='utf-8')
    (d.drop / 'song.wav').write_bytes(b'edited')
    (d.drop / 'B.txt').write_text('Now find the beat.', encoding='utf-8')
    r = d.check()
    assert len(r['new']) == 1, r
    assert next(j for j in d.jobs() if j.id == r['new'][0]).m['files'] == []
    assert any('song.wav' in t and 'not sent' in t for t in r['trouble']), r['trouble']


def test_a_readded_prompt_name_does_not_reclaim_an_edited_attachment(root):  # noqa: F811
    # Delete the prompt, re-add the same name changed, edit the attachment: ambiguous ownership.
    d = open_desk(root)
    (d.drop / 'A.txt').write_text('Hear the song.', encoding='utf-8')
    (d.drop / 'song.wav').write_bytes(b'sound')
    assert len(d.check()['new']) == 1
    (d.drop / 'A.txt').unlink()
    d.check()
    (d.drop / 'A.txt').write_text('Changed words.', encoding='utf-8')
    (d.drop / 'song.wav').write_bytes(b'edited')
    r = d.check()
    assert len(r['new']) == 1, r
    assert next(j for j in d.jobs() if j.id == r['new'][0]).m['files'] == []


def test_legacy_no_went_with_two_changed_prompts_fails_closed(root):  # noqa: F811
    # min(changed) must not be relied on when more than one prompt changed. Two loose prompts made
    # jobs in separate earlier checks; both are then edited -> no unambiguous reuse for a legacy file.
    d = open_desk(root)
    (d.drop / 'A.txt').write_text('Hear the song.', encoding='utf-8')
    (d.drop / 'song.wav').write_bytes(b'sound')
    assert len(d.check()['new']) == 1
    (d.drop / 'A.txt').unlink(); (d.drop / 'song.wav').unlink()
    (d.drop / 'B.txt').write_text('Second prompt.', encoding='utf-8')
    assert len(d.check()['new']) == 1
    (d.drop / 'B.txt').unlink()
    # legacy watch: used digests present, went mapping removed (as old records lack it)
    w = json.loads((d.folder / '.drop-watch.json').read_text(encoding='utf-8'))
    w['went'] = {}
    (d.folder / '.drop-watch.json').write_text(json.dumps(w), encoding='utf-8')
    (d.drop / 'A.txt').write_text('Hear it again.', encoding='utf-8')   # two changed prompts
    (d.drop / 'B.txt').write_text('Second prompt, edited.', encoding='utf-8')
    (d.drop / 'song.wav').write_bytes(b'sound')
    r = d.check()
    for jid in r['new']:
        names = [f['name'] for f in next(j for j in d.jobs() if j.id == jid).m['files']]
        assert 'song.wav' not in names, 'legacy file must not attach ambiguously: ' + str(names)


def test_legacy_no_went_with_one_changed_prompt_is_unambiguous_reuse(root):  # noqa: F811
    # Control: legacy record, exactly one changed prompt -> the file may return to it (e3a01a4 rule).
    d = open_desk(root)
    (d.drop / 'A.txt').write_text('Hear the song.', encoding='utf-8')
    (d.drop / 'song.wav').write_bytes(b'sound')
    assert len(d.check()['new']) == 1
    w = json.loads((d.folder / '.drop-watch.json').read_text(encoding='utf-8'))
    w['went'] = {}
    (d.folder / '.drop-watch.json').write_text(json.dumps(w), encoding='utf-8')
    (d.drop / 'A.txt').write_text('Hear it again.', encoding='utf-8')
    r = d.check()
    assert len(r['new']) == 1, r
    assert [f['name'] for f in next(j for j in d.jobs() if j.id == r['new'][0]).m['files']] == ['song.wav']


def test_valid_pair_and_changed_prompt_reuse_still_work(root):  # noqa: F811
    # Positive control: a fresh prompt with its own attachment groups normally, and a CHANGED prompt
    # still reclaims its own files (deliberate reuse/edit is preserved).
    d = open_desk(root)
    (d.drop / 'A.txt').write_text('Hear the song.', encoding='utf-8')
    (d.drop / 'song.wav').write_bytes(b'sound')
    assert len(d.check()['new']) == 1
    (d.drop / 'A.txt').write_text('Hear the song again.', encoding='utf-8')  # changed prompt
    r = d.check()
    assert [f['name'] for f in next(j for j in d.jobs() if j.id == r['new'][0]).m['files']] == ['song.wav']
    (d.drop / 'B.txt').write_text('A fresh job.', encoding='utf-8')
    (d.drop / 'beat.wav').write_bytes(b'beat')
    r = d.check()
    assert [f['name'] for f in next(j for j in d.jobs() if j.id == r['new'][0]).m['files']] == ['beat.wav']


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


def test_two_new_prompts_go_alone_beside_an_old_file(root):  # noqa: F811
    d = open_desk(root)
    (d.drop / 'review song.txt').write_text('Review it.', encoding='utf-8')
    (d.drop / 'my song.docx').write_bytes(b'words')
    assert len(d.check()['new']) == 1
    (d.drop / 'review song.txt').unlink()
    (d.drop / 'guitar.txt').write_text('Which guitar?', encoding='utf-8')
    (d.drop / 'drums.txt').write_text('Which drums?', encoding='utf-8')
    r = d.check()
    assert len(r['new']) == 2 and any('my song.docx' in t for t in r['trouble']), r
    assert all(j.m['files'] == [] for j in d.jobs() if j.id in r['new'])
