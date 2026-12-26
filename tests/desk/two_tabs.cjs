// DD-1 and DD-2 (Round 5): two tabs of the phone page sharing one copy of the jobs. Made-up jobs only.
// node tests/desk/two_tabs.cjs [path to desk.js]   (no browser needed)
// The tab-merge rule is tested directly. On a desk.js from before the repair, the rule is taken from inside the page.
const fs = require('fs'), path = require('path');
const file = path.resolve(process.argv[2] || path.join(__dirname, '../../desk-page/desk.js'));
const src = fs.readFileSync(file, 'utf8');
let merge = require(file).mergeJobs;
if (!merge) { const m = src.match(/const merge = (\(mine, theirs\) => \{[\s\S]*?\n {2}\};)/); merge = eval(m[1]); console.log('(older page: using its inner merge)'); }
let bad = 0;
const ok = (c, t) => { if (!c) bad++; console.log((c ? 'PASS  ' : 'FAIL  ') + t); };
const job = (id, made, replies = {}) => ({ job: id, code: id.slice(-6).toLowerCase(), title: id, seats: ['Qwen'], text: 'x', made, sent: false, replies });

// DD-2: tab 1 saved an older reply; tab 2 replaced it; tab 1 then saves (Send marks it shared). The newer reply must stay.
const old = { text: 'old reply', shape: 'whole', sent: false, at: 1000 }, newer = { text: 'newer reply', shape: 'whole', sent: false, at: 2000 };
const stored = [job('JOB-20261220-AAAAAA', 1, { Qwen: newer })];            // what tab 2 wrote
const tab1 = [job('JOB-20261220-AAAAAA', 1, { Qwen: { ...old, sent: true } })]; // tab 1's stale copy
ok(merge(tab1, stored)[0].replies.Qwen.text === 'newer reply', 'DD-2: an older tab never puts back a reply that was replaced');
ok(merge(stored, tab1)[0].replies.Qwen.text === 'newer reply', 'DD-2: the newer reply wins whichever tab merges');

// The same reply shared in one tab stays shared.
const a = [job('JOB-20261220-BBBBBB', 2, { Qwen: { ...newer, sent: true } })], b = [job('JOB-20261220-BBBBBB', 2, { Qwen: { ...newer } })];
ok(merge(b, a)[0].replies.Qwen.sent === true, 'The same reply, shared in the other tab, stays marked shared');

// DD-1: tab 2 adds a job while tab 1 holds a half-typed reply. Merging keeps both jobs and tab 1's reply.
const one = [job('JOB-20261220-CCCCCC', 3, { Qwen: { text: 'typed in tab 1', shape: 'whole', sent: false, at: 3000 } })];
const two = [job('JOB-20261220-CCCCCC', 3), job('JOB-20261220-DDDDDD', 4)];
const m = merge(one, two);
ok(m.length === 2 && m.find((j) => j.job.endsWith('CCCCCC')).replies.Qwen.text === 'typed in tab 1', 'DD-1: a new job in another tab keeps this tab\'s reply');

// DD-1, the page itself: every button finds its job by ID at the moment it is pressed.
ok(/const cur = live\(j\.job\)/.test(src) && !/j\.replies\[n\] = \{/.test(src), 'DD-1: Save this reply acts on the job as it is now, not on the drawn copy');
ok(/at: Date\.now\(\)/.test(src), 'DD-2: each saved reply carries the time it was saved');

// Old replies with no time: this tab's copy wins, as before.
const x = [job('JOB-20261220-EEEEEE', 5, { Qwen: { text: 'mine', shape: 'whole', sent: false } })], y = [job('JOB-20261220-EEEEEE', 5, { Qwen: { text: 'theirs', shape: 'whole', sent: false } })];
ok(merge(x, y)[0].replies.Qwen.text === 'mine', 'Replies from before this change behave as before');
// DD-8: after a reload, making the same job again gives the files back instead of going round in a circle.
ok(/picked\.set\(old\.job, old\.files\.map/.test(src), 'DD-8: the same job made again after a reload takes the files back');
console.log(bad ? `FAILED ${bad}` : 'ALL PASSED'); process.exit(bad ? 1 : 0);
