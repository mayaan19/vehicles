// Packs raw Blender exports into game-ready GLBs: dedup, LOD chain, WebP textures, meshopt compression, Khronos validation.
// usage: node pipeline/pack.mjs <slug> [<slug> ...]
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';
import { dedup, prune, weld, simplifyPrimitive, joinPrimitives, textureCompress, meshopt, unpartition } from '@gltf-transform/functions';
import { MeshoptEncoder, MeshoptDecoder, MeshoptSimplifier } from 'meshoptimizer';
import sharp from 'sharp';
import validator from 'gltf-validator';
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';

await Promise.all([MeshoptEncoder.ready, MeshoptDecoder.ready, MeshoptSimplifier.ready]);
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({ 'meshopt.encoder': MeshoptEncoder, 'meshopt.decoder': MeshoptDecoder });
const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');

function stats(doc) {
  let triangles = 0, draws = 0; const unique = new Set();
  for (const n of doc.getRoot().listNodes()) {
    const m = n.getMesh(); if (!m) continue;
    for (const p of m.listPrimitives()) { triangles += (p.getIndices()?.getCount() ?? p.getAttribute('POSITION').getCount()) / 3; draws++; unique.add(p); }
  }
  let uniqueTriangles = 0, vertices = 0;
  for (const p of unique) { uniqueTriangles += (p.getIndices()?.getCount() ?? 0) / 3; vertices += p.getAttribute('POSITION').getCount(); }
  return { triangles: Math.round(triangles), uniqueTriangles: Math.round(uniqueTriangles), vertices, primitives: draws, materials: doc.getRoot().listMaterials().length, textures: doc.getRoot().listTextures().length };
}

// error is absolute (metres): small parts collapse first, large silhouettes last
const LODS = [
  { ratio: 1, error: 0, tex: 1024, q: 82 },
  { ratio: 0.3, error: 0.0006, tex: 512, q: 78 },
  { ratio: 0.06, error: 0.003, tex: 256, q: 74 },
];
// Boats are ten times longer than a bicycle, so their error budget is larger. LOD 1 and 2 also merge parts that share a pivot and a material.
// Their reduction also weighs normals and baked occlusion, so flat panels lose triangles while shading stays put.
const BOAT_LODS = [
  { ratio: 0.3, error: 0.0004, normal: 0.035, shade: 0.05, tex: 1024, q: 76 },
  { ratio: 0.12, error: 0.0035, normal: 0.16, shade: 0.2, tex: 512, q: 72, merge: true },
  { ratio: 0.03, error: 0.016, normal: 0.45, shade: 0.5, tex: 256, q: 68, merge: true },
];
// Cars: smooth reflective skins, so LOD 0 keeps a tight error. LOD 1 and 2 merge parts that share a pivot and a material.
const ROAD_LODS = [
  { ratio: 0.8, error: 0.00006, normal: 0.012, shade: 0.03, tex: 1024, q: 80 },
  { ratio: 0.16, error: 0.0014, normal: 0.12, shade: 0.2, tex: 512, q: 74, merge: true },
  { ratio: 0.035, error: 0.008, normal: 0.4, shade: 0.5, tex: 256, q: 68, merge: true },
];
const FAMILY = { BICYCLE: LODS, BOAT: BOAT_LODS, CAR: ROAD_LODS, EMERGENCY: ROAD_LODS };
function reduceShaded(doc, L) {
  for (const mesh of doc.getRoot().listMeshes()) for (const p of mesh.listPrimitives()) {
    const P = p.getAttribute('POSITION'), N = p.getAttribute('NORMAL'), C = p.getAttribute('COLOR_0'), I = p.getIndices(); if (!N || !I || I.getCount() < 60) continue;
    const n = P.getCount(), pos = new Float32Array(n * 3), att = new Float32Array(n * 4), v = []; for (let i = 0; i < n; i++) { P.getElement(i, v); pos.set(v.slice(0, 3), i * 3); N.getElement(i, v); att.set(v.slice(0, 3), i * 4); att[i * 4 + 3] = C ? C.getElement(i, v)[0] : 1; }
    const scale = MeshoptSimplifier.getScale(pos, 3), rel = Math.min(0.3, L.error / Math.max(1e-6, scale)), target = Math.max(36, Math.floor((I.getCount() * L.ratio) / 3) * 3);
    const [idx] = MeshoptSimplifier.simplifyWithAttributes(new Uint32Array(I.getArray()), pos, 3, att, 4, [rel / L.normal, rel / L.normal, rel / L.normal, rel / L.shade], null, target, rel, []);
    if (idx.length >= 3 && idx.length < I.getCount()) p.setIndices(doc.createAccessor().setType('SCALAR').setArray(idx).setBuffer(I.getBuffer()));
  }
}
function mergeStatic(doc) {
  const users = new Map(), groups = new Map();
  for (const n of doc.getRoot().listNodes()) if (n.getMesh()) users.set(n.getMesh(), (users.get(n.getMesh()) ?? 0) + 1);
  for (const n of doc.getRoot().listNodes()) {
    const m = n.getMesh(), up = n.getParentNode();
    if (!m || !up || users.get(m) > 1 || n.listChildren().length) continue;
    for (const p of m.listPrimitives()) {
      const key = [up.getName(), p.getMaterial()?.getName(), p.listSemantics().sort().join(), p.getIndices()?.getComponentType()].join('|');
      if (!groups.has(key)) groups.set(key, { up, prims: [], nodes: new Set() });
      const g = groups.get(key); g.prims.push(p); g.nodes.add(n);
    }
  }
  const dead = new Set();
  for (const { up, prims, nodes } of groups.values()) {
    const name = `${up.getName()}_${prims[0].getMaterial()?.getName() ?? 'part'}`, mesh = doc.createMesh(name);
    for (const p of prims) p.setIndices(doc.createAccessor().setType('SCALAR').setArray(new Uint32Array(p.getIndices().getArray())).setBuffer(doc.getRoot().listBuffers()[0]));
    mesh.addPrimitive(prims.length > 1 ? joinPrimitives(prims) : prims[0].clone());
    up.addChild(doc.createNode(name).setMesh(mesh)); nodes.forEach((n) => dead.add(n));
  }
  dead.forEach((n) => n.dispose());
}
function reduce(doc, L) {
  for (const mesh of doc.getRoot().listMeshes()) for (const p of mesh.listPrimitives()) {
    const a = p.getAttribute('POSITION'), lo = a.getMin([]), hi = a.getMax([]), size = Math.max(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]);
    if (size > 0) simplifyPrimitive(p, { simplifier: MeshoptSimplifier, ratio: L.ratio, error: Math.min(0.5, L.error / size), lockBorder: false });
  }
}

for (const slug of process.argv.slice(2)) {
  const src = path.join(root, '.work/raw', `${slug}.glb`), out = path.join(root, 'assets/vehicles', slug);
  fs.mkdirSync(out, { recursive: true });
  const rawReport = await validator.validateBytes(new Uint8Array(fs.readFileSync(src)), { maxIssues: 20 });
  const info = { slug, validator: { errors: rawReport.issues.numErrors, warnings: rawReport.issues.numWarnings, messages: rawReport.issues.messages.filter((m) => m.severity < 2).slice(0, 6).map((m) => `${m.code} ${m.pointer ?? ''}`) }, lods: [] };
  const category = JSON.parse((await io.read(src)).getRoot().listNodes().find((n) => n.getName() === slug)?.getExtras().meta ?? '{}').category;
  for (const [i, L] of (FAMILY[category] ?? LODS).entries()) {
    const doc = await io.read(src);
    await doc.transform(dedup(), weld(), unpartition());
    if (L.normal) reduceShaded(doc, L);
    else if (L.ratio < 1) reduce(doc, L);
    if (L.normal) await doc.transform(weld());
    if (L.merge) mergeStatic(doc);
    await doc.transform(prune({ keepExtras: true, keepLeaves: true }), textureCompress({ encoder: sharp, targetFormat: 'webp', resize: [L.tex, L.tex], quality: L.q, effort: 6 }));
    const st = stats(doc), extras = doc.getRoot().listNodes().find((n) => n.getName() === slug)?.getExtras();
    if (i === 0 && extras?.meta) fs.writeFileSync(path.join(out, 'vehicle.json'), JSON.stringify(JSON.parse(extras.meta), null, 1));
    await doc.transform(meshopt({ encoder: MeshoptEncoder, level: 'high', quantizePosition: 16, quantizeNormal: 10, quantizeTexcoord: 14, quantizeColor: 8 }));
    const file = path.join(out, `lod${i}.glb`); await io.write(file, doc);
    const emb = path.join(root, 'assets/embedded'); fs.mkdirSync(emb, { recursive: true }); fs.writeFileSync(path.join(emb, `${slug}.lod${i}.glb.gz`), zlib.gzipSync(fs.readFileSync(file), { level: 9 }));
    const chk = await validator.validateBytes(new Uint8Array(fs.readFileSync(file)), { maxIssues: 20 });
    info.lods.push({ level: i, bytes: fs.statSync(file).size, errors: chk.issues.numErrors, ...st });
  }
  fs.writeFileSync(path.join(out, 'build.json'), JSON.stringify(info, null, 1));
  console.log(slug, 'raw validation errors:', info.validator.errors, info.validator.messages.join('; '));
  for (const l of info.lods) console.log(`  LOD${l.level}  ${l.triangles} tris  ${l.primitives} prims  ${l.materials} mats  ${l.textures} tex  ${(l.bytes / 1024).toFixed(0)} KB  errors ${l.errors}`);
}
