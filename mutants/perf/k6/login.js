// Sign-in under load, with an attack going on at the same time.
//
// Password hashing is slow on purpose (Argon2id), so sign-in is the most
// CPU-hungry thing the API does. This test answers three questions:
//   1. Capacity: can real buyers sign in at a busy-day rate inside the budget?
//   2. Sessions under load: does every new session work, and does signing out
//      end it at once, even when many sessions start and end together?
//   3. Brute force: while that happens, one account is guessed at as fast as
//      the attacker can go. After the allowed failures the account is locked,
//      so only that many guesses are ever checked, and real buyers aren't
//      slowed down or locked out.
//
// Run the API with AUTH_FAILURES_PER_MINUTE=0. k6 sends everything from one
// address, so the per-address limit (30 failures a minute across accounts)
// would otherwise lock out the buyers too. The attacker is then stopped by the
// lock per account and address. (The per-address limit, and the ceiling per
// account across addresses, have their own tests in tests/api/test_auth.py.)
import http from "k6/http";
import { check } from "k6";
import { Counter } from "k6/metrics";
import { BASE_URL } from "./lib/traffic.js";

const USERS = Number(__ENV.USERS || 200);
const PASSWORD = __ENV.DEMO_PASSWORD || "booking-demo-password";
const RATE = Number(__ENV.RATE || 10); // sign-ins per second
const DURATION = __ENV.DURATION || "40s";
const P95_MS = Number(__ENV.LOGIN_P95_MS || 1000);
// The account under attack is the last seeded buyer; real buyers are the rest.
const TARGET = `user${USERS}@example.test`;
const FAILURES_ALLOWED = Number(__ENV.LOGIN_FAILURES_PER_WINDOW || 5);

const guessesChecked = new Counter("guesses_checked");
const guessesRefused = new Counter("guesses_refused");
const guessesRight = new Counter("guesses_right");

const json = { "Content-Type": "application/json" };

export const options = {
  scenarios: {
    buyers: {
      executor: "constant-arrival-rate",
      exec: "buyer",
      rate: RATE,
      timeUnit: "1s",
      duration: DURATION,
      preAllocatedVUs: 20,
      maxVUs: 60,
    },
    attacker: {
      executor: "constant-arrival-rate",
      exec: "attacker",
      rate: 20,
      timeUnit: "1s",
      duration: DURATION,
      preAllocatedVUs: 5,
      maxVUs: 20,
    },
  },
  thresholds: {
    // Capacity: buyers sign in quickly, and nothing fails.
    "http_req_duration{name:POST /auth/login,scenario:buyers}": [`p(95)<${P95_MS}`],
    "http_req_duration{name:GET /auth/me}": ["p(95)<200"],
    "http_req_failed{scenario:buyers}": ["rate<0.01"],
    "checks{scenario:buyers}": ["rate>0.99"],
    // Brute force: only the allowed failures were ever checked, every other
    // guess was refused, and none got in.
    "http_reqs{name:POST /auth/login,scenario:buyers}": ["count>0"],
    guesses_checked: [`count<=${FAILURES_ALLOWED}`],
    guesses_refused: ["count>0"],
    guesses_right: ["count==0"],
  },
};

function post(path, name, body, token, expected) {
  const headers = token ? { ...json, Authorization: `Bearer ${token}` } : json;
  return http.post(`${BASE_URL}${path}`, body ? JSON.stringify(body) : null, {
    headers,
    tags: { name },
    responseCallback: http.expectedStatuses(...expected),
  });
}

// Sign in, use the session, sign out, and check the token is dead.
export function buyer() {
  const n = Math.floor(Math.random() * (USERS - 1)) + 1;
  const login = post(
    "/auth/login",
    "POST /auth/login",
    { email: `user${n}@example.test`, password: PASSWORD },
    null,
    [200],
  );
  if (!check(login, { "buyer signs in": (r) => r.status === 200 })) return;
  const token = login.json("token");
  const auth = { headers: { Authorization: `Bearer ${token}` }, tags: { name: "GET /auth/me" } };
  check(http.get(`${BASE_URL}/auth/me`, auth), {
    "the session works": (r) => r.status === 200 && r.json("email") === `user${n}@example.test`,
  });
  check(post("/auth/logout", "POST /auth/logout", null, token, [204]), {
    "buyer signs out": (r) => r.status === 204,
  });
  const after = http.get(`${BASE_URL}/auth/me`, {
    ...auth,
    tags: { name: "GET /auth/me (signed out)" },
    responseCallback: http.expectedStatuses(401),
  });
  check(after, { "signing out ends the session": (r) => r.status === 401 });
}

// One guess at the target account's password.
export function attacker() {
  const res = post(
    "/auth/login",
    "POST /auth/login (guess)",
    // Each guess only has to differ from the others; nothing here is secret.
    { email: TARGET, password: `guess-${__VU}-${__ITER}` },
    null,
    [401, 429],
  );
  if (res.status === 401) guessesChecked.add(1);
  else if (res.status === 429) guessesRefused.add(1);
  else if (res.status === 200) guessesRight.add(1);
  check(res, {
    "a locked account says when to come back": (r) =>
      r.status !== 429 || Number(r.headers["Retry-After"]) > 0,
  });
}

function ms(metric, stat) {
  return metric ? metric.values[stat].toFixed(0) : "-";
}

export function handleSummary(data) {
  const m = data.metrics;
  const login = m["http_req_duration{name:POST /auth/login,scenario:buyers}"];
  const count = (name) => (m[name] ? m[name].values.count : 0);
  const lines = [
    "",
    "login: sign-in under load, with a brute-force attack on one account",
    "",
    `buyer sign-ins:      ${count("http_reqs{name:POST /auth/login,scenario:buyers}")} ` +
      `(p50 ${ms(login, "med")} ms, p95 ${ms(login, "p(95)")} ms, budget ${P95_MS} ms)`,
    `buyer checks passed: ${m["checks{scenario:buyers}"] ? (m["checks{scenario:buyers}"].values.rate * 100).toFixed(2) : "-"}%`,
    `attacker guesses:    ${count("guesses_checked") + count("guesses_refused") + count("guesses_right")}` +
      ` (checked ${count("guesses_checked")}, allowed ${FAILURES_ALLOWED};` +
      ` refused ${count("guesses_refused")}; right ${count("guesses_right")})`,
    "",
  ];
  return {
    "results/login.json": JSON.stringify(data, null, 2),
    stdout: lines.join("\n"),
  };
}
