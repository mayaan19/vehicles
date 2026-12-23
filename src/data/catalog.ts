import manifest from '../../data/manifest.json';

export interface Entry {
  n: number;
  category: string;
  name: string;
  slug: string;
  state: 'complete' | 'review' | 'queued';
  reference: string | null;
  planned: string | null;
  flag: { kind: 'conflict' | 'choose' | 'note'; text: string } | null;
  status: Record<string, string | number>;
}
export interface Dossier {
  reference: string;
  why: string;
  images: number;
  visualReview: string;
  sources: { title: string; url: string; licence: string; angles: string[]; confidence: string }[];
  assumptions: string[];
  unavailable: string[];
  match?: { image: string; width: number; height: number; rear: [number, number]; front: [number, number]; credit: string; url: string };
}
export interface Qa {
  pass: boolean;
  rows: { label: string; published: string; value: number; unit: string; model: number; deviation: number; tolerance: number; pass: boolean }[];
  tech: { label: string; pass: boolean; detail: string }[];
}
export interface Build {
  lods: { level: number; bytes: number; triangles: number; materials: number; textures: number }[];
}

export const entries = manifest.vehicles as Entry[];
export const complete = manifest.complete;

const bySlug = <T,>(files: Record<string, unknown>, re: RegExp): Record<string, T> =>
  Object.fromEntries(Object.entries(files).map(([k, v]) => [k.match(re)![1], v as T]));

const packed = import.meta.glob('/assets/embedded/*.gz', { query: '?url', import: 'default', eager: true }) as Record<string, string>;
const photos = import.meta.glob('/assets/photos/*.jpg', { query: '?url', import: 'default', eager: true }) as Record<string, string>;
export const photoUrl = (file: string): string => photos[`/assets/photos/${file}`];

/** Models ship gzipped inside the page and are unpacked on demand. */
export async function unpack(url: string): Promise<ArrayBuffer> {
  const res = await fetch(url);
  return new Response(res.body!.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
}
export function loadModel(slug: string, lod: number): Promise<ArrayBuffer> | undefined {
  const url = packed[`/assets/embedded/${slug}.lod${lod}.glb.gz`];
  return url ? unpack(url) : undefined;
}
export async function saveModel(slug: string, lod: number) {
  const buf = await loadModel(slug, lod);
  if (!buf) return;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([buf], { type: 'model/gltf-binary' }));
  a.download = `${slug}_lod${lod}.glb`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}
export const dossiers = bySlug<Dossier>(import.meta.glob('/data/dossiers/*.json', { eager: true, import: 'default' }), /dossiers\/(.+)\.json$/);
export const reports = bySlug<Qa>(import.meta.glob('/assets/vehicles/*/qa.json', { eager: true, import: 'default' }), /vehicles\/(.+)\/qa\.json$/);
export const builds = bySlug<Build>(import.meta.glob('/assets/vehicles/*/build.json', { eager: true, import: 'default' }), /vehicles\/(.+)\/build\.json$/);
