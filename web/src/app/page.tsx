import { Code2, Headphones, Languages, PhoneForwarded } from 'lucide-react';
import { AudioPath } from '@/components/audio-path';
import { CallReplay } from '@/components/call-replay';
import { SpeedChart, TurnTimeline } from '@/components/charts';
import { HandoffSequence } from '@/components/handoff-sequence';
import { CALLS, LANGUAGES, LATENCY, NUMBERS, PROJECT, REPO_URL, ROUND_TRIP } from '@/lib/results';

// The home page: what Crossline does, how fast, and how it is built, down to
// the modules and messages. Every number comes from src/lib/results.ts.

const firstTeEn = CALLS.find((c) => c.teEn !== null)!;
const firstEnTe = CALLS.find((c) => c.enTe !== null)!;
const seconds = (ms: number) => `${(ms / 1000).toFixed(2)} s`;

const DIRECTIONS = [
  {
    title: 'Caller to agent',
    note: "The caller's language becomes English speech.",
    tone: 'border-te',
    stats: [
      { value: '1.36 s', label: 'Silence on a real phone', detail: 'after the caller stops, median, network included (call 12)' },
      { value: seconds(firstTeEn.teEn!), label: 'In the first real call', detail: '30 Nov, before the speed work' },
      { value: '2 steps', label: 'Per sentence', detail: 'Saaras goes straight from Indian-language speech to English text, then the voice' },
      { value: `${NUMBERS.length} of ${NUMBERS.length}`, label: 'Spoken numbers heard right', detail: 'order and phone numbers, rupees, times' },
    ],
  },
  {
    title: 'Agent to caller',
    note: "English speech becomes the caller's everyday language.",
    tone: 'border-en',
    stats: [
      { value: '1.89 s', label: 'First Telugu word', detail: "from the agent's first word, median, not cached (robot call, 3 Dec); 2.47 s worst" },
      { value: seconds(firstEnTe.enTe!), label: 'In the first two-way call', detail: '1 Dec; measured from the agent going quiet, so not the same clock' },
      { value: '3 steps', label: 'Per sentence', detail: "speech to text, English to the caller's language, then the voice; replies go clause by clause" },
      { value: '~0.65 s', label: 'The translate step', detail: 'sarvam-translate, since 3 Dec' },
    ],
  },
];

const STEPS = [
  {
    icon: PhoneForwarded,
    title: 'Bolna hands over',
    text: "Bolna's AI agent talks to the caller in their language. When the caller asks for a person, it sends Crossline a summary of the call and transfers it.",
  },
  {
    icon: Languages,
    title: 'Crossline joins the line',
    text: 'Crossline calls an English-speaking agent, reads them the summary in English, and connects the two through itself.',
  },
  {
    icon: Headphones,
    title: 'Each hears their own language',
    text: "Every sentence is translated when the speaker pauses and spoken on the other line. Crossline follows the caller's language, even if they switch mid-call.",
  },
];

const STACK = [
  { name: 'Bolna', logo: '/logos/bolna.svg', text: 'The AI voice agent that talks first, then sends the summary and transfers the call' },
  { name: 'Twilio', logo: '/logos/twilio.svg', text: 'Phone numbers, both call legs, live call audio and the browser Voice SDK' },
  { name: 'Sarvam AI', logo: '/logos/sarvam.svg', text: 'Saaras hears, Sarvam Translate translates, Bulbul speaks' },
  { name: 'Python', logo: '/logos/python.svg', text: `The whole server: ${PROJECT.codeLines.toLocaleString('en-IN')} lines of code` },
  { name: 'FastAPI', logo: '/logos/fastapi.svg', text: 'Webhooks, and the websockets that carry call audio' },
  { name: 'NumPy', logo: '/logos/numpy.svg', text: 'Audio maths: loudness, echo guard, resampling' },
  { name: 'pytest', logo: '/logos/pytest.svg', text: `${PROJECT.tests} tests, all with fake providers, so they cost nothing` },
  { name: 'GitHub Actions', logo: '/logos/githubactions.svg', text: 'Tests and lint on every push' },
  { name: 'uv', logo: '/logos/uv.svg', text: 'Python packages and scripts' },
  { name: 'Ruff', logo: '/logos/ruff.svg', text: 'Lint and formatting' },
  { name: 'ngrok', logo: '/logos/ngrok.svg', text: 'A public address for the laptop server during early tests; the live server now runs on Render' },
];

function SectionHead({ id, title, text }: { id?: string; title: string; text?: string }) {
  return (
    <div id={id} className="scroll-mt-8">
      <h2 className="font-display text-3xl font-semibold tracking-tight">{title}</h2>
      {text && <p className="mt-2 max-w-2xl text-neutral-600">{text}</p>}
    </div>
  );
}

function SubHead({ title, text }: { title: string; text: string }) {
  return (
    <div>
      <h3 className="font-display text-xl font-semibold tracking-tight">{title}</h3>
      <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-neutral-600">{text}</p>
    </div>
  );
}

export default function HomePage() {
  return (
    <div className="bg-white text-black">
      <main className="mx-auto flex min-h-screen max-w-6xl flex-col gap-20 px-5 py-12 sm:px-8 lg:py-16">
        <nav className="flex items-center justify-between">
          <p className="font-display text-lg font-semibold tracking-tight">Crossline</p>
          <a href={REPO_URL} className="inline-flex items-center gap-1.5 text-sm text-neutral-600 hover:text-black">
            <Code2 className="size-4" aria-hidden="true" />
            Code on GitHub
          </a>
        </nav>

        {/* The promise on the left, a real call on the right. */}
        <section className="-mt-6 grid items-center gap-12 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
          <div>
            <h1 className="font-display text-5xl leading-[1.05] font-semibold tracking-tight sm:text-6xl">
              The caller speaks their language. The agent hears English.
            </h1>
            <p className="mt-6 max-w-md text-lg leading-relaxed text-neutral-600">
              When a Bolna AI voice agent hands a call to a person, Crossline joins the phone line and translates both
              ways, one sentence at a time.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <a
                href="#design"
                className="inline-flex items-center gap-2 rounded-xl bg-brand px-6 py-3 text-base font-semibold text-white transition-colors hover:bg-brand-dark"
              >
                See how it is built
              </a>
              <a
                href={REPO_URL}
                className="inline-flex items-center gap-2 rounded-xl border border-neutral-200 px-6 py-3 text-base font-medium text-black transition-colors hover:border-brand"
              >
                <Code2 className="size-4" aria-hidden="true" />
                Read the code
              </a>
            </div>
            <p className="mt-6 text-sm text-neutral-600">Ten Indian languages and English, on Sarvam AI speech models and Twilio phone lines.</p>
          </div>
          <CallReplay />
        </section>

        {/* The honest breakdown first: most of the wait is people. */}
        <section>
          <SectionHead
            id="wait"
            title="Where the wait goes"
            text={`On a two-person call (call 14) the caller waited ${ROUND_TRIP.totalLow} to ${ROUND_TRIP.totalHigh} s for each answer. About ${ROUND_TRIP.machine} s of that was Crossline and the phone network, both directions. The other ${ROUND_TRIP.peopleLow} to ${ROUND_TRIP.peopleHigh} s was two people listening, thinking and speaking, which no translator can remove.`}
          />
          <div className="mt-6 flex h-9 w-full overflow-hidden rounded-lg text-xs font-medium text-white" role="img" aria-label={`About ${ROUND_TRIP.machine} seconds machine and network, ${ROUND_TRIP.peopleLow} to ${ROUND_TRIP.peopleHigh} seconds people`}>
            <span className="flex items-center bg-brand px-3" style={{ width: `${(ROUND_TRIP.machine / 10.5) * 100}%` }}>Crossline ~{ROUND_TRIP.machine} s</span>
            <span className="flex flex-1 items-center bg-neutral-400 px-3">People {ROUND_TRIP.peopleLow} to {ROUND_TRIP.peopleHigh} s</span>
          </div>
          <div className="mt-8 overflow-x-auto">
            <table className="w-full min-w-[640px] border-collapse text-sm">
              <thead>
                <tr className="border-b border-neutral-300 text-left text-xs text-neutral-500">
                  <th className="py-2 pr-4 font-medium">Path</th>
                  <th className="py-2 pr-4 text-right font-medium">p50</th>
                  <th className="py-2 pr-4 text-right font-medium">p90</th>
                  <th className="py-2 font-medium">How it was measured</th>
                </tr>
              </thead>
              <tbody>
                {LATENCY.map((l) => (
                  <tr key={l.what} className="border-b border-neutral-100 align-top">
                    <td className="py-2.5 pr-4 font-medium">{l.what}</td>
                    <td className="py-2.5 pr-4 text-right whitespace-nowrap tabular-nums">{l.p50}</td>
                    <td className="py-2.5 pr-4 text-right whitespace-nowrap tabular-nums">{l.p90}</td>
                    <td className="py-2.5 text-neutral-600">{l.basis}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-4 max-w-2xl text-xs text-neutral-600">
            Runs so far have only a handful of turns, so the p90 column shows the slowest turn rather than a true 90th percentile.
            Cached and uncached replies are kept apart on purpose.
          </p>
        </section>

        {/* The numbers, one column per direction of the call. */}
        <section>
          <SectionHead title="Two directions, measured on calls" text="Caller to agent runs from the caller going quiet to the agent hearing English. Agent to caller now runs from the agent's first word, because replies are translated clause by clause while the agent is still talking." />
          <div className="mt-8 grid gap-10 md:grid-cols-2">
            {DIRECTIONS.map((d) => (
              <div key={d.title} className={`border-t-2 pt-5 ${d.tone}`}>
                <h3 className="text-lg font-semibold">{d.title}</h3>
                <p className="mt-1 text-sm text-neutral-600">{d.note}</p>
                <dl className="mt-5 divide-y divide-neutral-200">
                  {d.stats.map((s) => (
                    <div key={s.label} className="flex items-baseline justify-between gap-4 py-3">
                      <div>
                        <dt className="text-sm font-medium">{s.label}</dt>
                        <dd className="text-xs text-neutral-600">{s.detail}</dd>
                      </div>
                      <p className="font-display text-2xl font-semibold whitespace-nowrap">{s.value}</p>
                    </div>
                  ))}
                </dl>
              </div>
            ))}
          </div>
          <p className="mt-6 max-w-2xl text-xs text-neutral-600">
            Caller-to-agent is from real phone calls. Agent-to-caller is from a robot call (two simulated phones, real Sarvam
            models) and adds about 0.45 s of network on a real call; it has not yet been measured on a recorded two-person
            call. A Bolna transfer reached Crossline {PROJECT.handoffSeconds} s after
            Bolna sent its summary (call 6).
          </p>
        </section>

        <section className="flex flex-col gap-6">
          <SectionHead
            title="Ten Indian languages, one English agent"
            text="Crossline starts in the language of Bolna's summary, which Bolna writes in the caller's language, and switches if the caller starts speaking another. Short words like “OK” never switch it. The agent always hears English."
          />
          <ul className="flex flex-wrap gap-2">
            {LANGUAGES.map((l) => (
              <li key={l.name} className="flex items-baseline gap-2 rounded-full border border-neutral-200 px-4 py-2">
                <span className="font-semibold">{l.native}</span>
                <span className="text-sm text-neutral-600">{l.name}</span>
                {l.tested && <span className="text-xs font-medium text-good">tested</span>}
              </li>
            ))}
          </ul>
          <p className="max-w-2xl text-xs text-neutral-600">
            &ldquo;Tested&rdquo; languages have run through a full robot call with the real Sarvam models. The others use the
            same models and their own voices, but have not been on a call yet.
          </p>
        </section>

        <section>
          <SectionHead title="How it works" />
          <ol className="mt-8 grid gap-8 md:grid-cols-3">
            {STEPS.map((step, i) => (
              <li key={step.title} className="border-t border-neutral-200 pt-5">
                <div className="flex items-center gap-3">
                  <span className="flex size-10 items-center justify-center rounded-xl bg-brand/10 text-brand">
                    <step.icon className="size-5" aria-hidden="true" />
                  </span>
                  <p className="font-display text-sm font-semibold text-brand">Step {i + 1}</p>
                </div>
                <p className="mt-2 text-lg font-semibold">{step.title}</p>
                <p className="mt-2 text-sm leading-relaxed text-neutral-600">{step.text}</p>
              </li>
            ))}
          </ol>
        </section>

        {/* The low-level design. */}
        <section className="flex flex-col gap-12">
          <SectionHead
            id="design"
            title="How it is built"
            text="The low-level design: who talks to whom during a hand-off, every module the audio passes through, and the timing of one sentence."
          />

          <div className="flex flex-col gap-5">
            <SubHead
              title="The whole system"
              text="The numbers are the steps of a hand-off. Blue is the caller's words becoming English, orange is the agent's English going back."
            />
            <a href="/architecture.svg" className="block overflow-x-auto rounded-2xl border border-neutral-200 bg-[#121212]">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src="/architecture.svg"
                alt="Crossline architecture: the caller, Bolna, Twilio, the Crossline server, Sarvam AI and the support agent, with the seven steps of a hand-off."
                className="w-full min-w-[900px]"
              />
            </a>
            <p className="text-xs text-neutral-500">
              Open the image for full size, or see{' '}
              <a href="/architecture-detailed.svg" className="underline hover:text-black">
                every part inside Crossline
              </a>
              .
            </p>
          </div>

          <div className="flex flex-col gap-5">
            <SubHead
              title="The hand-off, message by message"
              text="From the caller asking for a person to the two of them talking. Crossline places the agent's call itself, so the caller never waits in silence."
            />
            <div className="rounded-2xl border border-neutral-200 p-4 sm:p-6">
              <HandoffSequence />
            </div>
          </div>

          <div className="flex flex-col gap-5">
            <SubHead
              title="Inside Crossline: the audio path"
              text="Each person's call arrives as its own media stream. The caller's words cross the top row from left to right; the agent's English crosses the bottom row from right to left."
            />
            <AudioPath />
          </div>

          <div className="flex flex-col gap-5">
            <SubHead
              title="One sentence in time"
              text="One turn each way from robot call 2, in ms after the speaker went quiet. Speech-to-text starts 0.2 s into the pause (early start), so on the caller's side it is done before the pause is over."
            />
            <div className="grid gap-10 lg:grid-cols-2">
              <div>
                <p className="mb-3 text-sm font-semibold text-te">Caller to agent: &ldquo;My order number is 567.&rdquo;</p>
                <TurnTimeline direction="teEn" />
              </div>
              <div>
                <p className="mb-3 text-sm font-semibold text-en">Agent to caller: &ldquo;Sorry about that. Can you tell me your order number?&rdquo;</p>
                <TurnTimeline direction="enTe" />
              </div>
            </div>
          </div>
        </section>

        <section className="flex flex-col gap-6">
          <SectionHead title="Faster, call by call" text="The median for every test call that connected, oldest first. Each row names what changed before that call." />
          <div className="flex flex-wrap gap-5 text-xs text-neutral-600">
            <span className="inline-flex items-center gap-2">
              <span className="size-2.5 rounded-full bg-te" /> Caller to agent
            </span>
            <span className="inline-flex items-center gap-2">
              <span className="size-2.5 rounded-full bg-en" /> Agent to caller
            </span>
          </div>
          <SpeedChart />
        </section>

        <section className="flex flex-col gap-6">
          <SectionHead
            title="Numbers come through"
            text="Order numbers, amounts and times matter most on a support call. Each sentence was spoken by a robot voice at phone quality and checked three ways."
          />
          <ul className="grid gap-x-10 sm:grid-cols-2">
            {NUMBERS.map((n) => (
              <li key={n.meaning} className="flex items-baseline gap-3 border-b border-neutral-200 py-3">
                <span className="text-good font-semibold" aria-label="heard right">
                  ✓
                </span>
                <span>
                  <span lang="te" className="block font-script-te">
                    {n.telugu}
                  </span>
                  <span className="text-xs text-neutral-500">{n.meaning}</span>
                </span>
              </li>
            ))}
          </ul>
        </section>

        <section className="flex flex-col gap-6">
          <SectionHead title="Built with" text={`${PROJECT.tests} tests and ${PROJECT.commits} small commits, each checked on GitHub.`} />
          <ul className="grid gap-x-8 gap-y-6 sm:grid-cols-2 lg:grid-cols-3">
            {STACK.map((s) => (
              <li key={s.name} className="flex items-start gap-3">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-xl border border-neutral-200 bg-white">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={s.logo} alt="" className="size-6 object-contain" />
                </span>
                <span>
                  <span className="block font-semibold">{s.name}</span>
                  <span className="text-sm text-neutral-600">{s.text}</span>
                </span>
              </li>
            ))}
          </ul>
        </section>

        <section className="flex flex-col gap-6">
          <SectionHead title="Every test call" text="What changed before each call, and what it showed. Times are medians in ms." />
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] border-collapse text-sm">
              <thead>
                <tr className="border-b border-neutral-300 text-left text-xs text-neutral-500">
                  <th className="py-2 pr-4 font-medium">Call</th>
                  <th className="py-2 pr-4 font-medium">Date</th>
                  <th className="py-2 pr-4 font-medium">What changed</th>
                  <th className="py-2 pr-4 text-right font-medium">Caller to agent</th>
                  <th className="py-2 pr-4 text-right font-medium">Agent to caller</th>
                  <th className="py-2 font-medium">What happened</th>
                </tr>
              </thead>
              <tbody>
                {CALLS.map((c) => (
                  <tr key={c.call} className="border-b border-neutral-100 align-top">
                    <td className="py-2.5 pr-4 font-medium whitespace-nowrap">{c.call}</td>
                    <td className="py-2.5 pr-4 whitespace-nowrap text-neutral-600">{c.date}</td>
                    <td className="py-2.5 pr-4 text-neutral-700">{c.change}</td>
                    <td className="py-2.5 pr-4 text-right tabular-nums">{c.teEn?.toLocaleString('en-IN') ?? '–'}</td>
                    <td className="py-2.5 pr-4 text-right tabular-nums">{c.enTe?.toLocaleString('en-IN') ?? '–'}</td>
                    <td className="py-2.5 text-neutral-600">{c.outcome}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="flex flex-col items-start gap-4 border-t border-neutral-200 pt-12">
          <h2 className="font-display text-3xl font-semibold tracking-tight">Read the code</h2>
          <p className="max-w-xl text-neutral-600">
            Python, {PROJECT.tests} tests, and notes on every real call: what was tried, what broke and what fixed it.
          </p>
          <a href={REPO_URL} className="rounded-xl bg-brand px-8 py-3 text-base font-semibold text-white transition-colors hover:bg-brand-dark">
            Open on GitHub
          </a>
          <p className="mt-6 text-xs text-neutral-500">Crossline by Shaikh Abdul Mujeeb Masi.</p>
        </section>
      </main>
    </div>
  );
}
