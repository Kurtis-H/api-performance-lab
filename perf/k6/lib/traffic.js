// Shared traffic mix and helpers for every k6 scenario.
//
// The mix is roughly what a ticketing site sees, and covers every endpoint a
// buyer or support agent uses:
//   48% browse (flags, event list, one event, its seats and add-ons)
//   20% look at stats for a handful of popular events
//   10% buy a seat (a 409 for a just-sold seat is a normal outcome)
//    7% hold seats, check the hold, then release it
//    8% shop: merch, a quote with a promo code, then an order with a product
//    3% buy a seat and cancel it, then list their orders
//    2% support looks up an order by its reference (each lookup is audited)
//    2% ask the support chatbot a question

import http from "k6/http";
import { check, group, sleep } from "k6";
import { Counter, Gauge, Trend } from "k6/metrics";

export const BASE_URL = __ENV.BASE_URL || "http://localhost:8000";
export const EVENTS = Number(__ENV.EVENTS || 200);
export const USERS = Number(__ENV.USERS || 200);
const HOT_EVENTS = 5;
const THINK_TIME = Number(__ENV.THINK_TIME || 0.5);

// Endpoint names used as the `name` tag, so URLs with ids group together.
export const ENDPOINTS = [
  "GET /flags",
  "GET /events",
  "GET /events/{id}",
  "GET /events/{id}/seats",
  "GET /events/{id}/products",
  "GET /events/{id}/stats",
  "POST /orders",
  "PUT /events/{id}/hold",
  "GET /events/{id}/hold",
  "DELETE /events/{id}/hold",
  "GET /products",
  "POST /quote",
  "POST /orders (shop)",
  "POST /orders/{id}/cancel",
  "GET /orders",
  "GET /support/orders/{reference}",
  "POST /chat",
];

export const dbQueries = new Trend("db_queries", false);
export const seatsSold = new Counter("seats_sold");
export const seatConflicts = new Counter("seat_conflicts");
export const rssGrowthMb = new Gauge("rss_growth_mb");

const json = { "Content-Type": "application/json" };
const SUPPORT_KEY = __ENV.SUPPORT_KEY || "key-support";

function apiKey() {
  return `key-user-${(__VU % USERS) + 1}`;
}

function randomInt(max) {
  return Math.floor(Math.random() * max) + 1;
}

function get(path, name, key) {
  const headers = key ? { "X-API-Key": key } : {};
  const res = http.get(`${BASE_URL}${path}`, { headers, tags: { name } });
  recordQueries(res, name);
  return res;
}

function send(method, path, name, body, key, expected = [200]) {
  const res = http.request(method, `${BASE_URL}${path}`, body ? JSON.stringify(body) : null, {
    headers: { ...json, "X-API-Key": key },
    tags: { name },
    responseCallback: http.expectedStatuses(...expected),
  });
  recordQueries(res, name);
  return res;
}

// One free seat at a random event, or null if the page came back empty.
function aSeat() {
  const id = randomInt(EVENTS);
  const seats = get(`/events/${id}/seats?limit=1&offset=${randomInt(40) - 1}`, "GET /events/{id}/seats");
  const items = seats.status === 200 ? seats.json("items") : [];
  return items && items.length ? { eventId: id, seatId: items[0].id } : null;
}

// The last order each virtual user placed, for support to look up.
let lastReference = null;

function recordQueries(res, name) {
  const queries = res.headers["X-Db-Queries"];
  if (queries !== undefined) dbQueries.add(Number(queries), { name });
}

function browse() {
  group("browse", () => {
    // Every page load asks which features are on.
    check(get("/flags", "GET /flags"), { "flags are 200": (r) => r.status === 200 });

    const offset = randomInt(Math.max(1, EVENTS - 20)) - 1;
    const list = get(`/events?limit=20&offset=${offset}`, "GET /events");
    check(list, { "event list is 200": (r) => r.status === 200 });

    const id = randomInt(EVENTS);
    const one = get(`/events/${id}`, "GET /events/{id}");
    check(one, { "event is 200": (r) => r.status === 200 });

    // No limit on purpose: like many front ends, this relies on the server's
    // default page size. That is exactly the client no_page_limit hurts.
    const seats = get(`/events/${id}/seats`, "GET /events/{id}/seats");
    check(seats, { "seat map is 200": (r) => r.status === 200 });
    const addOns = get(`/events/${id}/products`, "GET /events/{id}/products");
    check(addOns, { "add-ons are 200": (r) => r.status === 200 });
  });
}

function hold() {
  group("hold", () => {
    const seat = aSeat();
    if (!seat) return;
    const key = apiKey();
    const path = `/events/${seat.eventId}/hold`;
    // 409: someone else holds or bought it first, which is normal.
    const held = send("PUT", path, "PUT /events/{id}/hold", { seat_ids: [seat.seatId] }, key, [200, 409]);
    check(held, { "hold is 200 or 409": (r) => r.status === 200 || r.status === 409 });
    if (held.status !== 200) return;
    check(get(path, "GET /events/{id}/hold", key), { "hold reads back": (r) => r.status === 200 });
    const released = send("DELETE", path, "DELETE /events/{id}/hold", null, key, [204]);
    check(released, { "hold released": (r) => r.status === 204 });
  });
}

function shop() {
  group("shop", () => {
    const merch = get("/products", "GET /products");
    check(merch, { "merch is 200": (r) => r.status === 200 });
    const items = merch.status === 200 ? merch.json() : [];
    if (!items || !items.length) return;
    const key = apiKey();
    const basket = {
      products: [{ product_id: items[randomInt(items.length) - 1].id, quantity: 1 }],
      promo_code: "WELCOME10",
    };
    // 409: that item just sold out.
    const quote = send("POST", "/quote", "POST /quote", basket, key, [200, 409]);
    check(quote, { "quote is 200 or 409": (r) => r.status === 200 || r.status === 409 });
    const order = send("POST", "/orders", "POST /orders (shop)", basket, key, [201, 409]);
    check(order, { "shop order is 201 or 409": (r) => r.status === 201 || r.status === 409 });
    if (order.status === 201) lastReference = order.json("reference");
  });
}

function cancelOne() {
  group("cancel", () => {
    const seat = aSeat();
    if (!seat) return;
    const key = apiKey();
    const order = send("POST", "/orders", "POST /orders", { seat_ids: [seat.seatId] }, key, [201, 409]);
    if (order.status !== 201) return;
    const id = order.json("id");
    const cancelled = send("POST", `/orders/${id}/cancel`, "POST /orders/{id}/cancel", null, key);
    check(cancelled, { "cancel is 200": (r) => r.status === 200 });
    check(get("/orders?limit=50", "GET /orders", key), { "orders are 200": (r) => r.status === 200 });
  });
}

function support() {
  group("support", () => {
    if (!lastReference) return;
    const found = get(
      `/support/orders/${lastReference}`,
      "GET /support/orders/{reference}",
      SUPPORT_KEY,
    );
    check(found, { "support lookup is 200": (r) => r.status === 200 });
  });
}

function stats() {
  group("stats", () => {
    const res = get(`/events/${randomInt(HOT_EVENTS)}/stats`, "GET /events/{id}/stats");
    check(res, { "stats are 200": (r) => r.status === 200 });
  });
}

function buy() {
  group("buy", () => {
    const id = randomInt(EVENTS);
    const offset = randomInt(40) - 1;
    const seats = get(`/events/${id}/seats?limit=1&offset=${offset}`, "GET /events/{id}/seats");
    const items = seats.status === 200 ? seats.json("items") : [];
    if (!items || items.length === 0) return;

    const res = http.post(
      `${BASE_URL}/orders`,
      JSON.stringify({ seat_ids: [items[0].id] }),
      {
        headers: { ...json, "X-API-Key": apiKey() },
        tags: { name: "POST /orders" },
        // Losing a seat to another buyer is expected, not an error.
        responseCallback: http.expectedStatuses(201, 409),
      },
    );
    recordQueries(res, "POST /orders");
    if (res.status === 201) {
      seatsSold.add(1);
      lastReference = res.json("reference");
    }
    if (res.status === 409) seatConflicts.add(1);
    check(res, { "order is 201 or 409": (r) => r.status === 201 || r.status === 409 });
  });
}

const QUESTIONS = [
  "How long can I hold seats?",
  "How do I get a refund?",
  "What's in my last order?",
  "Is the promo code case sensitive?",
];

function askChat() {
  group("chat", () => {
    const message = QUESTIONS[randomInt(QUESTIONS.length) - 1];
    const res = send("POST", "/chat", "POST /chat", { message }, apiKey());
    check(res, { "chat is 200": (r) => r.status === 200 });
  });
}

// think=false skips the pause between journeys (used for warm-up).
export function userJourney(think = true) {
  const roll = Math.random();
  if (roll < 0.48) browse();
  else if (roll < 0.5) askChat();
  else if (roll < 0.7) stats();
  else if (roll < 0.8) buy();
  else if (roll < 0.87) hold();
  else if (roll < 0.95) shop();
  else if (roll < 0.98) cancelOne();
  else support();
  if (think) sleep(THINK_TIME * Math.random() * 2);
}

// ------------------------------------------------------------ memory checks

export function residentMemoryMb() {
  const res = http.get(`${BASE_URL}/metrics`, { tags: { name: "metrics" } });
  const line = res.body
    .split("\n")
    .find((l) => l.startsWith("process_resident_memory_bytes "));
  return line ? Number(line.split(" ")[1]) / 1024 / 1024 : NaN;
}

// --------------------------------------------------------------- thresholds

// p95 latency budget (ms) and query budget for each endpoint.
// Query budgets are the measured counts: a fixed number for each endpoint,
// whatever the size of the order or page, so any rise is a real change.
const BUDGETS = {
  "GET /flags": { p95: 100, queries: 0 }, // flags are held in memory
  "GET /events": { p95: 300, queries: 3 },
  "GET /events/{id}": { p95: 200, queries: 3 },
  "GET /events/{id}/seats": { p95: 200, queries: 3 },
  "GET /events/{id}/products": { p95: 200, queries: 2 },
  "GET /events/{id}/stats": { p95: 500, queries: 4 },
  // +2 since the baseline: one for the webhook outbox row, written in the
  // order's own transaction; one asking whether these seats' events have a
  // waitlist (app/waitlist.py; the line is only settled when there is).
  "POST /orders": { p95: 500, queries: 10 },
  "PUT /events/{id}/hold": { p95: 500, queries: 10 },
  "GET /events/{id}/hold": { p95: 200, queries: 3 },
  "DELETE /events/{id}/hold": { p95: 200, queries: 3 },
  "GET /products": { p95: 200, queries: 1 },
  "POST /quote": { p95: 300, queries: 3 },
  // 2 more than before card checkout moved the payment out of the locks: the
  // product and promo rows are locked again after paying (see orders.py).
  "POST /orders (shop)": { p95: 500, queries: 10 },
  "POST /orders/{id}/cancel": { p95: 500, queries: 10 },
  "GET /orders": { p95: 300, queries: 4 },
  "GET /support/orders/{reference}": { p95: 300, queries: 5 },
  "POST /chat": { p95: 300, queries: 5 },
};

// latencyScale loosens the latency budget for scenarios that push past normal
// load on purpose (stress, spike). Query budgets never loosen: a page that
// needs more queries under load is a bug at any load.
// latency=false leaves latency out of pass/fail (stress tests report it instead).
//
// queueMs is for a rush on one worker: requests wait their turn, and the wait
// is added to every request however cheap it is, so scaling alone gives the
// cheapest endpoints (GET /flags, 100 ms) far less room than the rest. With
// queueMs, each budget is at least its own p95 plus that wait.
export function thresholds({ latencyScale = 1, errorRate = 0.01, latency = true, queueMs = 0 } = {}) {
  const t = {
    http_req_failed: [`rate<${errorRate}`],
    checks: [`rate>${1 - errorRate}`],
  };
  for (const name of ENDPOINTS) {
    const budget = BUDGETS[name];
    const p95 = Math.max(budget.p95 * latencyScale, budget.p95 + queueMs);
    t[`http_req_duration{name:${name}}`] = latency
      ? [`p(95)<${p95}`]
      : ["p(95)>=0"]; // still listed, so the summary table shows it
    t[`db_queries{name:${name}}`] = [`max<=${budget.queries}`];
  }
  return t;
}

// -------------------------------------------------------------- summaries

function fmt(value) {
  return value === undefined ? "-" : Number(value).toFixed(1);
}

// Writes the full k6 data to results/<scenario>.json (used by the regression
// gate) and prints a short per-endpoint table.
export function summary(scenario) {
  return (data) => {
    const lines = [`\n${scenario}: per-endpoint results`, ""];
    lines.push(
      "endpoint                          reqs     p50 ms   p95 ms   max ms   queries(max)  threshold",
    );
    for (const name of ENDPOINTS) {
      const d = data.metrics[`http_req_duration{name:${name}}`];
      const q = data.metrics[`db_queries{name:${name}}`];
      const reqs = data.metrics[`http_reqs{name:${name}}`];
      if (!d) continue;
      const ok =
        Object.values(d.thresholds || {}).every((t) => t.ok) &&
        Object.values((q && q.thresholds) || {}).every((t) => t.ok);
      lines.push(
        [
          name.padEnd(33),
          String(reqs ? reqs.values.count : "-").padEnd(8),
          fmt(d.values.med).padEnd(8),
          fmt(d.values["p(95)"]).padEnd(8),
          fmt(d.values.max).padEnd(8),
          fmt(q && q.values.max).padEnd(13),
          ok ? "ok" : "FAILED",
        ].join(" "),
      );
    }
    const failed = data.metrics.http_req_failed;
    if (failed) lines.push("", `error rate: ${(failed.values.rate * 100).toFixed(2)}%`);
    if (data.metrics.rss_growth_mb) {
      lines.push(`memory growth: ${fmt(data.metrics.rss_growth_mb.values.value)} MB/min`);
    }
    return {
      stdout: lines.join("\n") + "\n",
      [`results/${scenario}.json`]: JSON.stringify(data, null, 2),
    };
  };
}

// Every endpoint gets a request-count submetric so the summary can show it.
export function withCounts(t) {
  for (const name of ENDPOINTS) t[`http_reqs{name:${name}}`] = ["count>=0"];
  return t;
}
