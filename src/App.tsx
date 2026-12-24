import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { Minus, Plus } from 'lucide-react';
import { builds, entries, loadModel } from './data/catalog';
import { MODES, Stage, type Mode, type Snapshot } from './studio/Stage';
import { ENVS, type EnvId } from './studio/environment';
import { Inventory } from './ui/Inventory';
import { Sheet, TABS, type Tab } from './ui/Sheet';
import { cn } from './utils/cn';

const params = new URLSearchParams(window.location.search);
const bare = params.get('ui') === '0';
const first = entries.find((e) => e.slug === params.get('v')) ?? entries.find((e) => e.category === 'BOAT' && e.state !== 'queued') ?? entries.find((e) => e.slug === 'mountain_bicycle' && e.state !== 'queued') ?? entries.find((e) => e.state !== 'queued') ?? entries[0];
const none = () => () => undefined;

function Picker<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { id: T; label: string }[]; onChange: (v: T) => void }) {
  return (
    <label className="flex items-center gap-2 rounded-[3px] bg-panel pl-3">
      <span className="text-soft">{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value as T)} className="h-10 rounded-[3px] bg-transparent pr-2 font-medium">
        {options.map((o) => (
          <option key={o.id} value={o.id}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export default function App() {
  const host = useRef<HTMLDivElement>(null);
  const layer = useRef<HTMLDivElement>(null);
  const [stage, setStage] = useState<Stage | null>(null);
  const [slug, setSlug] = useState(first.slug);
  const [tab, setTab] = useState<Tab>('vehicles');
  const [failed, setFailed] = useState(false);
  const snap = useSyncExternalStore<Snapshot | null>(stage?.subscribe ?? none, () => stage?.getSnapshot() ?? null);
  const entry = entries.find((e) => e.slug === slug)!;
  const built = entry.state !== 'queued';
  // the big title only sits directly on the stage where there is clear, light space behind it
  const open = !built || (snap?.env !== 'dark' && !!snap?.views.some((v) => v.dir && v.id === snap.view));
  const desk: Tab = tab === 'vehicles' ? 'rig' : tab;

  useEffect(() => {
    try {
      const s = new Stage(host.current!, layer.current!, loadModel, (params.get('q') as 'high' | 'low') ?? undefined);
      setStage(s);
      (window as unknown as { studio: Stage }).studio = s;
      return () => s.dispose();
    } catch {
      setFailed(true);
    }
  }, []);
  useEffect(() => {
    void stage?.load(built ? slug : null, stage.quality === 'low' ? 1 : 0);
  }, [stage, slug, built]);

  const pick = (s: string) => {
    setSlug(s);
    if (window.innerWidth < 1024 && entries.find((e) => e.slug === s)?.state !== 'queued') setTab('rig');
  };

  return (
    <div className={cn('grid h-dvh', bare ? 'grid-cols-1' : 'grid-rows-[minmax(0,54fr)_auto_minmax(0,46fr)] lg:grid-cols-[288px_minmax(0,1fr)_336px] lg:grid-rows-1')}>
      {!bare && (
        <aside className={cn('order-3 min-h-0 border-line bg-panel lg:order-1 lg:block lg:border-r', tab !== 'vehicles' && 'hidden')}>
          <Inventory current={slug} onPick={pick} />
        </aside>
      )}

      <main className="relative order-1 min-h-0 min-w-0 overflow-hidden bg-stage lg:order-2">
        <div ref={host} className={cn('absolute inset-0 transition-opacity duration-300', built ? 'opacity-100' : 'opacity-0')} />
        <div ref={layer} aria-hidden className={cn('pointer-events-none absolute inset-0 overflow-hidden', !built && 'hidden')} />

        {!bare && (
          <>
            <div className={cn('pointer-events-none absolute left-4 top-3 max-w-[70%] lg:left-6 lg:top-5', !open && 'rounded-[3px] bg-panel px-3 py-2')}>
              <p className="num text-soft">
                {String(entry.n).padStart(3, '0')} of {entries.length}
              </p>
              <h2 className={cn('font-plate leading-[1.02]', open ? 'text-[30px] lg:text-[46px]' : 'text-[24px]')}>{entry.name}</h2>
              {built && open && entry.reference && <p className="mt-1 hidden text-soft sm:block">Modelled from the {entry.reference}</p>}
            </div>

            {!built && (
              <div className="absolute inset-0 grid place-items-center px-6">
                <div className="max-w-sm text-center">
                  <p className="text-[19px] font-semibold">No model yet</p>
                  <p className="mt-1 text-soft">Research on this vehicle has not started. It stays empty until a real model exists, because placeholders are not allowed in this library.</p>
                </div>
              </div>
            )}
            {failed && <p className="absolute inset-x-0 top-1/2 px-6 text-center">This browser could not start WebGL 2, which the 3D view needs. Try a current version of Chrome, Edge, Firefox or Safari.</p>}
            {snap?.error && built && <p className="absolute inset-x-0 top-1/2 text-center text-mark">The model could not be loaded: {snap.error}</p>}
            {snap?.loading && <p className="absolute bottom-20 left-1/2 -translate-x-1/2 rounded-[3px] bg-panel px-3 py-1.5">Loading model…</p>}

            {built && stage && snap && (
              <>
                <div className="absolute right-3 top-3 hidden flex-col items-end gap-1.5 text-[14px] sm:flex lg:right-5 lg:top-5">
                  <Picker<Mode> label="Render" value={snap.mode} options={MODES} onChange={(m) => stage.setMode(m)} />
                  <Picker<EnvId> label="Light" value={snap.env} options={ENVS.filter((e) => e.id !== 'sea' || entry.category === 'BOAT')} onChange={(e) => void stage.setEnv(e)} />
                  <Picker<string> label="Detail" value={String(snap.lod)} options={[0, 1, 2].map((l) => ({ id: String(l), label: `LOD ${l}` }))} onChange={(l) => void stage.load(slug, +l)} />
                  <p className="num rounded-[3px] bg-panel px-3 py-1.5 text-soft">{snap.tris.toLocaleString('en-GB')} triangles, {snap.meshes} draw calls</p>
                </div>
                <div className="absolute bottom-16 right-3 hidden flex-col gap-px lg:right-5 lg:flex">
                  <button aria-label="Zoom in" onClick={() => stage.zoom(0.8)} className="grid size-10 place-items-center rounded-t-[3px] bg-panel hover:bg-well">
                    <Plus className="size-4" />
                  </button>
                  <button aria-label="Zoom out" onClick={() => stage.zoom(1.25)} className="grid size-10 place-items-center rounded-b-[3px] bg-panel hover:bg-well">
                    <Minus className="size-4" />
                  </button>
                </div>
                <div role="group" aria-label="Camera views" className="absolute inset-x-0 bottom-0 flex overflow-x-auto border-t border-line bg-panel text-[14px] [scrollbar-width:none]">
                  {snap.views.map((v) => (
                    <button key={v.id} onClick={() => stage.setView(v.id)} aria-pressed={snap.view === v.id} className={cn('min-h-11 shrink-0 whitespace-nowrap px-3.5', snap.view === v.id ? 'bg-ink text-white' : 'hover:bg-well')}>
                      {v.label}
                    </button>
                  ))}
                </div>
              </>
            )}
          </>
        )}
      </main>

      {!bare && (
        <>
          <div role="tablist" aria-label="Panels" className="order-2 flex border-y border-line bg-panel lg:hidden">
            {[{ id: 'vehicles' as Tab, label: 'Vehicles' }, ...TABS].map((t) => (
              <button key={t.id} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)} className={cn('min-h-11 flex-1 border-b-2', tab === t.id ? 'border-ink font-semibold' : 'border-transparent text-soft')}>
                {t.label}
              </button>
            ))}
          </div>
          <aside className={cn('order-4 flex min-h-0 flex-col border-line bg-panel lg:order-3 lg:flex lg:border-l', tab === 'vehicles' && 'hidden')}>
            {built && (
              <div role="tablist" aria-label="Inspection sheet" className="hidden border-b border-line px-2 lg:flex">
                {TABS.map((t) => (
                  <button key={t.id} role="tab" aria-selected={desk === t.id} onClick={() => setTab(t.id)} className={cn('min-h-12 flex-1 border-b-2', desk === t.id ? 'border-ink font-semibold' : 'border-transparent text-soft hover:text-ink')}>
                    {t.label}
                  </button>
                ))}
              </div>
            )}
            <div className="scroll min-h-0 flex-1">{stage && snap && <Sheet tab={desk} snap={snap} stage={stage} entry={entry} />}</div>
          </aside>
        </>
      )}
      <span className="sr-only">{builds[slug] ? `${builds[slug].lods.length} detail levels available` : ''}</span>
    </div>
  );
}
