'use strict';
/* The phone side of the Dispatch Desk. packet() must give exactly what dispatch_desk/packet.py gives;
   tests/desk/test_page_parity.py checks that. Nothing here uses the internet: it copies, opens a site you tap, or shares a file. */
const RULE = '--- PROMPT ---';
const SEATS = [
  { name: 'GPT', box: true, on: true }, { name: 'Claude', box: true, on: true }, { name: 'Muse', box: true, on: true },
  { name: 'Claude Duet', box: true }, { name: 'Claude Code', box: true }, { name: 'Vibe Code', box: true }, { name: 'Vibe Computer Code', box: true },
  { name: 'Vibe Chat', url: '' }, { name: 'Perplexity', url: 'https://www.perplexity.ai/' }, { name: 'Z.ai', url: 'https://chat.z.ai/' },
  { name: 'Meta AI', url: 'https://www.meta.ai/' }, { name: 'Qwen', url: 'https://chat.qwen.ai/' }];
const SECRET = /(?:^|[^A-Za-z0-9])sk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}|AKIA[0-9A-Z]{16}|xox[abprs]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----/;
// Python's str.strip() and str.split() use this exact set of spaces.
const WS = '\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000';
const strip = (s) => s.replace(new RegExp(`^[${WS}]+|[${WS}]+$`, 'g'), '');
const tidy = (s) => strip(s.replace(/\ufeff/g, '').replace(/\r\n?/g, '\n').normalize('NFC'));
const hex = async (data) => [...new Uint8Array(await crypto.subtle.digest('SHA-256', data))].map((b) => b.toString(16).padStart(2, '0')).join('');
const wordCount = (s) => s.split(new RegExp(`[${WS}]+`)).filter(Boolean).length;
const cleanName = (name) => {
  const dot = name.lastIndexOf('.'), stem = dot > 0 ? name.slice(0, dot) : name, ext = dot > 0 ? name.slice(dot).toLowerCase() : '';
  const s = stem.replace(/[^\p{L}\p{N}_ .()-]+/gu, ' ').replace(/\s+/g, ' ').replace(/^[ .]+|[ .]+$/g, '');
  return ([...s].slice(0, 100).join('').replace(/^[ .]+|[ .]+$/g, '') || 'Untitled') + ext;
};
const byName = (a, b) => { const x = a.name.toLowerCase(), y = b.name.toLowerCase(); return x < y ? -1 : x > y ? 1 : 0; };

async function packet({ title, prompt, files, date, seats, outside, lane }) {
  title = tidy(title); prompt = tidy(prompt);
  const code = await hex(new TextEncoder().encode(['desk2', title, prompt, ...files.map((f) => f.sha256).sort(), 'to', ...[...seats].sort(), `outside ${outside ? 'yes' : 'no'}`, `lane ${lane}`].join('\n')));
  const job = `JOB-${date}-${code.slice(0, 6).toUpperCase()}`;
  const material = ([...files].sort(byName).map((f) => `- ${f.name} (${f.size} bytes, check ${f.sha256.slice(0, 12)})`).join('\n') || '- None. The prompt is the whole job.')
    + (files.length ? `\nIn Dropbox they are in AI TESTS/09 Dispatch Desk/02 Jobs, in the folder whose name starts with ${job}, inside Material.` : ''); // DD-7
  const text = `DISPATCH DESK JOB ${job}
Title: ${title}
Prompt check: ${code.slice(0, 12)} / ${wordCount(prompt)} words

Every reviewer gets this same text. Work alone. Do not look at other reviewers' answers for this job.

MATERIAL
${material}
If any of it did not reach you, say which, and review only what you have.

THE JOB
${prompt}

HOW TO ANSWER
Start your answer with these two lines, filled in:
Job: ${job}
Reviewer: your AI name, then the exact model if you know it
Say plainly what you did not check. Do not claim a test you did not run.
If Jason has to decide something, put it on its own line that starts with QUESTION FOR JASON:
End your answer with this line, so we can tell nothing was cut off:
END OF REVIEW ${job}
If you can write to Dropbox, save the answer as one text file in your usual Outbox or in the Dispatch Desk folder 03 Returns, with ${job} in the file name. Otherwise answer here in one message.
`;
  return { job, code, title, prompt, text };
}
const dropText = (d) => ['DISPATCH DESK DROP 1', `Job: ${d.job}`, `Title: ${d.title}`, `Date: ${d.date}`, `Lane: ${d.lane}`, `Reviewers: ${d.seats.join(', ')}`,
  `Outside reviewers: ${d.outside ? 'yes' : 'no'}`, `Due: ${d.due} hours`, `Files: ${d.files.map((f) => f.name).join(' | ')}`, RULE, d.prompt, ''].join('\n');

/* A reply is whole when the ending line is among its last few lines. */
function look(job, text) {
  const lines = text.split('\n').filter((l) => l.trim());
  const other = (text.match(/JOB-\d{8}-[0-9A-F]{6}/g) || []).filter((c) => c.slice(-6) !== job.slice(-6));
  if (!lines.length) return ['bad', 'There is nothing to save yet.'];
  if (/^DISPATCH DESK JOB /.test(lines[0])) return ['bad', 'That is the prompt, not the reply. Copy their answer and try again.'];
  if (other.length && !text.includes(job.slice(-6))) return ['bad', `That reply belongs to a different job (${other[0]}).`];
  if (!lines.slice(-4).join('\n').toUpperCase().includes(`END OF REVIEW ${job}`)) return ['cut', 'The ending line is missing, so it may be cut off. Saved as it is.'];
  return ['whole', 'Saved. The whole reply is here.'];
}

/* Two tabs may each hold a copy of the jobs. A job is the same job by its ID. For each reviewer the newest reply
   written wins, whichever tab holds it, so an older tab can never put back a reply that was replaced (DD-2, Round 5).
   Replies saved before this change have no time; between two such replies this tab's copy wins, as before. */
function mergeJobs(mine, theirs) {
  const out = new Map(theirs.map((j) => [j.job, j]));
  for (const j of mine) {
    const t = out.get(j.job);
    if (!t) { out.set(j.job, j); continue; }
    const replies = { ...(t.replies || {}) };
    for (const [n, r] of Object.entries(j.replies || {})) {
      const o = replies[n];
      if (!o) replies[n] = r;
      else if (o.text === r.text) replies[n] = { ...((r.at || 0) >= (o.at || 0) ? r : o), sent: !!(o.sent || r.sent) };
      else replies[n] = (r.at || 0) >= (o.at || 0) ? r : o;
    }
    out.set(j.job, { ...t, ...j, sent: !!(t.sent || j.sent), replies });
  }
  return [...out.values()].sort((a, b) => b.made - a.made);
}

if (typeof document !== 'undefined') (() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids.filter((k) => k != null)); return e; };
  let sayTimer; const say = (t) => { $('say').textContent = t; clearTimeout(sayTimer); sayTimer = setTimeout(() => { $('say').textContent = ''; }, 9000); };
  const KEY = 'dispatch-desk-jobs';
  const GONE = 'dispatch-desk-removed'; // jobs taken off this phone, so no other open tab brings them back
  let jobs = [], kept = true; const picked = new Map(); // files stay in memory only
  const read = () => { try { const v = JSON.parse(localStorage.getItem(KEY) || '[]'); return Array.isArray(v) ? v.filter((j) => j && j.job && j.text && Array.isArray(j.seats)) : []; } catch { return []; } };
  const readGone = () => { try { return new Set(JSON.parse(localStorage.getItem(GONE) || '[]')); } catch { return new Set(); } };
  const saveGone = () => { try { localStorage.setItem(GONE, JSON.stringify([...dropped].slice(-200))); } catch { /* this tab still remembers */ } };
  const fresh = () => merge(jobs, read()).filter((j) => !dropped.has(j.job));
  const merge = mergeJobs; // another tab may have added a job or a reply
  // DD-1: a button acts on the job as it is NOW, found by its ID, never on the copy that was drawn. Another tab can
  // replace every copy (a new job, a new reply) while this page waits with a half-typed reply.
  const live = (id) => { jobs = fresh(); return jobs.find((x) => x.job === id); };
  let dropped = readGone();
  const save = () => {
    jobs = fresh();
    try { localStorage.setItem(KEY, JSON.stringify(jobs)); kept = true; } catch { kept = false; say('This phone could not keep a copy. Share it to Dropbox before you close this page.'); }
    return kept;
  };
  const tick = (s) => { const i = el('input', { type: 'checkbox', value: s.name, checked: !!s.on }); return el('label', { className: 'tick' }, i, el('span', { textContent: s.name })); };
  for (const s of SEATS) $(s.box ? 'boxSeats' : 'pasteSeats').append(tick(s));
  const share = async (files, title, where) => {
    try { if (navigator.canShare && navigator.canShare({ files })) { await navigator.share({ files, title }); return 'shared'; } } catch (e) { if (e && e.name === 'AbortError') return false; }
    for (const f of files) { const a = el('a', { href: URL.createObjectURL(f), download: f.name }); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); }
    say(`Downloaded. Put ${files.length === 1 ? 'it' : 'them'} in the Dispatch Desk folder ${where}.`); return 'downloaded'; // that sentence stays on the page
  };
  const copy = async (text) => {
    try { await navigator.clipboard.writeText(text); return true; } catch { /* older phones */ }
    const t = el('textarea', { value: text }); document.body.append(t); t.select(); let ok = false; try { ok = document.execCommand('copy'); } catch { ok = false; } t.remove(); return ok;
  };
  const plain = (name, text) => new File([text], name, { type: 'text/plain' });

  $('files').addEventListener('change', () => { $('fileList').textContent = [...$('files').files].map((f) => f.name).join(', '); });
  $('make').addEventListener('click', async () => {
    const seats = [...document.querySelectorAll('.pick input:checked')].map((i) => i.value), files = [...$('files').files];
    const miss = !tidy($('title').value) ? ['title', 'Give it a short title.'] : !tidy($('prompt').value) ? ['prompt', 'Say what they should do.'] : null;
    if (miss) { say(miss[1]); return $(miss[0]).focus(); }
    if (!seats.length) return say('Choose at least one reviewer.');
    if (SECRET.test($('prompt').value)) return say('The prompt looks like it has a password or key in it. Take it out first.');
    if (files.some((f) => !f.size || f.size > 100 * 1024 * 1024)) return say('A file is empty or larger than 100 MB.');
    const outside = seats.some((n) => !SEATS.find((s) => s.name === n).box);
    $('make').disabled = true; say('Checking the files…');
    try {
      const info = [];
      for (const f of files) info.push({ name: cleanName(f.name), size: f.size, sha256: await hex(await f.arrayBuffer()) });
      if (new Set(info.map((f) => f.name.toLowerCase())).size !== info.length) return say('Two files have the same name. Rename one.');
      const t = new Date(), date = `${t.getFullYear()}${String(t.getMonth() + 1).padStart(2, '0')}${String(t.getDate()).padStart(2, '0')}`;
      const p = await packet({ title: $('title').value, prompt: $('prompt').value, files: info, date, seats, outside, lane: $('lane').value });
      const old = fresh().find((j) => j.code === p.code);
      if (old) { // DD-8: after a reload the phone no longer holds the files; making the same job again gives them back
        jobs = fresh(); picked.set(old.job, old.files.map((o) => files[info.findIndex((f) => f.sha256 === o.sha256)])); draw(); // in the job's own order, so each keeps its name
        say(files.length ? 'You already made this exact job, so these files were added back to it. Send it to Dropbox now.' : 'You already made this exact job. It is at the top.');
        return;
      }
      const j = { ...p, date, lane: $('lane').value, due: $('due').value, outside, seats, files: info, made: Date.now(), sent: false, replies: {} };
      dropped.delete(j.job); saveGone();
      jobs.push(j); picked.set(j.job, files); save(); draw();
      if (kept) say('The job is ready. Next, send it to Dropbox.');
      for (const id of ['title', 'prompt', 'files']) $(id).value = ''; $('fileList').textContent = '';
      $('jobs').querySelector('button').focus(); window.scrollTo(0, 0);
    } catch { say('A file could not be read. Choose it again.'); } finally { $('make').disabled = false; }
  });

  function draw() {
    const box = $('jobs'), typed = new Map([...box.querySelectorAll('textarea')].filter((t) => t.value).map((t) => [t.id, t.value])); // half-typed replies survive a redraw
    box.replaceChildren(); if (!jobs.length) return;
    box.append(el('h2', { textContent: 'Your jobs' }));
    for (const j of jobs) {
      const tag = `DESK-${j.code.slice(0, 6).toUpperCase()}`, paste = j.seats.filter((n) => !(SEATS.find((s) => s.name === n) || {}).box), boxed = j.seats.filter((n) => !paste.includes(n));
      const back = paste.filter((n) => j.replies[n]), unsent = back.filter((n) => !j.replies[n].sent);
      const card = el('section', { className: 'card' }, el('h3', { textContent: j.title }), el('p', { className: 'soft', textContent: j.job }));
      card.setAttribute('aria-label', j.title);
      const send = el('button', { className: j.sent ? '' : 'main', textContent: j.sent ? 'Send the job again' : 'Send the job to Dropbox' });
      send.onclick = async () => {
        const have = picked.get(j.job) || [];
        if (have.length !== j.files.length) return say('Your phone no longer has the files for this job. Make it again with the same title, prompt and files.');
        const out = [plain(`${tag} job.txt`, dropText(j)), ...have.map((f, i) => new File([f], `${tag} - ${j.files[i].name}`, { type: f.type }))];
        const how = await share(out, j.title, '01 Drop');
        if (how) { const cur = live(j.job); if (cur) cur.sent = true; save(); draw(); if (how === 'shared') say('If you saved it in 01 Drop, the desk takes it from there. The same job twice is harmless.'); }
      };
      card.append(el('div', { className: 'row' }, send));
      if (boxed.length) card.append(el('p', { className: 'soft', textContent: `${boxed.join(', ')} will answer in Dropbox. Open DESK STATUS there to see who is in.` }));
      if (paste.length) {
        const bar = el('progress', { max: paste.length, value: back.length }); bar.setAttribute('aria-label', 'Pasted replies back');
        card.append(el('p', { textContent: `${back.length} of ${paste.length} pasted replies back` }), bar);
        const list = el('ul');
        for (const n of paste) {
          const s = SEATS.find((x) => x.name === n) || {}, r = j.replies[n], li = el('li', { className: 'card' }, el('h3', { textContent: n }));
          if (r) li.append(el('p', { className: r.shape === 'whole' ? 'good' : 'warn', textContent: (r.shape === 'whole' ? 'Reply saved' : 'Reply saved, but it may be cut off') + (r.sent ? ' and shared.' : '.') }));
          const row = el('div', { className: 'row' }), c = el('button', { textContent: 'Copy prompt' }); c.setAttribute('aria-label', `Copy prompt for ${n}`);
          c.onclick = async () => say(await copy(j.text) ? `Copied. Paste it into ${n}${j.files.length ? ' and attach the files' : ''}.` : 'This phone would not copy. Press and hold the prompt in Dropbox instead.');
          row.append(c); if (s.url) { const a = el('a', { className: 'btn', href: s.url, target: '_blank', rel: 'noopener noreferrer', textContent: `Open ${n}` }); row.append(a); }
          li.append(row);
          const d = el('details'), id = `r-${j.code.slice(0, 6)}-${n.replace(/\W/g, '')}`, area = el('textarea', { id }), ok = el('button', { textContent: 'Save this reply' });
          d.append(el('summary', { textContent: r ? 'Replace the reply' : 'Paste their reply' }), el('label', { htmlFor: id, textContent: `${n}'s whole answer` }), area, el('div', { className: 'row' }, ok));
          ok.onclick = () => {
            const [shape, words] = look(j.job, area.value); if (shape === 'bad') return say(words);
            const cur = live(j.job);
            if (!cur) return say('This job was removed from this phone in another tab. The reply was not saved. Copy it before you leave.');
            const twin = Object.entries(cur.replies).find(([k, v]) => k !== n && v.text === area.value);
            if (twin) return say(`That is the same text you saved for ${twin[0]}.`);
            const was = cur.replies[n];
            if (was && was.text !== area.value && !confirm(`Replace the reply you saved from ${n}?`)) return;
            cur.replies[n] = { text: area.value, shape, sent: false, at: Date.now() };
            const stored = save(); area.value = ''; draw(); if (stored) say(words); // with no room to keep it, the button to send it matters most
          };
          if (typed.has(id) && !(r && r.text === typed.get(id))) { area.value = typed.get(id); d.open = true; }
          li.append(d); list.append(li);
        }
        card.append(list);
        if (back.length) {
          const b = el('button', { className: unsent.length ? 'main' : '', textContent: unsent.length ? `Send ${unsent.length} ${unsent.length === 1 ? 'reply' : 'replies'} to Dropbox` : 'Send the replies again' });
          b.onclick = async () => {
            const cur = live(j.job); // DD-2: send the newest replies, never the ones this tab drew earlier
            if (!cur) { draw(); return say('This job was removed from this phone in another tab.'); }
            const have = paste.filter((n) => cur.replies[n]), fresh = have.filter((n) => !cur.replies[n].sent), which = fresh.length ? fresh : have;
            if (!which.length) { draw(); return say('There is no reply to send yet.'); }
            const texts = Object.fromEntries(which.map((n) => [n, cur.replies[n].text]));
            const how = await share(which.map((n) => plain(`${tag} reply - ${n}.txt`, texts[n])), `${j.title} replies`, '03 Returns');
            if (how) {
              const after = live(j.job); // only what was really shared is marked shared
              if (after) for (const n of which) if (after.replies[n] && after.replies[n].text === texts[n]) after.replies[n].sent = true;
              save(); draw(); if (how === 'shared') say('If you saved them in 03 Returns, the desk files them from there.');
            }
          };
          card.append(b);
        }
      }
      const gone = el('button', { textContent: 'Remove from this phone' });
      gone.setAttribute('aria-label', `Remove from this phone: ${j.title}`);
      gone.onclick = () => {
        const risk = !j.sent || unsent.length; if (!confirm(risk ? 'Some of this has not been shared to Dropbox. Remove it anyway?' : 'Remove it from this phone? Dropbox is not touched.')) return;
        dropped.add(j.job); saveGone(); jobs = jobs.filter((x) => x.job !== j.job); picked.delete(j.job); save(); saveGone(); draw(); $('title').focus(); // again: on a full phone there is room only now
      };
      card.append(el('div', { className: 'row' }, gone)); box.append(card);
    }
  }
  window.addEventListener('storage', (e) => { if (e.key === GONE) { dropped = readGone(); for (const id of dropped) picked.delete(id); } if (e.key === KEY || e.key === GONE) { const busy = document.activeElement && document.activeElement.tagName === 'TEXTAREA' && document.activeElement.value; jobs = fresh(); if (!busy) draw(); } });
  window.addEventListener('beforeunload', (e) => { if (!kept) { e.preventDefault(); e.returnValue = ''; } });
  jobs = fresh(); draw();
})();
if (typeof module !== 'undefined') module.exports = { packet, dropText, look, cleanName, mergeJobs };
