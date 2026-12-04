import { CALL10_REPLIES } from '@/lib/results';

// p50 and p90 explained on real data: the agent's six sentences on call 10,
// sorted fastest to slowest, with a line at the middle and one at the slow end.

const sorted = [...CALL10_REPLIES].sort((a, b) => a.ms - b.ms);
const p50 = (sorted[2].ms + sorted[3].ms) / 2;
const p90 = sorted[sorted.length - 1].ms;

const MAX = 5200;
const LEFT = 250;
const RIGHT = 960;
const ROW = 34;
const TOP = 46;
const px = (ms: number) => LEFT + (ms / MAX) * (RIGHT - LEFT);
const s = (ms: number) => `${(ms / 1000).toFixed(2)} s`;

export function PercentileChart() {
  const bottom = TOP + sorted.length * ROW;
  return (
    <div className="overflow-x-auto">
      <svg
        viewBox={`0 0 1000 ${bottom + 40}`}
        className="min-w-[680px]"
        role="img"
        aria-label={`Six sentences from call 10, sorted from ${s(sorted[0].ms)} to ${s(p90)}. The p50 line sits at ${s(p50)}, the middle. The p90 line sits at ${s(p90)}, the slow end, where one translation stalled.`}
      >
        {/* Seconds along the bottom. */}
        {[0, 1000, 2000, 3000, 4000, 5000].map((t) => (
          <g key={t}>
            <line x1={px(t)} x2={px(t)} y1={TOP - 8} y2={bottom} stroke="#f0f0f0" />
            <text x={px(t)} y={bottom + 18} textAnchor="middle" fontSize={11} fill="#737373">
              {t / 1000} s
            </text>
          </g>
        ))}

        {/* One bar per sentence, fastest at the top. */}
        {sorted.map((r, i) => {
          const y = TOP + i * ROW + ROW / 2;
          const stall = r.ms === p90;
          return (
            <g key={r.said}>
              <text x={LEFT - 12} y={y + 4} textAnchor="end" fontSize={12} fill="#404040">
                {r.said}
              </text>
              <line x1={LEFT} x2={px(r.ms)} y1={y} y2={y} stroke={stall ? '#dc2626' : 'var(--color-en)'} strokeWidth={8} strokeLinecap="round" />
              <text x={px(r.ms) + 10} y={y + 4} fontSize={11} fill={stall ? '#dc2626' : '#404040'} stroke="#fff" strokeWidth={4} paintOrder="stroke" className="tabular-nums">
                {s(r.ms)}
                {stall ? '  (a translation stalled)' : ''}
              </text>
            </g>
          );
        })}

        {/* The two lines. */}
        <line x1={px(p50)} x2={px(p50)} y1={TOP - 14} y2={bottom} stroke="#000" strokeWidth={1.5} strokeDasharray="5 4" />
        <text x={px(p50)} y={TOP - 20} textAnchor="middle" fontSize={12} fontWeight={600}>
          p50 = {s(p50)}
        </text>
        <line x1={px(p90)} x2={px(p90)} y1={TOP - 14} y2={bottom} stroke="#dc2626" strokeWidth={1.5} strokeDasharray="5 4" />
        <text x={px(p90)} y={TOP - 20} textAnchor="middle" fontSize={12} fontWeight={600} fill="#dc2626">
          p90 ≈ {s(p90)}
        </text>
      </svg>
    </div>
  );
}

// What the gap between the two numbers tells you.
export const GAP_READINGS = [
  { p50: 'Fast', p90: 'Close to p50', meaning: 'Fast and steady. The goal.' },
  { p50: 'Fast', p90: 'Much higher', meaning: 'Usually fast, but something sometimes stalls. Find the stall.' },
  { p50: 'Slow', p90: 'Close to p50', meaning: 'Steady but slow. The design itself needs to get faster.' },
];

export const P50 = p50;
export const P90 = p90;
