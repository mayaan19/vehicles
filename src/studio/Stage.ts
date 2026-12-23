import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';
import { ContactShadow, ENVS, EnvironmentSet, floorTexture, gradientTexture, type EnvId } from './environment';
import { createRig, type BicycleRig, type RigControl, type VehicleMeta } from './rig';

export type Mode = 'beauty' | 'clay' | 'wire' | 'normals' | 'uv' | 'ao';
export const MODES: { id: Mode; label: string }[] = [
  { id: 'beauty', label: 'Final' },
  { id: 'clay', label: 'Clay' },
  { id: 'wire', label: 'Wireframe' },
  { id: 'normals', label: 'Normals' },
  { id: 'uv', label: 'UV checker' },
  { id: 'ao', label: 'Baked AO' },
];

export interface ViewDef {
  id: string;
  label: string;
  dir?: [number, number, number];
  eye?: [number, number, number];
  target?: [number, number, number];
  fov: number;
}
export const VIEWS: ViewDef[] = [
  { id: 'hero', label: 'Front ¾', dir: [-0.8, 0.27, 0.62], fov: 24 },
  { id: 'right', label: 'Right', dir: [-1, 0.03, 0], fov: 12 },
  { id: 'left', label: 'Left', dir: [1, 0.03, 0], fov: 12 },
  { id: 'front', label: 'Front', dir: [0, 0.06, 1], fov: 12 },
  { id: 'rear', label: 'Rear', dir: [0, 0.06, -1], fov: 12 },
  { id: 'rear34', label: 'Rear ¾', dir: [-0.72, 0.3, -0.7], fov: 24 },
  { id: 'top', label: 'Top', dir: [-0.002, 1, 0], fov: 14 },
  { id: 'under', label: 'Underside', dir: [-0.002, -1, 0], fov: 14 },
];

/** Long lens, straight from the right: as close to orthographic as a studio side shot. */
const PHOTO_VIEW: ViewDef = { id: 'photo', label: 'Photo match', dir: [-1, 0, 0], fov: 5 };

export interface PartInfo {
  id: number;
  name: string;
  label: string;
  group: string;
  material: string;
  tris: number;
  hidden: boolean;
}
export interface MatInfo {
  name: string;
  color: string;
  metal: number;
  rough: number;
  coat: number;
  maps: string[];
  parts: number;
}
export interface Snapshot {
  slug: string | null;
  loading: boolean;
  error: string | null;
  lod: number;
  tris: number;
  parts: PartInfo[];
  materials: MatInfo[];
  controls: RigControl[];
  selected: number | null;
  isolated: boolean;
  mode: Mode;
  env: EnvId;
  view: string;
  views: ViewDef[];
  explode: number;
  dims: boolean;
  pedalling: boolean;
  meta: VehicleMeta | null;
  match: number;
}

export interface PhotoMatch {
  url: string;
  width: number;
  height: number;
  rear: [number, number];
  front: [number, number];
}

const EMPTY: Snapshot = { slug: null, loading: false, error: null, lod: 0, tris: 0, parts: [], materials: [], controls: [], selected: null, isolated: false, mode: 'beauty', env: 'studio', view: 'hero', views: VIEWS, explode: 0, dims: false, pedalling: true, meta: null, match: 0 };
const MARK = new THREE.Color('#c8281e');
const GROUPS: Record<string, string> = { frame: 'Frame', steer: 'Front end', wheel_front: 'Front wheel', wheel_rear: 'Rear wheel', crank: 'Cranks', chain: 'Chain' };

interface Part {
  mesh: THREE.Mesh;
  material: THREE.Material;
  p0: THREE.Vector3;
  shift: THREE.Vector3;
  center: THREE.Vector3;
}

export class Stage {
  private snap: Snapshot = EMPTY;
  private listeners = new Set<() => void>();
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(24, 1, 0.02, 80);
  private controls: OrbitControls;
  private composer: EffectComposer;
  private bloom: UnrealBloomPass;
  private envs: EnvironmentSet;
  private key = new THREE.DirectionalLight('#fff', 1.5);
  private floor: THREE.Mesh;
  private catcher: THREE.Mesh;
  private contact: ContactShadow;
  private root: THREE.Object3D | null = null;
  private rig: BicycleRig | null = null;
  private parts: Part[] = [];
  private box = new THREE.Box3();
  private cloud: THREE.Vector3[] = [];
  private dimPts: THREE.Vector3[] = [];
  private dimGroup = new THREE.Group();
  private labels: { el: HTMLElement; pos: THREE.Vector3; follow?: THREE.Mesh }[] = [];
  private token = 0;
  private dirty = 4;
  private shadowDirty = true;
  private raf = 0;
  private last = 0;
  private tween: { t: number; dur: number; from: THREE.Spherical; to: THREE.Spherical; tf: THREE.Vector3; tt: THREE.Vector3; ff: number; ft: number } | null = null;
  private ro: ResizeObserver;
  private slow = 0;
  private aux: Record<string, THREE.Material> = {};
  private photo: { group: THREE.Group; plane: THREE.Plane; z0: number; z1: number; tex: THREE.Texture } | null = null;
  private still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  readonly quality: 'high' | 'low';

  constructor(private host: HTMLElement, private layer: HTMLElement, private fetchModel: (slug: string, lod: number) => Promise<ArrayBuffer> | undefined, quality?: 'high' | 'low') {
    const small = Math.min(window.innerWidth, window.innerHeight) < 600;
    this.quality = quality ?? (small ? 'low' : 'high');
    this.renderer = new THREE.WebGLRenderer({ antialias: false, powerPreference: 'high-performance' });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.toneMapping = THREE.NeutralToneMapping;
    this.renderer.shadowMap.enabled = true;
    this.renderer.localClippingEnabled = true;
    this.renderer.shadowMap.type = THREE.PCFShadowMap;
    host.appendChild(this.renderer.domElement);
    this.renderer.domElement.className = 'block h-full w-full touch-none outline-none';
    this.renderer.domElement.setAttribute('aria-label', '3D inspection view. Drag to orbit, scroll to zoom, click a part to identify it.');
    this.envs = new EnvironmentSet(this.renderer);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.zoomToCursor = true;
    this.controls.addEventListener('start', () => {
      this.tween = null;
      if (this.snap.view !== 'free') this.patch({ view: 'free' });
    });
    this.controls.addEventListener('change', () => this.touch());

    this.key.castShadow = true;
    this.key.shadow.mapSize.set(2048, 2048);
    this.key.shadow.radius = 5;
    this.key.shadow.bias = -0.0002;
    this.key.shadow.normalBias = 0.004;
    this.scene.add(this.key, this.key.target);

    this.floor = new THREE.Mesh(new THREE.CircleGeometry(1, 72).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ transparent: true, depthWrite: false }));
    this.floor.position.y = -0.002;
    this.floor.renderOrder = 0;
    this.catcher = new THREE.Mesh(new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2), new THREE.ShadowMaterial({ opacity: 0.2, depthWrite: false }));
    this.catcher.receiveShadow = true;
    this.catcher.renderOrder = 1;
    this.contact = new ContactShadow(3, 1);
    this.scene.add(this.floor, this.catcher, this.contact.plane, this.dimGroup);

    const rt = new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: 4 });
    this.composer = new EffectComposer(this.renderer, rt);
    this.bloom = new UnrealBloomPass(new THREE.Vector2(4, 4), 0.07, 0.35, 1.6);
    this.composer.addPass(new RenderPass(this.scene, this.camera));
    this.composer.addPass(this.bloom);
    this.composer.addPass(new OutputPass());

    let down: [number, number] | null = null;
    const el = this.renderer.domElement;
    el.addEventListener('pointerdown', (e) => (down = [e.clientX, e.clientY]));
    el.addEventListener('pointerup', (e) => {
      if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 5) this.pick(e);
      down = null;
    });
    this.ro = new ResizeObserver(() => this.resize());
    this.ro.observe(host);
    this.resize();
    void this.setEnv('studio');
    this.raf = requestAnimationFrame(this.frame);
  }

  // ---------------------------------------------------------------- store
  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };
  getSnapshot = () => this.snap;
  private patch(p: Partial<Snapshot>) {
    this.snap = { ...this.snap, ...p };
    this.listeners.forEach((f) => f());
  }
  private touch(n = 2) {
    this.dirty = Math.max(this.dirty, n);
  }

  // ---------------------------------------------------------------- loading
  async load(slug: string | null, lod = 0) {
    const token = ++this.token;
    const same = slug === this.snap.slug;
    if (!slug) {
      this.clear();
      this.patch({ ...EMPTY, env: this.snap.env, slug: null });
      return;
    }
    const job = this.fetchModel(slug, lod);
    if (!job) {
      this.clear();
      this.patch({ ...EMPTY, env: this.snap.env, slug, error: 'missing' });
      return;
    }
    this.patch({ loading: true, error: null });
    try {
      const buf = await job;
      const gltf = await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).parseAsync(buf, '');
      if (token !== this.token) return;
      const keep = same ? { mode: this.snap.mode, explode: this.snap.explode, dims: this.snap.dims } : { mode: this.snap.mode, explode: 0, dims: this.snap.dims };
      this.clear();
      const root = gltf.scene.getObjectByName(slug) ?? gltf.scene;
      const meta = JSON.parse(root.userData.meta as string) as VehicleMeta;
      this.root = root;
      this.scene.add(root);
      root.updateMatrixWorld(true);
      this.rig = createRig(root, meta);
      this.collect(root);
      this.box.setFromObject(root, true);
      this.sample();
      this.layoutLights();
      this.buildDims(meta);
      const views = [...VIEWS, ...(meta.views ?? [])];
      this.snap = { ...this.snap, views, meta };
      this.patch({ slug, lod, loading: false, match: 0, controls: [...this.rig.controls], parts: this.partInfo(), materials: this.matInfo(), tris: this.countTris(), selected: null, isolated: false, pedalling: true, ...keep });
      this.applyMode();
      this.applyExplode();
      this.refreshLabels();
      if (!same) this.setView('hero', true);
      this.shadowDirty = true;
      this.touch(4);
    } catch (e) {
      if (token === this.token) this.patch({ loading: false, error: e instanceof Error ? e.message : String(e) });
    }
  }

  private clear() {
    this.dropPhoto();
    if (this.root) {
      this.scene.remove(this.root);
      const mats = new Set<THREE.Material>();
      this.root.traverse((o) => {
        if (o instanceof THREE.Mesh) o.geometry.dispose();
      });
      this.parts.forEach((p) => mats.add(p.material));
      mats.forEach((m) => {
        for (const v of Object.values(m)) if (v instanceof THREE.Texture) v.dispose();
        m.dispose();
      });
    }
    this.root = null;
    this.rig = null;
    this.parts = [];
    this.setLabels([]);
    this.dimGroup.clear();
    this.shadowDirty = true;
    this.touch(4);
  }

  private collect(root: THREE.Object3D) {
    const aniso = Math.min(8, this.renderer.capabilities.getMaxAnisotropy());
    const all: THREE.Mesh[] = [];
    root.traverse((o) => {
      if (o instanceof THREE.Mesh) all.push(o);
    });
    const vc = new THREE.Box3().setFromObject(root, true).getCenter(new THREE.Vector3());
    const rank: Record<string, number> = {};
    const order = ['tyre', 'sidewall', 'rim', 'nipples', 'valve', 'spokes', 'driver', 'cassette', 'rotor', 'hub'];
    for (const mesh of all) {
      const mat = mesh.material as THREE.MeshPhysicalMaterial;
      const decal = mat.transparent && !mat.transmission;
      mesh.castShadow = !decal;
      mesh.receiveShadow = true;
      if (decal) {
        mat.polygonOffset = true;
        mat.polygonOffsetFactor = -2;
        mat.polygonOffsetUnits = -2;
        mat.depthWrite = false;
        mesh.renderOrder = 3;
      }
      for (const v of Object.values(mat)) if (v instanceof THREE.Texture) v.anisotropy = aniso;
      const b = new THREE.Box3().setFromObject(mesh);
      const c = b.getCenter(new THREE.Vector3());
      const g = this.groupOf(mesh);
      const world = new THREE.Vector3();
      if (g.startsWith('wheel_')) {
        const k = order.findIndex((w) => mesh.name.startsWith(w) || (mesh.parent?.name ?? '').startsWith(w));
        const r = k < 0 ? (rank[g] = (rank[g] ?? order.length - 1) + 1) : k;
        world.set(-0.055 * r - 0.05, 0, g === 'wheel_front' ? 0.12 : -0.12);
      } else {
        world.copy(c).sub(vc).multiplyScalar(0.55);
        world.x += Math.sign(Math.round(c.x * 60)) * 0.07;
        if (g === 'chain') world.set(-0.42, 0, 0);
        if (g === 'crank' || g.startsWith('pedal')) world.x += Math.sign(c.x || -1) * 0.2;
      }
      const q = mesh.parent!.getWorldQuaternion(new THREE.Quaternion()).invert();
      this.parts.push({ mesh, material: mat, p0: mesh.position.clone(), shift: world.applyQuaternion(q), center: c });
    }
  }

  private sample() {
    this.cloud = [];
    for (const { mesh } of this.parts) {
      if (mesh instanceof THREE.InstancedMesh) continue;
      const a = mesh.geometry.attributes.position;
      const step = Math.max(1, Math.floor(a.count / 24));
      for (let i = 0; i < a.count; i += step) this.cloud.push(new THREE.Vector3().fromBufferAttribute(a, i).applyMatrix4(mesh.matrixWorld));
    }
  }

  private groupOf(o: THREE.Object3D): string {
    let p: THREE.Object3D | null = o.parent;
    while (p && p !== this.root) {
      if (p.name && !(p as THREE.Mesh).isMesh && !p.userData.label) return p.name;
      p = p.parent;
    }
    return 'frame';
  }

  private triOf(m: THREE.Mesh) {
    const g = m.geometry;
    return ((g.index ? g.index.count : g.attributes.position.count) / 3) * (m instanceof THREE.InstancedMesh ? m.count : 1);
  }
  private countTris() {
    return Math.round(this.parts.reduce((a, p) => a + this.triOf(p.mesh), 0));
  }
  private partInfo(): PartInfo[] {
    return this.parts.map((p, id) => {
      const u = (p.mesh.userData.label as string) ?? (p.mesh.parent?.userData.label as string);
      const raw = p.mesh.userData.label || !p.mesh.parent?.userData.label ? p.mesh.name : p.mesh.parent!.name;
      const g = this.groupOf(p.mesh);
      const nice = raw.replace(/^decal_(.+?)(_[LR])?$/, 'lettering, $1$2').replace(/_/g, ' ').replace(/\b(L|R)\b/, (s) => (s === 'L' ? 'left' : 'right'));
      return { id, name: raw, label: u ?? nice.charAt(0).toUpperCase() + nice.slice(1), group: GROUPS[g] ?? g.replace(/_/g, ' ').replace(/^./, (s) => s.toUpperCase()), material: p.material.name, tris: Math.round(this.triOf(p.mesh)), hidden: !p.mesh.visible };
    });
  }
  private matInfo(): MatInfo[] {
    const m = new Map<THREE.Material, number>();
    this.parts.forEach((p) => m.set(p.material, (m.get(p.material) ?? 0) + 1));
    return [...m].map(([mat, parts]) => {
      const s = mat as THREE.MeshPhysicalMaterial;
      const maps = [s.map && 'base colour', s.normalMap && 'normal', s.roughnessMap && 'roughness', s.metalnessMap && 'metallic', s.sheen > 0 && 'sheen', s.transmission > 0 && 'transmission', s.anisotropy > 0 && 'anisotropy'].filter(Boolean) as string[];
      return { name: s.name, color: `#${s.color.getHexString()}`, metal: s.metalness, rough: s.roughness, coat: s.clearcoat ?? 0, maps, parts };
    });
  }

  // ---------------------------------------------------------------- look
  async setEnv(id: EnvId) {
    const e = ENVS.find((x) => x.id === id)!;
    const { env, backdrop } = await this.envs.get(id);
    this.scene.environment = env;
    this.scene.environmentIntensity = e.env;
    if (this.scene.background instanceof THREE.CanvasTexture) this.scene.background.dispose();
    this.scene.background = backdrop ?? gradientTexture(e.top, e.horizon);
    this.scene.backgroundBlurriness = backdrop ? 0.12 : 0;
    this.key.color.set(e.keyColor);
    this.key.intensity = e.key;
    this.key.userData.dir = e.keyDir;
    const fm = this.floor.material as THREE.MeshBasicMaterial;
    fm.map?.dispose();
    fm.map = floorTexture(e.floor);
    fm.opacity = backdrop ? 0.5 : 1;
    fm.needsUpdate = true;
    (this.catcher.material as THREE.ShadowMaterial).opacity = e.shadow;
    this.contact.opacity = e.contact;
    this.renderer.toneMappingExposure = e.exposure;
    this.layoutLights();
    this.patch({ env: id });
    this.touch(4);
  }

  private layoutLights() {
    const s = this.box.isEmpty() ? new THREE.Vector3(1, 1, 1.6) : this.box.getSize(new THREE.Vector3());
    const r = Math.max(s.x, s.y, s.z) * 0.62;
    const c = this.box.isEmpty() ? new THREE.Vector3(0, 0.5, 0) : this.box.getCenter(new THREE.Vector3());
    const d = new THREE.Vector3(...((this.key.userData.dir as [number, number, number]) ?? [-1.3, 3, 1.5])).normalize();
    this.key.position.copy(c).addScaledVector(d, r * 4);
    this.key.target.position.copy(c);
    const cam = this.key.shadow.camera;
    cam.left = cam.bottom = -r * 1.35;
    cam.right = cam.top = r * 1.35;
    cam.near = r;
    cam.far = r * 7;
    cam.updateProjectionMatrix();
    this.floor.scale.setScalar(r * 7);
    this.catcher.scale.setScalar(r * 9);
    const want = Math.max(s.x, s.z) * 1.7;
    if (Math.abs(want - this.contact.extent) > 0.15) {
      this.scene.remove(this.contact.plane);
      const o = (this.contact.plane.material as THREE.MeshBasicMaterial).opacity;
      this.contact.dispose();
      this.contact = new ContactShadow(want, Math.max(0.5, s.y * 0.75));
      this.contact.opacity = o;
      this.scene.add(this.contact.plane);
    }
    this.shadowDirty = true;
  }

  private auxMat(mode: Mode): THREE.Material {
    if (this.aux[mode]) return this.aux[mode];
    let m: THREE.Material;
    if (mode === 'normals') m = new THREE.MeshNormalMaterial();
    else if (mode === 'ao') m = new THREE.MeshBasicMaterial({ vertexColors: true });
    else if (mode === 'wire') m = new THREE.MeshBasicMaterial({ color: '#141b1e', wireframe: true, transparent: true, opacity: 0.16 });
    else if (mode === 'uv') {
      const c = document.createElement('canvas');
      c.width = c.height = 128;
      const g = c.getContext('2d')!;
      for (let i = 0; i < 64; i++) {
        g.fillStyle = (i + (i >> 3)) & 1 ? '#f4f5f5' : i % 8 < 4 ? '#c8281e' : '#2c3437';
        g.fillRect((i % 8) * 16, (i >> 3) * 16, 16, 16);
      }
      const t = new THREE.CanvasTexture(c);
      t.wrapS = t.wrapT = THREE.RepeatWrapping;
      t.repeat.set(4, 4);
      t.colorSpace = THREE.SRGBColorSpace;
      m = new THREE.MeshStandardMaterial({ map: t, roughness: 0.7 });
    } else m = new THREE.MeshStandardMaterial({ color: '#b9bec0', roughness: 0.62, vertexColors: true });
    return (this.aux[mode] = m);
  }

  private applyMode() {
    const { mode, selected, isolated } = this.snap;
    this.parts.forEach((p, i) => {
      if (mode === 'beauty') p.mesh.material = p.material;
      else p.mesh.material = this.auxMat(mode);
      if (mode !== 'beauty' && p.material.transparent) p.mesh.material = p.material;
      if (i === selected && mode === 'beauty' && !p.material.transparent) {
        const c = p.material.clone() as THREE.MeshStandardMaterial;
        c.emissive.copy(MARK);
        c.emissiveMap = null;
        c.emissiveIntensity = isolated ? 0 : 0.32;
        p.mesh.material = c;
      }
    });
    this.bloom.enabled = this.quality === 'high' && mode === 'beauty';
    this.touch(3);
  }
  setMode(mode: Mode) {
    this.patch({ mode });
    this.applyMode();
  }

  // ---------------------------------------------------------------- camera
  /** Distance and re-centred target that frame the actual silhouette, not the bounding box. */
  private fit(dir: THREE.Vector3, fov: number, target: THREE.Vector3) {
    const f = dir.clone().normalize();
    const r = new THREE.Vector3().crossVectors(new THREE.Vector3(0, 1, 0), f).normalize();
    const u = new THREE.Vector3().crossVectors(f, r);
    const tv = Math.tan((fov * Math.PI) / 360);
    const th = tv * this.camera.aspect;
    const v = new THREE.Vector3();
    const pts = this.snap.dims ? [...this.cloud, ...this.dimPts] : this.cloud;
    let d = 3;
    for (let pass = 0; pass < 5; pass++) {
      const lo = [1e9, 1e9];
      const hi = [-1e9, -1e9];
      d = 0;
      for (const p of pts) {
        v.copy(p).sub(target);
        d = Math.max(d, Math.abs(v.dot(r)) / th + v.dot(f), Math.abs(v.dot(u)) / tv + v.dot(f));
      }
      for (const p of pts) {
        v.copy(p).sub(target);
        const w = d - v.dot(f);
        const s = [v.dot(r) / w, v.dot(u) / w];
        for (const k of [0, 1]) {
          lo[k] = Math.min(lo[k], s[k]);
          hi[k] = Math.max(hi[k], s[k]);
        }
      }
      target.addScaledVector(r, ((lo[0] + hi[0]) / 2) * d).addScaledVector(u, ((lo[1] + hi[1]) / 2) * d);
    }
    return d * (this.host.clientHeight < 460 ? 1.3 : 1.2);
  }

  setView(id: string, instant = false) {
    const v = id === 'photo' ? PHOTO_VIEW : this.snap.views.find((x) => x.id === id);
    if (this.photo && id !== 'photo') {
      this.dropPhoto();
      this.patch({ match: 0 });
    }
    if (!v || this.box.isEmpty()) return;
    let target: THREE.Vector3;
    let off: THREE.Vector3;
    if (v.eye && v.target) {
      target = new THREE.Vector3(...v.target);
      off = new THREE.Vector3(...v.eye).sub(target);
      if (this.camera.aspect < 1) off.multiplyScalar(1 / Math.max(0.55, this.camera.aspect));
    } else {
      target = this.box.getCenter(new THREE.Vector3());
      const dir = new THREE.Vector3(...v.dir!).normalize();
      off = dir.multiplyScalar(this.fit(dir, v.fov, target));
    }
    const to = new THREE.Spherical().setFromVector3(off);
    const from = new THREE.Spherical().setFromVector3(this.camera.position.clone().sub(this.controls.target));
    while (to.theta - from.theta > Math.PI) from.theta += 2 * Math.PI;
    while (to.theta - from.theta < -Math.PI) from.theta -= 2 * Math.PI;
    this.controls.minDistance = 0.06;
    this.controls.maxDistance = to.radius * 3 + 2;
    this.patch({ view: id });
    if (instant || this.still) {
      this.tween = null;
      this.camera.fov = v.fov;
      this.camera.position.copy(target).add(off);
      this.controls.target.copy(target);
      this.camera.updateProjectionMatrix();
      this.controls.update();
    } else this.tween = { t: 0, dur: 0.75, from, to, tf: this.controls.target.clone(), tt: target, ff: this.camera.fov, ft: v.fov };
    this.touch(3);
  }

  zoom(k: number) {
    this.tween = null;
    this.camera.position.sub(this.controls.target).multiplyScalar(k).add(this.controls.target);
    this.touch(3);
  }

  // ---------------------------------------------------------------- inspection
  private pick(e: PointerEvent) {
    const r = this.renderer.domElement.getBoundingClientRect();
    const ray = new THREE.Raycaster();
    ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), this.camera);
    const hit = ray.intersectObjects(this.parts.filter((p) => p.mesh.visible).map((p) => p.mesh), false)[0];
    this.select(hit ? this.parts.findIndex((p) => p.mesh === hit.object) : null);
  }
  select(id: number | null) {
    if (this.snap.isolated) this.setIsolated(false);
    this.patch({ selected: id });
    this.applyMode();
    this.refreshLabels();
  }
  setIsolated(on: boolean) {
    const s = this.snap.selected;
    this.parts.forEach((p, i) => (p.mesh.visible = !on || i === s));
    this.patch({ isolated: on && s !== null, parts: this.partInfo() });
    this.applyMode();
    this.shadowDirty = true;
  }
  togglePart(id: number) {
    this.parts[id].mesh.visible = !this.parts[id].mesh.visible;
    this.patch({ parts: this.partInfo() });
    this.shadowDirty = true;
    this.touch(3);
  }
  setExplode(t: number) {
    this.patch({ explode: t });
    this.applyExplode();
    this.root?.updateMatrixWorld(true);
    this.sample();
    if (this.isWhole()) this.setView(this.snap.view, true);
  }
  private applyExplode() {
    this.parts.forEach((p) => p.mesh.position.copy(p.p0).addScaledVector(p.shift, this.snap.explode));
    this.shadowDirty = true;
    this.touch(3);
  }
  setRig(id: string, v: number) {
    this.rig?.set(id, v);
    if (this.rig) this.patch({ controls: this.rig.controls.map((c) => ({ ...c })) });
    this.shadowDirty = true;
    this.touch(3);
  }
  setPedalling(on: boolean) {
    if (this.rig) this.rig.pedalling = on;
    this.patch({ pedalling: on });
  }
  resetRig() {
    this.snap.controls.forEach((c) => this.setRig(c.id, 0));
    this.setExplode(0);
  }

  // ---------------------------------------------------------------- photograph wipe
  private dropPhoto() {
    if (!this.photo) return;
    this.scene.remove(this.photo.group);
    this.photo.tex.dispose();
    this.photo = null;
  }
  /** Lays the reference photograph over the model, registered on both axles. k = share of the width covered by the photo. */
  async setMatch(spec: PhotoMatch | undefined, k: number) {
    if (!spec || !this.snap.meta || !this.root) return;
    if (k <= 0) {
      this.dropPhoto();
      this.patch({ match: 0 });
      this.touch(3);
      return;
    }
    if (!this.photo) {
      const token = this.token;
      const tex = await new THREE.TextureLoader().loadAsync(spec.url);
      if (token !== this.token || this.photo) return;
      tex.colorSpace = THREE.SRGBColorSpace;
      this.resetRig();
      const [f, r] = this.snap.meta.rig.wheels.map((w) => this.root!.getObjectByName(w.node)!.getWorldPosition(new THREE.Vector3()));
      const dx = spec.front[0] - spec.rear[0];
      const dy = spec.rear[1] - spec.front[1];
      const s = Math.hypot(f.z - r.z, f.y - r.y) / Math.hypot(dx, dy);
      const plane = new THREE.Plane(new THREE.Vector3(0, 0, -1), 0);
      const mesh = new THREE.Mesh(new THREE.PlaneGeometry(spec.width * s, spec.height * s).rotateY(-Math.PI / 2), new THREE.MeshBasicMaterial({ map: tex, depthTest: false, depthWrite: false, transparent: true, clippingPlanes: [plane], side: THREE.DoubleSide }));
      mesh.position.set(0, (spec.rear[1] - spec.height / 2) * s, (spec.width / 2 - spec.rear[0]) * s);
      mesh.renderOrder = 50;
      const group = new THREE.Group();
      group.position.set(0, r.y, r.z);
      group.rotation.x = Math.atan2(dy, dx);
      group.add(mesh);
      this.scene.add(group);
      this.photo = { group, plane, z0: r.z - spec.rear[0] * s, z1: r.z + (spec.width - spec.rear[0]) * s, tex };
      this.snap = { ...this.snap, views: this.snap.views };
      this.setView('photo', this.still);
    }
    this.photo.plane.constant = this.photo.z0 + (this.photo.z1 - this.photo.z0) * Math.min(1, k);
    this.patch({ match: k });
    this.touch(3);
  }

  // ---------------------------------------------------------------- dimensions
  /** True while the camera shows a standard whole-vehicle view, which should keep framing everything. */
  private isWhole() {
    return VIEWS.some((v) => v.id === this.snap.view);
  }
  setDims(on: boolean) {
    this.patch({ dims: on });
    this.refreshLabels();
    if (this.isWhole()) this.setView(this.snap.view);
    this.touch(3);
  }
  private dimLabels: { text: string; pos: THREE.Vector3 }[] = [];
  private buildDims(meta: VehicleMeta) {
    this.dimGroup.clear();
    this.dimLabels = [];
    this.dimPts = [];
    const b = this.box;
    const seg: number[] = [];
    const off = 0.11 * Math.max(b.max.z - b.min.z, 0.6);
    const x = b.min.x;
    const line = (a: THREE.Vector3, c: THREE.Vector3, tick: THREE.Vector3) => {
      seg.push(...a.toArray(), ...c.toArray());
      this.dimPts.push(a.clone(), c.clone());
      for (const p of [a, c]) seg.push(...p.clone().addScaledVector(tick, -0.028).toArray(), ...p.clone().addScaledVector(tick, 0.028).toArray());
    };
    const V = (px: number, y: number, z: number) => new THREE.Vector3(px, y, z);
    const mm = (v: number) => `${Math.round(v * 1000).toLocaleString('en-GB')} mm`;
    const add = (t: string, a: THREE.Vector3, c: THREE.Vector3, tick: THREE.Vector3, at = 0.5) => {
      line(a, c, tick);
      this.dimLabels.push({ text: t, pos: a.clone().lerp(c, at) });
    };
    const g = 0.004;
    add(`Length ${mm(b.max.z - b.min.z)}`, V(x - off * 1.7, g, b.min.z), V(x - off * 1.7, g, b.max.z), V(1, 0, 0), 0.2);
    const w = meta.rig.wheels.map((k) => this.root!.getObjectByName(k.node)!.getWorldPosition(new THREE.Vector3()));
    add(`Wheelbase ${mm(Math.abs(w[0].z - w[1].z))}`, V(x - off * 0.75, g, w[1].z), V(x - off * 0.75, g, w[0].z), V(1, 0, 0));
    add(`Height ${mm(b.max.y - b.min.y)}`, V(0, b.min.y, b.min.z - off), V(0, b.max.y, b.min.z - off), V(0, 0, 1));
    const wide = this.parts.reduce((m, p) => (Math.abs(p.center.x) > Math.abs(m.center.x) ? p : m), this.parts[0]);
    add(`Width ${mm(b.max.x - b.min.x)}`, V(b.min.x, b.max.y + off * 0.6, wide.center.z), V(b.max.x, b.max.y + off * 0.6, wide.center.z), V(0, 1, 0));
    const geo = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(seg, 3));
    this.dimGroup.add(new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: MARK, toneMapped: false })));
  }
  private setLabels(list: { text: string; pos: THREE.Vector3; kind: string; follow?: THREE.Mesh }[]) {
    this.layer.replaceChildren();
    this.labels = list.map((l) => {
      const el = document.createElement('div');
      el.className = `stage-label ${l.kind}`;
      el.textContent = l.text;
      this.layer.appendChild(el);
      return { el, pos: l.pos, follow: l.follow };
    });
  }
  private refreshLabels() {
    const out: { text: string; pos: THREE.Vector3; kind: string; follow?: THREE.Mesh }[] = [];
    if (this.snap.dims) this.dimLabels.forEach((d) => out.push({ ...d, kind: 'is-dim' }));
    this.dimGroup.visible = this.snap.dims;
    const s = this.snap.selected;
    if (s !== null && this.parts[s]) out.push({ text: this.snap.parts[s].label, pos: this.parts[s].center.clone(), kind: 'is-part', follow: this.parts[s].mesh });
    this.setLabels(out);
    this.touch(3);
  }
  private placeLabels() {
    const w = this.host.clientWidth;
    const h = this.host.clientHeight;
    const v = new THREE.Vector3();
    for (const l of this.labels) {
      if (l.follow) {
        if (!l.follow.geometry.boundingSphere) l.follow.geometry.computeBoundingSphere();
        if (l.follow instanceof THREE.InstancedMesh) v.copy(l.pos);
        else v.copy(l.follow.geometry.boundingSphere!.center).applyMatrix4(l.follow.matrixWorld);
      } else v.copy(l.pos);
      v.project(this.camera);
      const x = Math.min(w - 8, Math.max(8, ((v.x + 1) / 2) * w));
      const y = Math.min(h - 8, Math.max(8, ((1 - v.y) / 2) * h));
      l.el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -50%)`;
      l.el.style.opacity = v.z > 1 ? '0' : '1';
    }
  }

  // ---------------------------------------------------------------- loop
  private resize() {
    const w = Math.max(2, this.host.clientWidth);
    const h = Math.max(2, this.host.clientHeight);
    this.renderer.setSize(w, h, false);
    this.composer.setPixelRatio(this.renderer.getPixelRatio());
    this.composer.setSize(w, h);
    const was = this.camera.aspect;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    if (Math.abs(was - this.camera.aspect) > 0.02 && this.snap.view !== 'free') this.setView(this.snap.view, true);
    this.touch(4);
  }

  private frame = (now: number) => {
    this.raf = requestAnimationFrame(this.frame);
    const dt = Math.min(0.05, (now - this.last) / 1000 || 0.016);
    this.last = now;
    if (this.tween) {
      const k = this.tween;
      k.t = Math.min(1, k.t + dt / k.dur);
      const e = k.t < 0.5 ? 4 * k.t ** 3 : 1 - (-2 * k.t + 2) ** 3 / 2;
      const s = new THREE.Spherical(THREE.MathUtils.lerp(k.from.radius, k.to.radius, e), THREE.MathUtils.lerp(k.from.phi, k.to.phi, e), THREE.MathUtils.lerp(k.from.theta, k.to.theta, e));
      this.controls.target.lerpVectors(k.tf, k.tt, e);
      this.camera.position.setFromSpherical(s).add(this.controls.target);
      this.camera.fov = THREE.MathUtils.lerp(k.ff, k.ft, e);
      this.camera.updateProjectionMatrix();
      if (k.t >= 1) this.tween = null;
      this.touch(2);
    }
    this.controls.update();
    if (this.rig?.update(dt)) {
      this.shadowDirty = true;
      this.touch(2);
      if (this.rig.speed > 0 && (now | 0) % 8 === 0) this.patch({ controls: this.rig.controls.map((c) => ({ ...c })) });
    }
    if (this.dirty <= 0) return;
    this.dirty--;
    this.draw();
    if (dt > 0.045 && this.quality === 'high') {
      if (++this.slow > 40) {
        this.bloom.enabled = false;
        (this as { quality: string }).quality = 'low';
        this.renderer.setPixelRatio(1);
        this.resize();
      }
    } else this.slow = Math.max(0, this.slow - 1);
  };

  draw() {
    this.camera.updateMatrixWorld();
    if (this.shadowDirty) {
      this.shadowDirty = false;
      this.contact.update(this.renderer, this.scene, [this.floor, this.catcher, this.dimGroup]);
    }
    const below = this.camera.position.y < 0;
    this.floor.visible = this.catcher.visible = !below;
    this.contact.plane.visible = !below;
    this.composer.render();
    this.placeLabels();
  }

  /** Used by the QA screenshots: settle everything and draw one frame synchronously. */
  settle() {
    this.tween = null;
    this.controls.enableDamping = false;
    this.controls.update();
    this.rig?.update(0);
    this.shadowDirty = true;
    this.draw();
  }

  dispose() {
    cancelAnimationFrame(this.raf);
    this.ro.disconnect();
    this.clear();
    this.envs.dispose();
    this.composer.dispose();
    this.controls.dispose();
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }
}
