// Every number on the site, in one place. All of them come from the server's
// own timing logs, written up in the project notes (real-call-results.md).
// "ms" is always: from the speaker going quiet to the first translated audio
// going out on the other line.

export type Turn = {
  speaker: 'caller' | 'agent';
  said: string;
  heard: string;
  ms: number;
};

// Robot call 2 (2 Dec 2026): two simulated phones talking through Crossline
// with the real Sarvam models. Only Twilio is faked.
export const ROBOT_CALL: Turn[] = [
  { speaker: 'caller', said: 'నమస్కారం, నా ఆర్డర్ నాలుగు రోజులుగా రాలేదు.', heard: 'Hello. My order has not arrived for four days.', ms: 752 },
  { speaker: 'agent', said: 'Sorry about that. Can you tell me your order number?', heard: 'అయ్యో! Sorry. మీ order number చెప్పగలరా?', ms: 1558 },
  { speaker: 'caller', said: 'నా ఆర్డర్ నంబర్ ఐదు ఆరు ఏడు.', heard: 'My order number is 567.', ms: 751 },
  { speaker: 'agent', said: 'Thank you. Your order will arrive today by six in the evening.', heard: 'Thank you. మీ order ఈరోజు evening six-కి వస్తుంది.', ms: 1622 },
  { speaker: 'caller', said: 'సరే, చాలా ధన్యవాదాలు.', heard: 'Okay, thank you very much.', ms: 1142 },
  { speaker: 'agent', said: "You're welcome. Have a nice day.", heard: 'మీకు స్వాగతం. Day బాగుండాలని కోరుకుంటున్నాను.', ms: 1248 },
];

// The fixed wait before a turn counts as finished.
export const END_OF_TURN_MS = 500;

// The calls that changed the story, oldest first. Every call is written up in
// the project notes (real-call-results.md).
export const MILESTONES = [
  { call: 'Call 1', date: '30 Nov', text: 'First real call: Telugu to English in 2.17 s, median.' },
  { call: 'Call 4', date: '1 Dec', text: 'One-step speech-to-English, an echo guard and a streamed voice: 1.24 s.' },
  { call: 'Call 6', date: '1 Dec', text: "A real Bolna transfer reached Crossline 5.7 s after Bolna's summary." },
  { call: 'Call 10', date: '3 Dec', text: 'Two people, both directions, on the cloud server.' },
  { call: 'Call 12', date: '3 Dec', text: 'Recorded: 1.36 s of real silence, Telugu to English, network included.' },
  { call: 'Call 14', date: '3 Dec', text: 'Recorded both sides: each answer took 10 to 12 s, two thirds of it people.' },
  { call: 'Call 16', date: '4 Dec', text: 'Sentences split at mid-sentence pauses, and a short "okay" cut replies off. Both fixed that night.' },
  { call: 'Call 17', date: '4 Dec', text: 'A clean call: the caller waited about 8.4 s at his ear per answer, down from 10 to 12 s.' },
];

// Sarvam's ten Indian languages. "tested" ones have run through a robot call.
export const LANGUAGES = [
  { name: 'Hindi', native: 'हिन्दी', tested: true },
  { name: 'Telugu', native: 'తెలుగు', tested: true },
  { name: 'Tamil', native: 'தமிழ்', tested: true },
  { name: 'Kannada', native: 'ಕನ್ನಡ', tested: false },
  { name: 'Malayalam', native: 'മലയാളം', tested: false },
  { name: 'Marathi', native: 'मराठी', tested: false },
  { name: 'Bengali', native: 'বাংলা', tested: false },
  { name: 'Gujarati', native: 'ગુજરાતી', tested: false },
  { name: 'Punjabi', native: 'ਪੰਜਾਬੀ', tested: false },
  { name: 'Odia', native: 'ଓଡ଼ିଆ', tested: false },
];

// scripts/number_check.py, 2 Dec: robot voice, phone quality, three set-ups.
export const NUMBERS = [
  { telugu: 'నా ఆర్డర్ నంబర్ ఐదు ఆరు ఏడు.', meaning: 'order number 5 6 7' },
  { telugu: 'ఆర్డర్ నంబర్ నాలుగు ఎనిమిది తొమ్మిది రెండు.', meaning: 'order number 4 8 9 2' },
  { telugu: 'నా ఫోన్ నంబర్ తొమ్మిది ఎనిమిది నాలుగు ఒకటి సున్నా.', meaning: 'phone 9 8 4 1 0' },
  { telugu: 'నేను రెండు వందల యాభై రూపాయలు కట్టాను.', meaning: 'I paid 250 rupees' },
  { telugu: 'మొత్తం వెయ్యి రెండు వందల రూపాయలు.', meaning: 'total 1,200 rupees' },
  { telugu: 'నాకు పదిహేను కిలోల బియ్యం కావాలి.', meaning: 'I need 15 kg of rice' },
  { telugu: 'ఆర్డర్ మూడు రోజుల క్రితం వచ్చింది.', meaning: 'it came 3 days ago' },
  { telugu: 'సాయంత్రం ఆరున్నరకు డెలివరీ చేయండి.', meaning: 'deliver at 6:30 pm' },
];

// The repo on 4 Dec.
export const PROJECT = { tests: 372, commits: 115, codeLines: 3914, testLines: 4304, handoffSeconds: 5.7 };

// Call 17 (4 Dec): the caller's wait for each answer, at his ear (his own phone
// recording lined up with Twilio's): 7.4 to 9.6 s, median about 8.4 s. Call 14
// was 10 to 12 s. Split with the server log: Crossline about 1.3 s (a cached reply)
// to 2.3 s (a live one), the phone network about 1.3 s (India - Twilio in the US -
// the server in Singapore - back, plus the handset), and about 5 s people.
export const ROUND_TRIP = {
  total: 8.4,
  low: 7.4,
  high: 9.6,
  machineLow: 1.3,
  machineHigh: 2.3,
  network: 1.3,
  people: 5,
  before: '10 to 12',
};

// Server-side speed, split so nothing is hidden. p90 needs more turns than we
// have, so where a run had only a few turns the slowest turn is shown instead.
export type Latency = { what: string; p50: string; p90: string; basis: string };
export const LATENCY: Latency[] = [
  { what: 'Caller to agent (call 17)', p50: '0.94 s', p90: '0.99 s (slowest)', basis: 'Server, from the caller going quiet; 5 sentences' },
  { what: 'Caller to agent, network included (call 12)', p50: '1.36 s', p90: '1.52 s (slowest)', basis: 'Twilio recording, 5 sentences; call 13: 1.28 to 1.36 s' },
  { what: 'Agent to caller, live translation (call 17)', p50: '1.35 s', p90: '2.26 s (slowest)', basis: "Server, from the end of each piece of the agent's reply, translated while they kept talking. The slowest was a Sarvam stall, re-sent after 1 s" },
  { what: 'Agent to caller, stock phrase from the cache (call 17)', p50: '0.32 s', p90: '–', basis: '5 of 12 pieces. They hit the cache because the agent followed a script; free wording hits it less' },
  { what: 'Agent to caller, before 3 Dec (call 10)', p50: '1.75 s', p90: '3.94 s (slowest)', basis: 'Server, from the agent going quiet; one translation stalled' },
];

// Call 10 (3 Dec): the agent's six English sentences and how long the caller
// waited for the Telugu to start (server log, speech end to first audio).
export const CALL10_REPLIES = [
  { said: '"Hello, this is Mujib from QuickKart…"', ms: 1755 },
  { said: '"How can I help you?"', ms: 1641 },
  { said: '"Sorry about that. Your order number?"', ms: 1754 },
  { said: '"Thank you. I can see order 567…"', ms: 1766 },
  { said: '"Your order will arrive today by six…"', ms: 3937 },
  { said: "\"Of course, if it's late, we will refund you.\"", ms: 1607 },
];

export const REPO_URL = 'https://github.com/mujeebmasi/crossline';
