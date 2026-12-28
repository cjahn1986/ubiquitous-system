#!/usr/bin/env node
/* Research Hub + Synoptic smoke test: one system, end to end, in a real browser.

   It starts its own `syn serve` on a throwaway library and research folder (your data is never touched),
   opens the Research Hub through it, and checks: the dashboard ⇄ workbench links, the agent bridge,
   reading packs, Send to record (a PDF, a note, a whole pack, with citation labels), duplicate detection,
   the Record view, opening a record document in the workbench, and that an agent's file arrives.

   Needs: Synoptic installed (`syn` on PATH, or SYN=/path/to/syn) and Playwright for Node
   (npm i -g playwright; if installed globally, run with NODE_PATH="$(npm root -g)").

     node tools/research/tests/smoke.js            # exit code 0 = all passed
*/
'use strict';
const { spawn, execFileSync } = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path');
let chromium;
try { ({ chromium } = require('playwright')); } catch (e) { console.error('Playwright for Node is needed: npm i -g playwright (then NODE_PATH="$(npm root -g)")'); process.exit(2); }

const ROOT = path.resolve(__dirname, '..', '..', '..');
const SYN = process.env.SYN || 'syn';
const PORT = +(process.env.PORT || 8790);
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'hub-smoke-'));
const env = { ...process.env, SYNOPTIC_HOME: path.join(TMP, 'synoptic'), HUB_RESEARCH: path.join(TMP, 'research'), SYNOPTIC_ACTOR: 'smoke-tester' };
const syn = args => execFileSync(SYN, args, { env, encoding: 'utf8', cwd: ROOT });
const results = [];
const ok = (cond, msg) => { results.push(!!cond); console.log((cond ? 'PASS ' : 'FAIL ') + msg); };
const wait = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  syn(['init']);
  fs.writeFileSync(path.join(TMP, 'herbal.txt'), 'Mandrake root was said to shriek when pulled.\fThe leaves were laid on burns.');
  syn(['add', path.join(TMP, 'herbal.txt'), '--title', 'Herbal notes', '--year', '1612']);
  const server = spawn(SYN, ['serve', '--port', String(PORT)], { env, cwd: ROOT, stdio: ['ignore', 'pipe', 'pipe'] });
  let log = ''; server.stdout.on('data', d => { log += d; }); server.stderr.on('data', d => { log += d; });
  await wait(1500);
  const proxy = process.env.HTTPS_PROXY ? { server: process.env.HTTPS_PROXY, bypass: 'localhost,127.0.0.1' } : undefined;
  const browser = await chromium.launch(proxy ? { proxy } : {});
  const page = await (await browser.newContext({ viewport: { width: 1360, height: 900 } })).newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource|net::|CORS/.test(m.text())) errors.push(m.text()); });
  const B = `http://localhost:${PORT}`, U = `${B}/tools/research/`;
  try {
    ok(/Research Hub \(the workbench\) at/.test(log), 'syn serve announces the Research Hub');
    await page.goto(B + '/library');
    ok(await page.locator('a[href="/tools/research/"]').count() === 1, 'the dashboard links to the workbench');
    await page.goto(U); await wait(1500);
    ok(await page.locator('#recordlink:not([hidden])').count() === 1, 'the Hub links back to the record');
    ok((await page.locator('#bridgepill').textContent()).includes('Bridge on'), 'the agent bridge is connected');
    await page.evaluate(async () => { await RH.loadStarter(); });
    await wait(1200);

    // a PDF through the archive, then Send to record from its page
    const pdfPage = await page.context().newPage();
    await pdfPage.setContent('<h1>Notes on Logos</h1><p>Heraclitus called the Logos common to all.</p>');
    await pdfPage.pdf({ path: path.join(TMP, 'logos-notes.pdf') }); await pdfPage.close();
    await page.goto(U + '#/archive'); await wait(500);
    await page.setInputFiles('input[type=file]', path.join(TMP, 'logos-notes.pdf')); await wait(2500);
    const pdfId = await page.evaluate(() => [...RH.S.docs.values()].find(d => d.kind === 'pdf').id);
    await page.goto(U + '#/doc/' + pdfId); await wait(1000);
    await page.locator('.toolbar button', { hasText: 'Send to record' }).click(); await wait(300);
    await page.locator('.modal button.primary', { hasText: 'Send' }).click(); await wait(2500);
    ok(await page.locator('.toolbar a', { hasText: 'In the record' }).count() === 1, 'a PDF is sent to the record from its page');

    // a note (paragraphs) and the whole reading pack (sections)
    const r = await page.evaluate(async () => {
      const note = [...RH.S.docs.values()].find(d => /John 1:1/.test(d.title));
      const a = await RH.record.send(note), again = await RH.record.send(note);
      const packs = await RH.fetchJSON('data/packs/index.json');
      const p = await RH.record.sendPack(packs[0]);
      return { a, again, p };
    });
    ok(!r.a.duplicate && r.again.duplicate && r.again.document_id === r.a.document_id, 'sending the same text twice is caught as a duplicate');
    ok(r.p.sent === 6, `the reading pack's ${r.p.sent} texts are sent to the record`);
    const lib = JSON.parse(syn(['docs', '--json']));
    const deAnima = lib.find(d => /De anima .* Greek/.test(d.title));
    ok(lib.length === 9 && deAnima, `the record now holds ${lib.length} documents`);
    const sec = JSON.parse(syn(['show', String(deAnima.id), '--page', '1', '--json']));
    ok(sec.label === '2.12.1' && sec.text.normalize('NFC').includes('κατὰ τὸν λόγον'.normalize('NFC')), 'sections keep their citation labels (De anima 2.12.1)');
    syn(['claim', 'add', '--doc', String(deAnima.id), '--page', '1', '--quote', 'καὶ κατὰ τὸν λόγον', '--statement', 'Sense is affected according to the logos', '--kind', 'assertion', '--grade', 'B']);
    ok(/page 1 \(2\.12\.1\)/.test(syn(['claim', 'show', '1'])), 'a claim on a sent section cites its label');

    // the Record view and opening a record document in the workbench
    await page.goto(U + '#/record'); await wait(1500);
    ok(await page.locator('.docrow').count() === 9, 'the Record view lists the library');
    await page.locator('.docrow', { hasText: 'Herbal notes' }).locator('button', { hasText: 'Open in the workbench' }).click(); await wait(1500);
    ok(/#\/doc\/syn-/.test(page.url()) && (await page.locator('.psg').count()) === 2, 'a record document opens in the workbench, page by page');
    ok(await page.locator('.toolbar a', { hasText: 'In the record' }).count() === 1, '…marked as a copy of the record');

    // the agents' side
    await wait(4500);
    const exp = JSON.parse(fs.readFileSync(path.join(env.HUB_RESEARCH, 'hub-export.json'), 'utf8'));
    ok(exp.docs.length >= 10, `the bridge keeps the agents' copy current (${exp.docs.length} sources)`);
    execFileSync('python3', [path.join(ROOT, 'scripts', 'hub.py'), 'add', 'node', path.join(env.HUB_RESEARCH, 'hub-import-cartographer.json'), '--label', 'Smoke test node', '--by', 'cartographer'], { env });
    await wait(6500);
    ok(await page.evaluate(() => !!RH.findNode('Smoke test node')), 'an agent file arrives in the Hub on its own');
    ok(errors.length === 0, 'no errors in the page' + (errors.length ? ': ' + errors.join(' | ') : ''));
  } catch (e) {
    ok(false, 'the test itself failed: ' + e.message);
  } finally {
    await browser.close(); server.kill();
    fs.rmSync(TMP, { recursive: true, force: true });
  }
  const failed = results.filter(x => !x).length;
  console.log(`\n${results.length - failed}/${results.length} passed`);
  process.exit(failed ? 1 : 0);
})();
