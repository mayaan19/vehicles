# Vehicle Works

A library of individually modelled vehicles for a Three.js open-world game, with an inspection studio.
Progress lives in `data/manifest.json`. A vehicle only counts as complete when its files exist, the Khronos validator reports no errors, the measured dimensions pass, and it was reviewed against its reference.

## Files

| Path | Contents |
| --- | --- |
| `assets/vehicles/<slug>/` | `lod0-2.glb`, `vehicle.json` (rig, physics, collision), `build.json`, `qa.json` |
| `data/dossiers/<slug>.json` | Reference vehicle, sources, published figures, assumptions, missing views |
| `references/<category>/<slug>/` | Source list, plus the photographs whose licence allows redistribution |
| `pipeline/kernel.py` | Shared tooling: lofts, sweeps, welds, lacing, chain, fusing, AO, export, body-panel surfaces (`cage`, `Skin`), wheels, lamps, photo overlay. No vehicle geometry |
| `pipeline/vehicles/<category>/<slug>.py` | One modelling file per vehicle |
| `src/studio/` | Three.js stage, lighting and rig controllers |

GLB conventions: metres, +Z forward, +Y up, origin on the ground between the wheels. Moving parts sit under named pivot nodes.

## Making the next vehicle

Run `pipeline/setup.sh` once on a new machine. Names that fit several real vehicles have a proposed reference in `data/choices.json`. Change an entry there before its research starts. `node pipeline/manifest.mjs` prints the next vehicle in order.

1. Research it and write `data/dossiers/<slug>.json`.
2. Model it in `pipeline/vehicles/<category>/<slug>.py`. Run with `over` for the photo overlay, `prev` for previews, `export` to bake and write the raw GLB.
3. `node pipeline/pack.mjs <slug>` builds the LODs and validates them.
4. `node pipeline/verify.mjs <slug>` measures the export against the published figures.
5. `npm run build`, then `node pipeline/shoot.mjs <slug> out.jpg hero right ...` renders it in the real viewer. Look at the result, then record the review in the dossier.
6. `node pipeline/manifest.mjs` updates the manifest.

A new vehicle family also needs a controller in `src/studio/`. Bicycles (`rig.ts`), boats (`boatRig.ts`) and road vehicles (`roadRig.ts`) have one. Emergency vehicles, pickups, SUVs, vans and trucks can use the road controller. Motorcycles, helicopters and planes still need theirs, plus a budget in `FAMILY` in `pipeline/pack.mjs`.

`over3` in `kernel.py` solves the camera of a three-quarter photograph from a few known points and stacks photo, render and blend. Use it when no true side view exists.

Reference photographs are credited in each dossier. The parking-lot HDRI is by Jacopo Voltolina (Poly Haven, CC0).
