import * as THREE from 'three';
import { BoatRig, type BoatRigMeta } from './boatRig';
import { RoadRig, type RoadRigMeta } from './roadRig';

export interface Joint {
  id: string;
  label: string;
  node: string;
  axis: [number, number, number];
  kind: 'rotate' | 'slide' | 'scale';
  /** Resting input when it is not zero (a furled sail, a raised drive). */
  start?: number;
  min: number;
  max: number;
  unit: string;
  /** Sampled input to output for the joint's own node. Without it the input is used directly (degrees or millimetres). */
  curve?: [number, number][];
  /** Other nodes driven from the same input, with a ratio or a sampled curve [input, output][]. */
  drives?: { node: string; axis: [number, number, number]; kind: 'rotate' | 'slide' | 'scale'; ratio?: number; curve?: [number, number][] }[];
}

export interface BicycleRigMeta {
  type: 'bicycle';
  wheels: { node: string; radius: number; driven: boolean }[];
  steer: { node: string; limit: number };
  crank: { node: string; ratio: number; pedals: string[]; coaster?: boolean; fixed?: boolean };
  chain?: { node: string; teeth: number; spin?: { node: string; teeth: number; dir: number }[] };
  joints?: Joint[];
  /** True when wheels move relative to the frame: enables ground contact solving and live chain tension. */
  suspension?: boolean;
}

export interface Figure {
  value: number;
  unit?: string;
  source?: string;
  note?: string;
  approx?: boolean;
}

export interface VehicleMeta<R = BicycleRigMeta | BoatRigMeta | RoadRigMeta> {
  slug: string;
  name: string;
  category: string;
  index: number;
  dimensions: { length: number; width: number; height: number; wheelbase?: number; draft?: number };
  mass?: number;
  /** Waterplane outline of a boat, metres, x to port and z forward. */
  waterline?: [number, number][];
  views?: { id: string; label: string; eye: [number, number, number]; target: [number, number, number]; fov: number; inside?: number }[];
  rig: R;
  physics: { com: [number, number, number]; colliders: unknown[]; propulsion?: { type: string; engines: string }; maxSpeed?: Figure; acceleration?: Figure; turnRate?: Figure; passengers?: Figure; buoyancy?: [number, number, number][] };
}

export interface RigControl {
  id: string;
  label: string;
  min: number;
  max: number;
  step: number;
  unit: string;
  value: number;
}

const X = new THREE.Vector3(1, 0, 0);
const Y = new THREE.Vector3(0, 1, 0);
const D2R = Math.PI / 180;

export function sample(v: number, c?: [number, number][]) {
  if (!c) return v;
  const k = Math.max(1, c.findIndex((p) => p[0] >= v));
  const [x0, y0] = c[k - 1];
  const [x1, y1] = c[k];
  return y0 + ((y1 - y0) * (v - x0)) / (x1 - x0 || 1);
}

/** A live chain line: circles in travel order. rho > 0 when the circle centre lies on the right of travel. */
interface LiveChain {
  circles: { node: string; r: number; x: number; s: 1 | -1 }[];
  cage: { node: string; range: [number, number] };
}

/** Tangent belt round circles in the (z forward, y up) plane, with the lateral position blended along each straight run. */
function belt(c: { z: number; y: number; r: number; x: number }[]): THREE.Vector3[] {
  const n = c.length;
  const tan: [number, number, number, number][] = [];
  for (let i = 0; i < n; i++) {
    const a = c[i];
    const b = c[(i + 1) % n];
    const dz = b.z - a.z;
    const dy = b.y - a.y;
    const g = Math.atan2(dy, dz) + Math.acos(THREE.MathUtils.clamp((a.r - b.r) / Math.hypot(dz, dy), -1, 1));
    tan.push([a.z + Math.cos(g) * a.r, a.y + Math.sin(g) * a.r, b.z + Math.cos(g) * b.r, b.y + Math.sin(g) * b.r]);
  }
  const out: THREE.Vector3[] = [];
  const T = Math.PI * 2;
  for (let i = 0; i < n; i++) {
    const q = c[i];
    const p = tan[(i + n - 1) % n];
    const e = tan[i];
    const t0 = Math.atan2(p[3] - q.y, p[2] - q.z);
    let d = Math.atan2(e[1] - q.y, e[0] - q.z) - t0;
    d = q.r > 0 ? -(((-d % T) + T) % T) : ((d % T) + T) % T;
    const k = Math.max(3, Math.ceil((Math.abs(d) * Math.abs(q.r)) / 0.003));
    for (let j = 0; j <= k; j++) out.push(new THREE.Vector3(q.x, q.y + Math.abs(q.r) * Math.sin(t0 + (d * j) / k), q.z + Math.abs(q.r) * Math.cos(t0 + (d * j) / k)));
  }
  return out;
}

/** Runs real chain links along the pitch line that was exported with the model. */
class ChainRunner {
  readonly meshes: THREE.InstancedMesh[] = [];
  private pts: THREE.Vector3[] = [];
  private len: number[] = [0];
  private total = 0;
  private pitch: number;
  private links: number;
  private slots: { mesh: THREE.InstancedMesh; parity: number; local: THREE.Matrix4 }[] = [];
  private a = new THREE.Vector3();
  private b = new THREE.Vector3();
  private m = new THREE.Matrix4();
  private bx = new THREE.Vector3();
  private by = new THREE.Vector3();
  private bz = new THREE.Vector3();

  private live: LiveChain | null;

  constructor(private node: THREE.Object3D, private root: THREE.Object3D) {
    const d = JSON.parse(node.userData.chain as string) as { links: number; pitch: number; path: [number, number, number][]; live: LiveChain | null };
    this.live = d.live;
    this.links = d.links;
    this.pitch = d.pitch;
    this.setPath(d.path.map((p) => new THREE.Vector3(...p)));
    const children = [...node.children];
    node.updateWorldMatrix(true, true);
    const inv = node.matrixWorld.clone().invert();
    for (const parity of [0, 1]) {
      const src = children.find((c) => c.userData.link === parity);
      if (!src) continue;
      const rest = this.pose(parity * this.pitch, new THREE.Matrix4()).invert();
      src.traverse((o) => {
        if (!(o instanceof THREE.Mesh)) return;
        const local = rest.clone().multiply(inv.clone().multiply(o.matrixWorld));
        const mesh = new THREE.InstancedMesh(o.geometry, o.material, Math.ceil(this.links / 2));
        mesh.name = parity ? 'chain_outer_links' : 'chain_inner_links';
        mesh.userData = { label: src.userData.label, instances: Math.ceil(this.links / 2) };
        mesh.castShadow = mesh.receiveShadow = true;
        mesh.frustumCulled = false;
        this.slots.push({ mesh, parity, local });
        this.meshes.push(mesh);
      });
    }
    children.forEach((c) => node.remove(c));
    this.meshes.forEach((m) => node.add(m));
    this.update(0);
  }

  private setPath(p: THREE.Vector3[]) {
    this.pts = [...p, p[0].clone()];
    this.len = [0];
    this.total = 0;
    for (let i = 1; i < this.pts.length; i++) this.len.push((this.total += this.pts[i].distanceTo(this.pts[i - 1])));
  }

  /** Re-solves the chain line after the suspension moved: the derailleur cage swings until the chain length fits again. */
  retension() {
    const L = this.live;
    const cage = L && this.root.getObjectByName(L.cage.node);
    if (!L || !cage) return;
    const inv = this.node.matrixWorld.clone().invert();
    const v = new THREE.Vector3();
    const solve = (a: number) => {
      cage.rotation.x = a;
      cage.updateMatrixWorld(true);
      return belt(
        L.circles.map((c) => {
          this.root.getObjectByName(c.node)!.getWorldPosition(v).applyMatrix4(inv);
          return { z: v.z, y: v.y, r: c.r * c.s, x: c.x };
        }),
      );
    };
    const size = (p: THREE.Vector3[]) => p.reduce((s, q, i) => s + q.distanceTo(p[(i + 1) % p.length]), 0);
    const want = this.links * this.pitch;
    let [lo, hi] = L.cage.range;
    const up = size(solve(hi)) > size(solve(lo));
    let path = solve(lo);
    for (let i = 0; i < 16; i++) {
      const mid = (lo + hi) / 2;
      path = solve(mid);
      if (size(path) > want === up) hi = mid;
      else lo = mid;
    }
    this.setPath(path);
  }

  private at(s: number, out: THREE.Vector3) {
    s = ((s % this.total) + this.total) % this.total;
    let lo = 0;
    let hi = this.len.length - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (this.len[mid] <= s) lo = mid;
      else hi = mid;
    }
    return out.copy(this.pts[lo]).lerp(this.pts[hi], (s - this.len[lo]) / Math.max(1e-9, this.len[hi] - this.len[lo]));
  }

  private pose(s: number, out: THREE.Matrix4) {
    this.at(s, this.a);
    this.at(s + this.pitch, this.b);
    this.bz.copy(this.b).sub(this.a).normalize();
    this.bx.copy(X).addScaledVector(this.bz, -this.bz.x).normalize();
    this.by.crossVectors(this.bz, this.bx);
    return out.makeBasis(this.bx, this.by, this.bz).setPosition(this.a);
  }

  update(offset: number) {
    for (const s of this.slots) {
      for (let i = 0; i < s.mesh.count; i++) s.mesh.setMatrixAt(i, this.pose((i * 2 + s.parity) * this.pitch + offset, this.m).multiply(s.local));
      s.mesh.instanceMatrix.needsUpdate = true;
    }
  }

  get linkPitch() {
    return this.pitch;
  }
}

/** Kinematic controller for human-powered two-wheelers. Purely visual: a physics engine can drive the same setters. */
export class BicycleRig {
  readonly controls: RigControl[];
  readonly chain: ChainRunner | null = null;
  pedalling = true;
  private value: Record<string, number> = {};
  private rest = new Map<THREE.Object3D, { q: THREE.Quaternion; p: THREE.Vector3 }>();
  private wheel = 0;
  private crank = 0;
  private moving = true;
  private q = new THREE.Quaternion();
  private v = new THREE.Vector3();

  constructor(private root: THREE.Object3D, readonly meta: VehicleMeta<BicycleRigMeta>) {
    const r = meta.rig;
    const names = [r.steer.node, r.crank.node, ...r.crank.pedals, ...r.wheels.map((w) => w.node), ...(r.chain?.spin ?? []).map((s) => s.node)];
    for (const j of r.joints ?? []) names.push(j.node, ...(j.drives ?? []).map((d) => d.node));
    for (const n of names) {
      const o = root.getObjectByName(n);
      if (o) this.rest.set(o, { q: o.quaternion.clone(), p: o.position.clone() });
    }
    const cn = r.chain && root.getObjectByName(r.chain.node);
    if (cn?.userData.chain) this.chain = new ChainRunner(cn, root);
    this.controls = [
      { id: 'speed', label: 'Road speed', min: 0, max: 45, step: 0.5, unit: 'km/h', value: 0 },
      { id: 'steer', label: 'Steering', min: -r.steer.limit, max: r.steer.limit, step: 1, unit: '°', value: 0 },
      { id: 'crank', label: 'Crank position', min: 0, max: 360, step: 1, unit: '°', value: 0 },
      ...(r.joints ?? []).map((j) => ({ id: j.id, label: j.label, min: j.min, max: j.max, step: (j.max - j.min) / 100, unit: j.unit, value: 0 })),
    ];
    this.controls.forEach((c) => (this.value[c.id] = c.value));
  }

  private node(name: string) {
    return this.root.getObjectByName(name);
  }

  private spin(name: string, axis: THREE.Vector3, angle: number) {
    const o = this.node(name);
    const r = o && this.rest.get(o);
    if (o && r) o.quaternion.copy(r.q).multiply(this.q.setFromAxisAngle(axis, angle));
  }

  private slide(name: string, axis: THREE.Vector3, dist: number) {
    const o = this.node(name);
    const r = o && this.rest.get(o);
    if (o && r) o.position.copy(r.p).add(this.v.copy(axis).multiplyScalar(dist).applyQuaternion(r.q));
  }

  set(id: string, v: number) {
    if (id === 'crank') {
      const d = v * D2R - this.crank;
      this.crank = v * D2R;
      if (this.meta.rig.crank.fixed || d > 0) this.wheel += d * this.meta.rig.crank.ratio;
    }
    this.value[id] = v;
    const c = this.controls.find((k) => k.id === id);
    if (c) c.value = v;
    this.moving = true;
  }

  /** Puts both tyres back on the ground after the suspension moved, so the chassis sinks and pitches. */
  private settle() {
    const [f, b] = this.meta.rig.wheels;
    this.root.position.y = 0;
    this.root.rotation.x = 0;
    this.root.updateMatrixWorld(true);
    const pf = this.node(f.node)!.getWorldPosition(new THREE.Vector3());
    const pb = this.node(b.node)!.getWorldPosition(new THREE.Vector3());
    const a = Math.atan2(pf.y - f.radius - (pb.y - b.radius), pf.z - pb.z);
    this.root.rotation.x = a;
    this.root.position.y = b.radius - (pb.y * Math.cos(a) - pb.z * Math.sin(a));
    this.root.updateMatrixWorld(true);
  }

  get speed() {
    return this.value.speed;
  }

  /** Advances the rig. Returns true while something moved. */
  update(dt: number): boolean {
    const r = this.meta.rig;
    const v = this.value.speed / 3.6;
    if (v > 0) {
      const w = (v / r.wheels[0].radius) * dt;
      this.wheel += w;
      if (this.pedalling || r.crank.fixed) {
        this.crank += w / r.crank.ratio;
        const c = this.controls.find((k) => k.id === 'crank')!;
        c.value = Math.round((((this.crank / D2R) % 360) + 360) % 360);
      }
      this.moving = true;
    }
    if (!this.moving) return false;
    this.moving = v > 0;
    r.wheels.forEach((w) => this.spin(w.node, X, this.wheel));
    this.spin(r.crank.node, X, this.crank);
    r.crank.pedals.forEach((p) => this.spin(p, X, -this.crank));
    this.spin(r.steer.node, Y, this.value.steer * D2R);
    for (const j of r.joints ?? []) {
      const val = this.value[j.id];
      const ax = new THREE.Vector3(...j.axis);
      const own = sample(val, j.curve);
      if (j.kind === 'rotate') this.spin(j.node, ax, own * D2R);
      else this.slide(j.node, ax, own / 1000);
      for (const d of j.drives ?? []) {
        const out = sample(val, d.curve) * (d.ratio ?? 1);
        const dx = new THREE.Vector3(...d.axis);
        if (d.kind === 'rotate') this.spin(d.node, dx, out * D2R);
        else this.slide(d.node, dx, out / 1000);
      }
    }
    if (r.suspension) this.settle();
    if (this.chain && r.chain) {
      if (r.suspension) this.chain.retension();
      this.chain.update((this.crank / (2 * Math.PI)) * r.chain.teeth * this.chain.linkPitch);
      for (const s of r.chain.spin ?? []) this.spin(s.node, X, (this.crank * r.chain.teeth * s.dir) / s.teeth);
    }
    return true;
  }
}

/** Controller registry. A vehicle family gets its controller when its first asset is built, so none ships untested. */
export function createRig(root: THREE.Object3D, meta: VehicleMeta): BicycleRig | BoatRig | RoadRig {
  if (meta.rig.type === 'bicycle') return new BicycleRig(root, meta as VehicleMeta<BicycleRigMeta>);
  if (meta.rig.type === 'boat') return new BoatRig(root, meta as VehicleMeta<BoatRigMeta>);
  if (meta.rig.type === 'road') return new RoadRig(root, meta as VehicleMeta<RoadRigMeta>);
  throw new Error(`No controller for rig type ${(meta.rig as { type: string }).type}`);
}
