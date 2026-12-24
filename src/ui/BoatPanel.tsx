import { Anchor, RotateCcw } from 'lucide-react';
import type { CutAxis, Snapshot, Stage } from '../studio/Stage';
import type { Figure, VehicleMeta } from '../studio/rig';
import { cn } from '../utils/cn';
import { Button, Row, Section, Slider } from './Sheet';

const CUTS: { id: CutAxis; label: string }[] = [
  { id: 'off', label: 'Whole' },
  { id: 'length', label: 'Lengthwise' },
  { id: 'deck', label: 'Lift decks' },
  { id: 'beam', label: 'Crosswise' },
];

export function BoatTab({ snap, stage }: { snap: Snapshot; stage: Stage }) {
  const speed = snap.controls.find((c) => c.id === 'throttle')?.value ?? 0;
  const drive = snap.controls.filter((c) => c.id === 'throttle' || c.id === 'steer');
  const joints = snap.controls.filter((c) => c.id !== 'throttle' && c.id !== 'steer');
  const open = joints.some((c) => Math.abs(c.value) > 1e-6);
  return (
    <>
      <Section title="Helm">
        {drive.map((c) => (
          <Slider key={c.id} {...c} onChange={(v) => stage.setRig(c.id, v)} />
        ))}
        <div className="mt-2 flex flex-wrap gap-2">
          <Button solid onClick={() => stage.setRig('throttle', speed === 0 ? 45 : 0)}>
            {speed === 0 ? 'Turn the propellers' : 'Stop'}
          </Button>
          <Button onClick={() => stage.setRig('steer', 0)}>Rudder amidships</Button>
        </div>
      </Section>
      {snap.switches.length > 0 && (
        <Section title="Lights and systems">
          {snap.switches.map((s) => (
            <label key={s.id} className="flex min-h-10 cursor-pointer items-center justify-between gap-3">
              <span>{s.label}</span>
              <input type="checkbox" role="switch" className="size-4 accent-ink" checked={s.on} onChange={(e) => stage.setSwitch(s.id, e.target.checked)} />
            </label>
          ))}
        </Section>
      )}
      {joints.length > 0 && (
        <Section
          title="Moving parts"
          aside={
            <button className="text-[14px] underline underline-offset-2" onClick={() => joints.forEach((c) => stage.setRig(c.id, open ? 0 : c.max))}>
              {open ? 'Reset all' : 'Run all'}
            </button>
          }
        >
          {joints.map((c) => (
            <Slider key={c.id} {...c} onChange={(v) => stage.setRig(c.id, v)} />
          ))}
        </Section>
      )}
      <Section title="Section view">
        <div role="group" aria-label="Section view" className="grid grid-cols-2 gap-px overflow-hidden rounded-[3px] border border-[#a9b2b5] bg-[#a9b2b5]">
          {CUTS.map((c) => (
            <button key={c.id} aria-pressed={snap.cut === c.id} onClick={() => stage.setCut(c.id, c.id === 'deck' ? 0.62 : 0.5)} className={cn('min-h-10 px-2 text-[14px]', snap.cut === c.id ? 'bg-ink font-semibold text-white' : 'bg-panel hover:bg-well')}>
              {c.label}
            </button>
          ))}
        </div>
        {snap.cut !== 'off' && <Slider label="Position" value={snap.cutAt * 100} min={2} max={98} step={1} unit="%" onChange={(v) => stage.setCut(snap.cut, v / 100)} />}
      </Section>
      <Section title="Inspect">
        <Slider label="Exploded view" value={snap.explode * 100} min={0} max={100} step={1} unit="%" onChange={(v) => stage.setExplode(v / 100)} />
        <label className="flex min-h-10 cursor-pointer items-center gap-2.5">
          <input type="checkbox" className="size-4 accent-ink" checked={snap.dims} onChange={(e) => stage.setDims(e.target.checked)} />
          Show dimensions
        </label>
        <label className="flex min-h-10 cursor-pointer items-center gap-2.5">
          <input type="checkbox" className="size-4 accent-ink" checked={snap.hulls} onChange={(e) => stage.setHulls(e.target.checked)} />
          Show collision shapes
        </label>
        <Button onClick={() => stage.resetRig()}>
          <RotateCcw aria-hidden className="size-4" /> Reset
        </Button>
        <p className="mt-3 flex gap-2 text-[14px] text-soft">
          <Anchor aria-hidden className="mt-0.5 size-4 shrink-0" /> The swell and the wheel, drives and sails are display animation. Water physics is left to the game.
        </p>
      </Section>
    </>
  );
}

const figure = (f?: Figure) => (f ? `${f.approx ? '≈ ' : ''}${f.value}${f.unit ? ` ${f.unit}` : ''}` : '—');

export function BoatRows({ meta }: { meta: VehicleMeta }) {
  const p = meta.physics;
  if (meta.rig.type !== 'boat') return null;
  return (
    <>
      {meta.dimensions.draft && <Row k="Draft">{Math.round(meta.dimensions.draft * 1000).toLocaleString('en-GB')} mm</Row>}
      {p.propulsion && <Row k="Propulsion">{p.propulsion.type}</Row>}
      {p.propulsion && <Row k="Engines">{p.propulsion.engines}</Row>}
      <Row k="Top speed">{figure(p.maxSpeed)}</Row>
      <Row k="Acceleration">{figure(p.acceleration)}</Row>
      <Row k="Turn rate">{figure(p.turnRate)}</Row>
      <Row k="People on board">{figure(p.passengers)}</Row>
      <Row k="Centre of mass">{p.com.map((v) => v.toFixed(2)).join(', ')} m</Row>
    </>
  );
}
