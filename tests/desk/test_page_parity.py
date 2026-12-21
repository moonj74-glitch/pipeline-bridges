"""The phone page and the desk must agree exactly about what a job is."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from dispatch_desk import packet
from dispatch_desk.desk import safe_name

PAGE = Path(__file__).resolve().parents[2] / 'desk-page' / 'desk.js'
CASES = [
    ('Moon song', 'Check the chorus.\r\n\r\nThen stop.  ', []),
    (' Caf\u0065\u0301 \u201cquoted\u201d ', '\ufeffTabs\tand\u00a0spaces\u2003here \U0001f319\n', ['b.pdf', 'A (1).docx', 'c.txt']),
    ('x', 'one\x1ctwo\u2028three', ['z.wav']),
]


@pytest.mark.skipif(not shutil.which('node'), reason='needs Node.js')
@pytest.mark.parametrize('title,prompt,names', CASES)
def test_page_and_desk_agree(title, prompt, names):
    files = [{'name': n, 'sha256': packet.sha(n.encode()), 'size': len(n)} for n in names]
    js = "const d=require(process.argv[1]);let s='';process.stdin.on('data',c=>s+=c).on('end',async()=>{const i=JSON.parse(s);const p=await d.packet(i);" \
         "console.log(JSON.stringify({p,drop:d.dropText({...p,date:i.date,lane:'Programming',seats:['GPT','Qwen'],outside:true,due:'4',files:i.files}),names:i.raw.map(d.cleanName)}))})"
    raw = ['My song: take #2?.WAV', '..odd  name..md', 'na\u00efve_\u6b4c.txt', 'x' * 130 + '.pdf']
    out = json.loads(subprocess.run(['node', '-e', js, str(PAGE)], input=json.dumps(dict(title=title, prompt=prompt, files=files, date='20261220', raw=raw, seats=['Qwen', 'GPT'], outside=True, lane='Programming')),
                                    capture_output=True, text=True, check=True, encoding='utf-8').stdout)
    t, p = packet.tidy(title), packet.tidy(prompt)
    code = packet.fingerprint(title, prompt, [f['sha256'] for f in files], ['GPT', 'Qwen'], True, 'Programming')
    job = f'JOB-20261220-{code[:6].upper()}'
    assert out['p']['code'] == code and out['p']['job'] == job
    assert out['p']['text'] == packet.compose(job, code, t, p, sorted(files, key=lambda f: f['name'].casefold()))
    d = packet.read_drop(out['drop'], 'file')
    assert (d['title'], d['prompt'], d['reviewers'], d['outside'], d['due_hours'], d['lane'], d['job']) == (t, p, ['GPT', 'Qwen'], True, 4, 'Programming', job)
    assert out['names'] == [safe_name(Path(n).stem, 100) + Path(n).suffix.lower() for n in raw]


def test_page_offers_exactly_the_desks_seats():
    # A reviewer ticked on the phone must be one the desk knows, and every desk seat can be picked on the phone.
    import re
    from dispatch_desk import seats as seatlist
    block = PAGE.read_text(encoding='utf-8').split('const SEATS = [', 1)[1].split('];', 1)[0]
    on_page = re.findall(r"name: '([^']+)'", block)
    assert sorted(on_page) == sorted(s['name'] for s in seatlist.DEFAULT)
