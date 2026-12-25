import type { ReactNode } from 'react';
import { Check, Download, Eye, EyeOff, RotateCcw, X } from 'lucide-react';
import { builds, dossiers, photoUrl, reports, saveModel, type Entry } from '../data/catalog';
import type { Snapshot, Stage } from '../studio/Stage';
import { cn } from '../utils/cn';
import { BoatRows, BoatTab } from './BoatPanel';
import { RoadTab } from './RoadPanel';

export type Tab = 'vehicles' | 'rig' | 'parts' | 'spec' | 'check';
export const TABS: { id: Tab; label: string }[] = [
  { id: 'rig', label: 'Rig' },
  { id: 'parts', label: 'Parts' },
  { id: 'spec', label: 'Spec' },
  { id: 'check', label: 'Checks' },
];

export const Section = ({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) => (
  <section className="border-b border-line px-4 py-4 last:border-0">
    <div className="mb-2 flex items-baseline justify-between gap-3">
      <h3 className="font-semibold">{title}</h3>
      {aside}
    </div>
    {children}
  </section>
);

export const Row = ({ k, children }: { k: string; children: ReactNode }) => (
  <div className="flex justify-between gap-4 py-1">
    <dt className="text-soft">{k}</dt>
    <dd className="num text-right font-medium">{children}</dd>
  </div>
);

export function Slider({ label, value, min, max, step, unit, onChange }: { label: string; value: number; min: number; max: number; step: number; unit: string; onChange: (v: number) => void }) {
  const digits = step < 1 ? 1 : 0;
  return (
    <label className="block py-1.5">
      <span className="flex justify-between">
        <span>{label}</span>
        <span className="num text-soft">
          {value.toFixed(digits)}
          {unit === '°' ? '°' : ` ${unit}`}
        </span>
      </span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(+e.target.value)} />
    </label>
  );
}

export const Button = ({ children, onClick, solid }: { children: ReactNode; onClick: () => void; solid?: boolean }) => (
  <button onClick={onClick} className={cn('inline-flex min-h-10 items-center gap-2 rounded-[3px] border px-3 font-medium', solid ? 'border-ink bg-ink text-white hover:bg-[#2b3235]' : 'border-[#a9b2b5] hover:border-ink hover:bg-well')}>
    {children}
  </button>
);

function RigTab({ snap, stage }: { snap: Snapshot; stage: Stage }) {
  if (snap.meta?.rig.type === 'road') return <RoadTab snap={snap} stage={stage} />;
  if (snap.meta?.rig.type !== 'bicycle') return <BoatTab snap={snap} stage={stage} />;
  const riding = snap.controls.find((c) => c.id === 'speed')?.value ?? 0;
  const fixed = snap.meta.rig.crank.fixed;
  return (
    <>
      <Section title="Motion">
        {snap.controls.map((c) => (
          <Slider key={c.id} {...c} onChange={(v) => stage.setRig(c.id, v)} />
        ))}
        <div className="mt-2 flex flex-wrap gap-2">
          <Button solid onClick={() => stage.setRig('speed', riding > 0 ? 0 : 14)}>
            {riding > 0 ? 'Stop' : 'Ride at 14 km/h'}
          </Button>
          {!fixed && <Button onClick={() => stage.setPedalling(!snap.pedalling)}>{snap.pedalling ? 'Coast' : 'Pedal'}</Button>}
        </div>
        {fixed && <p className="mt-3 text-soft">Fixed gear: the cranks always turn with the rear wheel.</p>}
      </Section>
      <Section title="Take apart">
        <Slider label="Exploded view" value={snap.explode * 100} min={0} max={100} step={1} unit="%" onChange={(v) => stage.setExplode(v / 100)} />
        <label className="flex min-h-10 cursor-pointer items-center gap-2.5">
          <input type="checkbox" className="size-4 accent-ink" checked={snap.dims} onChange={(e) => stage.setDims(e.target.checked)} />
          Show dimensions
        </label>
        <Button onClick={() => stage.resetRig()}>
          <RotateCcw aria-hidden className="size-4" /> Reset
        </Button>
      </Section>
    </>
  );
}

function PartsTab({ snap, stage }: { snap: Snapshot; stage: Stage }) {
  const sel = snap.selected !== null ? snap.parts[snap.selected] : null;
  const groups = [...new Set(snap.parts.map((p) => p.group))];
  return (
    <>
      {sel ? (
        <Section title={sel.label}>
          <dl>
            <Row k="Mesh">{sel.name}</Row>
            <Row k="Material">{sel.material}</Row>
            <Row k="Triangles">{sel.tris.toLocaleString('en-GB')}</Row>
          </dl>
          <div className="mt-3 flex gap-2">
            <Button solid={!snap.isolated} onClick={() => stage.setIsolated(!snap.isolated)}>
              {snap.isolated ? 'Show everything' : 'Isolate'}
            </Button>
            <Button onClick={() => stage.select(null)}>Clear</Button>
          </div>
        </Section>
      ) : (
        <p className="border-b border-line px-4 py-4 text-soft">Click any part of the model to identify it.</p>
      )}
      {groups.map((g) => (
        <Section key={g} title={g}>
          <ul className="-mx-2">
            {snap.parts
              .filter((p) => p.group === g)
              .map((p) => (
                <li key={p.id} className={cn('flex items-stretch', snap.selected === p.id && 'bg-well')}>
                  <button onClick={() => stage.select(p.id)} className={cn('min-h-8 min-w-0 flex-1 px-2 py-1 text-left leading-snug hover:bg-well', p.hidden && 'text-faint line-through')}>
                    {p.label}
                  </button>
                  <button onClick={() => stage.togglePart(p.id)} aria-label={`${p.hidden ? 'Show' : 'Hide'} ${p.label}`} className="px-2 text-faint hover:text-ink">
                    {p.hidden ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                  </button>
                </li>
              ))}
          </ul>
        </Section>
      ))}
      <Section title="Materials">
        <ul className="space-y-2.5">
          {snap.materials.map((m) => (
            <li key={m.name} className="flex gap-3">
              <span aria-hidden className="mt-0.5 size-6 shrink-0 rounded-full border border-line" style={{ background: `radial-gradient(circle at 34% 28%, #fff ${m.metal > 0.5 ? 6 : 0}%, ${m.color} ${30 + m.rough * 40}%)` }} />
              <span className="min-w-0">
                <span className="block break-words font-medium leading-snug">{m.name.replace(/_/g, ' ')}</span>
                <span className="num block text-[14px] text-soft">
                  Metal {m.metal.toFixed(2)}, rough {m.rough.toFixed(2)}
                  {m.coat > 0 && `, clearcoat ${m.coat.toFixed(2)}`}
                  {m.maps.length > 0 && `. Maps: ${m.maps.join(', ')}`}
                </span>
              </span>
            </li>
          ))}
        </ul>
      </Section>
    </>
  );
}

function SpecTab({ snap, entry }: { snap: Snapshot; entry: Entry }) {
  const m = snap.meta;
  const b = builds[entry.slug];
  const d = dossiers[entry.slug];
  if (!m) return null;
  const mm = (v: number) => `${Math.round(v * 1000).toLocaleString('en-GB')} mm`;
  return (
    <>
      <Section title="Reference vehicle">
        <p className="font-medium">{d?.reference}</p>
        <p className="mt-1 text-soft">{d?.why}</p>
      </Section>
      <Section title="Dimensions">
        <dl>
          <Row k="Length">{mm(m.dimensions.length)}</Row>
          <Row k="Width">{mm(m.dimensions.width)}</Row>
          <Row k="Height">{mm(m.dimensions.height)}</Row>
          {m.dimensions.wheelbase && <Row k="Wheelbase">{mm(m.dimensions.wheelbase)}</Row>}
          {m.mass && <Row k="Mass">{m.mass.toLocaleString('en-GB')} kg</Row>}
          {m.rig.type === 'bicycle' && <Row k="Gear ratio">{m.rig.crank.ratio.toFixed(2)} : 1</Row>}
          <Row k="Steering lock">±{m.rig.steer.limit}°</Row>
          <BoatRows meta={m} />
          <Row k="Collision shapes">{m.physics.colliders.length}</Row>
        </dl>
      </Section>
      <Section title="Game files" aside={<span className="text-[14px] text-soft">Metres, +Z forward, +Y up</span>}>
        <ul>
          {b?.lods.map((l) => (
            <li key={l.level} className="flex items-center justify-between gap-3 py-1.5">
              <span>
                <span className="font-medium">LOD {l.level}</span>
                <span className="num block text-[14px] text-soft">
                  {l.triangles.toLocaleString('en-GB')} triangles, {(l.bytes / 1048576).toFixed(1)} MB
                </span>
              </span>
              <Button onClick={() => void saveModel(entry.slug, l.level)}>
                <Download aria-hidden className="size-4" /> GLB
              </Button>
            </li>
          ))}
        </ul>
        <a href={`data:application/json;charset=utf-8,${encodeURIComponent(JSON.stringify(m, null, 1))}`} download={`${entry.slug}.json`} className="mt-1 inline-block underline underline-offset-2">
          Rig, collision and physics data (JSON)
        </a>
      </Section>
    </>
  );
}

function PhotoWipe({ snap, stage, entry }: { snap: Snapshot; stage: Stage; entry: Entry }) {
  const m = dossiers[entry.slug]?.match;
  if (!m) return null;
  const set = (k: number) => void stage.setMatch({ ...m, url: photoUrl(m.image) }, k);
  return (
    <Section title="Model against photograph">
      <Slider label="Photograph" value={snap.match * 100} min={0} max={100} step={1} unit="%" onChange={(v) => set(v / 100)} />
      <div className="mt-1 flex items-center gap-3">
        <Button solid={snap.match === 0} onClick={() => set(snap.match === 0 ? 0.5 : 0)}>
          {snap.match === 0 ? 'Compare with the photo' : 'Hide the photo'}
        </Button>
      </div>
      <p className="mt-2.5 text-[14px] text-soft">
        Lined up on both axles only. Photo:{' '}
        <a href={m.url} target="_blank" rel="noreferrer" className="underline underline-offset-2">
          {m.credit}
        </a>
      </p>
    </Section>
  );
}

function CheckTab({ entry, snap, stage }: { entry: Entry; snap: Snapshot; stage: Stage }) {
  const q = reports[entry.slug];
  const d = dossiers[entry.slug];
  if (!q || !d) return <p className="px-4 py-4 text-soft">This vehicle has not been checked yet.</p>;
  const sign = (v: number) => (v > 0 ? `+${v}` : `${v}`);
  return (
    <>
      <PhotoWipe snap={snap} stage={stage} entry={entry} />
      <Section title="Published figures against the exported model">
        <table className="num w-full text-[14px]">
          <thead className="text-left text-soft">
            <tr className="border-b border-line">
              <th className="py-1.5 pr-2 font-medium">Measure</th>
              <th className="py-1.5 pr-2 text-right font-medium">Published</th>
              <th className="py-1.5 pr-2 text-right font-medium">Model</th>
              <th className="whitespace-nowrap py-1.5 text-right font-medium">Off by</th>
            </tr>
          </thead>
          <tbody>
            {q.rows.map((r) => (
              <tr key={r.label} className="border-b border-line/60">
                <td className="py-1.5 pr-2">{r.label}</td>
                <td className="py-1.5 pr-2 text-right">
                  {r.value}
                  {r.unit === '°' ? '°' : ` ${r.unit}`}
                </td>
                <td className="py-1.5 pr-2 text-right font-medium">{r.model}</td>
                <td className={cn('py-1.5 text-right', !r.pass && 'font-semibold text-mark')}>{sign(r.deviation)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <ul className="mt-3 space-y-1.5">
          {q.tech.map((t) => (
            <li key={t.label} className="flex gap-2">
              {t.pass ? <Check aria-label="Pass" className="mt-0.5 size-4 shrink-0" /> : <X aria-label="Fail" className="mt-0.5 size-4 shrink-0 text-mark" />}
              <span>
                {t.label} <span className="text-soft">({t.detail})</span>
              </span>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-soft">{d.visualReview}</p>
      </Section>
      <Section title="Assumed, not verified">
        <ul className="space-y-2">
          {d.assumptions.map((a) => (
            <li key={a}>{a}</li>
          ))}
        </ul>
        {d.unavailable.length > 0 && <p className="mt-3 text-soft">No photograph found for: {d.unavailable.join(', ').toLowerCase()}.</p>}
      </Section>
      <Section title={`Sources, ${d.images} reference images`}>
        <ul className="space-y-3.5">
          {d.sources.map((s) => (
            <li key={s.url}>
              <a href={s.url} target="_blank" rel="noreferrer" className="font-medium underline underline-offset-2">
                {s.title}
              </a>
              <span className="block text-[14px] text-soft">Shows {s.angles.join(', ')}.</span>
              <span className="block text-[14px] text-soft">{s.licence}</span>
            </li>
          ))}
        </ul>
      </Section>
    </>
  );
}

const STEPS: [string, string][] = [
  ['research', 'Research'],
  ['references', 'Reference images'],
  ['exterior', 'Exterior'],
  ['interior', 'Interior'],
  ['engine', 'Engine and drivetrain'],
  ['material', 'Materials'],
  ['rigging', 'Rig'],
  ['animation', 'Animation'],
  ['export', 'Export'],
  ['qa', 'Checks'],
];

function QueuedSheet({ entry }: { entry: Entry }) {
  return (
    <>
      {entry.flag && (
        <Section title={entry.flag.kind === 'conflict' ? 'The name does not match a real vehicle' : entry.flag.kind === 'choose' ? 'Needs an exact vehicle' : 'Filing note'}>
          <p>{entry.flag.text}</p>
          {entry.planned && (
            <p className="mt-3">
              <span className="block text-soft">Proposed reference</span>
              <span className="font-medium">{entry.planned}</span>
            </p>
          )}
          {entry.planned && <p className="mt-2 text-[14px] text-soft">Work continues with this one unless it is changed in data/choices.json.</p>}
        </Section>
      )}
      <Section title="Production status">
        <dl>
          {STEPS.map(([k, label]) => (
            <Row key={k} k={label}>
              <span className="font-normal first-letter:uppercase">{k === 'references' ? entry.status[k] : String(entry.status[k]).replace(/^./, (s) => s.toUpperCase())}</span>
            </Row>
          ))}
        </dl>
      </Section>
    </>
  );
}

export function Sheet({ tab, snap, stage, entry }: { tab: Tab; snap: Snapshot; stage: Stage; entry: Entry }) {
  if (entry.state === 'queued') return <QueuedSheet entry={entry} />;
  if (!snap.meta || snap.meta.slug !== entry.slug) return <p className="px-4 py-4 text-soft">Loading {entry.name}…</p>;
  if (tab === 'parts') return <PartsTab snap={snap} stage={stage} />;
  if (tab === 'spec') return <SpecTab snap={snap} entry={entry} />;
  if (tab === 'check') return <CheckTab entry={entry} snap={snap} stage={stage} />;
  return <RigTab snap={snap} stage={stage} />;
}
