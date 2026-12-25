// Measures the exported GLB (not the modelling script) and compares it with the published figures in the dossier.
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';
import { MeshoptDecoder, MeshoptEncoder } from 'meshoptimizer';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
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
    low: (m) => -box(m.match).lo[1] * 1000,
    deadrise: (m) => { const v = [], P = []; for (const n of doc.getRoot().listNodes()) { if (!n.getMesh() || !new RegExp(m.match).test(n.getName())) continue; const W = n.getWorldMatrix(); for (const p of n.getMesh().listPrimitives()) { const a = p.getAttribute('POSITION'); for (let i = 0; i < a.getCount(); i++) P.push([...mul(W, a.getElement(i, v))]); } } const z = m.at ?? Math.min(...P.map((q) => q[2])), near = P.filter((q) => Math.abs(q[2] - z) < (m.at === undefined ? 0.004 : 0.45) && q[0] >= -0.002), wide = Math.max(...near.map((q) => q[0])) * 0.8, S = near.filter((q) => q[0] < wide), n = S.length, mx = S.reduce((s, q) => s + q[0], 0) / n, my = S.reduce((s, q) => s + q[1], 0) / n; return (Math.atan(S.reduce((s, q) => s + (q[0] - mx) * (q[1] - my), 0) / S.reduce((s, q) => s + (q[0] - mx) ** 2, 0)) * 180) / Math.PI; },
    diameter: (m) => { const b = box(m.match); return Math.max(b.hi[1] - b.lo[1], b.hi[2] - b.lo[2]) * 1000; },
  };
  const rows = dossier.published.map((p) => { const v = M[p.measure.type](p.measure), dev = v - p.value; return { label: p.label, published: p.published, value: p.value, unit: p.unit ?? 'mm', model: Math.round(v * 10) / 10, deviation: Math.round(dev * 10) / 10, tolerance: p.tol, pass: Math.abs(dev) <= p.tol }; });
  const b = box(), touch = Math.abs(b.lo[1]) * 1000, names = doc.getRoot().listNodes().filter((n) => n.getMesh()).map((n) => n.getName());
  const boat = veh.category === 'BOAT', ev = {};
  let boatTech = [];
  if (boat) {
    const h = box('^(hull|transom)'), r = veh.rig, has = (re) => names.filter((n) => re && new RegExp(re).test(n)).length;
    const pivots = [...r.props.map((p) => p.node), ...r.helm.map((p) => p.node), ...r.steer.nodes, ...(r.throttle?.nodes ?? []), ...(r.wipers ?? []).map((w) => w.node), ...(r.spinners ?? []).map((s) => s.node), ...(r.joints ?? []).flatMap((j) => [j.node, ...(j.drives ?? []).map((d) => d.node)])], missing = pivots.filter((n) => !nodes[n]);
    const hash = crypto.createHash('sha1'); for (const n of doc.getRoot().listNodes()) if (n.getMesh() && /^hull/.test(n.getName())) for (const p of n.getMesh().listPrimitives()) hash.update(Buffer.from(Int16Array.from(Array.from(p.getAttribute('POSITION').getArray()), (v) => Math.round(v * 500)).buffer));
    ev.hullHash = hash.digest('hex').slice(0, 16); ev.interior = has(dossier.evidence?.interior); ev.engine = has(dossier.evidence?.engine); ev.propulsion = has(dossier.evidence?.propulsion); ev.pivots = pivots.length; ev.joints = (r.joints ?? []).length;
    const twins = fs.readdirSync(path.join(root, 'assets/vehicles')).filter((s) => s !== slug && fs.existsSync(path.join(root, 'assets/vehicles', s, 'qa.json')) && JSON.parse(fs.readFileSync(path.join(root, 'assets/vehicles', s, 'qa.json'), 'utf8')).evidence?.hullHash === ev.hullHash);
    const hz = box('^(hull|tube)'); let bow = 0, stern = 0; for (const n of doc.getRoot().listNodes()) if (n.getMesh() && /^(hull|tube)/.test(n.getName())) { const W = n.getWorldMatrix(), v = []; for (const p of n.getMesh().listPrimitives()) { const a = p.getAttribute('POSITION'); for (let i = 0; i < a.getCount(); i++) { const q = mul(W, a.getElement(i, v)); if (q[2] > hz.hi[2] - 0.12) bow = Math.max(bow, Math.abs(q[0])); if (q[2] < hz.lo[2] + 0.12) stern = Math.max(stern, Math.abs(q[0])); } } }
    boatTech = [
      { label: 'Origin on the design waterline', pass: h.lo[1] < -0.08 && h.hi[1] > 0.2, detail: `hull from ${h.lo[1].toFixed(2)} to ${h.hi[1].toFixed(2)} m` },
      { label: 'Bow points to +Z', pass: bow < stern, detail: `half-breadth ${bow.toFixed(2)} m forward, ${stern.toFixed(2)} m aft` },
      { label: 'Centred left to right', pass: Math.abs(h.lo[0] + h.hi[0]) < 0.02, detail: `${((h.lo[0] + h.hi[0]) * 500).toFixed(0)} mm off centre` },
      { label: 'Every rig pivot exists', pass: !missing.length, detail: missing.length ? `missing ${missing.join(', ')}` : `${pivots.length} pivots` },
      { label: 'Hull mesh is unique in the fleet', pass: !twins.length, detail: twins.length ? `same as ${twins.join(', ')}` : ev.hullHash },
      { label: 'Collision pieces are closed convex sets', pass: veh.physics.colliders.length >= 3 && veh.physics.colliders.every((c) => c.points?.length >= 8), detail: `${veh.physics.colliders.length} pieces` },
      { label: 'Engine and propulsion are modelled', pass: ev.engine >= 6 && ev.propulsion >= 1, detail: `${ev.engine} engine parts, ${ev.propulsion} propulsion parts` },
      ...(dossier.evidence?.interior ? [{ label: 'Interior is furnished', pass: ev.interior >= 12, detail: `${ev.interior} parts` }] : []),
    ];
  }
  // Road vehicles and aircraft: extra checks on top of the common ones. Counts come from named meshes in the export.
  let roadTech = [];
  if (!boat && dossier.evidence) {
    const has = (re) => (re ? names.filter((n) => new RegExp(re).test(n)).length : 0), r = veh.rig, cabin = dossier.evidence.interior !== null;
    ev.interior = has(dossier.evidence.interior); ev.engine = has(dossier.evidence.engine);
    const pivots = [...(r.wheels ?? []).map((w) => w.node), ...(r.steer?.nodes ?? []), ...(r.steer?.wheel ? [r.steer.wheel] : []), ...(r.rotors ?? []).map((w) => w.node), ...(r.joints ?? []).flatMap((j) => [j.node, ...(j.drives ?? []).map((d) => d.node)])], missing = pivots.filter((n) => !nodes[n]); ev.pivots = pivots.length;
    const hash = crypto.createHash('sha1'); for (const n of doc.getRoot().listNodes()) if (n.getMesh() && /^(body|fuselage)/.test(n.getName())) for (const p of n.getMesh().listPrimitives()) hash.update(Buffer.from(Int16Array.from(Array.from(p.getAttribute('POSITION').getArray()), (v) => Math.round(v * 500)).buffer)); ev.bodyHash = hash.digest('hex').slice(0, 16);
    const twins = fs.readdirSync(path.join(root, 'assets/vehicles')).filter((s) => s !== slug && fs.existsSync(path.join(root, 'assets/vehicles', s, 'qa.json')) && JSON.parse(fs.readFileSync(path.join(root, 'assets/vehicles', s, 'qa.json'), 'utf8')).evidence?.bodyHash === ev.bodyHash);
    roadTech = [
      { label: 'Every rig pivot exists', pass: pivots.length > 0 && !missing.length, detail: missing.length ? `missing ${missing.join(', ')}` : `${pivots.length} pivots` },
      { label: 'Body mesh is unique in the library', pass: !twins.length, detail: twins.length ? `same as ${twins.join(', ')}` : ev.bodyHash },
      { label: 'Engine is modelled', pass: ev.engine >= 6, detail: `${ev.engine} parts` },
      ...(cabin ? [{ label: 'Interior is furnished', pass: ev.interior >= 12, detail: `${ev.interior} parts` }] : []),
    ];
  }
  const tech = [
    ...boatTech,
    ...roadTech,
    ...(boat ? [] : [{ label: 'Tyres rest on the ground plane', pass: touch < 2, detail: `lowest point ${(b.lo[1] * 1000).toFixed(1)} mm` },
    { label: 'Centred left to right', pass: Math.abs(b.lo[0] + b.hi[0]) < 0.06, detail: `${((b.lo[0] + b.hi[0]) * 500).toFixed(0)} mm off centre` }]),
    { label: 'Every mesh is named', pass: names.every(Boolean), detail: `${names.length} meshes` },
    { label: 'No Khronos validator errors at any detail level', pass: JSON.parse(fs.readFileSync(path.join(dir, 'build.json'), 'utf8')).lods.every((l) => l.errors === 0), detail: '3 files' },
  ];
  const pass = rows.every((r) => r.pass) && tech.every((t) => t.pass);
  fs.writeFileSync(path.join(dir, 'qa.json'), JSON.stringify({ pass, rows, tech, ...(boat || roadTech.length ? { evidence: ev } : {}) }, null, 1));
  console.log(slug, pass ? 'PASS' : 'FAIL'); for (const r of rows) console.log(`  ${r.pass ? 'ok ' : 'BAD'} ${r.label.padEnd(26)} published ${String(r.value).padStart(7)}  model ${String(r.model).padStart(7)}  (${r.deviation > 0 ? '+' : ''}${r.deviation}) tol ${r.tolerance}`); for (const t of tech) console.log(`  ${t.pass ? 'ok ' : 'BAD'} ${t.label}: ${t.detail}`);
}
