// The phone page repairs from the code check of December 26, in a real browser. Made-up jobs only.
// NODE_PATH=<global modules> node tests/desk/phone_repairs.cjs [folder with desk.js and index.html]
const { chromium } = require('playwright'), fs = require('fs'), path = require('path'), http = require('http');
const site = path.resolve(process.argv[2] || path.join(__dirname, '../../desk-page')); let bad = 0, n = 0;
const ok = (c, t) => { n++; if (!c) bad++; console.log((c ? 'PASS  ' : 'FAIL  ') + t); };
(async () => {
  const srv = http.createServer((q, r) => { const f = path.join(site, q.url === '/' ? 'index.html' : path.basename(q.url)); if (!fs.existsSync(f)) { r.writeHead(404); return r.end(); } r.writeHead(200, { 'content-type': f.endsWith('.js') ? 'text/javascript' : 'text/html' }); r.end(fs.readFileSync(f)); }).listen(0, '127.0.0.1');
  await new Promise((r) => srv.on('listening', r)); const url = `http://127.0.0.1:${srv.address().port}/`, b = await chromium.launch();
  const open = async (share = true) => {
    const c = await b.newContext(); c.setDefaultTimeout(8000);
    if (share) await c.addInitScript(() => { window.shared = []; navigator.canShare = () => true; navigator.share = async ({ files }) => { for (const f of files) window.shared.push([f.name, await f.text()]); }; });
    else await c.addInitScript(() => { navigator.canShare = undefined; });
    c.on('page', (p) => p.on('dialog', (d) => d.accept())); return c;
  };
  const tab = async (c) => { const p = await c.newPage(); await p.goto(url); return p; };
  const make = async (p, title, files = [], who = []) => {
    await p.fill('#title', title); await p.fill('#prompt', 'See the risk-assessment-and-mitigation-plan.');
    if (files.length) await p.setInputFiles('#files', files.map(([name, text]) => ({ name, mimeType: 'text/plain', buffer: Buffer.from(text) })));
    for (const w of who) await p.check(`input[value="${w}"]`);
    await p.click('#make');
  };
  const say = (p) => p.textContent('#say'), tries = async (t, work) => { try { ok(await work(), t); } catch (e) { ok(false, `${t} (${String(e).split('\n')[0]})`); } };

  await tries('Ordinary words with "sk-" inside them are not taken for a key', async () => { const p = await tab(await open()); await make(p, 'Plan'); await p.waitForSelector('h3:has-text("Plan")'); return true; });

  await tries('A reply can be sent when the phone has no room to keep it', async () => {
    const p = await tab(await open()); await make(p, 'Full', [], ['Qwen']); await p.waitForSelector('h3:has-text("Full")'); const id = await p.textContent('p.soft:has-text("JOB-")');
    await p.evaluate(() => { Storage.prototype.setItem = () => { throw new DOMException('full', 'QuotaExceededError'); }; });
    await p.click('summary:has-text("Paste their reply")'); await p.fill('li.card textarea', `Good.\nEND OF REVIEW ${id}`); await p.click('text=Save this reply');
    const told = /could not keep a copy/.test(await say(p)); await p.click('text=Send 1 reply to Dropbox'); await p.waitForSelector('text=Send the replies again');
    return told && (await p.evaluate(() => window.shared))[0][1].startsWith('Good.');
  });

  await tries('Files picked again in another order keep their own names', async () => {
    const p = await tab(await open()), a = ['a.txt', 'words of a'], z = ['b.txt', 'words of b'];
    await make(p, 'Two files', [a, z]); await p.waitForSelector('h3:has-text("Two files")'); await p.reload(); await make(p, 'Two files', [z, a]);
    await p.waitForFunction(() => /already made/.test(document.querySelector('#say').textContent)); await p.click('text=Send the job to Dropbox'); await p.waitForSelector('text=Send the job again');
    const sent = Object.fromEntries((await p.evaluate(() => window.shared)).map(([k, v]) => [k.replace(/^DESK-\w+ - /, ''), v])); return sent['a.txt'] === 'words of a' && sent['b.txt'] === 'words of b';
  });

  await tries('A removed job stays removed when another tab saves, and can be made again', async () => {
    const c = await open(), one = await tab(c); await make(one, 'Gone', [], ['Qwen']); await one.waitForSelector('h3:has-text("Gone")'); const two = await tab(c); await two.waitForSelector('h3:has-text("Gone")');
    await one.click('text=Remove from this phone'); await two.waitForSelector('h3:has-text("Gone")', { state: 'detached' });
    await make(two, 'Kept'); await one.waitForSelector('h3:has-text("Kept")'); const back = await one.isVisible('h3:has-text("Gone")'); await one.reload(); const later = await one.isVisible('h3:has-text("Gone")');
    await make(one, 'Gone', [], ['Qwen']); await one.waitForSelector('h3:has-text("Gone")'); await two.waitForSelector('h3:has-text("Gone")'); await two.click('text=Send the job to Dropbox'); await one.reload();
    return !back && !later && await one.isVisible('h3:has-text("Gone")');
  });

  await tries('A removal is remembered on a phone that had no room until then', async () => {
    const p = await tab(await open()); await make(p, 'Big', [], ['Qwen']); await p.waitForSelector('h3:has-text("Big")'); const id = await p.textContent('p.soft:has-text("JOB-")');
    await p.evaluate(() => { const real = Storage.prototype.setItem; Storage.prototype.setItem = function (k, v) { if (k === 'dispatch-desk-removed' && Object.values(localStorage).some((x) => x.includes('"Big"'))) throw new DOMException('full', 'QuotaExceededError'); return real.call(this, k, v); }; });
    await p.click('text=Remove from this phone'); await p.waitForSelector('h3:has-text("Big")', { state: 'detached' });
    return (await p.evaluate(() => localStorage.getItem('dispatch-desk-removed') || '')).includes(id.trim());
  });

  await tries('Where the downloaded files go stays on the page', async () => {
    const p = await tab(await open(false)); await make(p, 'By hand', [], ['Qwen']); await p.waitForSelector('h3:has-text("By hand")'); await p.click('text=Send the job to Dropbox'); await p.waitForSelector('text=Send the job again'); return /^Downloaded\. Put it in .*01 Drop/.test(await say(p));
  });
  await b.close(); srv.close(); console.log(`${n - bad} passed, ${bad} failed`); process.exit(bad ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
