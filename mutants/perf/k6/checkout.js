// Card checkout under load, with card testing going on at the same time.
//
// Card checkout adds a call to the payment processor (a fake one here, with
// PAYMENT_DELAY_MS standing in for its round trip) to every order. This test
// answers three questions:
//   1. Capacity: can buyers pay by card at a busy-day rate inside the budget,
//      for tickets and for merch shipped to an address?
//   2. Correctness under load: does every order come back paid, with only the
//      card's brand and last four digits, and never the number?
//   3. Card testing: while that happens, one buyer tries card after card, as a
//      fraudster checking a list of stolen numbers would. After the allowed
//      refusals every card is refused, a good one too, so the list can't be
//      checked, and real buyers aren't slowed down.
//
// Card checkout is off on a fresh API: setup() turns it on, teardown() off.
// Only test cards are used. Run the API with RATE_LIMIT_PER_MINUTE=0, since
// k6 sends everything from one address.
import http from "k6/http";
import { check } from "k6";
import exec from "k6/execution";
import { Counter } from "k6/metrics";
import { BASE_URL } from "./lib/traffic.js";

const USERS = Number(__ENV.USERS || 200);
const RATE = Number(__ENV.RATE || 10); // orders per second
const DURATION = __ENV.DURATION || "40s";
const P95_MS = Number(__ENV.CHECKOUT_P95_MS || 800);
const REFUSALS_ALLOWED = Number(__ENV.CARD_FAILURES_PER_WINDOW || 5);
const ADMIN = { "X-API-Key": __ENV.ADMIN_KEY || "key-admin", "Content-Type": "application/json" };
// The last seeded buyer tests cards; the others are real buyers.
const CARD_TESTER = `key-user-${USERS}`;

const VISA = { number: "4242 4242 4242 4242", exp_month: 12, exp_year: 2034, cvc: "123" };
const DECLINED = { ...VISA, number: "4000 0000 0000 0002" };
const ADDRESS = {
  name: "Load Test",
  line1: "1 Main St",
  city: "Eagle Mountain",
  state: "UT",
  postal_code: "84005",
};

const cardsChecked = new Counter("cards_checked");
const cardsRefused = new Counter("cards_refused");
const cardsApproved = new Counter("cards_approved_for_tester");

export const options = {
  scenarios: {
    buyers: {
      executor: "constant-arrival-rate",
      exec: "buyer",
      rate: RATE,
      timeUnit: "1s",
      duration: DURATION,
      preAllocatedVUs: 20,
      maxVUs: 80,
    },
    card_tester: {
      executor: "constant-arrival-rate",
      exec: "cardTester",
      rate: 10,
      timeUnit: "1s",
      duration: DURATION,
      preAllocatedVUs: 5,
      maxVUs: 20,
    },
  },
  thresholds: {
    "http_req_duration{name:POST /orders (card),scenario:buyers}": [`p(95)<${P95_MS}`],
    "http_req_failed{scenario:buyers}": ["rate<0.01"],
    "checks{scenario:buyers}": ["rate>0.99"],
    "http_reqs{name:POST /orders (card),scenario:buyers}": ["count>0"],
    cards_checked: [`count<=${REFUSALS_ALLOWED}`],
    cards_refused: ["count>0"],
    cards_approved_for_tester: ["count==0"],
  },
};

function admin(method, path, body) {
  const res = http.request(method, `${BASE_URL}${path}`, body ? JSON.stringify(body) : null, {
    headers: ADMIN,
  });
  if (res.status >= 300) throw new Error(`${method} ${path}: ${res.status} ${res.body}`);
  return res;
}

export function setup() {
  admin("PUT", "/admin/flags/card_checkout", { enabled: true, rollout_percent: 100 });
  const event = admin("POST", "/admin/events", {
    name: "Checkout load test",
    venue: "Main hall",
    starts_at: "2027-09-01T19:00:00+00:00",
    seats: 1000,
    price_cents: 2500,
  }).json();
  const merch = admin("POST", "/admin/products", {
    name: "Load test poster",
    category: "merch",
    price_cents: 1200,
  }).json();
  // Every seat id, so each order can take one no other order has.
  const seats = [];
  for (let offset = 0; offset < 1000; offset += 100) {
    const page = http.get(`${BASE_URL}/events/${event.id}/seats?limit=100&offset=${offset}`);
    for (const s of page.json("items")) seats.push(s.id);
  }
  return { seats, merch: merch.id };
}

export function teardown() {
  admin("PUT", "/admin/flags/card_checkout", { enabled: false, rollout_percent: 100 });
}

function order(key, body, name, expected) {
  return http.post(`${BASE_URL}/orders`, JSON.stringify(body), {
    headers: { "X-API-Key": key, "Content-Type": "application/json" },
    tags: { name },
    responseCallback: http.expectedStatuses(...expected),
  });
}

// Half the orders are a seat, half are merch shipped to an address.
export function buyer(data) {
  // Spread over the buyers by iteration: no randomness needed (or wanted).
  const i = exec.scenario.iterationInTest;
  const n = (i % (USERS - 1)) + 1;
  const merch = i % 2 === 0;
  const body = merch
    ? { products: [{ product_id: data.merch, quantity: 1 }], payment: VISA, shipping_address: ADDRESS }
    : { seat_ids: [data.seats[Math.floor(i / 2) % data.seats.length]], payment: VISA };
  const res = order(`key-user-${n}`, body, "POST /orders (card)", [201, 409]);
  // 409 only if the run outlasts the seats: each seat is offered once.
  check(res, {
    "paid by card": (r) => r.status === 409 || r.json("payment.last4") === "4242",
    "never shows the card number": (r) => !r.body.includes("4242424242424242"),
    "merch has its address": (r) => r.status === 409 || !merch || r.json("shipping_address.state") === "UT",
  });
}

// Try another card, as a fraudster checking stolen numbers would. From the
// 30th try on, every fifth is a good card: by then the limit is long reached,
// so it must be refused too, without saying whether it would have worked.
export function cardTester(data) {
  const n = exec.scenario.iterationInTest;
  const good = n >= 30 && n % 5 === 0;
  const res = order(
    CARD_TESTER,
    {
      products: [{ product_id: data.merch, quantity: 1 }],
      payment: good ? VISA : DECLINED,
      shipping_address: ADDRESS,
    },
    "POST /orders (card testing)",
    [201, 402, 429],
  );
  if (res.status === 402) cardsChecked.add(1);
  else if (res.status === 429) cardsRefused.add(1);
  else if (res.status === 201 && good) cardsApproved.add(1);
  check(res, {
    "a blocked buyer is told when to come back": (r) =>
      r.status !== 429 || Number(r.headers["Retry-After"]) > 0,
  });
}

function ms(metric, stat) {
  return metric ? metric.values[stat].toFixed(0) : "-";
}

export function handleSummary(data) {
  const m = data.metrics;
  const orders = m["http_req_duration{name:POST /orders (card),scenario:buyers}"];
  const count = (name) => (m[name] ? m[name].values.count : 0);
  const lines = [
    "",
    "checkout: card payments under load, with card testing going on",
    "",
    `card orders:         ${count("http_reqs{name:POST /orders (card),scenario:buyers}")} ` +
      `(p50 ${ms(orders, "med")} ms, p95 ${ms(orders, "p(95)")} ms, budget ${P95_MS} ms)`,
    `buyer checks passed: ${m["checks{scenario:buyers}"] ? (m["checks{scenario:buyers}"].values.rate * 100).toFixed(2) : "-"}%`,
    `card tester:         ${count("cards_checked")} cards checked (allowed ${REFUSALS_ALLOWED}), ` +
      `${count("cards_refused")} refused unchecked, ${count("cards_approved_for_tester")} approved after the limit`,
    "",
  ];
  return {
    "results/checkout.json": JSON.stringify(data, null, 2),
    stdout: lines.join("\n"),
  };
}
