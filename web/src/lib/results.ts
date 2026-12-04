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
  { call: 'Call 14', date: '3 Dec', text: 'Recorded both sides: about 3.5 s of each wait is the machine, 6 to 8 s is people.' },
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
export const PROJECT = { tests: 358, commits: 98, codeLines: 3914, testLines: 4304, handoffSeconds: 5.7 };

// Call 14 (3 Dec): Mustafa waited 9.7 to 11.3 s for each answer. Split with the
// agent leg's recording: about 3.5 s was Crossline and the phone network, and
// the other 6 to 8 s was two people listening, thinking and speaking.
export const ROUND_TRIP = {
  totalLow: 9.7,
  totalHigh: 11.3,
  machine: 3.5,
  peopleLow: 6,
  peopleHigh: 8,
};

// Server-side speed, split so nothing is hidden. p90 needs more turns than we
// have, so where a run had only a few turns the slowest turn is shown instead.
export type Latency = { what: string; p50: string; p90: string; basis: string };
export const LATENCY: Latency[] = [
  { what: 'Caller to agent, real phone, network included', p50: '1.36 s', p90: '1.52 s (slowest)', basis: 'Twilio recording, call 12 (5 turns, slowest 1.52 s); call 13: 1.28 to 1.36 s' },
  { what: 'Agent to caller, new path, not cached', p50: '1.89 s', p90: '2.47 s (slowest)', basis: "Robot call, real Sarvam, 3 turns (slowest shown). From the agent's first word, so it overlaps the agent still talking. Add about 0.45 s of network" },
  { what: 'Agent to caller, a stock phrase from the cache', p50: 'about 1 s', p90: 'not enough turns yet', basis: 'One run: "Thank you." played in 0.98 s. Cache hits are reported apart from the rest' },
  { what: 'Agent to caller, before 3 Dec', p50: '1.75 s', p90: '3.94 s (slowest)', basis: 'Call 10, 6 turns, from the agent going quiet; one translate stall' },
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
