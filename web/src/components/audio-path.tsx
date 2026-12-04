'use client';

import { useState } from 'react';

// Inside Crossline: the low-level design of the audio path. The caller's
// words cross the top row from left to right; the agent's English crosses
// the bottom row from right to left. Every box is a module in the repo; pick
// one to see what it does.

type Node = {
  id: string;
  title: string[];
  sub: string[];
  x: number;
  y: number;
  w: number;
  h: number;
  tone: 'external' | 'leg' | 'te' | 'en' | 'core' | 'skip';
  file: string;
  heading: string;
  body: string;
  facts: string[];
};

const ROW1 = 128; // caller to agent
const ROW2 = 446; // agent to caller
const ROW_H = 100;
const SLOTS = [352, 461, 570, 679, 788];
const SLOT_W = 82;

const NODES: Node[] = [
  {
    id: 'twilio-caller', title: ['Twilio', "caller's call"], sub: ['media stream', 'websocket'], x: 16, y: ROW1, w: 120, h: ROW2 + ROW_H - ROW1, tone: 'external',
    file: 'telephony/twilio.py', heading: "Twilio Media Streams: the caller's call",
    body: "Twilio sends the call's audio to Crossline over a websocket as small JSON messages, and plays back whatever Crossline sends.",
    facts: ['In: start, media (8 kHz μ-law, 20 ms each), mark, stop', 'Out: media, a mark after each reply, clear to stop playback', 'One stream per person, tagged with the bridge id and role'],
  },
  {
    id: 'leg-caller', title: ['PhoneLeg', 'caller'], sub: ['decode, resample,', 'echo guard, play'], x: 170, y: ROW1, w: 150, h: ROW2 + ROW_H - ROW1, tone: 'leg',
    file: 'telephony/leg.py', heading: "PhoneLeg: one person's side of the call",
    body: 'Turns Twilio messages into clean audio for the turn detector, and sends replies back as Twilio messages.',
    facts: [
      'In: μ-law decoded, resampled 8 → 16 kHz with soxr, keeping filter state between frames',
      'Echo guard: while a reply plays (and 0.5 s after), sound below −30 dBFS counts as the phone hearing itself',
      'Out: replies sent in 20 ms frames, then a mark; Twilio echoes the mark once it has really played',
      'Barge-in: if the person talks over a reply, it sends clear and the rest is dropped',
      'One reply at a time on a line',
    ],
  },
  {
    id: 'turn-te', title: ['Turn', 'detector'], sub: ['0.5 s pause', 'early at 0.2 s'], x: SLOTS[0], y: ROW1, w: SLOT_W, h: ROW_H, tone: 'te',
    file: 'turn/detector.py, turn/vad.py', heading: 'Turn detector: when has the person finished?',
    body: 'Cuts the stream of audio into sentences. It is the same on both lines.',
    facts: [
      '20 ms frames; a frame is speech when it is louder than 3× the background noise',
      'A turn ends after 0.5 s of quiet; sounds shorter than 0.4 s are ignored as noise',
      '0.2 s of audio before the speech is kept, so the first syllable isn’t clipped',
      'Early start: after 0.2 s of quiet it sends a hint with exactly the audio the turn will have',
      'Speech over 15 s is cut, so a long story is translated in pieces',
    ],
  },
  {
    id: 'interp-te', title: ['Interpreter'], sub: ['queue, early', 'start, timings'], x: SLOTS[1], y: ROW1, w: SLOT_W, h: ROW_H, tone: 'te',
    file: 'interpreter.py', heading: 'Interpreter: one per direction',
    body: 'Translates turns in the order they were said and plays the result on the other line.',
    facts: [
      'On an early hint it starts speech-to-text and translation straight away',
      'If the turn ends with the same audio it uses that work (0.2 to 0.3 s saved), otherwise it cancels it',
      'Streams the voice piece by piece to the other line',
      'Logs every stage of every turn, and p50/p90 per call',
    ],
  },
  {
    id: 'saaras-te', title: ['Saaras v4'], sub: ['any Indian', 'speech → English'], x: SLOTS[2], y: ROW1, w: SLOT_W, h: ROW_H, tone: 'te',
    file: 'providers/sarvam.py (SarvamSpeechTranslate)', heading: 'Saaras v4, translate mode',
    body: 'Speech in any of ten Indian languages in, English text out, in one request. It also says which language it heard.',
    facts: ['About 0.2 to 0.4 s', 'No separate translate step on this side', 'The language it heard tells the bridge which language to reply in'],
  },
  {
    id: 'mayura-te', title: ['Translate'], sub: ['not needed:', 'already English'], x: SLOTS[3], y: ROW1, w: SLOT_W, h: ROW_H, tone: 'skip',
    file: 'pipeline/chained.py', heading: 'Translate: skipped on this side',
    body: 'The pipeline checks the language speech-to-text returned. Saaras already gave English, so the translate round trip is skipped.',
    facts: ['This is why the caller-to-agent side is about 0.7 s faster than the other way'],
  },
  {
    id: 'bulbul-te', title: ['Bulbul v4', 'Flash'], sub: ['English voice,', 'streamed'], x: SLOTS[4], y: ROW1, w: SLOT_W, h: ROW_H, tone: 'te',
    file: 'providers/sarvam.py (SarvamFlashTextToSpeech)', heading: 'Bulbul v4 Flash, streamed',
    body: "Asks Sarvam's streaming endpoint for phone audio (8 kHz μ-law), so each piece goes straight onto the call with no conversion.",
    facts: ['First audio in about 0.2 to 0.26 s, however long the sentence', 'A third cheaper than Bulbul v3'],
  },
  {
    id: 'leg-agent', title: ['PhoneLeg', 'agent'], sub: ['decode, resample,', 'echo guard, play'], x: 880, y: ROW1, w: 150, h: ROW2 + ROW_H - ROW1, tone: 'leg',
    file: 'telephony/leg.py', heading: "PhoneLeg: the agent's side of the call",
    body: 'The same class as the caller’s side, on the second media stream.',
    facts: ['Plays the briefing to the agent before the two are connected', 'Echo guard and barge-in work the same way'],
  },
  {
    id: 'twilio-agent', title: ['Twilio', "agent's call"], sub: ['phone or', 'browser'], x: 1064, y: ROW1, w: 120, h: ROW2 + ROW_H - ROW1, tone: 'external',
    file: 'telephony/twilio_rest.py, telephony/twilio_token.py', heading: "Twilio: the agent's call",
    body: 'Crossline places this call itself, through Twilio’s REST API.',
    facts: ['Rings for up to 30 s; if nobody answers, the caller is told and the call ends', 'Can ring a phone, or the browser console through the Voice SDK with a short-lived access token'],
  },
  {
    id: 'turn-en', title: ['Turn', 'detector'], sub: ['same rules', 'as the caller'], x: SLOTS[4], y: ROW2, w: SLOT_W, h: ROW_H, tone: 'en',
    file: 'turn/detector.py', heading: "Turn detector on the agent's line",
    body: 'Same rules as on the caller’s line, including the early start.',
    facts: ['A sentence the agent says while a translation plays to them interrupts it (barge-in)'],
  },
  {
    id: 'interp-en', title: ['Interpreter'], sub: ['agent to', 'caller'], x: SLOTS[3], y: ROW2, w: SLOT_W, h: ROW_H, tone: 'en',
    file: 'interpreter.py', heading: 'Interpreter, agent to caller',
    body: 'The second interpreter: the same code, with its own queue and its own timings.',
    facts: ['The two directions run at the same time, so both people can talk'],
  },
  {
    id: 'saaras-en', title: ['Saaras v4'], sub: ['English speech', '→ text'], x: SLOTS[2], y: ROW2, w: SLOT_W, h: ROW_H, tone: 'en',
    file: 'providers/sarvam.py (SarvamSpeechToText)', heading: 'Saaras v4, transcribe mode',
    body: 'English speech in, English text out.',
    facts: ['About 0.2 to 0.5 s'],
  },
  {
    id: 'mayura-en', title: ['Sarvam', 'Translate'], sub: ['English →', "caller's language"], x: SLOTS[1], y: ROW2, w: SLOT_W, h: ROW_H, tone: 'en',
    file: 'providers/sarvam.py (SarvamTranslator)', heading: 'sarvam-translate, formal style',
    body: "English to the caller's language, in plain full sentences. Mayura's colloquial style was tried first, but it mixed in English words and dropped some (call 14), so it was replaced on 3 Dec.",
    facts: ['About 0.65 s: still the slowest step', 'A stalled request is re-sent after 1 s, and replies are translated clause by clause'],
  },
  {
    id: 'bulbul-en', title: ['Bulbul v4', 'Flash'], sub: ["caller's voice,", 'streamed'], x: SLOTS[0], y: ROW2, w: SLOT_W, h: ROW_H, tone: 'en',
    file: 'providers/sarvam.py', heading: "Bulbul v4 Flash, in the caller's language",
    body: "A voice for each language, streamed as phone audio to the caller.",
    facts: ['Eight languages have their own v4 Flash voice (Telugu: kavitha)', 'Malayalam and Odia have none yet, so Bulbul v3 speaks those'],
  },
  {
    id: 'app', title: ['FastAPI app'], sub: ['webhooks and', 'websockets'], x: SLOTS[0], y: 287, w: 150, h: 100, tone: 'core',
    file: 'app.py', heading: 'FastAPI app: the doors into Crossline',
    body: 'Every outside system reaches Crossline through one of these routes.',
    facts: [
      'POST /bolna/pre-transfer: Bolna’s call summary',
      'POST /twilio/voice: a call arrives; returns TwiML that opens the media stream',
      'WS /twilio/stream: the audio of each call',
      'POST /twilio/call-status: busy, no answer or failed',
      'POST /bridge/start: start a test call (needs the admin token)',
      'GET /agent and POST /agent/token: the browser console',
    ],
  },
  {
    id: 'bridge', title: ['Bridge'], sub: ['pairs the two', 'lines'], x: SLOTS[0] + 166, y: 287, w: 184, h: 100, tone: 'core',
    file: 'bridge.py, briefings.py', heading: 'Bridge: one call between two people',
    body: 'Pairs the caller’s and the agent’s lines into one translated call.',
    facts: [
      'Follows the caller’s language: starts in the language of Bolna’s summary, switches when the caller speaks at least a second of another one',
      'Until the agent answers: plays the hold message in the caller’s language and keeps what they say, to translate once the agent joins',
      'Then reads the agent Bolna’s summary in English (the briefing, kept for 2 min)',
      'Then starts the two interpreters',
      'If one side never answers, tells the other and hangs up',
    ],
  },
  {
    id: 'sarvam', title: ['Sarvam client'], sub: ['one shared', 'connection pool'], x: SLOTS[0] + 366, y: 287, w: 152, h: 100, tone: 'core',
    file: 'providers/sarvam.py, providers/registry.py', heading: 'Sarvam client and providers',
    body: 'Every Sarvam request goes through one shared HTTP connection pool, so calls reuse a warm connection instead of paying for a new handshake.',
    facts: ['Speech-to-text, translation and voice are plain interfaces, picked by name in settings', 'Tests swap in fakes, so 358 tests cost nothing'],
  },
];

const TONES: Record<Node['tone'], { fill: string; stroke: string; title: string; sub: string; dash?: string }> = {
  external: { fill: '#fafafa', stroke: '#d4d4d4', title: '#000', sub: '#737373', dash: '5 4' },
  leg: { fill: '#fff', stroke: '#171717', title: '#000', sub: '#525252' },
  te: { fill: '#eef5ff', stroke: '#1780fe', title: '#0b4fa8', sub: '#3f5f86' },
  en: { fill: '#fff3ec', stroke: '#e8590c', title: '#a33c06', sub: '#8a5a3c' },
  core: { fill: '#171717', stroke: '#171717', title: '#fff', sub: '#d4d4d4' },
  skip: { fill: '#fff', stroke: '#bfbfbf', title: '#8c8c8c', sub: '#a3a3a3', dash: '4 4' },
};

// Arrows: [x1, y, x2, label, tone]
const MID1 = ROW1 + ROW_H / 2;
const MID2 = ROW2 + ROW_H / 2;
const ARROWS: { x1: number; x2: number; y: number; label: string; tone: 'te' | 'en' }[] = [
  { x1: 136, x2: 170, y: MID1, label: '', tone: 'te' },
  { x1: 320, x2: SLOTS[0], y: MID1, label: '16 kHz', tone: 'te' },
  { x1: SLOTS[0] + SLOT_W, x2: SLOTS[1], y: MID1, label: 'turn', tone: 'te' },
  { x1: SLOTS[1] + SLOT_W, x2: SLOTS[2], y: MID1, label: 'audio', tone: 'te' },
  { x1: SLOTS[2] + SLOT_W, x2: SLOTS[3], y: MID1, label: 'English', tone: 'te' },
  { x1: SLOTS[3] + SLOT_W, x2: SLOTS[4], y: MID1, label: 'text', tone: 'te' },
  { x1: SLOTS[4] + SLOT_W, x2: 880, y: MID1, label: 'μ-law', tone: 'te' },
  { x1: 1030, x2: 1064, y: MID1, label: '', tone: 'te' },
  { x1: 1064, x2: 1030, y: MID2, label: '', tone: 'en' },
  { x1: 880, x2: SLOTS[4] + SLOT_W, y: MID2, label: '16 kHz', tone: 'en' },
  { x1: SLOTS[4], x2: SLOTS[3] + SLOT_W, y: MID2, label: 'turn', tone: 'en' },
  { x1: SLOTS[3], x2: SLOTS[2] + SLOT_W, y: MID2, label: 'audio', tone: 'en' },
  { x1: SLOTS[2], x2: SLOTS[1] + SLOT_W, y: MID2, label: 'English', tone: 'en' },
  { x1: SLOTS[1], x2: SLOTS[0] + SLOT_W, y: MID2, label: 'Telugu', tone: 'en' },
  { x1: SLOTS[0], x2: 320, y: MID2, label: 'μ-law', tone: 'en' },
  { x1: 170, x2: 136, y: MID2, label: '', tone: 'en' },
];

export function AudioPath() {
  const [selected, setSelected] = useState('turn-te');
  const node = NODES.find((n) => n.id === selected)!;

  return (
    <div>
      <div className="overflow-x-auto rounded-2xl border border-neutral-200 bg-white">
        <svg viewBox="0 0 1200 580" className="min-w-[900px]" role="group" aria-label="Crossline's audio path. Pick a part to read about it.">
          <defs>
            {(['te', 'en'] as const).map((t) => (
              <marker key={t} id={`ap-${t}`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M0 0 10 5 0 10z" fill={t === 'te' ? '#1780fe' : '#e8590c'} />
              </marker>
            ))}
          </defs>

          {/* Crossline's own boundary */}
          <rect x={158} y={54} width={884} height={510} rx={18} fill="#fcfcfc" stroke="#e5e5e5" />
          <text x={176} y={80} fontSize={13} fontWeight={600} fill="#000" className="font-display">
            Crossline server
          </text>
          <text x={176} y={98} fontSize={11} fill="#737373">
            Python, one process
          </text>

          <text x={SLOTS[0]} y={ROW1 - 12} fontSize={12} fontWeight={600} fill="#1780fe">
            Caller to agent: their language becomes English
          </text>
          <text x={SLOTS[0]} y={ROW2 - 12} fontSize={12} fontWeight={600} fill="#e8590c">
            Agent to caller: English becomes their language
          </text>

          {/* Bridge routes each line's turns to its interpreter */}
          <path d={`M ${SLOTS[0] + 258} 287 V 257 H ${SLOTS[1] + SLOT_W / 2} V ${ROW1 + ROW_H}`} fill="none" stroke="#a3a3a3" strokeDasharray="3 4" />
          <path d={`M ${SLOTS[0] + 258} 387 V 416 H ${SLOTS[3] + SLOT_W / 2} V ${ROW2}`} fill="none" stroke="#a3a3a3" strokeDasharray="3 4" />

          {ARROWS.map((a, i) => (
            <g key={i}>
              <line x1={a.x1} x2={a.x2} y1={a.y} y2={a.y} stroke={a.tone === 'te' ? '#1780fe' : '#e8590c'} strokeWidth={1.6} markerEnd={`url(#ap-${a.tone})`} />
            </g>
          ))}

          {NODES.map((n) => {
            const t = TONES[n.tone];
            const active = n.id === selected;
            const cx = n.x + n.w / 2;
            const tall = n.h > ROW_H + 20;
            const top = tall ? n.y + 36 : n.y + 30;
            return (
              <g
                key={n.id}
                role="button"
                tabIndex={0}
                aria-pressed={active}
                aria-label={`${n.title.join(' ')}: ${n.sub.join(' ')}`}
                onClick={() => setSelected(n.id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    setSelected(n.id);
                  }
                }}
                className="cursor-pointer outline-none"
              >
                <rect
                  x={n.x}
                  y={n.y}
                  width={n.w}
                  height={n.h}
                  rx={12}
                  fill={t.fill}
                  stroke={active ? (n.tone === 'core' ? '#1780fe' : '#000') : t.stroke}
                  strokeWidth={active ? (n.tone === 'core' ? 4 : 2.5) : 1.3}
                  strokeDasharray={active ? undefined : t.dash}
                />
                {n.title.map((line, i) => (
                  <text key={i} x={cx} y={top + i * 16} textAnchor="middle" fontSize={13.5} fontWeight={600} fill={t.title} className="font-display">
                    {line}
                  </text>
                ))}
                {n.sub.map((line, i) => (
                  <text key={i} x={cx} y={top + n.title.length * 16 + 6 + i * 13} textAnchor="middle" fontSize={10.5} fill={t.sub}>
                    {line}
                  </text>
                ))}
              </g>
            );
          })}
        </svg>
      </div>

      <div className="mt-4 grid gap-6 rounded-2xl border border-neutral-200 bg-neutral-50 p-6 md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]" aria-live="polite">
        <div>
          <p className="text-xs text-neutral-500">{node.file}</p>
          <h3 className="mt-1 font-display text-xl font-semibold tracking-tight text-black">{node.heading}</h3>
          <p className="mt-2 text-sm leading-relaxed text-neutral-700">{node.body}</p>
        </div>
        <ul className="space-y-2 text-sm leading-relaxed text-neutral-700">
          {node.facts.map((f) => (
            <li key={f} className="flex gap-2">
              <span className="mt-2 size-1.5 shrink-0 rounded-full bg-brand" aria-hidden="true" />
              <span>{f}</span>
            </li>
          ))}
        </ul>
      </div>
      <p className="mt-3 text-xs text-neutral-500">Pick any box in the diagram to see what that part does.<span className="md:hidden"> Scroll sideways to see all of it.</span></p>
    </div>
  );
}
