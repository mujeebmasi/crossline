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

export type Call = {
  call: string;
  date: string;
  change: string;
  teEn: number | null; // caller's language to English, median ms
  enTe: number | null; // English to the caller's language, median ms
  outcome: string;
};

export const CALLS: Call[] = [
  { call: 'Call 1', date: '30 Nov', change: 'Baseline: speech to text, then translate, then voice', teEn: 2174, enTe: null, outcome: 'Worked; one translate stalled for 2.1 s and Hindi was misread' },
  { call: 'Call 2', date: '30 Nov', change: 'One step: Telugu speech straight to English, language auto-detect', teEn: 1399, enTe: null, outcome: 'Hindi now right; echo cut the voice short' },
  { call: 'Call 3', date: '30 Nov', change: 'Echo guard', teEn: 1607, enTe: null, outcome: 'Every translation heard in full' },
  { call: 'Call 4', date: '1 Dec', change: 'Voice streamed while it is made', teEn: 1236, enTe: null, outcome: 'Smooth audio; the voice starts in about 0.26 s' },
  { call: 'Call 5', date: '1 Dec', change: 'Bolna transfer through Vobiz', teEn: null, enTe: null, outcome: 'Summary arrived; transfer refused ("Invalid number")' },
  { call: 'Call 6', date: '1 Dec', change: 'Bolna agent on Twilio hands the call to Crossline', teEn: 1054, enTe: null, outcome: "Call reached Crossline 5.7 s after Bolna's summary" },
  { call: 'Call 7', date: '1 Dec', change: 'Two-way bridge with the browser console', teEn: 1038, enTe: 1910, outcome: 'Both directions work' },
  { call: 'Call 8', date: '1 Dec', change: 'Two-way bridge', teEn: 1127, enTe: 1946, outcome: 'Works; one person on two devices caused cross-talk' },
  { call: 'Robot 1', date: '2 Dec', change: 'Repeatable robot call with real Sarvam', teEn: 960, enTe: 1658, outcome: 'All right except 567 heard as 562 (a bad robot recording)' },
  { call: 'Robot 2', date: '2 Dec', change: 'Early start after 0.2 s of quiet', teEn: 752, enTe: 1558, outcome: '0.2 to 0.3 s faster on every turn; 567 heard right' },
  { call: 'Robot 3', date: '3 Dec', change: 'A Hindi caller; the summary is in English', teEn: 815, enTe: 1531, outcome: 'Started in Telugu, switched to Hindi after the first sentence; every reply in Hindi' },
  { call: 'Robot 4', date: '3 Dec', change: "A Tamil caller; Bolna's summary in Tamil", teEn: 823, enTe: 1493, outcome: 'Started in Tamil from the summary; every reply in Tamil' },
];

// The robot call with the latest speed work, used for the headline numbers.
export const HEADLINE_CALL = 'Robot 2';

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

// One turn each way from robot call 2 (turns 3 and 2), in ms after the
// speaker went quiet, worked out from the stage timings in the log.
export type Step = { step: string; start: number; end: number; kind: 'wait' | 'work' };

export const TIMELINE: { teEn: Step[]; enTe: Step[] } = {
  teEn: [
    { step: 'Waiting to be sure they finished', start: 0, end: 500, kind: 'wait' },
    { step: 'Speech to English text (Saaras)', start: 180, end: 407, kind: 'work' },
    { step: 'First words of the voice (Bulbul)', start: 500, end: 748, kind: 'work' },
  ],
  enTe: [
    { step: 'Waiting to be sure they finished', start: 0, end: 500, kind: 'wait' },
    { step: 'Speech to text (Saaras)', start: 180, end: 664, kind: 'work' },
    { step: 'English to Telugu (Mayura)', start: 664, end: 1360, kind: 'work' },
    { step: 'First words of the voice (Bulbul)', start: 1360, end: 1555, kind: 'work' },
  ],
};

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

// The repo on 2 Dec.
export const PROJECT = { tests: 215, commits: 69, codeLines: 2598, testLines: 2663, handoffSeconds: 5.7 };

export const REPO_URL = 'https://github.com/mujeebmasi/crossline';
