import { CALLS, END_OF_TURN_MS, TIMELINE, type Step } from '@/lib/results';

const fmt = (ms: number) => ms.toLocaleString('en-IN');

function Ticks({ ticks, max }: { ticks: number[]; max: number }) {
  return (
    <div className="relative h-5 border-b border-neutral-300 text-[11px] text-neutral-500 tabular-nums" aria-hidden="true">
      {ticks.map((t, i) => (
        <span
          key={t}
          className="absolute top-0 whitespace-nowrap"
          style={{
            left: `${(t / max) * 100}%`,
            transform: i === 0 ? 'none' : i === ticks.length - 1 ? 'translateX(-100%)' : 'translateX(-50%)',
          }}
        >
          {i === ticks.length - 1 ? `${fmt(t)} ms` : fmt(t)}
        </span>
      ))}
    </div>
  );
}

// One sentence in time: every step of one turn, from the speaker going quiet.
export function TurnTimeline({ direction }: { direction: 'teEn' | 'enTe' }) {
  const steps: Step[] = TIMELINE[direction];
  const max = 1600;
  const colour = direction === 'teEn' ? 'bg-te' : 'bg-en';
  const end = Math.max(...steps.map((s) => s.end));
  return (
    <div>
      <div className="grid grid-cols-[minmax(0,2fr)_minmax(0,5fr)] gap-4">
        <span />
        <Ticks ticks={[0, 400, 800, 1200, 1600]} max={max} />
      </div>
      <ul className="mt-1">
        {steps.map((s) => (
          <li key={s.step} className="grid grid-cols-[minmax(0,2fr)_minmax(0,5fr)] items-center gap-4 border-b border-neutral-100 py-1.5">
            <span className="text-xs leading-snug text-neutral-700">{s.step}</span>
            <span className="relative block h-6">
              <span className="absolute inset-y-0 border-l border-dashed border-neutral-400" style={{ left: `${(END_OF_TURN_MS / max) * 100}%` }} aria-hidden="true" />
              <span
                className={`absolute top-1 h-4 rounded ${s.kind === 'wait' ? 'bg-wait' : colour}`}
                style={{ left: `${(s.start / max) * 100}%`, width: `${((s.end - s.start) / max) * 100}%` }}
              />
              <span
                className={`absolute top-1/2 -translate-y-1/2 text-[11px] whitespace-nowrap tabular-nums ${
                  s.end > max * 0.85 ? '-translate-x-[calc(100%+6px)] text-neutral-700' : 'pl-1.5 text-neutral-700'
                }`}
                style={{ left: `${((s.end > max * 0.85 ? s.start : s.end) / max) * 100}%` }}
              >
                {fmt(s.end - s.start)} ms
              </span>
            </span>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-neutral-500">
        Dashed line: the turn officially ends at {fmt(END_OF_TURN_MS)} ms. The other side hears the first word at about {fmt(end)} ms.
      </p>
    </div>
  );
}

// Every test call that connected, oldest first: the dots move left as it gets faster.
export function SpeedChart() {
  const rows = CALLS.filter((c) => c.teEn !== null || c.enTe !== null);
  const max = 2500;
  const pos = (v: number) => `${(v / max) * 100}%`;
  return (
    <div role="img" aria-label="Median time per test call. Caller to agent falls from 2,174 ms in call 1 to about 900 ms on the 3 December calls; agent to caller from 1,910 ms to 1,558 ms.">
      <div className="grid grid-cols-[minmax(0,2fr)_minmax(0,5fr)] gap-4" aria-hidden="true">
        <span />
        <Ticks ticks={[0, 500, 1000, 1500, 2000, 2500]} max={max} />
      </div>
      <ul aria-hidden="true">
        {rows.map((c) => (
          <li key={c.call} className="grid grid-cols-[minmax(0,2fr)_minmax(0,5fr)] items-center gap-4 border-b border-neutral-100 py-2">
            <span className="min-w-0 text-xs leading-snug">
              <span className="block font-semibold text-black">{c.call}</span>
              <span className="text-neutral-500">{c.change}</span>
            </span>
            <span className="relative block h-7">
              <span
                className="absolute inset-y-0 left-0"
                style={{
                  width: pos(END_OF_TURN_MS),
                  background: 'repeating-linear-gradient(135deg, #ededed 0 2px, transparent 2px 7px)',
                }}
              />
              {c.teEn !== null && <Dot value={c.teEn} pos={pos(c.teEn)} tone="te" />}
              {c.enTe !== null && <Dot value={c.enTe} pos={pos(c.enTe)} tone="en" />}
            </span>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-neutral-500">Striped: the fixed half-second wait for the speaker to finish, which no amount of speed-up removes.</p>
    </div>
  );
}

function Dot({ value, pos, tone }: { value: number; pos: string; tone: 'te' | 'en' }) {
  const left = value > 2000;
  return (
    <>
      <span
        className={`absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white ${tone === 'te' ? 'bg-te' : 'bg-en'}`}
        style={{ left: pos }}
      />
      <span
        className={`absolute top-1/2 -translate-y-1/2 text-[11px] whitespace-nowrap tabular-nums ${tone === 'te' ? 'text-te' : 'text-en'} ${
          left ? '-translate-x-[calc(100%+10px)]' : 'translate-x-2.5'
        }`}
        style={{ left: pos }}
      >
        {fmt(value)}
      </span>
    </>
  );
}
