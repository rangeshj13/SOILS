// k6 load test for the KisanMitra API.
//
//   k6 run loadtest/kisanmitra.js                              # default: ramp to 50 users
//   k6 run -e BASE_URL=https://api.example.com -e PROFILE=smoke loadtest/kisanmitra.js
//
// Profiles: smoke (2 users, 30s), load (ramp to 50 users, ~4 min), stress (ramp to 150).
// Point it at a backend started with LLM_PROVIDERS=mock to measure our own stack (DB, search,
// cache, SSE) without spending Gemini quota; with a real model the /ask times include the model.
//
// Each virtual user gets its own farmer, because /ask is rate-limited per farmer (20/min).
import http from "k6/http";
import { check, group, sleep } from "k6";
import { Trend, Rate, Counter } from "k6/metrics";

const BASE = __ENV.BASE_URL || "http://localhost:8000";
const PROFILE = __ENV.PROFILE || "load";
const ADMIN_KEY = __ENV.ADMIN_API_KEY || "";

const askDuration = new Trend("ask_full_ms", true);
const askFirstByte = new Trend("ask_first_byte_ms", true);
const askCacheHit = new Rate("ask_cache_hit");
const askDone = new Rate("ask_completed");
const rateLimited = new Counter("rate_limited");

const PROFILES = {
  smoke: { stages: [{ duration: "30s", target: 2 }] },
  load: {
    stages: [
      { duration: "30s", target: 10 },
      { duration: "1m", target: 30 },
      { duration: "1m30s", target: 50 },
      { duration: "30s", target: 0 },
    ],
  },
  stress: {
    stages: [
      { duration: "1m", target: 50 },
      { duration: "2m", target: 150 },
      { duration: "1m", target: 0 },
    ],
  },
};

export const options = {
  scenarios: {
    farmers: { executor: "ramping-vus", startVUs: 1, ...PROFILES[PROFILE], gracefulRampDown: "20s" },
  },
  thresholds: {
    http_req_failed: ["rate<0.01"],
    "http_req_duration{endpoint:read}": ["p(95)<500"],
    "http_req_duration{endpoint:weather}": ["p(95)<800"],
    ask_first_byte_ms: ["p(95)<2500"],
    ask_completed: ["rate>0.99"],
  },
};

// Real questions from the eval set, in all three languages. Repeats are deliberate:
// popular questions should be served from the answer cache.
const QUESTIONS = [
  ["en", "How do I control whitefly on my tomato plants?"],
  ["en", "How to control yellow stem borer in paddy?"],
  ["en", "How to manage pink bollworm in cotton?"],
  ["en", "Red palm weevil in coconut, how to manage?"],
  ["en", "How to manage banana bunchy top virus?"],
  ["en", "How to control leaf miner in groundnut?"],
  ["en", "How to control early shoot borer in sugarcane?"],
  ["en", "How to control thrips in chilli?"],
  ["ta", "தக்காளியில் வெள்ளை ஈ கட்டுப்படுத்துவது எப்படி?"],
  ["ta", "நெல்லில் குலை நோய் வந்தால் என்ன செய்வது?"],
  ["hi", "धान में तना छेदक कीट का नियंत्रण कैसे करें?"],
  ["hi", "कपास में गुलाबी सुंडी का प्रबंधन"],
];

const JSON_HEADERS = { "Content-Type": "application/json" };

function farmerFor(lang) {
  const res = http.post(
    `${BASE}/farmers`,
    JSON.stringify({ name: `Load ${__VU}`, language: lang, district: "Coimbatore", crops: ["Tomato", "Paddy"] }),
    { headers: JSON_HEADERS, tags: { endpoint: "write" } }
  );
  check(res, { "farmer created": (r) => r.status === 201 });
  return res.json("id");
}

let farmers = null; // per VU: { en, ta, hi }

export default function () {
  if (!farmers) farmers = { en: farmerFor("en"), ta: farmerFor("ta"), hi: farmerFor("hi") };

  group("open app", () => {
    const r1 = http.get(`${BASE}/farmers/${farmers.en}`, { tags: { endpoint: "read" } });
    check(r1, { "profile 200": (r) => r.status === 200 });
    const r2 = http.get(`${BASE}/farmers/${farmers.en}/conversations`, { tags: { endpoint: "read" } });
    check(r2, { "conversations 200": (r) => r.status === 200 });
  });

  group("ask", () => {
    const [lang, question] = QUESTIONS[Math.floor(Math.random() * QUESTIONS.length)];
    const res = http.post(
      `${BASE}/ask`,
      JSON.stringify({ farmer_id: farmers[lang], question }),
      { headers: JSON_HEADERS, tags: { endpoint: "ask" }, timeout: "60s" }
    );
    if (res.status === 429) {
      rateLimited.add(1);
      return;
    }
    const done = res.body && res.body.includes('"type": "done"');
    askDone.add(done);
    askDuration.add(res.timings.duration);
    askFirstByte.add(res.timings.waiting);
    askCacheHit.add(done && res.body.includes('"cache_hit": true'));
    check(res, { "ask 200": (r) => r.status === 200, "ask finished": () => done });
  });

  if (Math.random() < 0.3) {
    group("weather", () => {
      const r = http.get(`${BASE}/weather/advice?farmer_id=${farmers.en}`, { tags: { endpoint: "weather" } });
      check(r, { "weather 200 or 503": (x) => x.status === 200 || x.status === 503 });
    });
  }

  sleep(2 + Math.random() * 4); // a farmer reads the answer before asking again
}

export function teardown() {
  if (!ADMIN_KEY) return;
  const m = http.get(`${BASE}/admin/metrics`, { headers: { "X-Admin-Key": ADMIN_KEY } });
  if (m.status === 200) console.log(`server metrics: ${m.body}`);
}
