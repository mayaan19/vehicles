import * as THREE from 'three';
import skyUrl from '../assets/env/sea.jpg?url';

/**
 * Open-water presentation for boats: a harbour sky (Reinhard-packed HDR in one JPEG), animated swell, planar reflection of the
 * hull and a mask that keeps the sea out of the bilge. It is a display surface, not a water simulation.
 */
const UNPACK = /* glsl */ `
  vec3 unpackSky(vec3 c) { c = pow(c, vec3(2.2)); return c / max(vec3(0.026), 1.0 - c); }
  vec2 skyUv(vec3 d) { return vec2(atan(d.z, d.x) * 0.15915494 + 0.5, asin(clamp(d.y, -1.0, 1.0)) * 0.31830989 + 0.5); }
`;

/** Tileable wave normals from a sum of whole-number wave vectors. */
function waveNormals(n = 256, seed = 7): THREE.DataTexture {
  let s = seed;
  const rnd = () => ((s = (s * 16807) % 2147483647) - 1) / 2147483646;
  const waves = Array.from({ length: 34 }, (_, i) => {
    const k = 1 + Math.floor(i / 2.6);
    const a = (rnd() - 0.5) * 2.4 + 0.5;
    const kx = Math.round(k * Math.cos(a)) || 1;
    const ky = Math.round(k * Math.sin(a));
    return { kx, ky, p: rnd() * 6.283, a: 1 / Math.pow(Math.hypot(kx, ky), 1.25) };
  });
  const d = new Uint8Array(n * n * 4);
  for (let y = 0; y < n; y++)
    for (let x = 0; x < n; x++) {
      let gx = 0;
      let gy = 0;
      for (const w of waves) {
        const c = Math.cos(((w.kx * x + w.ky * y) / n) * 6.28318 + w.p) * w.a;
        gx += c * w.kx;
        gy += c * w.ky;
      }
      const l = 1 / Math.hypot(gx * 0.16, gy * 0.16, 1);
      const o = (y * n + x) * 4;
      d[o] = (gx * 0.16 * l * 0.5 + 0.5) * 255;
      d[o + 1] = (gy * 0.16 * l * 0.5 + 0.5) * 255;
      d[o + 2] = l * 255;
      d[o + 3] = 255;
    }
  const t = new THREE.DataTexture(d, n, n, THREE.RGBAFormat);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.magFilter = THREE.LinearFilter;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.generateMipmaps = true;
  t.anisotropy = 8;
  t.needsUpdate = true;
  return t;
}

export class Sea {
  readonly group = new THREE.Group();
  readonly sky: THREE.Mesh;
  private water: THREE.Mesh<THREE.BufferGeometry, THREE.ShaderMaterial>;
  private bed: THREE.Mesh;
  private rt: THREE.WebGLRenderTarget;
  private cam = new THREE.PerspectiveCamera();
  private clip = [new THREE.Plane(new THREE.Vector3(0, 1, 0), 0.01)];
  private lid: THREE.Mesh[] = [];

  private constructor(tex: THREE.Texture, private mirror: boolean) {
    this.sky = new THREE.Mesh(
      new THREE.SphereGeometry(1, 48, 32),
      new THREE.ShaderMaterial({
        uniforms: { map: { value: tex } },
        vertexShader: 'varying vec3 vD; void main(){ vD = position; vec4 p = projectionMatrix * vec4(mat3(modelViewMatrix) * position, 1.0); gl_Position = p.xyww; }',
        fragmentShader: `${UNPACK} uniform sampler2D map; varying vec3 vD; void main(){ vec2 u = skyUv(normalize(vD)); vec2 e = vec2(1.0) / vec2(textureSize(map, 0)); vec3 c = vec3(0.0); for (int i = -2; i <= 2; i++) for (int j = -2; j <= 2; j++) { float w = float((3 - abs(i)) * (3 - abs(j))); c += w * textureLod(map, u + vec2(float(i), float(j)) * e * 1.7, 0.8).rgb; } gl_FragColor = vec4(unpackSky(c / 81.0), 1.0); }`,
        side: THREE.BackSide,
        depthWrite: false,
        depthTest: true,
        depthFunc: THREE.LessEqualDepth,
      }),
    );
    this.sky.frustumCulled = false;
    this.sky.renderOrder = -100;

    this.rt = new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: 2 });
    this.water = new THREE.Mesh(
      new THREE.CircleGeometry(2600, 96).rotateX(-Math.PI / 2),
      new THREE.ShaderMaterial({
        uniforms: {
          sky: { value: tex },
          normals: { value: waveNormals() },
          mirror: { value: this.rt.texture },
          matrix: { value: new THREE.Matrix4() },
          time: { value: 0 },
          sun: { value: new THREE.Vector3(0.3, 0.6, 0.7) },
          sunColor: { value: new THREE.Color('#fff2dc') },
          deep: { value: new THREE.Color('#06262f') },
          lit: { value: new THREE.Color('#0f5a62') },
          size: { value: new THREE.Vector2(2, 6) },
          useMirror: { value: 1 },
        },
        vertexShader: 'uniform mat4 matrix; varying vec3 vW; varying vec4 vM; void main(){ vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz; vM = matrix * w; gl_Position = projectionMatrix * viewMatrix * w; }',
        fragmentShader: `${UNPACK}
          uniform sampler2D sky, normals, mirror; uniform float time, useMirror; uniform vec3 sun, sunColor, deep, lit; uniform vec2 size;
          varying vec3 vW; varying vec4 vM;
          void main(){
            vec2 p = vW.xz; float dist = distance(cameraPosition, vW);
            vec2 a = texture2D(normals, p / 9.0 + time * vec2(0.010, 0.013)).xy + texture2D(normals, p.yx / 4.1 - time * vec2(0.021, 0.012)).xy - 1.0;
            vec2 b = texture2D(normals, p / 31.0 + time * vec2(0.004, -0.003)).xy - 0.5;
            vec2 c = texture2D(normals, p / 1.55 + time * vec2(-0.05, 0.04)).xy - 0.5;
            vec2 g = a * 0.40 + b * 0.80 + c * 0.16 * (1.0 - smoothstep(10.0, 45.0, dist));
            g *= mix(0.40, 0.10, smoothstep(20.0, 500.0, dist));
            vec3 n = normalize(vec3(-g.x, 1.0, -g.y));
            vec3 v = normalize(cameraPosition - vW);
            bool under = cameraPosition.y < 0.0; if (under) n = -n;
            float f = 0.02 + 0.98 * pow(1.0 - max(dot(n, v), 0.0), 5.0);
            vec3 r = reflect(-v, n); r.y = abs(r.y) + 0.004;
            vec3 refl = unpackSky(textureLod(sky, skyUv(normalize(r)), mix(3.2, 5.0, smoothstep(6.0, 160.0, dist))).rgb); refl = min(refl, vec3(2.6));
            float m = 0.0;
            if (useMirror > 0.5 && !under) { vec2 q = vM.xy / vM.w - g * vec2(0.10, 0.22); vec4 k = texture2D(mirror, clamp(q, 0.002, 0.998)); m = k.a; refl = refl * (1.0 - m) + k.rgb; }
            float glint = max(dot(normalize(r), sun), 0.0);
            vec3 spark = sunColor * (pow(glint, 1200.0) * 34.0 + pow(glint, 140.0) * 0.7) * (1.0 - m);
            float up = clamp(0.35 + 0.65 * dot(n, sun), 0.0, 1.0);
            vec3 body = mix(deep, lit, up * 0.75 + 0.25 * pow(1.0 - abs(v.y), 3.0));
            vec3 col = mix(body, refl, f) + spark;
            float e = length(max(abs(p) - size, 0.0));
            float alpha = mix(0.66, 0.97, smoothstep(0.0, 5.0, e)); alpha = max(alpha, f);
            vec3 haze = unpackSky(textureLod(sky, skyUv(normalize(vec3(-v.x, 0.010, -v.z))), 3.0).rgb);
            float h = smoothstep(320.0, 2100.0, dist); col = mix(col, haze, h); alpha = max(alpha, h);
            if (under) { alpha = 0.55; col = body * 1.6; }
            gl_FragColor = vec4(col, alpha);
          }`,
        transparent: true,
        depthWrite: false,
        side: THREE.DoubleSide,
      }),
    );
    this.water.renderOrder = 1;
    this.bed = new THREE.Mesh(new THREE.CircleGeometry(2600, 32).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: '#04191f' }));
    this.bed.position.y = -16;
    this.group.add(this.sky, this.bed, this.water);
  }

  static async create(renderer: THREE.WebGLRenderer, mirror: boolean): Promise<Sea> {
    const tex = await new THREE.TextureLoader().loadAsync(skyUrl);
    tex.colorSpace = THREE.NoColorSpace;
    tex.wrapS = THREE.RepeatWrapping;
    tex.generateMipmaps = true;
    tex.minFilter = THREE.LinearMipmapLinearFilter;
    tex.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
    return new Sea(tex, mirror);
  }

  /** Image-based light from the same sky. */
  light(pmrem: THREE.PMREMGenerator): THREE.Texture {
    const s = new THREE.Scene();
    const k = this.sky.clone();
    const ground = new THREE.Mesh(new THREE.CircleGeometry(60, 24).rotateX(-Math.PI / 2), new THREE.MeshBasicMaterial({ color: new THREE.Color(0.05, 0.13, 0.16) }));
    ground.position.y = -1.2;
    s.add(k, ground);
    return pmrem.fromScene(s, 0, 0.1, 100, { size: 512 }).texture;
  }

  set sunDir(d: THREE.Vector3) {
    this.water.material.uniforms.sun.value.copy(d).normalize();
  }

  /** Seals the hull at the waterline (outline in metres: x to port, z forward). */
  seal(root: THREE.Object3D, outline: [number, number][] | undefined, half: [number, number]) {
    this.water.material.uniforms.size.value.set(...half);
    this.unseal();
    if (!outline?.length) return;
    const g = new THREE.ShapeGeometry(new THREE.Shape(outline.map(([x, z]) => new THREE.Vector2(x * 0.992, -z)))).rotateX(-Math.PI / 2);
    for (const y of [0.012, -0.012]) {
      const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ colorWrite: false, side: THREE.DoubleSide }));
      m.position.y = y;
      m.renderOrder = 80;
      m.name = 'waterline_mask';
      m.raycast = () => undefined;
      root.add(m);
      this.lid.push(m);
    }
  }
  unseal() {
    this.lid.forEach((m) => {
      m.removeFromParent();
      m.geometry.dispose();
    });
    this.lid = [];
  }

  tick(t: number) {
    this.water.material.uniforms.time.value = t;
  }

  /** Draws the boat seen from below the surface; the water shader samples it with the wave slope. */
  reflect(renderer: THREE.WebGLRenderer, scene: THREE.Scene, camera: THREE.PerspectiveCamera) {
    const u = this.water.material.uniforms;
    u.useMirror.value = this.mirror && camera.position.y > 0.05 ? 1 : 0;
    if (!u.useMirror.value) return;
    const size = renderer.getDrawingBufferSize(new THREE.Vector2()).multiplyScalar(0.5).floor();
    if (this.rt.width !== size.x || this.rt.height !== size.y) this.rt.setSize(Math.max(2, size.x), Math.max(2, size.y));
    const c = this.cam;
    const e = camera.matrixWorld.elements;
    const eye = new THREE.Vector3(e[12], -e[13], e[14]);
    const look = new THREE.Vector3(-e[8], e[9], -e[10]);
    c.position.copy(eye);
    c.up.set(0, 1, 0);
    c.lookAt(eye.clone().add(look));
    c.updateMatrixWorld();
    c.projectionMatrix.copy(camera.projectionMatrix);
    c.projectionMatrixInverse.copy(camera.projectionMatrixInverse);
    (u.matrix.value as THREE.Matrix4).set(0.5, 0, 0, 0.5, 0, 0.5, 0, 0.5, 0, 0, 0.5, 0.5, 0, 0, 0, 1).multiply(c.projectionMatrix).multiply(c.matrixWorldInverse);
    const bg = scene.background;
    const auto = renderer.shadowMap.autoUpdate;
    const planes = renderer.clippingPlanes;
    const target = renderer.getRenderTarget();
    const alpha = renderer.getClearAlpha();
    scene.background = null;
    this.group.visible = false;
    this.lid.forEach((m) => (m.visible = false));
    renderer.shadowMap.autoUpdate = false;
    renderer.clippingPlanes = this.clip;
    renderer.setRenderTarget(this.rt);
    renderer.setClearAlpha(0);
    renderer.clear();
    renderer.render(scene, c);
    renderer.setRenderTarget(target);
    renderer.setClearAlpha(alpha);
    renderer.clippingPlanes = planes;
    renderer.shadowMap.autoUpdate = auto;
    this.lid.forEach((m) => (m.visible = true));
    this.group.visible = true;
    scene.background = bg;
  }

  dispose() {
    this.unseal();
    this.rt.dispose();
    this.water.geometry.dispose();
    this.water.material.uniforms.normals.value.dispose();
    this.water.material.uniforms.sky.value.dispose();
    this.water.material.dispose();
  }
}

/** Closed rooms see little sky: outside light is dimmed and replaced by an even interior fill, shaped by the baked occlusion. */
export function shelter(m: THREE.MeshStandardMaterial, u: { fill: { value: THREE.Color }; sky: { value: number } }) {
  m.onBeforeCompile = (s) => {
    s.uniforms.roomFill = u.fill;
    s.uniforms.roomSky = u.sky;
    s.fragmentShader = s.fragmentShader
      .replace('#include <common>', '#include <common>\nuniform vec3 roomFill; uniform float roomSky;')
      .replace('#include <lights_fragment_maps>', '#include <lights_fragment_maps>\n irradiance = irradiance * roomSky + roomFill * 3.14159; radiance = radiance * roomSky + roomFill * 0.75;\n#ifdef USE_CLEARCOAT\n clearcoatRadiance = clearcoatRadiance * roomSky + roomFill * 0.75;\n#endif\n');
  };
  m.customProgramCacheKey = () => 'shelter';
}

/** Thin glazing: tint is blended, reflections keep their full strength. */
export function glaze(m: THREE.MeshPhysicalMaterial) {
  m.transparent = true;
  m.depthWrite = false;
  m.side = THREE.DoubleSide;
  m.forceSinglePass = true;
  m.blending = THREE.CustomBlending;
  m.blendSrc = THREE.OneFactor;
  m.blendDst = THREE.OneMinusSrcAlphaFactor;
  m.onBeforeCompile = (s) => {
    s.fragmentShader = s.fragmentShader.replace('#include <opaque_fragment>', 'gl_FragColor = vec4( totalDiffuse * diffuseColor.a + totalSpecular + totalEmissiveRadiance, diffuseColor.a );');
  };
}
