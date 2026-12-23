// QA renders from the shipped build, in the real Three.js viewer.
// usage: node pipeline/shoot.mjs <slug> <out.jpg> <view[:env[:mode[:rig k=v,k=v]]]> ... [--size=WxH] [--cols=N] [--ui] [--q=high|low]
import { chromium } from 'playwright';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import fs from 'node:fs';
const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const args = process.argv.slice(2), opt = Object.fromEntries(args.filter((a) => a.startsWith('--')).map((a) => { const [k, v] = a.slice(2).split('='); return [k, v ?? true]; }));
const [slug, out, ...shots] = args.filter((a) => !a.startsWith('--'));
const [w, h] = (opt.size ?? '900x620').split('x').map(Number), ui = !!opt.ui;
const browser = await chromium.launch({ args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--allow-file-access-from-files'] });
const page = await browser.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
page.on('console', (m) => ['error', 'warning'].includes(m.type()) && !/GPU stall|swiftshader|GL Driver/i.test(m.text()) && console.log('console', m.type(), m.text().slice(0, 300)));
page.on('pageerror', (e) => console.log('PAGE ERROR', e.message.slice(0, 400)));
await page.goto(`file://${root}/dist/index.html?v=${slug}&q=${opt.q ?? 'high'}${ui ? '' : '&ui=0'}`);
await page.waitForFunction((s) => window.studio?.getSnapshot().meta?.slug === s && !window.studio.getSnapshot().loading, slug, { timeout: 120000 });
const files = []; fs.mkdirSync(path.join(root, '.work'), { recursive: true });
for (const [i, shot] of shots.entries()) {
  const [view, env = 'studio', mode = 'beauty', rig = ''] = shot.split(':');
  await page.evaluate(async ([view, env, mode, rig]) => {
    const s = window.studio;
    if (s.getSnapshot().env !== env) await s.setEnv(env);
    s.setMode(mode || 'beauty');
    s.resetRig();
    s.setDims(false);
    for (const kv of rig.split(',').filter(Boolean)) { const [k, v] = kv.split('='); if (k === 'explode') s.setExplode(+v); else if (k === 'dims') s.setDims(true); else if (k === 'match') { [...document.querySelectorAll('[role=tab]')].find((b) => b.textContent === 'Checks')?.click(); await new Promise((r) => setTimeout(r, 200)); [...document.querySelectorAll('button')].find((b) => b.textContent.includes('Compare with'))?.click(); await new Promise((r) => setTimeout(r, 900)); } else if (k === 'lod') await s.load(s.getSnapshot().slug, +v); else if (k === 'select') s.select(s.getSnapshot().parts.findIndex((p) => p.name.startsWith(v))); else s.setRig(k, +v); }
    if (view !== 'keep') s.setView(view, true);
    s.settle();
  }, [view, env, mode, rig]);
  await page.waitForTimeout(ui ? 900 : 250);
  if (/match|settle/.test(rig)) { await page.evaluate(() => { window.studio.setView('photo', true); window.studio.settle(); }); await page.waitForTimeout(500); }
  const f = path.join(root, '.work', `_s${i}.png`); await page.screenshot({ path: f }); files.push(f);
}
await browser.close();
const cols = +(opt.cols ?? Math.min(3, files.length));
execFileSync('python3', ['-c', `
import sys
from PIL import Image
fs=sys.argv[3:]; c=int(sys.argv[2]); I=[Image.open(f).convert('RGB') for f in fs]; w,h=I[0].size; r=(len(I)+c-1)//c
S=Image.new('RGB',(c*w,r*h),'white')
for i,m in enumerate(I): S.paste(m,((i%c)*w,(i//c)*h))
S.save(sys.argv[1],quality=88)`, path.resolve(root, out), String(cols), ...files]);
console.log('wrote', out, fs.statSync(path.resolve(root, out)).size);
