import type { Snapshot, Stage } from '../studio/Stage';
import { Button, Section, Slider } from './Sheet';

export function RoadTab({ snap, stage }: { snap: Snapshot; stage: Stage }) {
  const speed = snap.controls.find((c) => c.id === 'speed')?.value ?? 0;
  const drive = snap.controls.filter((c) => c.id === 'speed' || c.id === 'steer');
  const joints = snap.controls.filter((c) => c.id !== 'speed' && c.id !== 'steer');
  const open = joints.some((c) => Math.abs(c.value) > 1e-6);
  return (
    <>
      <Section title="Driving">
        {drive.map((c) => (
          <Slider key={c.id} {...c} onChange={(v) => stage.setRig(c.id, v)} />
        ))}
        <div className="mt-2 flex flex-wrap gap-2">
          <Button solid onClick={() => stage.setRig('speed', speed > 0 ? 0 : 30)}>
            {speed > 0 ? 'Stop' : 'Drive at 30 km/h'}
          </Button>
          <Button onClick={() => stage.setRig('steer', 0)}>Wheels straight</Button>
        </div>
      </Section>
      {joints.length > 0 && (
        <Section
          title="Moving parts"
          aside={
            <button className="text-[14px] underline underline-offset-2" onClick={() => joints.forEach((c) => stage.setRig(c.id, open ? 0 : c.max))}>
              {open ? 'Close all' : 'Open all'}
            </button>
          }
        >
          {joints.map((c) => (
            <Slider key={c.id} {...c} onChange={(v) => stage.setRig(c.id, v)} />
          ))}
        </Section>
      )}
    </>
  );
}
