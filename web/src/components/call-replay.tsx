'use client';

import { useEffect, useState, useSyncExternalStore } from 'react';
import { CALL_17 } from '@/lib/results';

// The hero: call 17 played back turn by turn. The speaker talks, goes
// quiet, and the bar fills for exactly as long as Crossline took on that turn
// (grey: the fixed wait to be sure they finished; colour: Crossline working).
// Then the listener hears the translation.

type Phase = 'speaking' | 'working' | 'heard';

const BARS = [0.5, 0.9, 0.6, 1, 0.7, 0.4, 0.85, 0.55, 0.95, 0.65, 0.45];
const HOLD_MS = 2600;

function speakingMs(text: string) {
  return Math.min(3000, Math.max(1400, text.length * 45));
}

function subscribeToMotionPreference(onChange: () => void) {
  const query = window.matchMedia('(prefers-reduced-motion: reduce)');
  query.addEventListener('change', onChange);
  return () => query.removeEventListener('change', onChange);
}

export function CallReplay() {
  const reducedMotion = useSyncExternalStore(
    subscribeToMotionPreference,
    () => window.matchMedia('(prefers-reduced-motion: reduce)').matches,
    () => false,
  );
  const [index, setIndex] = useState(0);
  const [phase, setPhase] = useState<Phase>('speaking');

  const turn = CALL_17[index];
  const caller = turn.speaker === 'caller';

  useEffect(() => {
    if (reducedMotion) return;
    const wait = phase === 'speaking' ? speakingMs(turn.said) : phase === 'working' ? turn.ms : HOLD_MS;
    const timer = setTimeout(() => {
      if (phase === 'speaking') setPhase('working');
      else if (phase === 'working') setPhase('heard');
      else {
        setIndex((i) => (i + 1) % CALL_17.length);
        setPhase('speaking');
      }
    }, wait);
    return () => clearTimeout(timer);
  }, [phase, turn, reducedMotion]);

  const shown: Phase = reducedMotion ? 'heard' : phase;
  const speaker = caller ? { who: 'Caller', lang: 'Telugu' } : { who: 'Support agent', lang: 'English' };
  const listener = caller ? { who: 'Support agent', lang: 'English' } : { who: 'Caller', lang: 'Telugu' };
  const waitShare = (Math.min(turn.endpoint, turn.ms) / turn.ms) * 100;

  return (
    <figure className="w-full">
      <div
        className="grid gap-3 sm:grid-cols-2"
        role="img"
        aria-label={`${speaker.who} says "${turn.said}" in ${speaker.lang}. ${listener.who} hears "${turn.heard}" in ${listener.lang}, ${turn.ms} ms after the speaker stopped.`}
      >
        <div className="flex min-h-60 flex-col justify-between rounded-2xl border border-neutral-200 bg-neutral-50 p-5" aria-hidden="true">
          <div className="flex items-center justify-between gap-2">
            <p className="text-sm font-medium text-black">{speaker.who}</p>
            <span className="rounded-full bg-neutral-200 px-2.5 py-0.5 text-xs text-neutral-600">speaks {speaker.lang}</span>
          </div>
          <p key={index} lang={caller ? 'te' : 'en'} className={`min-h-20 text-xl leading-relaxed text-black ${caller ? 'font-script-te' : ''}`}>
            {turn.said}
          </p>
          <div className="flex h-8 items-end gap-1">
            {BARS.map((height, i) => (
              <span
                key={i}
                className={`w-1.5 rounded-full ${caller ? 'bg-te' : 'bg-en'} ${shown === 'speaking' ? 'wave-bar' : 'opacity-25'}`}
                style={{ height: shown === 'speaking' ? `${height * 100}%` : '12%', animationDelay: `${i * 70}ms` }}
              />
            ))}
          </div>
        </div>

        <div className="flex min-h-60 flex-col justify-between rounded-2xl border border-neutral-200 bg-white p-5" aria-hidden="true">
          <div className="flex items-center justify-between gap-2">
            <p className="text-sm font-medium text-black">{listener.who}</p>
            <span className="rounded-full bg-neutral-100 px-2.5 py-0.5 text-xs text-neutral-600">hears {listener.lang}</span>
          </div>
          <p
            key={index}
            lang={caller ? 'en' : 'te'}
            className={`min-h-20 text-xl leading-relaxed transition-opacity duration-300 ${caller ? 'text-te' : 'font-script-te text-en'} ${
              shown === 'heard' ? 'opacity-100' : 'opacity-0'
            }`}
          >
            {turn.heard}
          </p>
          <div>
            <div className="h-1.5 overflow-hidden rounded-full bg-neutral-100">
              {shown !== 'speaking' && (
                <div
                  key={`${index}-${shown === 'heard' ? 'done' : 'run'}`}
                  className={`flex h-full ${shown === 'working' ? 'meter-fill' : ''}`}
                  style={{ animationDuration: `${turn.ms}ms` }}
                >
                  <span className="h-full bg-wait" style={{ width: `${waitShare}%` }} />
                  <span className={`h-full flex-1 ${caller ? 'bg-te' : 'bg-en'}`} />
                </div>
              )}
            </div>
            <p className="mt-2 text-xs text-neutral-600">
              {shown === 'speaking' && 'Listening…'}
              {shown === 'working' && 'Translating…'}
              {shown === 'heard' && (
                <>
                  Heard <span className={`font-semibold ${caller ? 'text-te' : 'text-en'}`}>{turn.ms.toLocaleString('en-IN')} ms</span> after the speaker stopped
                </>
              )}
            </p>
          </div>
        </div>
      </div>
      <figcaption className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-neutral-500">
        <span>Call 17, 4 Dec: a real phone call, timings from the server log, played at real speed. The caller&rsquo;s Telugu is the script he read.</span>
        <span className="flex gap-1.5" aria-hidden="true">
          {CALL_17.map((t, i) => (
            <span
              key={i}
              className={`size-1.5 rounded-full ${i === index ? (t.speaker === 'caller' ? 'bg-te' : 'bg-en') : 'bg-neutral-300'}`}
            />
          ))}
        </span>
      </figcaption>
    </figure>
  );
}
