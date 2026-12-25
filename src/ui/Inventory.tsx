import { useMemo, useState } from 'react';
import { Search } from 'lucide-react';
import { complete, entries, type Entry } from '../data/catalog';
import { cn } from '../utils/cn';

const title = (c: string) => (c === 'SUV' ? 'SUV' : c.charAt(0) + c.slice(1).toLowerCase());

export function StateMark({ state }: { state: Entry['state'] }) {
  return (
    <span
      aria-hidden
      className={cn('inline-block size-2.5 shrink-0 border', state === 'complete' ? 'border-ink bg-ink' : state === 'review' ? 'border-ink bg-[linear-gradient(135deg,var(--color-ink)_50%,transparent_50%)]' : 'border-[#a9b2b5]')}
    />
  );
}

export function Inventory({ current, onPick }: { current: string; onPick: (slug: string) => void }) {
  const [query, setQuery] = useState('');
  const [only, setOnly] = useState<'all' | 'built' | 'open'>('all');
  const groups = useMemo(() => {
    const q = query.trim().toLowerCase();
    const out = new Map<string, Entry[]>();
    for (const e of entries) {
      if (q && !`${e.name} ${e.category}`.toLowerCase().includes(q)) continue;
      if (only === 'built' && e.state === 'queued') continue;
      if (only === 'open' && e.state !== 'queued') continue;
      out.set(e.category, [...(out.get(e.category) ?? []), e]);
    }
    return [...out];
  }, [query, only]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="border-b border-line px-4 pb-3 pt-4">
        <h1 className="font-plate text-[26px] leading-none">Vehicle Works</h1>
        <p className="mt-1.5 text-soft">
          <span className="num font-semibold text-ink">{complete}</span> of <span className="num">{entries.length}</span> vehicles built and checked
        </p>
        <div aria-hidden className="mt-2.5 flex h-3.5 w-full items-stretch">
          {entries.map((e) => (
            <i key={e.n} className={cn('min-w-0 flex-1 border-r border-panel', e.slug === current ? 'bg-mark' : e.state === 'complete' ? 'bg-ink' : 'bg-[#cdd4d6]')} />
          ))}
        </div>
        <label className="mt-3 flex items-center gap-2 border-b border-[#a9b2b5] focus-within:border-ink">
          <Search aria-hidden className="size-4 text-faint" />
          <span className="sr-only">Search the inventory</span>
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={`Search ${entries.length} vehicles`} className="h-10 w-full bg-transparent outline-none placeholder:text-faint" />
        </label>
        <div role="group" aria-label="Filter by state" className="mt-2 flex gap-4 text-[14px]">
          {(
            [
              ['all', 'All'],
              ['built', 'Built'],
              ['open', 'Not started'],
            ] as const
          ).map(([id, label]) => (
            <button key={id} onClick={() => setOnly(id)} aria-pressed={only === id} className={cn('min-h-8 border-b-2', only === id ? 'border-ink font-semibold' : 'border-transparent text-soft hover:text-ink')}>
              {label}
            </button>
          ))}
        </div>
      </header>
      <nav aria-label="Vehicles" className="scroll min-h-0 flex-1 pb-6">
        {groups.length === 0 && (
          <p className="px-4 py-6 text-soft">
            Nothing in the inventory matches that.{' '}
            <button className="font-medium text-ink underline underline-offset-2" onClick={() => (setQuery(''), setOnly('all'))}>
              Show all vehicles
            </button>
          </p>
        )}
        {groups.map(([cat, list]) => (
          <section key={cat}>
            <h2 className="sticky top-0 z-10 flex justify-between bg-panel px-4 pb-1 pt-4 font-semibold">
              {title(cat)}
              <span className="num font-normal text-soft">
                {list.filter((e) => e.state === 'complete').length} of {list.length}
              </span>
            </h2>
            <ul>
              {list.map((e) => (
                <li key={e.slug}>
                  <button
                    onClick={() => onPick(e.slug)}
                    aria-current={e.slug === current}
                    className={cn('flex min-h-9 w-full items-center gap-2.5 px-4 py-1 text-left', e.slug === current ? 'bg-ink text-white' : 'hover:bg-well', e.state === 'queued' && e.slug !== current && 'text-soft')}
                  >
                    <span className={cn('num w-7 shrink-0 text-[13px]', e.slug === current ? 'text-white/75' : 'text-faint')}>{String(e.n).padStart(3, '0')}</span>
                    <span className="min-w-0 flex-1 leading-tight">{e.name}</span>
                    {e.flag?.kind === 'conflict' && <span className={cn('text-[13px] font-medium', e.slug === current ? 'text-white' : 'text-mark')}>Query</span>}
                    {e.slug === current ? <span className={cn('size-2.5 border border-white', e.state === 'complete' && 'bg-white')} aria-hidden /> : <StateMark state={e.state} />}
                    <span className="sr-only">{e.state === 'queued' ? 'not started' : e.state}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </nav>
    </div>
  );
}
