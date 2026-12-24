import * as THREE from 'three';
import type { Joint, RigControl, VehicleMeta } from './rig';

export interface LightGroup {
  id: string;
  label: string;
  /** Lens materials that glow when the group is switched on. */
  materials: string[];
  points: { at: [number, number, number]; color: string; power: number; reach: number }[];
}

export interface BoatRigMeta {
  type: 'boat';
  kind: 'planing' | 'displacement' | 'sail' | 'rib' | 'jet';
  props: { node: string; dir: number }[];
  propAxis: [number, number, number];
  helm: { node: string; turns: number }[];
  /** Drives, rudders or the steering nozzle. Positive input turns the boat to starboard. */
  steer: { nodes: string[]; limit: number };
  /** Personal watercraft steer with a handlebar instead of a wheel. */
  handlebar?: { node: string; ratio: number };
  throttle?: { nodes: string[]; angle: number };
  wipers?: { node: string; min: number; max: number }[];
  spinners?: { node: string; rpm: number; label: string }[];
  joints?: Joint[];
  lights?: LightGroup[];
  /** Display heel under full sail, degrees to leeward. */
  heel?: number;
}

export interface RigSwitch {
  id: string;
  label: string;
  on: boolean;
}

const D2R = Math.PI / 180;

function sample(v: number, c?: [number, number][]) {
  if (!c) return v;
  const k = Math.max(1, c.findIndex((p) => p[0] >= v));
  const [x0, y0] = c[k - 1];
  const [x1, y1] = c[k];
  return y0 + ((y1 - y0) * (v - x0)) / (x1 - x0 || 1);
}

/**
 * Kinematic controller for boats: helm, drives or rudders, propellers, hatches, doors, sails, wipers and lights.
 * It only poses the model. It is not water physics: a buoyancy solver can drive the same setters.
 */
export class BoatRig {
  readonly controls: RigControl[];
  readonly switches: RigSwitch[] = [];
  pedalling = false;
  private rest = new Map<string, { o: THREE.Object3D; q: THREE.Quaternion; p: THREE.Vector3; s: THREE.Vector3 }>();
  private now: Record<string, number> = {};
  private want: Record<string, number> = {};
  private lit = new Map<string, { mats: { m: THREE.MeshStandardMaterial; k: number }[]; lamps: { l: THREE.PointLight; k: number }[] }>();
  private shaft = 0;
  private sweep = 0;
  private scan = 0;
  private fresh = true;
  private q = new THREE.Quaternion();
  private v = new THREE.Vector3();

  constructor(private root: THREE.Object3D, readonly meta: VehicleMeta<BoatRigMeta>) {
    const r = meta.rig;
    this.controls = [
      { id: 'throttle', label: 'Throttle', min: -40, max: 100, step: 1, unit: '%', value: 0 },
      { id: 'steer', label: r.kind === 'sail' ? 'Rudder' : 'Steering', min: -r.steer.limit, max: r.steer.limit, step: 1, unit: '°', value: 0 },
      ...(r.joints ?? []).map((j) => ({ id: j.id, label: j.label, min: j.min, max: j.max, step: (j.max - j.min) / 100, unit: j.unit, value: j.start ?? Math.max(0, j.min) })),
    ];
    this.controls.forEach((c) => (this.now[c.id] = this.want[c.id] = c.value));
    if (r.wipers?.length) this.switches.push({ id: 'wipers', label: 'Windscreen wipers', on: false });
    for (const s of r.spinners ?? []) this.switches.push({ id: `spin:${s.node}`, label: s.label, on: false });

    const byName = new Map<string, Set<THREE.MeshStandardMaterial>>();
    root.traverse((o) => {
      if (!(o instanceof THREE.Mesh)) return;
      const m = o.material as THREE.MeshStandardMaterial;
      if (m.name.startsWith('light_')) byName.set(m.name, (byName.get(m.name) ?? new Set()).add(m));
    });
    for (const g of r.lights ?? []) {
      const mats = g.materials.flatMap((n) => [...(byName.get(n) ?? [])]).map((m) => ({ m, k: m.emissiveIntensity || 1 }));
      const lamps = g.points.map((p) => {
        const l = new THREE.PointLight(p.color, 0, p.reach, 1.6);
        l.position.set(...p.at);
        l.visible = false;
        root.add(l);
        return { l, k: p.power };
      });
      this.lit.set(g.id, { mats, lamps });
      this.switches.push({ id: g.id, label: g.label, on: false });
      this.glow(g.id, false);
    }
  }

  private pivot(name: string) {
    let r = this.rest.get(name);
    if (!r) {
      const o = this.root.getObjectByName(name);
      if (!o) return undefined;
      r = { o, q: o.quaternion.clone(), p: o.position.clone(), s: o.scale.clone() };
      this.rest.set(name, r);
    }
    return r;
  }

  private turn(name: string, axis: [number, number, number], deg: number) {
    const r = this.pivot(name);
    if (r) r.o.quaternion.copy(r.q).multiply(this.q.setFromAxisAngle(this.v.set(...axis).normalize(), deg * D2R));
  }

  private move(name: string, axis: [number, number, number], mm: number) {
    const r = this.pivot(name);
    if (r) r.o.position.copy(r.p).add(this.v.set(...axis).multiplyScalar(mm / 1000).applyQuaternion(r.q));
  }

  /** Furling and folding: shrinks the part along the marked axes. */
  private furl(name: string, axis: [number, number, number], pct: number) {
    const r = this.pivot(name);
    if (!r) return;
    const k = Math.max(0.012, pct / 100);
    r.o.scale.set(axis[0] ? r.s.x * k : r.s.x, axis[1] ? r.s.y * k : r.s.y, axis[2] ? r.s.z * k : r.s.z);
    r.o.visible = pct > 1.5;
  }

  private glow(id: string, on: boolean) {
    const g = this.lit.get(id);
    g?.mats.forEach(({ m, k }) => (m.emissiveIntensity = k * (on ? 7 : 0.1)));
    g?.lamps.forEach(({ l, k }) => {
      l.visible = on;
      l.intensity = on ? k : 0;
    });
  }

  set(id: string, v: number) {
    this.want[id] = v;
    const c = this.controls.find((k) => k.id === id);
    if (c) c.value = v;
    this.fresh = true;
  }

  toggle(id: string, on: boolean) {
    const s = this.switches.find((k) => k.id === id);
    if (!s) return;
    s.on = on;
    this.glow(id, on);
    this.fresh = true;
  }

  private on(id: string) {
    return this.switches.some((s) => s.id === id && s.on);
  }

  /** Share of the sail area that is set, 0 to 1. Drives the display heel only. */
  get canvas() {
    const s = (this.meta.rig.joints ?? []).filter((j) => j.kind === 'scale');
    return s.length ? s.reduce((a, j) => a + (this.now[j.id] ?? 0) / 100, 0) / s.length : 0;
  }

  get speed() {
    return this.want.throttle;
  }

  /** Eases every joint towards its input. dt = 0 jumps straight to the target. Returns true while something moved. */
  update(dt: number): boolean {
    const r = this.meta.rig;
    const k = dt === 0 ? 1 : 1 - Math.exp(-dt * 7);
    let busy = this.fresh;
    this.fresh = false;
    for (const id of Object.keys(this.want)) {
      const d = this.want[id] - this.now[id];
      if (d === 0) continue;
      const span = this.controls.find((c) => c.id === id);
      this.now[id] = Math.abs(d) < ((span?.max ?? 1) - (span?.min ?? 0)) * 0.001 ? this.want[id] : this.now[id] + d * k;
      busy = true;
    }
    const thr = this.now.throttle;
    if (thr !== 0) {
      this.shaft += (thr / 100) * dt * 360 * 5.5;
      busy = true;
    }
    if (this.on('wipers')) {
      this.sweep += dt * 3.4;
      busy = true;
    } else if (this.sweep) {
      this.sweep = 0;
      busy = true;
    }
    for (const s of r.spinners ?? []) if (this.on(`spin:${s.node}`)) busy = true;
    if (!busy) return false;

    for (const p of r.props) this.turn(p.node, r.propAxis, this.shaft * p.dir);
    for (const n of r.steer.nodes) this.turn(n, [0, 1, 0], this.now.steer);
    for (const h of r.helm) this.turn(h.node, [0, 1, 0], (-this.now.steer / r.steer.limit) * h.turns * 180);
    if (r.handlebar) this.turn(r.handlebar.node, [0, 1, 0], -this.now.steer * r.handlebar.ratio);
    for (const n of r.throttle?.nodes ?? []) this.turn(n, [0, 1, 0], (thr / 100) * (r.throttle?.angle ?? 45));
    for (const w of r.wipers ?? []) this.turn(w.node, [0, 1, 0], this.sweep ? w.min + (w.max - w.min) * (0.5 - 0.5 * Math.cos(this.sweep)) : 0);
    this.scan += dt;
    for (const s of r.spinners ?? []) if (this.on(`spin:${s.node}`)) this.turn(s.node, [0, 1, 0], this.scan * s.rpm * 6);
    for (const j of r.joints ?? []) {
      const val = this.now[j.id];
      this.pose(j.kind, j.node, j.axis, sample(val, j.curve));
      for (const d of j.drives ?? []) this.pose(d.kind, d.node, d.axis, sample(val, d.curve) * (d.ratio ?? 1));
    }
    return true;
  }

  private pose(kind: Joint['kind'], node: string, axis: [number, number, number], v: number) {
    if (kind === 'rotate') this.turn(node, axis, v);
    else if (kind === 'slide') this.move(node, axis, v);
    else this.furl(node, axis, v);
  }
}
