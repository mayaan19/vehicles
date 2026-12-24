import * as THREE from 'three';
import { HDRLoader } from 'three/examples/jsm/loaders/HDRLoader.js';
import { HorizontalBlurShader } from 'three/examples/jsm/shaders/HorizontalBlurShader.js';
import { VerticalBlurShader } from 'three/examples/jsm/shaders/VerticalBlurShader.js';
import parkingUrl from '../assets/env/parking.hdr.gz?url';
import { unpack } from '../data/catalog';
import { Sea } from './sea';

export type EnvId = 'sea' | 'studio' | 'lot' | 'dark';

export interface EnvPreset {
  id: EnvId;
  label: string;
  top: string;
  horizon: string;
  floor: string;
  key: number;
  keyColor: string;
  keyDir: [number, number, number];
  env: number;
  shadow: number;
  contact: number;
  exposure: number;
}

export const ENVS: EnvPreset[] = [
  { id: 'sea', label: 'Harbour', top: '#9db9d3', horizon: '#dfe8ee', floor: '#8fa3ad', key: 3.1, keyColor: '#fff0da', keyDir: [-0.287, 0.545, 0.788], env: 0.95, shadow: 0, contact: 0, exposure: 0.92 },
  { id: 'studio', label: 'Studio', top: '#dce0e1', horizon: '#eceeee', floor: '#e3e6e6', key: 1.5, keyColor: '#ffffff', keyDir: [-1.3, 3, 1.5], env: 1, shadow: 0.2, contact: 0.85, exposure: 1 },
  { id: 'lot', label: 'Parking lot', top: '#cfd8df', horizon: '#d9d8d2', floor: '#b9b8b3', key: 1.3, keyColor: '#ffe3c0', keyDir: [2.2, 1.9, -1.4], env: 1.35, shadow: 0.3, contact: 0.9, exposure: 1.15 },
  { id: 'dark', label: 'Dark bay', top: '#2b3033', horizon: '#4a5255', floor: '#434b4e', key: 1.5, keyColor: '#eef3ff', keyDir: [-1.6, 2.4, 1.2], env: 1.7, shadow: 0.45, contact: 1, exposure: 1.1 },
];

/** Light tent built for vehicle paint and chrome: long softboxes with dark flags between them. */
function lightTent(dark: boolean): THREE.Scene {
  const s = new THREE.Scene();
  const shell = new THREE.SphereGeometry(12, 32, 24);
  const pos = shell.attributes.position;
  const col = new Float32Array(pos.count * 3);
  for (let i = 0; i < pos.count; i++) {
    const y = pos.getY(i) / 12;
    const v = dark ? (y < 0 ? 0.045 : 0.02 + 0.03 * Math.max(0, 1 - Math.abs(y) * 3)) : y < -0.03 ? 0.5 - 0.3 * Math.max(0, 1 + y * 3.2) : 0.13 + 0.3 * Math.min(1, Math.max(0, (y - 0.03) * 3)) - 0.24 * Math.max(0, y - 0.45);
    col.set([v, v * 1.005, v * 1.015], i * 3);
  }
  shell.setAttribute('color', new THREE.BufferAttribute(col, 3));
  s.add(new THREE.Mesh(shell, new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.BackSide })));
  const box = (w: number, h: number, p: [number, number, number], look: [number, number, number], k: number, tint = '#ffffff') => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(tint).multiplyScalar(k), side: THREE.DoubleSide }));
    m.position.set(...p);
    m.lookAt(...look);
    s.add(m);
  };
  const d = dark ? 0.55 : 1;
  box(5.4, 1.5, [-0.8, 4.2, 0.4], [0, 0, 0], 11 * d);
  box(5.6, 0.34, [0.9, 3.9, -2.2], [0, 0.5, 0], 9 * d);
  box(0.55, 3.6, [-4.4, 1.9, 2.4], [0, 0.6, 0], 9 * d, '#fffaf2');
  box(0.3, 3.4, [-4.2, 1.9, -2.6], [0, 0.6, 0], 7 * d);
  box(0.42, 3.4, [4.3, 1.9, -1.7], [0, 0.6, 0], dark ? 7 : 8, '#eef4ff');
  box(1.1, 2.4, [3.4, 1.6, 3.6], [0, 0.6, 0], 2.6 * d);
  // flags: matte black panels that give chrome its dark edge
  box(1.2, 3.4, [-4.9, 1.7, 0.4], [0, 0.6, 0], 0.004);
  box(1.4, 3.2, [4.9, 1.6, 0.9], [0, 0.6, 0], 0.004);
  box(2.4, 0.9, [0.2, 2.2, 5.6], [0, 0.6, 0], 0.01);
  box(2.6, 1.2, [0, 1.6, -5.6], [0, 0.6, 0], 0.01);
  return s;
}

export class EnvironmentSet {
  private pmrem: THREE.PMREMGenerator;
  private cache = new Map<EnvId, THREE.Texture>();
  private equirect: THREE.Texture | null = null;
  sea: Sea | null = null;

  constructor(private renderer: THREE.WebGLRenderer) {
    this.pmrem = new THREE.PMREMGenerator(renderer);
  }

  /** Loads the harbour sky and water once. */
  async openSea(mirror: boolean): Promise<Sea> {
    if (!this.sea) {
      this.sea = await Sea.create(this.renderer, mirror);
      this.cache.set('sea', this.sea.light(this.pmrem));
    }
    return this.sea;
  }

  async get(id: EnvId): Promise<{ env: THREE.Texture; backdrop: THREE.Texture | null }> {
    if (id === 'sea') await this.openSea(true);
    if (!this.cache.has(id)) {
      if (id === 'lot') {
        const hdr = new HDRLoader().setDataType(THREE.HalfFloatType).parse(await unpack(parkingUrl));
        this.equirect = new THREE.DataTexture(hdr.data, hdr.width, hdr.height, THREE.RGBAFormat, hdr.type);
        this.equirect.minFilter = this.equirect.magFilter = THREE.LinearFilter;
        this.equirect.flipY = true;
        this.equirect.needsUpdate = true;
        this.equirect.mapping = THREE.EquirectangularReflectionMapping;
        this.cache.set(id, this.pmrem.fromEquirectangular(this.equirect).texture);
      } else {
        const scene = lightTent(id === 'dark');
        this.cache.set(id, this.pmrem.fromScene(scene, 0, 0.1, 40, { size: 512, position: new THREE.Vector3(0, 0.6, 0) }).texture);
        scene.traverse((o) => {
          if (o instanceof THREE.Mesh) {
            o.geometry.dispose();
            (o.material as THREE.Material).dispose();
          }
        });
      }
    }
    return { env: this.cache.get(id)!, backdrop: id === 'lot' ? this.equirect : null };
  }

  dispose() {
    this.sea?.dispose();
    this.cache.forEach((t) => t.dispose());
    this.equirect?.dispose();
    this.pmrem.dispose();
  }
}

/** Backdrop gradient with per-pixel dither, so it never bands. */
export function gradientTexture(top: string, horizon: string): THREE.Texture {
  const c = document.createElement('canvas');
  c.width = 256;
  c.height = 1024;
  const g = c.getContext('2d')!;
  const im = g.createImageData(c.width, c.height);
  const hex = (h: string) => [1, 3, 5].map((k) => parseInt(h.slice(k, k + 2), 16));
  const a = hex(top);
  const b = hex(horizon);
  for (let y = 0; y < c.height; y++) {
    const k = Math.min(1, y / (c.height * 0.55));
    const s = k * k * (3 - 2 * k);
    for (let x = 0; x < c.width; x++) {
      const o = (y * c.width + x) * 4;
      const n = Math.random() + Math.random() - 1;
      for (let q = 0; q < 3; q++) im.data[o + q] = Math.round(a[q] + (b[q] - a[q]) * s + n);
      im.data[o + 3] = 255;
    }
  }
  g.putImageData(im, 0, 0);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.generateMipmaps = false;
  t.minFilter = THREE.LinearFilter;
  return t;
}

export function floorTexture(color: string): THREE.Texture {
  const c = document.createElement('canvas');
  c.width = c.height = 512;
  const g = c.getContext('2d')!;
  const l = g.createRadialGradient(256, 256, 0, 256, 256, 256);
  const k = new THREE.Color(color);
  const rgba = (a: number) => `rgba(${Math.round(k.r ** (1 / 2.2) * 255)},${Math.round(k.g ** (1 / 2.2) * 255)},${Math.round(k.b ** (1 / 2.2) * 255)},${a})`;
  l.addColorStop(0, rgba(1));
  l.addColorStop(0.35, rgba(0.85));
  l.addColorStop(1, rgba(0));
  g.fillStyle = l;
  g.fillRect(0, 0, 512, 512);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

/** Soft contact shadow: depth of the model seen from below, blurred. Follows every moving part. */
export class ContactShadow {
  readonly plane: THREE.Mesh;
  private cam: THREE.OrthographicCamera;
  private rt: THREE.WebGLRenderTarget;
  private rtBlur: THREE.WebGLRenderTarget;
  private depth: THREE.ShaderMaterial;
  private blurPlane: THREE.Mesh;
  private h = new THREE.ShaderMaterial(HorizontalBlurShader);
  private v = new THREE.ShaderMaterial(VerticalBlurShader);

  constructor(private size: number, height: number, res = 768) {
    this.rt = new THREE.WebGLRenderTarget(res, res);
    this.rtBlur = new THREE.WebGLRenderTarget(res, res);
    this.rt.texture.generateMipmaps = this.rtBlur.texture.generateMipmaps = false;
    const geo = new THREE.PlaneGeometry(size, size).rotateX(Math.PI / 2);
    this.plane = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ map: this.rt.texture, transparent: true, depthWrite: false, toneMapped: false }));
    this.plane.scale.y = -1;
    this.plane.position.y = 0.0012;
    this.plane.renderOrder = 2;
    this.blurPlane = new THREE.Mesh(geo);
    this.blurPlane.visible = false;
    this.cam = new THREE.OrthographicCamera(-size / 2, size / 2, size / 2, -size / 2, 0, height);
    this.cam.rotation.x = Math.PI / 2;
    this.depth = new THREE.ShaderMaterial({
      vertexShader: '#include <common>\nvoid main(){\n#include <begin_vertex>\n#include <project_vertex>\n}',
      fragmentShader: 'void main(){ float k = 1.0 - gl_FragCoord.z; gl_FragColor = vec4(vec3(0.0), pow(k, 5.0) * 0.92); }',
      depthTest: false,
      depthWrite: false,
      blending: THREE.CustomBlending,
      blendEquation: THREE.MaxEquation,
      blendSrc: THREE.OneFactor,
      blendDst: THREE.OneFactor,
    });
    this.h.depthTest = this.v.depthTest = false;
  }

  /** Height of the ground the shadow lies on. */
  setLevel(y: number) {
    this.cam.position.y = y;
    this.plane.position.y = y + 0.0012;
  }

  set opacity(o: number) {
    (this.plane.material as THREE.MeshBasicMaterial).opacity = o;
  }

  private blur(renderer: THREE.WebGLRenderer, amount: number) {
    this.blurPlane.visible = true;
    this.blurPlane.material = this.h;
    this.h.uniforms.tDiffuse.value = this.rt.texture;
    this.h.uniforms.h.value = amount / 256;
    renderer.setRenderTarget(this.rtBlur);
    renderer.render(this.blurPlane, this.cam);
    this.blurPlane.material = this.v;
    this.v.uniforms.tDiffuse.value = this.rtBlur.texture;
    this.v.uniforms.v.value = amount / 256;
    renderer.setRenderTarget(this.rt);
    renderer.render(this.blurPlane, this.cam);
    this.blurPlane.visible = false;
  }

  update(renderer: THREE.WebGLRenderer, scene: THREE.Scene, hide: THREE.Object3D[]) {
    const bg = scene.background;
    const vis = hide.map((o) => o.visible);
    const alpha = renderer.getClearAlpha();
    const shadows = renderer.shadowMap.enabled;
    hide.forEach((o) => (o.visible = false));
    this.plane.visible = false;
    scene.background = null;
    scene.overrideMaterial = this.depth;
    renderer.shadowMap.enabled = false;
    renderer.setClearAlpha(0);
    renderer.setRenderTarget(this.rt);
    renderer.clear();
    renderer.render(scene, this.cam);
    scene.overrideMaterial = null;
    this.blur(renderer, 1.6);
    this.blur(renderer, 0.6);
    renderer.setRenderTarget(null);
    renderer.setClearAlpha(alpha);
    renderer.shadowMap.enabled = shadows;
    scene.background = bg;
    this.plane.visible = true;
    hide.forEach((o, i) => (o.visible = vis[i]));
  }

  get extent() {
    return this.size;
  }

  dispose() {
    this.rt.dispose();
    this.rtBlur.dispose();
    this.plane.geometry.dispose();
    (this.plane.material as THREE.Material).dispose();
    this.depth.dispose();
    this.h.dispose();
    this.v.dispose();
  }
}
