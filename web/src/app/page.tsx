import { Code2, Headphones, Languages, PhoneForwarded } from 'lucide-react';
import { CallReplay } from '@/components/call-replay';
import { HandoffSequence } from '@/components/handoff-sequence';
import { GAP_READINGS, P50, P90, PercentileChart } from '@/components/percentiles';
import { LANGUAGES, MILESTONES, LATENCY, NUMBERS, PROJECT, REPO_URL, ROUND_TRIP } from '@/lib/results';

// The home page: what Crossline does, how fast, and how it is built, down to
// the modules and messages. Every number comes from src/lib/results.ts.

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

// What's next, in the order it would be done. Mirrors the README's roadmap.
const FUTURE = [
  {
    title: 'Proof the translations are right',
    text: 'An unscripted call, with a native Telugu speaker scoring every line by hand. Then the same for the seven languages that haven’t been on a call yet.',
  },
  {
    title: 'Patience for hesitant callers',
    text: 'Confused callers pause to think mid-sentence. Learn each caller’s pauses and wait longer for someone who keeps resuming, or let a small model judge from the words whether a sentence is finished.',
  },
  {
    title: 'A smarter “one moment”',
    text: 'Say it once per real turn, after the agent has answered, so a caller who stops to think doesn’t hear it twice.',
  },
  {
    title: 'A shorter network path',
    text: 'About 1.3 s of every wait is network: India → a US Twilio number → a Singapore server → back. Measure a Mumbai server with an Indian number (Exotel, Plivo or Vobiz).',
  },
  {
    title: 'Clause by clause for the caller too',
    text: 'The agent’s replies already go clause by clause. Doing it for the caller is harder, because most Indian languages put the verb last, so the meaning arrives at the end.',
  },
  {
    title: 'A live transcript for desktop agents',
    text: 'The English text as a panel inside the tool the agent already uses, Bolna’s console or their CRM, so they can glance back at an order number.',
  },
];

const STACK = [
  { name: 'Bolna', logo: '/logos/bolna.svg', text: 'The AI voice agent that talks first, then sends the summary and transfers the call' },
  { name: 'Twilio', logo: '/logos/twilio.svg', text: 'Phone numbers, both call legs, live call audio and the browser Voice SDK' },
  { name: 'Sarvam AI', logo: '/logos/sarvam.svg', text: 'Saaras hears, Sarvam Translate translates, Bulbul speaks' },
  { name: 'Python', logo: '/logos/python.svg', text: 'The whole server, asyncio throughout' },
  { name: 'FastAPI', logo: '/logos/fastapi.svg', text: 'Webhooks, and the websockets that carry call audio' },
  { name: 'NumPy', logo: '/logos/numpy.svg', text: 'Audio maths: loudness, echo guard, resampling' },
  { name: 'pytest', logo: '/logos/pytest.svg', text: `${PROJECT.tests} tests, all with fake providers, so they cost nothing` },
  { name: 'GitHub Actions', logo: '/logos/githubactions.svg', text: 'Tests and lint on every push' },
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

        {/* The real call, from the caller's side, waits included. */}
        <section>
          <SectionHead
            id="demo"
            title="Watch a real call"
            text="Call 17, from the caller's side: you hear only what Mustafa heard on his phone, his Telugu, the wait, and the Telugu answer. Nothing is cut. While he waits, the screen shows what happens on the agent's side, with Crossline's time for each step from the server log."
          />
          <video
            className="mt-6 w-full rounded-xl border border-neutral-200 bg-neutral-900"
            controls
            preload="none"
            playsInline
            poster="/demo-poster.jpg"
          >
            <source src="/crossline-demo.mp4" type="video/mp4" />
          </video>
          <p className="mt-3 max-w-2xl text-xs text-neutral-600">
            4 December 2026, made-up order details. Two lines show the call script&rsquo;s wording, because
            the server log for that minute wasn&rsquo;t saved.
          </p>
        </section>

        {/* The honest breakdown first: most of the wait is people. */}
        <section>
          <SectionHead
            id="wait"
            title="Where the wait goes"
            text={`On a recorded call between two people (call 17), the caller waited about ${ROUND_TRIP.total} s at his ear for each answer (${ROUND_TRIP.low} to ${ROUND_TRIP.high} s; ${ROUND_TRIP.before} s on call 14). Crossline took ${ROUND_TRIP.machineLow} to ${ROUND_TRIP.machineHigh} s of that and the phone network about ${ROUND_TRIP.network} s. The other ${ROUND_TRIP.people} s or so was two people listening, thinking and speaking, which no translator can remove.`}
          />
          <div
            className="mt-6 flex h-9 w-full overflow-hidden rounded-lg text-xs font-medium text-white"
            role="img"
            aria-label={`About ${ROUND_TRIP.total} seconds: Crossline ${ROUND_TRIP.machineLow} to ${ROUND_TRIP.machineHigh}, network ${ROUND_TRIP.network}, people about ${ROUND_TRIP.people}`}
          >
            <span className="flex items-center bg-brand px-3 whitespace-nowrap" style={{ width: `${(2.1 / ROUND_TRIP.total) * 100}%` }}>
              Crossline {ROUND_TRIP.machineLow}&ndash;{ROUND_TRIP.machineHigh} s
            </span>
            <span className="flex items-center bg-neutral-600 px-3 whitespace-nowrap" style={{ width: `${(ROUND_TRIP.network / ROUND_TRIP.total) * 100}%` }}>
              Network ~{ROUND_TRIP.network} s
            </span>
            <span className="flex flex-1 items-center bg-neutral-400 px-3 whitespace-nowrap">People ~{ROUND_TRIP.people} s</span>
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
            Each run has only a handful of sentences, so the p90 column shows the slowest one rather than a true 90th percentile.
            Cached and live replies are kept apart on purpose. At the caller&rsquo;s ear, add about 0.66 s for the network to
            his handset and back, measured by lining up his own phone recording with Twilio&rsquo;s.
          </p>
        </section>

        {/* For readers who don't know the terms. */}
        <section className="flex flex-col gap-6">
          <SectionHead
            id="p50-p90"
            title="What p50 and p90 mean"
            text="Two numbers that describe a whole call better than one. Take every sentence's wait and sort them from fastest to slowest. p50 is the one in the middle: half the sentences were faster, half slower. It is the usual wait. p90 is the point that 90% of sentences beat: only the slowest 1 in 10 took longer. It is the bad wait."
          />
          <div className="rounded-2xl border border-neutral-200 p-4 sm:p-6">
            <p className="mb-2 text-sm font-semibold">
              Call 10: the agent&rsquo;s six sentences, and how long the caller waited for the Telugu to start
            </p>
            <PercentileChart />
          </div>
          <div className="grid gap-6 md:grid-cols-3">
            <div className="border-t-2 border-black pt-4">
              <p className="font-display text-2xl font-semibold">p50 = {(P50 / 1000).toFixed(2)} s</p>
              <p className="mt-1 text-sm text-neutral-600">&ldquo;Usually the caller waited about 1.75 s.&rdquo; Three sentences were faster, three slower.</p>
            </div>
            <div className="border-t-2 border-red-600 pt-4">
              <p className="font-display text-2xl font-semibold text-red-600">p90 &asymp; {(P90 / 1000).toFixed(2)} s</p>
              <p className="mt-1 text-sm text-neutral-600">
                &ldquo;On a bad sentence the caller waited about 4 s.&rdquo; With only six sentences, this is simply the slowest one.
              </p>
            </div>
            <div className="border-t-2 border-neutral-300 pt-4">
              <p className="font-display text-2xl font-semibold text-neutral-500">average = 2.08 s</p>
              <p className="mt-1 text-sm text-neutral-600">
                Matches none of the six. It makes normal sentences look slow and hides the 4 s stall. That is why it isn&rsquo;t used.
              </p>
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] border-collapse text-sm">
              <thead>
                <tr className="border-b border-neutral-300 text-left text-xs text-neutral-500">
                  <th className="py-2 pr-4 font-medium">p50</th>
                  <th className="py-2 pr-4 font-medium">p90</th>
                  <th className="py-2 font-medium">What it tells you</th>
                </tr>
              </thead>
              <tbody>
                {GAP_READINGS.map((g) => (
                  <tr key={g.meaning} className="border-b border-neutral-100">
                    <td className="py-2.5 pr-4">{g.p50}</td>
                    <td className="py-2.5 pr-4">{g.p90}</td>
                    <td className="py-2.5 text-neutral-700">{g.meaning}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="max-w-2xl text-sm text-neutral-600">
            Call 10 was the middle row: usually 1.75 s, once 3.94 s. The gap pointed at a translation request that sometimes hung
            for 3 s, so Crossline now re-sends a translation that takes longer than 1 s. p50 shows the design is fast enough; p90
            shows where it breaks.
          </p>
          <p className="max-w-2xl text-sm text-neutral-600">
            The latest call, call 17, after that fix: the caller&rsquo;s sentences reached the agent at p50 0.94 s, p90 0.99 s,
            the top row. The agent&rsquo;s live replies reached the caller at p50 1.35 s; the slowest, 2.26 s, was a stall that
            the re-send cut short.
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
            text="The low-level design: the whole system, and who talks to whom during a hand-off."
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
            <p className="text-xs text-neutral-500">Open the image for full size.</p>
          </div>

          <div className="flex flex-col gap-5">
            <SubHead
              title="The hand-off, step by step"
              text="From the caller asking for a person to the two of them talking. Crossline calls the agent the moment the transfer arrives, so the caller only hears a short hold message."
            />
            <div className="rounded-2xl border border-neutral-200 p-4 sm:p-6">
              <HandoffSequence />
            </div>
            <ul className="grid gap-x-10 gap-y-3 text-sm leading-relaxed text-neutral-700 md:grid-cols-2">
              <li>
                <span className="font-semibold text-brand">1&ndash;3</span> The caller asks Bolna&rsquo;s AI for a person. Bolna
                sends Crossline a summary of the call and the caller&rsquo;s number, then transfers the call to Crossline&rsquo;s
                phone number.
              </li>
              <li>
                <span className="font-semibold text-brand">4&ndash;5</span> Twilio tells Crossline a call has arrived. Crossline
                asks for the call&rsquo;s live audio, so every word now passes through it.
              </li>
              <li>
                <span className="font-semibold text-brand">6&ndash;8</span> Crossline rings the English-speaking agent straight
                away. Until they answer, the caller hears &ldquo;please wait&rdquo; in their own language.
              </li>
              <li>
                <span className="font-semibold text-brand">9</span> The agent hears the summary in English, so they know the
                problem before saying a word. Then both talk, each in their own language, with Crossline translating in the middle.
              </li>
            </ul>
          </div>
        </section>

        <section className="flex flex-col gap-6">
          <SectionHead
            title="Numbers come through"
            text="Order numbers, amounts and times matter most on a support call. Each sentence was spoken by a robot voice at phone quality and checked three ways. On call 17, spoken by a real caller, order 567 and 250 rupees came through right too."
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
          <SectionHead title="Built with" text={`${PROJECT.tests} tests, all with fake providers, run on every push.`} />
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
          <SectionHead title="Key test calls" text="Seventeen real phone calls and several robot calls. These are the ones that changed something." />
          <ol className="divide-y divide-neutral-200 border-y border-neutral-200">
            {MILESTONES.map((m) => (
              <li key={m.call} className="grid grid-cols-[5rem_4rem_1fr] gap-4 py-3 text-sm">
                <span className="font-medium">{m.call}</span>
                <span className="text-neutral-500">{m.date}</span>
                <span className="text-neutral-700">{m.text}</span>
              </li>
            ))}
          </ol>
        </section>

        <section className="flex flex-col gap-6">
          <SectionHead
            id="next"
            title="What's next"
            text="The waits are now mostly people, so the next work isn't speed. It's proof that the translations are right on real voices, and patience for callers who need time."
          />
          <ul className="grid gap-x-10 gap-y-6 md:grid-cols-2">
            {FUTURE.map((f, i) => (
              <li key={f.title} className="border-t border-neutral-200 pt-4">
                <p className="font-semibold">
                  <span className="mr-2 text-brand">{i + 1}</span>
                  {f.title}
                </p>
                <p className="mt-1.5 text-sm leading-relaxed text-neutral-600">{f.text}</p>
              </li>
            ))}
          </ul>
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
