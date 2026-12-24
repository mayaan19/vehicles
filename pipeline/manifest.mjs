// Rebuilds data/manifest.json from evidence on disk. A status is only "done" when its artefact exists and passed its check.
import fs from 'node:fs';
import path from 'node:path';
const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const I = {
  BICYCLE: 'BMX Freestyle Bicycle|Mountain Bicycle',
  BOAT: 'Sunseeker Predator 62 Speedboat|Beneteau Oceanis Sailing Yacht',
  CAR: 'Aston Martin DB5|Aston Martin Vanquish|Bugatti Veyron 16.4 Super Sport|Chevrolet Camaro Z28|Chevrolet Corvette C3|Dodge Charger|Ferrari 458 Italia|Ford Mustang Boss 302 1970|Lamborghini Aventador LP 700-4|Porsche 911 Carrera 997',
  EMERGENCY: 'Ford Crown Victoria Police Interceptor|Ford E-Series Ambulance|Pierce Arrow XT Fire Truck',
  HELICOPTER: 'Bell 206 JetRanger Helicopter|Bell 412 Helicopter',
  MOTORCYCLE: 'Harley-Davidson Breakout Cruiser|Honda CRF450X Dirt Bike',
  PICKUP: 'Ford F-100 Pickup 1972|Ford F-150 SVT Raptor',
  PLANE: 'Boeing 747-400 Jumbo Jet|Cessna 172 Skyhawk',
  SUV: 'Jeep Wrangler JK|Land Rover Range Rover',
  TRUCK: 'Garbage Truck|Peterbilt 379 Semi Truck',
  VAN: 'Ford Transit Van|Volkswagen Type 2 Surf Van',
};
// Inventory names that contradict the real vehicle. These need a ruling before research can start.
const CONFLICT = {
};
const FILED = {};
const MULTI = new Set(['Aston Martin Vanquish', 'Chevrolet Camaro Z28', 'Dodge Charger', 'Land Rover Range Rover', 'Ford Transit Van', 'Beneteau Oceanis Sailing Yacht']);
const GENERIC = new Set(['Garbage Truck']);

const slugify = (s) => s.toLowerCase().replace(/[()]/g, '').replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
const json = (p) => (fs.existsSync(p) ? JSON.parse(fs.readFileSync(p, 'utf8')) : null);
const CHOICE = json(path.join(root, 'data/choices.json')) ?? {};
let n = 0;
const vehicles = [];
for (const [category, list] of Object.entries(I)) for (const name of list.split('|')) {
  const slug = slugify(name), dir = path.join(root, 'assets/vehicles', slug);
  const dossier = json(path.join(root, 'data/dossiers', `${slug}.json`)), build = json(path.join(dir, 'build.json')), qa = json(path.join(dir, 'qa.json'));
  const glb = [0, 1, 2].every((l) => fs.existsSync(path.join(dir, `lod${l}.glb`))), cabin = !['BICYCLE', 'MOTORCYCLE'].includes(category);
  const y = (ok) => (ok ? 'done' : 'not started'), valid = !!build && build.lods.every((l) => l.errors === 0), passed = !!qa && qa.pass && !!dossier?.visualReview;
  const status = { research: y(dossier?.sources?.length), references: dossier?.images ?? 0, modelling: y(glb), exterior: y(glb), interior: !cabin || dossier?.evidence?.interior === null ? 'not applicable' : y(passed && qa.evidence?.interior >= 12), engine: category === 'BICYCLE' ? 'not applicable' : y(passed && qa.evidence?.engine >= 6), material: y(glb && build.lods[0].materials > 1), rigging: y(glb), animation: y(glb && dossier?.rigTested), export: y(glb && valid), qa: passed ? 'done' : glb ? 'open' : 'not started' };
  const flag = CONFLICT[name] ? { kind: 'conflict', text: CONFLICT[name] } : FILED[name] ? { kind: 'note', text: FILED[name] } : MULTI.has(name) ? { kind: 'choose', text: 'Several generations or sizes carry this name. One has to be chosen before research starts.' } : GENERIC.has(name) ? { kind: 'choose', text: 'No make or model is given. A specific real vehicle has to be chosen as the reference.' } : null;
  vehicles.push({ n: ++n, category, name, slug, state: passed && valid ? 'complete' : glb ? 'review' : 'queued', reference: dossier?.reference ?? null, planned: dossier ? null : CHOICE[name] ?? null, flag: dossier ? null : flag, status });
}
if (n !== 31) throw new Error(`Inventory count is ${n}, expected 31`);
const done = vehicles.filter((v) => v.state === 'complete').length;
fs.mkdirSync(path.join(root, 'data'), { recursive: true });
fs.writeFileSync(path.join(root, 'data/manifest.json'), JSON.stringify({ total: n, complete: done, next: vehicles.find((v) => v.state !== 'complete')?.name ?? null, vehicles }, null, 1));
// per-vehicle reference folders
for (const v of vehicles) {
  const d = json(path.join(root, 'data/dossiers', `${v.slug}.json`)); if (!d) continue;
  const f = path.join(root, 'references', v.category.toLowerCase(), v.slug); fs.mkdirSync(f, { recursive: true });
  fs.writeFileSync(path.join(f, 'reference_sources.json'), JSON.stringify({ vehicle: v.name, reference: d.reference, sources: d.sources, unavailable: d.unavailable, assumptions: d.assumptions }, null, 1));
}
const unplanned = vehicles.filter((v) => (v.flag?.kind === 'choose' || v.flag?.kind === 'conflict') && !v.planned).map((v) => v.name); if (unplanned.length) console.log('no proposal yet:', unplanned.join(', '));
const unknown = Object.keys(CHOICE).filter((k) => !vehicles.some((v) => v.name === k)); if (unknown.length) console.log('choices.json names not in the inventory:', unknown.join(', '));
console.log(`manifest: ${done}/${n} complete, next: ${vehicles.find((v) => v.state !== 'complete')?.name}; conflicts ${Object.keys(CONFLICT).length}, need a choice ${vehicles.filter((v) => v.flag?.kind === 'choose').length}`);
