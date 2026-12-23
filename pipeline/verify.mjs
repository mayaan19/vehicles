// Measures the exported GLB (not the modelling script) and compares it with the published figures in the dossier.
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';
import { MeshoptDecoder, MeshoptEncoder } from 'meshoptimizer';
import fs from 'node:fs';
import path from 'node:path';
await Promise.all([MeshoptDecoder.ready, MeshoptEncoder.ready]);
const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({ 'meshopt.decoder': MeshoptDecoder, 'meshopt.encoder': MeshoptEncoder });
const mul = (m, [x, y, z]) => [m[0]*x + m[4]*y + m[8]*z + m[12], m[1]*x + m[5]*y + m[9]*z + m[13], m[2]*x + m[6]*y + m[10]*z + m[14]];

for (const slug of process.argv.slice(2)) {
  const dir = path.join(root, 'assets/vehicles', slug), dossier = JSON.parse(fs.readFileSync(path.join(root, 'data/dossiers', `${slug}.json`), 'utf8'));
  const doc = await io.read(path.join(dir, 'lod0.glb')), nodes = Object.fromEntries(doc.getRoot().listNodes().map((n) => [n.getName(), n]));
  const pos = (n) => { if (!nodes[n]) throw new Error(`${slug}: no node ${n}`); return nodes[n].getWorldTranslation(); };
  const box = (match) => {
    const lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9], v = [];
    for (const n of doc.getRoot().listNodes()) {
      const m = n.getMesh(); if (!m || (match && !new RegExp(match).test(n.getName()))) continue; const W = n.getWorldMatrix();
      for (const p of m.listPrimitives()) { const a = p.getAttribute('POSITION'); for (let i = 0; i < a.getCount(); i++) { const q = mul(W, a.getElement(i, v)); for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], q[k]); hi[k] = Math.max(hi[k], q[k]); } } }
    }
    return { lo, hi };
  };
  const veh = JSON.parse(fs.readFileSync(path.join(dir, 'vehicle.json'), 'utf8'));
  const M = {
    curveEnd: (m) => { const j = veh.rig.joints.find((k) => k.id === m.joint); return Math.abs((m.drive ? j.drives.find((d) => d.node === m.drive) : j).curve.at(-1)[1]); },
    jointMax: (m) => veh.rig.joints.find((k) => k.id === m.joint).max,
    dist: (m) => Math.hypot(...pos(m.a).map((v, i) => v - pos(m.b)[i])) * 1000,
    planar: (m) => Math.hypot(pos(m.a)[1] - pos(m.b)[1], pos(m.a)[2] - pos(m.b)[2]) * 1000,
    dz: (m) => Math.abs(pos(m.a)[2] - pos(m.b)[2]) * 1000,
    dy: (m) => (pos(m.a)[1] - pos(m.b)[1]) * 1000,
    height: (m) => pos(m.a)[1] * 1000,
    axisAngle: (m) => { const W = nodes[m.a].getWorldMatrix(); return (Math.atan2(W[5], -W[6]) * 180) / Math.PI; },
    axisOffset: (m) => { const W = nodes[m.axis].getWorldMatrix(), a = pos(m.axis), b = pos(m.b), y = [W[5], W[6]], d = [b[1] - a[1], b[2] - a[2]]; return Math.abs(d[0] * y[1] - d[1] * y[0]) * 1000; },
    size: (m) => { const b = box(m.match); return (b.hi[m.k] - b.lo[m.k]) * 1000; },
    axial: (m) => { const W = nodes[m.axis].getWorldMatrix(), y = [W[4], W[5], W[6]], v = []; let lo = 1e9, hi = -1e9; for (const n of doc.getRoot().listNodes()) { const q = n.getMesh(); if (!q || !new RegExp(m.match).test(n.getName())) continue; const Q = n.getWorldMatrix(); for (const p of q.listPrimitives()) { const a = p.getAttribute('POSITION'); for (let i = 0; i < a.getCount(); i++) { const s = mul(Q, a.getElement(i, v)); const d = s[0]*y[0] + s[1]*y[1] + s[2]*y[2]; lo = Math.min(lo, d); hi = Math.max(hi, d); } } } return (hi - lo) * 1000; },
    top: (m) => box(m.match).hi[1] * 1000,
    diameter: (m) => { const b = box(m.match); return Math.max(b.hi[1] - b.lo[1], b.hi[2] - b.lo[2]) * 1000; },
  };
  const rows = dossier.published.map((p) => { const v = M[p.measure.type](p.measure), dev = v - p.value; return { label: p.label, published: p.published, value: p.value, unit: p.unit ?? 'mm', model: Math.round(v * 10) / 10, deviation: Math.round(dev * 10) / 10, tolerance: p.tol, pass: Math.abs(dev) <= p.tol }; });
  const b = box(), touch = Math.abs(b.lo[1]) * 1000, names = doc.getRoot().listNodes().filter((n) => n.getMesh()).map((n) => n.getName());
  const tech = [
    { label: 'Tyres rest on the ground plane', pass: touch < 2, detail: `lowest point ${(b.lo[1] * 1000).toFixed(1)} mm` },
    { label: 'Centred left to right', pass: Math.abs(b.lo[0] + b.hi[0]) < 0.06, detail: `${((b.lo[0] + b.hi[0]) * 500).toFixed(0)} mm off centre` },
    { label: 'Every mesh is named', pass: names.every(Boolean), detail: `${names.length} meshes` },
    { label: 'No Khronos validator errors at any detail level', pass: JSON.parse(fs.readFileSync(path.join(dir, 'build.json'), 'utf8')).lods.every((l) => l.errors === 0), detail: '3 files' },
  ];
  const pass = rows.every((r) => r.pass) && tech.every((t) => t.pass);
  fs.writeFileSync(path.join(dir, 'qa.json'), JSON.stringify({ pass, rows, tech }, null, 1));
  console.log(slug, pass ? 'PASS' : 'FAIL'); for (const r of rows) console.log(`  ${r.pass ? 'ok ' : 'BAD'} ${r.label.padEnd(26)} published ${String(r.value).padStart(7)}  model ${String(r.model).padStart(7)}  (${r.deviation > 0 ? '+' : ''}${r.deviation}) tol ${r.tolerance}`); for (const t of tech) console.log(`  ${t.pass ? 'ok ' : 'BAD'} ${t.label}: ${t.detail}`);
}
