// Packs raw Blender exports into game-ready GLBs: dedup, LOD chain, WebP textures, meshopt compression, Khronos validation.
// usage: node pipeline/pack.mjs <slug> [<slug> ...]
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';
import { dedup, prune, weld, simplifyPrimitive, textureCompress, meshopt, unpartition } from '@gltf-transform/functions';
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
  for (const [i, L] of LODS.entries()) {
    const doc = await io.read(src);
    await doc.transform(dedup(), weld(), unpartition());
    if (L.ratio < 1) reduce(doc, L);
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
