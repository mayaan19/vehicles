import * as THREE from 'three';
import { sample, type Joint, type RigControl, type VehicleMeta } from './rig';

/** Cars, vans and trucks: rolling wheels, steered front axle, steering wheel, doors, lids and suspension travel. */
export interface RoadRigMeta {
  type: 'road';
  /** Front axle first, rear axle last. */
  wheels: { node: string; radius: number; driven: boolean }[];
  /** Kingpin nodes, each with its own share of the lock (inner and outer wheel differ). */
  steer: { limit: number; nodes: string[]; wheel?: string; ratio?: number; base?: number; track?: number };
  joints?: Joint[];
  maxSpeed?: number;
  spinners?: { node: string; axis: [number, number, number]; ratio: number }[];
}

const X = new THREE.Vector3(1, 0, 0);
const Y = new THREE.Vector3(0, 1, 0);
const D2R = Math.PI / 180;

export class RoadRig {
  readonly controls: RigControl[];
  pedalling = true;
  private value: Record<string, number> = {};
  private rest = new Map<string, { o: THREE.Object3D; q: THREE.Quaternion; p: THREE.Vector3; s: THREE.Vector3 }>();
  private dist = 0;
  private moving = true;
  private q = new THREE.Quaternion();
  private v = new THREE.Vector3();

  constructor(root: THREE.Object3D, readonly meta: VehicleMeta<RoadRigMeta>) {
    const r = meta.rig;
    const names = [...r.wheels.map((w) => w.node), ...r.steer.nodes, r.steer.wheel ?? '', ...(r.spinners ?? []).map((s) => s.node)];
    for (const j of r.joints ?? []) names.push(j.node, ...(j.drives ?? []).map((d) => d.node));
    for (const n of names) {
      const o = n && root.getObjectByName(n);
      if (o) this.rest.set(n, { o, q: o.quaternion.clone(), p: o.position.clone(), s: o.scale.clone() });
    }
    this.controls = [
      { id: 'speed', label: 'Road speed', min: 0, max: r.maxSpeed ?? 120, step: 1, unit: 'km/h', value: 0 },
      { id: 'steer', label: 'Steering', min: -r.steer.limit, max: r.steer.limit, step: 1, unit: '°', value: 0 },
      ...(r.joints ?? []).map((j) => ({ id: j.id, label: j.label, min: j.min, max: j.max, step: (j.max - j.min) / 100, unit: j.unit, value: j.start ?? 0 })),
    ];
    this.controls.forEach((c) => (this.value[c.id] = c.value));
  }

  private spin(name: string, axis: THREE.Vector3, angle: number) {
    const r = this.rest.get(name);
    if (r) r.o.quaternion.copy(r.q).multiply(this.q.setFromAxisAngle(axis, angle));
  }

  private apply(d: { node: string; axis: [number, number, number]; kind: string }, out: number) {
    const r = this.rest.get(d.node);
    if (!r) return;
    this.v.set(...d.axis);
    if (d.kind === 'rotate') this.spin(d.node, this.v, out * D2R);
    else if (d.kind === 'slide') r.o.position.copy(r.p).add(this.v.multiplyScalar(out / 1000).applyQuaternion(r.q));
    else r.o.scale.copy(r.s).multiply(this.v.multiplyScalar(out).addScalar(1));
  }

  set(id: string, v: number) {
    this.value[id] = v;
    const c = this.controls.find((k) => k.id === id);
    if (c) c.value = v;
    this.moving = true;
  }

  get speed() {
    return this.value.speed;
  }

  /** Ackermann angle for a kingpin at lateral position x (metres, + is left) when the axle centre turns by a. */
  private lock(a: number, x: number) {
    const { base } = this.meta.rig.steer;
    if (!base || Math.abs(a) < 1e-4) return a;
    return Math.atan(base / (base / Math.tan(a) - x));
  }

  update(dt: number): boolean {
    const r = this.meta.rig;
    const v = this.value.speed / 3.6;
    if (v > 0) this.moving = true;
    if (!this.moving) return false;
    this.moving = v > 0;
    this.dist += v * dt;
    for (const w of r.wheels) this.spin(w.node, X, this.dist / w.radius);
    for (const s of r.spinners ?? []) this.spin(s.node, this.v.set(...s.axis).clone(), this.dist * s.ratio);
    const a = this.value.steer * D2R;
    for (const n of r.steer.nodes) this.spin(n, Y, this.lock(a, this.rest.get(n)?.p.x ?? 0));
    if (r.steer.wheel) this.spin(r.steer.wheel, Y, a * (r.steer.ratio ?? 15));
    for (const j of r.joints ?? []) {
      this.apply(j, sample(this.value[j.id], j.curve));
      for (const d of j.drives ?? []) this.apply(d, sample(this.value[j.id], d.curve) * (d.ratio ?? 1));
    }
    return true;
  }
}
