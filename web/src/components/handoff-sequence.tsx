// The hand-off, as a sequence diagram: who sends what to whom, in order,
// from the caller asking for a person to the two of them talking.

const LANES = [
  { id: 'caller', label: 'Caller', sub: 'phone, their language', x: 90 },
  { id: 'bolna', label: 'Bolna AI agent', sub: 'answers first', x: 285, logo: '/logos/bolna.svg' },
  { id: 'twilio', label: 'Twilio', sub: 'phone network', x: 500, logo: '/logos/twilio.svg' },
  { id: 'crossline', label: 'Crossline', sub: 'the translator', x: 720 },
  { id: 'agent', label: 'Support agent', sub: 'phone or browser, English', x: 930 },
] as const;

type LaneId = (typeof LANES)[number]['id'];

type Message = { from: LaneId; to: LaneId; text: string; note?: string; dashed?: boolean };

const MESSAGES: Message[] = [
  { from: 'caller', to: 'bolna', text: 'Asks for a person' },
  { from: 'bolna', to: 'crossline', text: "Webhook: call summary and caller's number", note: 'kept for up to 2 min' },
  { from: 'bolna', to: 'twilio', text: "Transfers the call to Crossline's number" },
  { from: 'twilio', to: 'crossline', text: 'Webhook: a call has arrived' },
  { from: 'crossline', to: 'twilio', text: "Reply: send me this call's live audio", dashed: true },
  { from: 'crossline', to: 'twilio', text: 'Call the agent (at the same moment)' },
  { from: 'crossline', to: 'caller', text: '"Please wait", in their language' },
  { from: 'twilio', to: 'agent', text: 'Rings the agent; they answer' },
  { from: 'crossline', to: 'agent', text: 'The summary, translated into English' },
];

const TOP = 86;
const STEP = 46;
const x = (id: LaneId) => LANES.find((l) => l.id === id)!.x;

export function HandoffSequence() {
  const lastY = TOP + MESSAGES.length * STEP + 18;
  const height = lastY + 60;
  return (
    <div className="overflow-x-auto">
      <svg
        viewBox={`0 0 1020 ${height}`}
        className="min-w-[760px]"
        role="img"
        aria-label="The caller asks Bolna for a person. Bolna sends Crossline the summary and transfers the call through Twilio. Crossline asks Twilio for the live audio, calls the agent, tells the caller to wait, then reads the agent the summary in English and translates both ways."
      >
        <defs>
          <marker id="seq-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0 10 5 0 10z" fill="#404040" />
          </marker>
          <marker id="seq-arrow-te" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0 10 5 0 10z" fill="var(--color-te)" />
          </marker>
          <marker id="seq-arrow-en" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0 10 5 0 10z" fill="var(--color-en)" />
          </marker>
        </defs>

        {LANES.map((lane) => (
          <g key={lane.id}>
            <rect
              x={lane.x - 78}
              y={8}
              width={156}
              height={52}
              rx={12}
              fill={lane.id === 'crossline' ? '#000' : '#fafafa'}
              stroke={lane.id === 'crossline' ? '#000' : '#e5e5e5'}
            />
            {'logo' in lane && <image href={lane.logo} x={lane.x - 66} y={22} width={22} height={22} />}
            <text
              x={'logo' in lane ? lane.x + 10 : lane.x}
              y={31}
              textAnchor="middle"
              className="font-display"
              fontSize={15}
              fontWeight={600}
              fill={lane.id === 'crossline' ? '#fff' : '#000'}
            >
              {lane.label}
            </text>
            <text x={'logo' in lane ? lane.x + 10 : lane.x} y={48} textAnchor="middle" fontSize={11} fill={lane.id === 'crossline' ? '#d4d4d4' : '#737373'}>
              {lane.sub}
            </text>
            <line x1={lane.x} x2={lane.x} y1={60} y2={height - 8} stroke="#e5e5e5" strokeDasharray="4 4" />
          </g>
        ))}

        {MESSAGES.map((m, i) => {
          const y = TOP + i * STEP;
          const x1 = x(m.from);
          const x2 = x(m.to);
          const right = x2 > x1;
          const pad = 6;
          return (
            <g key={i}>
              <circle cx={x1} cy={y} r={3} fill="#404040" />
              <line
                x1={x1}
                x2={right ? x2 - pad : x2 + pad}
                y1={y}
                y2={y}
                stroke="#404040"
                strokeWidth={1.4}
                strokeDasharray={m.dashed ? '5 4' : undefined}
                markerEnd="url(#seq-arrow)"
              />
              <text x={(x1 + x2) / 2} y={y - 8} textAnchor="middle" fontSize={12} fill="#171717">
                <tspan fontWeight={600} fill="var(--color-brand)">
                  {i + 1}{' '}
                </tspan>
                {m.text}
              </text>
              {m.note && (
                <text x={x2 + 12} y={y + 16} fontSize={11} fill="#737373">
                  {m.note}
                </text>
              )}
            </g>
          );
        })}

        {/* The two of them talking, through Crossline. */}
        <g>
          <rect x={x('caller') - 40} y={lastY - 22} width={x('agent') - x('caller') + 80} height={44} rx={10} fill="#f5f9ff" />
          <line x1={x('caller') + 6} x2={x('crossline') - 8} y1={lastY - 6} y2={lastY - 6} stroke="var(--color-te)" strokeWidth={2} markerEnd="url(#seq-arrow-te)" />
          <line x1={x('crossline') + 6} x2={x('agent') - 8} y1={lastY - 6} y2={lastY - 6} stroke="var(--color-te)" strokeWidth={2} markerEnd="url(#seq-arrow-te)" />
          <line x1={x('agent') - 6} x2={x('crossline') + 8} y1={lastY + 8} y2={lastY + 8} stroke="var(--color-en)" strokeWidth={2} markerEnd="url(#seq-arrow-en)" />
          <line x1={x('crossline') - 6} x2={x('caller') + 8} y1={lastY + 8} y2={lastY + 8} stroke="var(--color-en)" strokeWidth={2} markerEnd="url(#seq-arrow-en)" />
          <text x={(x('caller') + x('crossline')) / 2} y={lastY - 12} textAnchor="middle" fontSize={11} fill="var(--color-te)">
            Their language in
          </text>
          <text x={(x('crossline') + x('agent')) / 2} y={lastY - 12} textAnchor="middle" fontSize={11} fill="var(--color-te)">
            English out
          </text>
          <text x={(x('caller') + x('crossline')) / 2} y={lastY + 22} textAnchor="middle" fontSize={11} fill="var(--color-en)">
            Their language out
          </text>
          <text x={(x('crossline') + x('agent')) / 2} y={lastY + 22} textAnchor="middle" fontSize={11} fill="var(--color-en)">
            English in
          </text>
        </g>
      </svg>
    </div>
  );
}
