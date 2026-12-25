"""The Dispatch Desk, start to finish, on made-up jobs in throwaway folders. No network and no real boxes."""
import json
import os
import shutil
import zipfile
from datetime import timedelta
from pathlib import Path

import pytest

from dispatch_desk import desk as engine
from dispatch_desk import packet
from dispatch_desk.cli import main
from dispatch_desk.desk import Desk, Refused

BOXES = ['07 Master Boxes/Master Hub', '07 Master Boxes/Programming', 'Claude Box', '03 Handoffs']


@pytest.fixture
def root(tmp_path):
    for b in BOXES:
        for n in ('Inbox', 'Outbox'):
            (tmp_path / b / n).mkdir(parents=True)
    for s in ('GPT', 'Claude', 'Muse', 'Perplexity', 'Qwen'):
        (tmp_path / '01 Submissions' / s).mkdir(parents=True)
    (tmp_path / '09 Dispatch Desk' / '01 Drop').mkdir(parents=True)
    return tmp_path


def open_desk(root, by='Muse'):
    return Desk(root / '09 Dispatch Desk', by, settle=0)


def drop(root, title='Moon song test', prompt='Check the chorus.', seats='GPT, Claude, Perplexity', extra='Outside reviewers: yes', files=None):
    folder = root / '09 Dispatch Desk' / '01 Drop' / title
    folder.mkdir(parents=True)
    (folder / 'Prompt.txt').write_text(f'Title: {title}\nReviewers: {seats}\nDate: 2026-12-20\n{extra}\n--- PROMPT ---\n{prompt}\n', encoding='utf-8')
    for n, data in (files or {}).items():
        (folder / n).write_bytes(data)
    return folder


def reply(job, who, body='Looks good to me.', end=True):
    return f'Job: {job}\nReviewer: {who}\n\n{body}\n' + (f'END OF REVIEW {job}\n' if end else '')


def snap(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob('*') if p.is_file()}


def test_whole_job(root):
    d = open_desk(root)
    drop(root, files={'song.docx': b'pretend document'})
    before = snap(d.drop)
    r = d.check()
    assert len(r['new']) == 1 and not r['trouble']
    j = d.jobs()[0]
    prompt = (j.folder / 'PROMPT.txt').read_bytes()
    gpt = list((root / '07 Master Boxes/Master Hub/Inbox').iterdir())
    claude = list((root / 'Claude Box/Inbox').iterdir())
    assert gpt[0].read_bytes() == claude[0].read_bytes() == prompt, 'every reviewer gets identical words'
    assert (j.folder / 'PASTES.txt').read_bytes().endswith(prompt)
    # Filed in a box is not the same as picked up.
    assert j.state('GPT')[0] == 'delivered' and j.state('Perplexity')[0] == 'paste'
    (root / '07 Master Boxes/Master Hub/Outbox' / f'RECEIPT {j.id} GPT.txt').write_text(f'Job: {j.id}\nReviewer: GPT\nStarted.')
    d.check()
    assert d.jobs()[0].state('GPT')[0] == 'picked up'
    a, b, c = reply(j.id, 'GPT-5, codex'), reply(j.id, 'Claude, opus 5.5', 'QUESTION FOR JASON: Keep the bridge?'), reply(j.id, 'Perplexity', '```odd``` marks')
    (root / '01 Submissions/GPT/answer.txt').write_text(a)
    (root / 'Claude Box/Outbox/answer.txt').write_text(b)
    (d.returns / f'DESK-{j.code[:6].upper()} reply - Perplexity.txt').write_text(c)
    assert len(d.check()['returned']) == 3
    assert d.jobs()[0].stage() == 'READY'
    page = (d.folder / 'DESK STATUS.md').read_text()
    assert 'is ready. Say DONE and name the Guide' in page and '3 of 3 replies in' in page
    holder = d.close(j.id, 'GPT').read_text()
    assert all(x.strip() in holder for x in (a, b, c)) and 'Keep the bridge? (Claude)' in holder
    assert snap(d.drop) == before
    assert (root / '01 Submissions/GPT/answer.txt').read_text() == a


def test_checking_again_changes_nothing(root):
    d = open_desk(root)
    drop(root)
    d.check()
    j = d.jobs()[0]
    (d.returns / 'x.txt').write_text(reply(j.id, 'GPT'))
    d.check()
    first = snap(root)
    r = d.check()
    second = snap(root)
    assert not r['new'] and not r['returned']
    strip = lambda s: {k: v for k, v in s.items() if not k.endswith('DESK STATUS.md')}
    assert strip(first) == strip(second)


def test_same_job_dropped_twice_is_one_job(root):
    d = open_desk(root)
    f = drop(root)
    d.check()
    shutil.copytree(f, f.with_name('copy of it'))
    assert not d.check()['new'] and len(d.jobs()) == 1
    drop(root, title='Other song')
    assert len(d.check()['new']) == 1


@pytest.mark.parametrize('point', range(1, 11))
def test_a_crash_anywhere_is_finished_by_the_next_check(root, monkeypatch, point):
    drop(root, files={'a.txt.pdf': b'one', 'b.pdf': b'two'})
    real, count = engine.write_new, [0]

    def dying(path, data):
        count[0] += 1
        if count[0] == point:
            raise KeyboardInterrupt
        return real(path, data)
    monkeypatch.setattr(engine, 'write_new', dying)
    with pytest.raises(KeyboardInterrupt):
        open_desk(root).check()
    monkeypatch.setattr(engine, 'write_new', real)
    d = open_desk(root)
    d.check()
    d.check()
    assert len(d.jobs()) == 1
    j = d.jobs()[0]
    assert [j.state(s)[0] for s in j.m['seats']] == ['delivered', 'delivered', 'paste']
    assert len(list((root / 'Claude Box/Inbox').iterdir())) == 1
    assert not list(root.rglob('.desk-*'))


def test_two_coordinators_never_both_own_a_job(root):
    drop(root)
    a, b = open_desk(root, 'Muse'), open_desk(root, 'Claude')
    a.check()
    b.check()
    j = b.jobs()[0]
    assert j.owner == 'Muse' and len(j.of('delivered', seat='GPT')) == 1
    for act in (lambda: b.close(j.id, 'GPT'), lambda: b.retry(j.id, 'GPT'), lambda: b.claim(j.id), lambda: b.release(j.id),
                lambda: b.takeover(j.id, 'GPT', 'It has stopped working'), lambda: b.takeover(j.id, 'Muse', '')):
        with pytest.raises(Refused):
            act()
    b.takeover(j.id, 'Muse', 'Muse filed a note that it is out of credits')
    with pytest.raises(Refused):
        a.retry(j.id, 'GPT')
    assert b.jobs()[0].owner == 'Claude'
    b.release(j.id)
    assert a.claim(j.id).owner == 'Muse'


def test_both_computers_start_the_same_job_before_syncing(root, tmp_path_factory):
    """Dropbox then brings the two copies together, with a conflicted copy of anything that differs."""
    drop(root)
    other = tmp_path_factory.mktemp('pc') / 'AI TESTS'
    shutil.copytree(root, other)
    open_desk(root, 'Muse').check()
    open_desk(other, 'Claude').check()
    a, b = snap(root / '09 Dispatch Desk/02 Jobs'), snap(other / '09 Dispatch Desk/02 Jobs')
    assert all(a[k] == b[k] for k in a.keys() & b.keys() if not k.endswith('STATUS.md'))
    for k, v in b.items():
        t = root / '09 Dispatch Desk/02 Jobs' / k
        t.parent.mkdir(parents=True, exist_ok=True)
        if not t.exists():
            t.write_bytes(v)
    j = open_desk(root).jobs()[0]
    assert len(open_desk(root).jobs()) == 1 and j.owner == 'Muse' and len(list((root / 'Claude Box/Inbox').iterdir())) == 1
    log = next((j.folder / 'log').glob('*claimed*'))
    shutil.copy(log, log.with_name(log.stem + " (Jason's conflicted copy).json"))
    assert len(open_desk(root).jobs()[0].events) == len(j.events)


def test_replies_that_are_cut_off_doubled_wrong_or_late(root):
    d = open_desk(root)
    drop(root)
    d.check()
    j = d.jobs()[0]
    put = lambda n, t: (d.returns / n).write_text(t)
    put('one.txt', reply(j.id, 'GPT', end=False))
    d.check()
    assert d.jobs()[0].state('GPT')[0] == 'partial'
    put('two.txt', reply(j.id, 'GPT', 'The whole thing this time.'))
    put('two again.txt', reply(j.id, 'GPT', 'The whole thing this time.'))
    d.check()
    now = d.jobs()[0]
    assert now.state('GPT')[0] == 'returned' and len(now.replies('GPT')) == 2 and '2 different versions' in now.state('GPT')[1]
    put('lost.txt', 'A lovely review with no job on it')
    put('other.txt', reply('JOB-20261220-ABCDEF', 'GPT'))
    put('uninvited.txt', reply(j.id, 'Qwen'))
    put('nobody.txt', f'Job: {j.id}\nfine\nEND OF REVIEW {j.id}')
    put('echo.txt', (j.folder / 'PROMPT.txt').read_text())
    put(f'DESK-{j.code[:6].upper()} reply - Claude.txt', reply(j.id, 'Perplexity', 'Mixed up'))
    r = d.check()
    text = '\n'.join(r['trouble'])
    assert 'lost.txt: no job matches' in text and 'other.txt: no job matches' in text and 'Qwen was not asked' in text and 'nobody.txt' in text
    assert 'echo' not in text and len(d.jobs()[0].replies('Claude')) == 0
    assert d.jobs()[0].state('Perplexity')[0] == 'check'
    assert (d.returns / 'lost.txt').exists()
    d.close(j.id, 'Claude')
    assert 'Claude: not received' in (j.folder / 'CONSOLIDATION.md').read_text()
    done = (j.folder / 'CONSOLIDATION.md').read_bytes()
    put('late.txt', reply(j.id, 'Claude', 'Sorry I am late'))
    d.check()
    d.close(j.id, 'Claude')
    assert (j.folder / 'CONSOLIDATION.md').read_bytes() == done
    assert 'Arrived after the job closed' in (j.folder / 'STATUS.md').read_text()


def test_a_note_that_only_mentions_the_job_is_not_a_reply(root):
    d = open_desk(root)
    drop(root, seats='Claude')
    d.check()
    j = d.jobs()[0]
    (root / 'Claude Box/Outbox/progress.txt').write_text(f'I will look at {j.id} tomorrow.')
    r = d.check()
    assert not r['returned'] and not r['trouble']


def test_word_and_unreadable_replies(root):
    d = open_desk(root)
    drop(root, seats='GPT, Claude')
    d.check()
    j = d.jobs()[0]
    body = ''.join(f'<w:p><w:r><w:t>{x}</w:t></w:r></w:p>' for x in reply(j.id, 'GPT').splitlines())
    with zipfile.ZipFile(d.returns / 'r.docx', 'w') as z:
        z.writestr('word/document.xml', f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    (d.returns / f'{j.id} review - Claude.pdf').write_bytes(b'%PDF not really')
    d.check()
    j = d.jobs()[0]
    assert j.state('GPT')[0] == 'returned' and j.state('Claude')[0] == 'check'
    assert 'cannot be shown here' in d.close(j.id, 'Muse').read_text()


def test_refuses_what_should_not_travel(root):
    d = open_desk(root)
    drop(root, title='Key', prompt='use sk-ant-' + 'a' * 30)
    drop(root, title='Key in file', files={'notes.csv': b'ghp_' + b'b' * 36})
    drop(root, title='Private', extra='')
    drop(root, title='Nobody', seats='Gemini')
    drop(root, title='Lane', extra='Lane: Nowhere')
    (d.drop / 'song.docx').write_bytes(b'x')
    r = d.check()
    text = '\n'.join(r['trouble'])
    assert text.count('password or key') == 2 and '"Gemini" is not on the seat list' in text and 'no master box' in text and 'no prompt with this' in text
    assert len(r['new']) == 1
    j = d.jobs()[0]
    assert j.state('Perplexity') == ('blocked', 'This job was not marked OK for outside reviewers.')
    with pytest.raises(Refused):
        bad = root / 'OneDrive' / 'desk'
        bad.mkdir(parents=True)
        Desk(bad, 'Muse')


def test_plain_words_dropped_from_a_phone(root):
    d = open_desk(root)
    (d.drop / 'Check the two verses.txt').write_text('Which verse is stronger?')
    (d.drop / 'Another idea.md').write_text('Is this title good?')
    assert len(d.check()['new']) == 2
    assert d.jobs()[0].m['seats'] == ['GPT', 'Claude', 'Muse']


def test_waits_for_files_and_half_synced_drops(root):
    d = open_desk(root)
    f = drop(root, extra='Files: song.pdf')
    assert 'Waiting for song.pdf' in d.check()['trouble'][0]
    (f / 'song.pdf').write_bytes(b'here')
    assert Desk(d.folder, 'Muse').check()['new'] == [], 'a file that just changed is left to settle'
    assert len(d.check()['new']) == 1


def test_changed_prompt_or_occupied_box(root):
    d = open_desk(root)
    drop(root, seats='GPT')
    d.check()
    j = d.jobs()[0]
    sent = next((root / '07 Master Boxes/Master Hub/Inbox').iterdir())
    sent.unlink()
    d.check()
    assert sent.exists() and d.jobs()[0].of('sent again')
    (j.folder / 'PROMPT.txt').write_text('something else')
    assert 'was changed after the job started' in d.check()['trouble'][0]
    drop(root, title='Two', seats='Muse')
    shutil.rmtree(root / '03 Handoffs/Inbox')
    d.check()
    two = next(x for x in d.jobs() if x.m['title'] == 'Two')
    assert two.state('Muse')[0] == 'blocked' and len(two.of('blocked')) == 1
    d.check()
    assert len(d.job(two.id).of('blocked')) == 1
    (root / '03 Handoffs/Inbox').mkdir()
    d.check()
    assert d.job(two.id).state('Muse')[0] == 'delivered'


def test_late_retry_and_leaving_out(root, monkeypatch):
    d = open_desk(root)
    drop(root, seats='GPT, Claude', extra='Due: 1 hour')
    d.check()
    j = d.jobs()[0]
    assert j.stage() == 'WAITING'
    real = engine.now
    monkeypatch.setattr(engine, 'now', lambda: real() + timedelta(hours=2))
    d.check()
    assert d.jobs()[0].stage() == 'READY, SOME MISSING' and 'and it is late' in (j.folder / 'STATUS.md').read_text()
    d.retry(j.id, 'GPT')
    d.retry(j.id, 'GPT')
    with pytest.raises(Refused, match='tried three times'):
        d.retry(j.id, 'GPT')
    assert len({p.read_bytes() for p in (root / '07 Master Boxes/Master Hub/Inbox').iterdir()}) == 1
    d.leave_out(j.id, 'Claude', 'Out of credits today')
    (d.returns / 'x.txt').write_text(reply(j.id, 'GPT'))
    d.check()
    assert d.jobs()[0].stage() == 'READY'
    with pytest.raises(Refused, match='already answered'):
        d.retry(j.id, 'GPT')


def test_jason_is_asked_once_and_never_again(root):
    d = open_desk(root)
    drop(root, seats='GPT, Claude')
    drop(root, title='Second', seats='GPT')
    d.check()
    a, b = sorted(d.jobs(), key=lambda j: j.m['title'])
    (d.returns / '1.txt').write_text(reply(a.id, 'GPT', 'QUESTION FOR JASON: Should the song keep verse 2?'))
    (d.returns / '2.txt').write_text(reply(a.id, 'Claude', '**QUESTION FOR JASON:** Should the song keep verse 2'))
    (d.returns / '3.txt').write_text(reply(b.id, 'GPT', 'QUESTION FOR JASON: Should the song keep verse 3?'))
    d.check()
    q = d.questions(d.jobs())
    assert sorted(len(x['from']) for x in q) == [1, 2]
    d.decide('Should the song keep verse 2?', 'Yes', 'Jason in chat')
    d.check()
    assert [x['question'] for x in d.questions(d.jobs())] == ['Should the song keep verse 3?']
    d.decide('Should the song keep verse 2?', 'No, cut it', 'Jason changed his mind')
    d.check()
    page = (d.folder / 'QUESTIONS AND DECISIONS.md').read_text()
    assert 'No, cut it' in page and '**Yes**' not in page and len(d.decisions()) == 2


def test_status_never_claims_an_unproved_route(root, capsys):
    d = open_desk(root)
    assert main(['--desk', str(d.folder), '--by', 'Muse', 'seats']) == 0
    out = capsys.readouterr().out
    assert out.count('not proved') == len(d.seats) and 'box found' in out
    assert main(['--desk', str(d.folder), '--by', 'Muse', 'close', 'JOB-1', '--guide', 'GPT']) == 2


def test_one_check_at_a_time(root):
    d = open_desk(root)
    with d.alone():
        with pytest.raises(Refused, match='Another check'):
            open_desk(root).check()
    open_desk(root).check()


def test_folder_links_and_escapes(root):
    d = open_desk(root)
    (d.folder / 'seats.json').write_text(json.dumps([dict(name='Bad', route='box', inbox='../../elsewhere', outboxes=[])]))
    drop(root, seats='Bad')
    drop(root, title='Good one', seats='Bad')
    bad = open_desk(root)
    bad.check()
    assert all('inside the AI TESTS folder' in j.state('Bad')[1] for j in bad.jobs())
    if os.name != 'nt':
        (d.folder / 'seats.json').unlink()
        (d.drop / 'link.txt').symlink_to('/etc/hostname')
        drop(root, title='After', seats='GPT')
        now = open_desk(root)
        assert 'shortcut' in now.check()['trouble'][0]
        states = {j.m['title']: j.state(j.m['seats'][0]) for j in now.jobs()}
        assert states['After'][0] == 'delivered' and 'not on the seat list' in states['Good one'][1]


def test_same_words_same_job():
    base = ('A', 'x\ny', ['1', '2'], ['GPT', 'Muse'], False, 'Programming')
    assert packet.fingerprint('A ', 'x\r\ny ', ['2', '1'], ['Muse', 'GPT'], False, 'Programming') == packet.fingerprint(*base)
    for i, other in enumerate(['B', 'z', ['1'], ['GPT'], True, 'Master Hub']):
        assert packet.fingerprint(*[other if k == i else v for k, v in enumerate(base)]) != packet.fingerprint(*base)


def test_changed_material_or_filed_reply_is_never_passed_on(root):
    d = open_desk(root)
    drop(root, seats='GPT, Claude', files={'song.pdf': b'as dropped'})
    d.check()
    j = d.jobs()[0]
    (d.returns / 'a.txt').write_text(reply(j.id, 'GPT', 'The true words'))
    d.check()
    (j.folder / d.job(j.id).replies('GPT')[0]['file']).write_text(reply(j.id, 'GPT', 'Not what GPT said'))
    page = d.close(j.id, 'Muse').read_text()
    assert 'Not what GPT said' not in page and 'changed or removed after it was filed' in page
    drop(root, title='Next', seats='GPT', files={'song.pdf': b'as dropped'})
    d.check()
    two = next(x for x in d.jobs() if x.m['title'] == 'Next')
    (two.folder / 'Material/song.pdf').write_bytes(b'swapped')
    next(p for p in (root / '07 Master Boxes/Master Hub/Inbox').iterdir() if 'Next' in p.name).unlink()
    r = d.check()
    assert 'was changed after the job started' in r['trouble'][0]
    assert not [p for p in (root / '07 Master Boxes/Master Hub/Inbox').iterdir() if 'Next' in p.name]


def test_the_same_words_filed_for_two_reviewers(root):
    d = open_desk(root)
    drop(root, seats='Perplexity, Qwen')
    d.check()
    j = d.jobs()[0]
    text = f'Job: {j.id}\nNo name given.\nEND OF REVIEW {j.id}'
    tag = f'DESK-{j.code[:6].upper()} reply - '
    (d.returns / (tag + 'Perplexity.txt')).write_text(text)
    d.check()
    assert d.job(j.id).state('Perplexity')[0] == 'returned'
    (d.returns / (tag + 'Qwen.txt')).write_text(text)
    d.check()
    now = d.job(j.id)
    assert now.state('Perplexity')[0] == now.state('Qwen')[0] == 'check' and 'probably misfiled' in now.state('Qwen')[1]
    with pytest.raises(Refused, match='probably misfiled'):
        d.verify(j.id, 'Qwen', 'Looks fine to me')
    (d.returns / (tag + 'Qwen 2.txt')).write_text(reply(j.id, 'Qwen, 3.5 max', 'My own words'))
    d.check()
    assert len(d.job(j.id).replies('Qwen')) == 2


def test_a_person_checks_a_reply_and_a_new_one_undoes_it(root):
    d = open_desk(root)
    drop(root, seats='GPT')
    d.check()
    j = d.jobs()[0]
    with pytest.raises(Refused, match='not answered'):
        d.verify(j.id, 'GPT', 'Read all of it')
    (d.returns / '1.txt').write_text(reply(j.id, 'GPT, some-model-1'))
    d.check()
    assert d.job(j.id).state('GPT')[0] == 'returned', 'arriving is never the same as checked'
    d.verify(j.id, 'GPT', 'Read all of it, right job')
    d.check()
    assert d.job(j.id).state('GPT')[0] == 'verified' and 'says GPT, some-model-1' in (j.folder / 'STATUS.md').read_text()
    (d.returns / '2.txt').write_text(reply(j.id, 'GPT, some-model-2', 'Different'))
    d.check()
    assert d.job(j.id).state('GPT')[0] == 'returned'


def test_frozen_commits_are_part_of_the_job(root):
    d = open_desk(root)
    a, b = 'moonj74-glitch/demo ' + 'a' * 40, 'moonj74-glitch/demo ' + 'b' * 40
    drop(root, title='One', extra=f'Source: {a}')
    drop(root, title='Short', extra='Source: moonj74-glitch/demo abc1234')
    r = d.check()
    assert len(r['new']) == 1 and 'full 40-letter commit' in r['trouble'][0]
    assert a in (d.jobs()[0].folder / 'PROMPT.txt').read_text()
    (d.drop / 'One/Prompt.txt').write_text((d.drop / 'One/Prompt.txt').read_text().replace(a, b))
    assert len(d.check()['new']) == 1, 'a new commit is a new job'


def test_nothing_in_a_drop_can_choose_a_path(root):
    d = open_desk(root)
    drop(root, title='x', extra='Job: ../../escape', prompt='hello')
    drop(root, title='y', extra='Title: ../../../etc/passwd')
    d.check()
    inside = {p.resolve() for p in d.jobs_dir.rglob('*')}
    assert all(p.is_relative_to(d.jobs_dir) for p in inside)
    assert {p.name for p in root.iterdir()} == {'07 Master Boxes', 'Claude Box', '03 Handoffs', '01 Submissions', '09 Dispatch Desk'}


def test_a_retry_obeys_every_rule_a_first_send_does(root):
    """GPT's review of fb8eaae: a retry could send a changed prompt, and could get round the outside-reviewer rule."""
    d = open_desk(root)
    drop(root, seats='GPT, Perplexity', extra='', files={'song.pdf': b'as dropped'})
    d.check()
    j = d.jobs()[0]
    with pytest.raises(Refused, match='not marked OK for outside'):
        d.retry(j.id, 'Perplexity')
    (j.folder / 'Material/song.pdf').write_bytes(b'swapped')
    with pytest.raises(Refused, match='song.pdf in Material'):
        d.retry(j.id, 'GPT')
    (j.folder / 'Material/song.pdf').write_bytes(b'as dropped')
    (j.folder / 'PROMPT.txt').write_text('Altered')
    with pytest.raises(Refused, match='PROMPT.txt is missing or was changed'):
        d.retry(j.id, 'GPT')
    assert not d.job(j.id).of('retry') and len(list((root / '07 Master Boxes/Master Hub/Inbox').iterdir())) == 1
    with pytest.raises(Refused, match='PROMPT.txt'):
        d.close(j.id, 'Muse')


def test_the_same_prompt_for_other_reviewers_is_another_job(root):
    """GPT's review of fb8eaae: asking a different reviewer was treated as a repeat and quietly dropped."""
    d = open_desk(root)
    f = drop(root, seats='GPT', extra='')
    d.check()
    text = (f / 'Prompt.txt').read_text()
    for change in (('Reviewers: GPT', 'Reviewers: Claude'), ('Reviewers: GPT', 'Reviewers: GPT, Claude'), ('Date: 2026-12-20', 'Date: 2026-12-20\nLane: Programming'),
                   ('Date: 2026-12-20', 'Date: 2026-12-20\nOutside reviewers: yes')):
        (f / 'Prompt.txt').write_text(text.replace(*change))
        assert len(d.check()['new']) == 1, change
    (f / 'Prompt.txt').write_text(text.replace('Date: 2026-12-20', 'Due: 2 days'))
    assert not d.check()['new'], 'only the deadline differs, so it is the same job'


def test_an_edited_job_record_cannot_send_work_anywhere(root):
    """GPT's review of 3c0d321: adding a reviewer to manifest.json sent them the prompt, and changing the prompt together
    with its hash let the new words go out."""
    d = open_desk(root)
    drop(root, seats='GPT', extra='')
    d.check()
    j = d.jobs()[0]
    f, good, prompt = j.folder / 'manifest.json', (j.folder / 'manifest.json').read_bytes(), (j.folder / 'PROMPT.txt').read_bytes()
    boxes = lambda: sorted(p.name for b in BOXES for p in (root / b / 'Inbox').iterdir())
    before = boxes()

    def stopped(why):
        r = d.check()
        assert why in '\n'.join(r['trouble']) and boxes() == before
        assert 'STOPPED' in (j.folder / 'STATUS.md').read_text()
        for act in (lambda: d.retry(j.id, 'GPT'), lambda: d.close(j.id, 'Muse')):
            with pytest.raises(Refused):
                act()
    m = json.loads(good)
    f.write_text(json.dumps({**m, 'seats': ['GPT', 'Claude']}))
    stopped('not the one this job started with')
    f.write_text(json.dumps({**m, 'outside': True}))
    stopped('not the one this job started with')
    (j.folder / 'PROMPT.txt').write_text('Other words')
    f.write_text(json.dumps({**m, 'packet_sha256': packet.sha(b'Other words')}))
    stopped('not the one this job started with')
    f.write_bytes(good)
    stopped('PROMPT.txt')
    (j.folder / 'PROMPT.txt').write_bytes(prompt)
    f.unlink()
    assert 'manifest.json is missing' in '\n'.join(d.check()['trouble'])
    f.write_bytes(good)
    (d.returns / 'a.txt').write_text(reply(j.id, 'GPT'))
    assert d.check() == {'new': [], 'returned': [f'{j.id}: GPT'], 'trouble': []}, 'putting the original back is enough'


def test_a_bad_job_does_not_stop_the_good_ones(root):
    d = open_desk(root)
    drop(root, seats='GPT')
    d.check()
    (d.jobs()[0].folder / 'manifest.json').write_text('{"job": "JOB-20261220-000000"}')
    drop(root, title='Good', seats='GPT')
    assert len(d.check()['new']) == 1


def test_windows_line_endings(root):
    """GPT's Windows run of 3c0d321: questions kept a stray character, and our own prompt came back as a reply."""
    d = open_desk(root)
    drop(root, seats='GPT')
    d.check()
    j = d.jobs()[0]
    crlf = lambda t: t.replace('\n', '\r\n').encode()
    (d.returns / 'echo.txt').write_bytes(crlf((j.folder / 'PROMPT.txt').read_text()))
    raw = crlf(reply(j.id, 'GPT, model 5', 'QUESTION FOR JASON: Keep verse 2?'))
    (d.returns / 'a.txt').write_bytes(raw)
    r = d.check()
    assert not r['trouble'] and len(r['returned']) == 1
    got = d.job(j.id).replies('GPT')[0]
    assert got['questions'] == ['Keep verse 2?'] and got['says'] == 'GPT, model 5' and got['shape'] == 'whole'
    assert (j.folder / got['file']).read_bytes() == raw


# ---------- a reply that names no job

ANSWER = 'Reviewer: Claude, opus 5.5\n\nPRIVATE WORDS about the bridge.\n'


def listed(r):
    return [t for t in r['trouble'] if 'does not say which job' in t]


@pytest.mark.parametrize('name, body', [('answer.txt', ANSWER), ('answer.md', 'Fine.\n**END OF REVIEW**\n'), ('Review - Claude.pdf', '%PDF not really')])
def test_a_reply_that_names_no_job_is_pointed_out_and_never_filed(root, name, body):
    d = open_desk(root)
    drop(root)
    drop(root, title='Second song')
    d.check()
    f = root / 'Claude Box/Outbox' / name
    f.write_text(body)
    before = [snap(j.folder) for j in d.jobs()]
    r = d.check()
    assert len(listed(r)) == 1 and listed(r)[0].startswith(f'Claude Box/Outbox/{name}: ') and not r['returned']
    assert f.read_text() == body and all(j.state('Claude')[0] == 'delivered' for j in d.jobs())
    assert [snap(j.folder) for j in d.jobs()] == before, 'the log, status and prompt of every job stay as they were'
    everything = json.dumps(r) + ''.join(p.read_text() for p in d.folder.rglob('*') if p.is_file() and p.suffix in ('.md', '.json'))
    assert 'PRIVATE WORDS' not in everything
    assert not any(j.id in listed(r)[0] for j in d.jobs()), 'no guess at the job'
    # Checking again, or a second copy of the same bytes, does not add another line.
    (root / 'Claude Box/Outbox' / ('copy ' + name)).write_text(body)
    for _ in range(3):
        r = d.check()
        assert len(listed(r)) == 1
        assert (d.folder / 'DESK STATUS.md').read_text().count('does not say which job') == 1
    assert f'Claude Box/Outbox/{name}' in listed(r)[0] and f'Claude Box/Outbox/copy {name}' in listed(r)[0]


def test_every_seat_is_its_own_reviewer():
    # Jason, 2026-12-21: Vibe Computer Code, Vibe Code (mistral-large-4-0) and Vibe Chat are never merged,
    # and Claude Duet is never counted as Claude. A name that could be several seats names nobody.
    from dispatch_desk import seats as seatlist
    s = seatlist.DEFAULT
    who = lambda text: (seatlist.find(s, text) or {}).get('name')
    assert who('Vibe Computer Code') == 'Vibe Computer Code'
    assert who('Vibe Code (mistral-large-4-0)') == 'Vibe Code'
    assert who('Vibe Chat (GLM 5.3)') == 'Vibe Chat'
    assert who('Claude Duet (claude-opus-5-5)') == 'Claude Duet'
    assert who('Claude, opus 5.5') == 'Claude'
    assert who('Claude Code, cloud seat') == 'Claude Code'
    for unclear in ('Vibe', 'Mistral Vibe', 'Mistral'):
        assert who(unclear) is None, unclear


def test_a_reply_without_a_job_in_a_shared_folder_is_not_guessed(root):
    d = open_desk(root)
    drop(root)
    d.check()
    (root / '01 Submissions/Claude/answer.txt').write_text(ANSWER)
    r = d.check()
    assert not r['returned'] and all(j.state('Claude')[0] == 'delivered' for j in d.jobs())


def test_a_named_copy_is_counted_and_ends_the_notice(root):
    d = open_desk(root)
    drop(root)
    d.check()
    (root / 'Claude Box/Outbox/answer.txt').write_text(ANSWER)
    assert listed(d.check())
    j = d.jobs()[0]
    shutil.copy(root / 'Claude Box/Outbox/answer.txt', d.returns / f'{j.id} reply - Claude.txt')
    r = d.check()
    assert r['returned'] == [f'{j.id}: Claude'] and not listed(r)
    assert not listed(d.check()) and d.jobs()[0].state('Claude')[0] == 'partial', 'it still has no ending line, and says so'


def test_only_a_reply_that_is_wanted_from_the_one_who_uses_the_folder(root):
    d = open_desk(root)
    old = root / 'Claude Box/Outbox/old review.txt'
    old.write_text(ANSWER)
    os.utime(old, (1_700_000_000, 1_700_000_000))
    drop(root, seats='GPT, Claude', extra='Lane: Programming')
    d.check()
    j = d.jobs()[0]
    (root / 'Claude Box/Outbox/note.txt').write_text('I am reading it now.')
    (root / 'Claude Box/Outbox/RECEIPT Claude.txt').write_text('Reviewer: Claude\nStarted.')
    (root / 'Claude Box/Outbox/elsewhere.txt').write_text(reply('JOB-20261220-ABCDEF', 'Claude'))
    (root / '03 Handoffs/Outbox/muse.txt').write_text('Reviewer: Muse\nNot asked.')
    # Vibe and Claude Code also use this one, though only GPT was asked.
    (root / '07 Master Boxes/Programming/Outbox/answer.txt').write_text('Reviewer: GPT\nShared box.')
    assert not listed(d.check())
    (d.returns / 'claude.txt').write_text(reply(j.id, 'Claude'))
    d.check()
    (root / 'Claude Box/Outbox/spare.txt').write_text(ANSWER)
    assert not listed(d.check()), 'the whole reply is already in'


def test_a_closed_job_waits_for_nobody(root):
    d = open_desk(root)
    drop(root)
    d.check()
    (root / 'Claude Box/Outbox/answer.txt').write_text(ANSWER)
    assert listed(d.check())
    d.close(d.jobs()[0].id, 'GPT')
    assert not listed(d.check())


def test_a_reply_in_a_jobs_own_reviewer_folder(root):
    d = open_desk(root)
    drop(root)
    drop(root, title='Second song')
    d.check()
    one, two = d.jobs()
    (one.folder / 'GPT').mkdir()
    (one.folder / 'GPT/answer.txt').write_text('Reviewer: GPT\nNo job here.')
    assert len(listed(d.check())) == 1
    (d.returns / 'gpt.txt').write_text(reply(one.id, 'GPT'))
    d.check()
    assert not listed(d.check()), 'the other job still waiting for GPT has nothing to do with this folder'


@pytest.mark.parametrize('stray', ['[]', '"x"', '{"at": 5, "what": "claimed", "by": "Muse"}',
                                   '{"at": "20260101T000000000000Z", "what": "takeover", "by": "Muse"}',
                                   '{"at": "not a time", "what": "claimed", "by": "Muse"}'])
def test_a_stray_log_file_stops_only_its_own_job(root, stray):
    """A valid-JSON file in a job's log that is not a desk entry used to stop the whole check with a Python error."""
    d = open_desk(root)
    drop(root)
    drop(root, title='Second job', prompt='Check the verse.')
    d.check()
    bad, good = d.jobs()
    (bad.folder / 'log' / 'zz-stray.json').write_text(stray, encoding='utf-8')
    r = d.check()
    assert any(bad.id in t and 'not a desk log entry' in t for t in r['trouble'])
    assert [j.id for j in d.jobs()] == [good.id]
    assert main(['--desk', str(d.folder), '--by', 'Muse', 'check']) == 1


def test_a_log_entry_cannot_pull_a_file_from_outside_the_job_into_the_holder(root):
    outside = root.parent / (root.name + '-outside.txt')
    outside.write_text('TEXT FROM OUTSIDE THE DESK')
    d = open_desk(root)
    drop(root, seats='GPT')
    d.check()
    j = d.jobs()[0]
    entry = {'at': '29990101T000000000000Z', 'what': 'returned', 'by': 'Muse', 'seat': 'GPT', 'sha256': packet.sha(outside.read_bytes()),
             'file': Path('..', '..', '..', '..', outside.name).as_posix(), 'found': 'a.txt', 'shape': 'whole', 'why': '',
             'words': 5, 'questions': [], 'late': False}
    (j.folder / 'log' / '29990101T000000000000Z-returned-x.json').write_text(json.dumps(entry))
    with pytest.raises(Refused):
        d.close(j.id, 'GPT')
    assert not (j.folder / 'CONSOLIDATION.md').exists()
    assert any('points outside the job folder' in t for t in d.check()['trouble'])


# ---------- Round 5 high findings DD-3 and DD-4 (Claude Code PC seat), repaired 2026-12-23 by Claude Duet

def test_dd3_a_whole_reply_for_a_job_about_receipts_is_a_reply(root):
    d = open_desk(root)
    drop(root, title='Receipt scanner', seats='GPT, Claude')
    d.check()
    j = d.jobs()[0]
    (d.returns / f'{j.id} - Receipt scanner reply - GPT.txt').write_text(reply(j.id, 'GPT', 'The scanner reads totals well.'))
    (d.returns / f'RECEIPT {j.id} - Receipt scanner - Claude.txt').write_text(reply(j.id, 'Claude', 'Filed whole under a RECEIPT name.'))
    got = d.check()['returned']
    now = d.jobs()[0]
    assert now.state('GPT')[0] == 'returned', 'a whole reply whose job is about receipts was taken for a receipt'
    assert now.state('Claude')[0] == 'returned', 'a whole reply with the ending line is a reply, whatever its name'
    assert len(got) == 2
    # A real receipt is still only a receipt.
    drop(root, title='Other song', seats='GPT')
    d.check()
    k = [x for x in d.jobs() if x.id != j.id][0]
    (d.returns / f'RECEIPT {k.id} GPT.txt').write_text(f'Job: {k.id}\nReviewer: GPT\nStarted.')
    d.check()
    assert [x for x in d.jobs() if x.id == k.id][0].state('GPT')[0] == 'picked up'


def test_dd3_an_unnamed_reply_with_receipt_in_its_name_is_still_pointed_out(root):
    d = open_desk(root)
    drop(root, title='Receipt scanner', seats='Claude')
    d.check()
    (root / 'Claude Box/Outbox/Receipt scanner review - Claude.txt').write_text('Reviewer: Claude\nIt works.\nEND OF REVIEW\n')
    text = '\n'.join(d.check()['trouble'])
    assert 'Receipt scanner review - Claude.txt' in text and 'does not say which job' in text


def test_dd4_closing_waits_for_a_reply_that_is_still_landing(root):
    d = open_desk(root)
    drop(root, seats='GPT, Claude')
    d.check()
    j = d.jobs()[0]
    (d.returns / 'gpt.txt').write_text(reply(j.id, 'GPT'))
    d.check()
    slow = Desk(root / '09 Dispatch Desk', 'Muse', settle=20)
    late = d.returns / 'claude.txt'
    late.write_text(reply(j.id, 'Claude', 'Just landed.'))  # written a moment ago
    with pytest.raises(Refused, match='still arriving'):
        slow.close(j.id, 'GPT')
    assert not slow.jobs()[0].closed, 'nothing may be closed while a reply is landing'
    old = late.stat().st_mtime - 30
    os.utime(late, (old, old))  # it has sat still now
    holder = slow.close(j.id, 'GPT').read_text()
    assert 'Just landed.' in holder and 'Claude: not received' not in holder


def test_dd4_a_landing_file_for_another_job_or_a_plain_note_does_not_block(root):
    d = open_desk(root)
    drop(root, seats='GPT')
    d.check()
    j = d.jobs()[0]
    (d.returns / 'gpt.txt').write_text(reply(j.id, 'GPT'))
    d.check()
    slow = Desk(root / '09 Dispatch Desk', 'Muse', settle=20)
    (d.returns / 'other.txt').write_text(reply('JOB-20261220-ABCDEF', 'GPT'))
    (root / '07 Master Boxes/Master Hub/Outbox/note.txt').write_text('Lunch at noon.')
    assert slow.close(j.id, 'GPT').exists()
    assert slow.jobs()[0].closed


# ---------- Round 5 mediums DD-5, DD-6, DD-9 (Claude Code PC seat), repaired 2026-12-23 by Claude Duet

def test_dd5_a_question_about_another_verse_is_not_hidden_as_answered(root):
    d = open_desk(root)
    drop(root, seats='GPT, Claude')
    d.check()
    j = d.jobs()[0]
    d.decide('Should the second verse keep the line about the river?', 'Yes', 'Jason in chat')
    (d.returns / '1.txt').write_text(reply(j.id, 'GPT', 'QUESTION FOR JASON: Should the third verse keep the line about the river?'))
    (d.returns / '2.txt').write_text(reply(j.id, 'Claude', 'QUESTION FOR JASON: Should the second verse keep the line about the rivers?'))
    d.check()
    asked = [q['question'] for q in d.questions(d.jobs())]
    assert 'Should the third verse keep the line about the river?' in asked, 'a different verse was hidden as answered'
    page = (d.folder / 'QUESTIONS AND DECISIONS.md').read_text()
    assert 'Maybe answered already' in page


def test_dd6_a_loose_prompt_that_made_a_job_is_never_sent_again_with_a_new_file(root):
    d = open_desk(root)
    p = d.drop / 'Prompt.txt'
    p.write_text('Title: Old one\nReviewers: GPT\nDate: 2026-12-20\n--- PROMPT ---\nCheck the chorus.\n', encoding='utf-8')
    assert len(d.check()['new']) == 1
    (d.drop / 'new song.pdf').write_bytes(b'a new file for some other job')
    r = d.check()
    assert not r['new'], 'the old prompt was sent again with the new file'
    assert any('already made a job' in t for t in r['trouble'])
    assert len(d.jobs()) == 1


def test_dd9_a_folder_still_arriving_waits_until_its_list_stops_changing(root):
    drop(root, title='Syncing', seats='GPT', files={'one.pdf': b'first file'})
    slow = Desk(root / '09 Dispatch Desk', 'Muse', settle=20)
    folder = slow.drop / 'Syncing'
    old = folder.stat().st_mtime - 3600
    for f in folder.iterdir():
        os.utime(f, (old, old))  # Dropbox keeps each file's own time, so every file looks settled
    assert not slow.check()['new'], 'a folder seen for the first time must not start at once'
    (folder / 'two.pdf').write_bytes(b'second file, still arriving')
    os.utime(folder / 'two.pdf', (old, old))
    assert not slow.check()['new'], 'the list changed, so it waits again'
    w = json.loads((slow.folder / '.drop-watch.json').read_text())
    w['lists']['Syncing']['since'] -= 30  # the list has now stood still for the settle time
    (slow.folder / '.drop-watch.json').write_text(json.dumps(w))
    assert len(slow.check()['new']) == 1
    j = slow.jobs()[0]
    assert sorted(f['name'] for f in j.m['files']) == ['one.pdf', 'two.pdf']


def test_dd7_the_prompt_says_where_the_files_are(root):
    d = open_desk(root)
    drop(root, seats='GPT', files={'song.pdf': b'pretend score'})
    d.check()
    j = d.jobs()[0]
    sent = next((root / '07 Master Boxes/Master Hub/Inbox').iterdir()).read_text()
    assert f'09 Dispatch Desk/02 Jobs, in the folder whose name starts with {j.id}, inside Material' in sent
    hits = [p for p in (root / '09 Dispatch Desk' / '02 Jobs').iterdir() if p.name.startswith(j.id)]
    assert len(hits) == 1 and (hits[0] / 'Material' / 'song.pdf').read_bytes() == b'pretend score'


def test_dd11_closing_one_job_never_calls_another_jobs_reply_unmatched(root):
    d = open_desk(root)
    drop(root, title='Job A', seats='GPT')
    drop(root, title='Job B', seats='GPT')
    d.check()
    a, b = sorted(d.jobs(), key=lambda j: j.m['title'])
    (d.returns / 'a.txt').write_text(reply(a.id, 'GPT'))
    (d.returns / 'b.txt').write_text(reply(b.id, 'GPT'))
    d.close(a.id, 'GPT')
    assert not any('no job matches' in t for t in d.trouble), d.trouble
    assert d.job(b.id).state('GPT')[0] == 'returned'


def test_dd10_a_reply_signed_by_another_seat_than_its_folder_is_flagged(root):
    d = open_desk(root)
    drop(root, seats='Claude, Claude Code')
    d.check()
    j = d.jobs()[0]
    (j.folder / 'Claude Code').mkdir(exist_ok=True)
    (j.folder / 'Claude Code' / 'answer.txt').write_text(reply(j.id, 'Claude'))  # Claude Code signed it "Claude"
    d.check()
    r = d.jobs()[0].replies('Claude')
    assert r and r[0]['shape'] == 'look' and 'found in the folder Claude Code uses' in r[0]['why'], r


def test_questions_that_are_only_alike_are_both_shown_and_no_decision_hides_another(root):
    d = open_desk(root)
    drop(root, seats='GPT, Claude, Muse')
    d.check()
    j = d.jobs()[0]
    red, blue = (f'Should we use the {c} cover for the first book?' for c in ('red', 'blue'))
    (d.returns / '1.txt').write_text(reply(j.id, 'GPT', f'QUESTION FOR JASON: {red}'))
    (d.returns / '2.txt').write_text(reply(j.id, 'Claude', f'QUESTION FOR JASON: {blue}'))
    (d.returns / '3.txt').write_text(reply(j.id, 'Muse', f'QUESTION FOR JASON: {red.upper()}'))
    d.check()
    asked = {q['question'].casefold(): len(q['from']) for q in d.questions(d.jobs())}
    assert asked == {red.casefold(): 2, blue.casefold(): 1}
    page = (d.folder / 'QUESTIONS AND DECISIONS.md').read_text()
    assert 'Much like number 1' in page
    d.decide(red, 'No', 'Jason in chat')
    d.decide(blue, 'Yes', 'Jason in chat')
    d.check()
    decided = (d.folder / 'QUESTIONS AND DECISIONS.md').read_text().split('## Decided')[1].casefold()
    assert red.casefold() in decided and blue.casefold() in decided
