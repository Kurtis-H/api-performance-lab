# api-performance-lab

[![CI](https://github.com/Kurtis-H/api-performance-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/Kurtis-H/api-performance-lab/actions/workflows/ci.yml)
[![CodeQL](https://github.com/Kurtis-H/api-performance-lab/actions/workflows/codeql.yml/badge.svg)](https://github.com/Kurtis-H/api-performance-lab/actions/workflows/codeql.yml)

A ticket-booking API with **six classic performance problems you can switch on**, and the API, contract, security, concurrency and load tests that catch each one, with measured before-and-after numbers.

Building it, the load tests also found **three real problems I hadn't planted** (a connection-pool deadlock, a cache that still used the database on every hit, and latency that depended on when autovacuum ran), and Schemathesis found **five contract bugs**. Those are written up in [docs/findings.md](docs/findings.md).

Everything here is free: Python, Postgres, k6, Prometheus, Grafana, Schemathesis and Newman, run on GitHub Actions' free runners.

## What it looks like

These come from a real `docker compose up` with k6 traffic, taken in CI by [`scripts/screenshots.py`](scripts/screenshots.py) ([Screenshots workflow](.github/workflows/screenshots.yml)).

| The N+1 problem in a trace | The same page, fixed |
|---|---|
| ![Jaeger trace of GET /events with the n_plus_one problem on: 22 query spans, one SELECT seats per event, 16 ms](docs/screenshots/trace-events-n-plus-one.png) | ![Jaeger trace of GET /events with every fix on: 2 query spans, 4 ms](docs/screenshots/trace-events-fixed.png) |
| **Grafana dashboard** during a load test | **API docs** (`/docs`), from the OpenAPI spec |
| ![Grafana dashboard: requests per second, p95 latency, SQL queries per request, errors, memory and the debug buffer, per route](docs/screenshots/grafana-dashboard.png) | ![Swagger UI listing the API's endpoints by tag](docs/screenshots/api-docs.png) |

A receipt email, as the API sends it (see [Email receipts](#email-receipts)):

```text
From: Booking <receipts@booking.example>
To: user7@example.test
Subject: Your booking BK-7Q4M-2X9C

Thanks for your order. Your reference is BK-7Q4M-2X9C.

  Seat B-4                                     $45.00
  Seat B-5                                     $45.00
  Parking x 1                                  $15.00
  Discount (WELCOME10)                        -$10.50
  Total paid                                   $94.50

You can cancel for a full refund until Mon 31 May 2027, 19:00 UTC.
Quote your reference if you contact us.
```

## The problems

Measured with k6 against 1,000 events and **1,000,000 seats**, 50 virtual users, unless noted. The race conditions, the audit gap, the mail outage, the two sign-in problems and the migration locks are measured with pytest.

| Problem | Switch on | What it does to the API | Caught by |
|---|---|---|---|
| [N+1 queries](docs/problems/n-plus-one.md) | `n_plus_one` | 22 queries per page instead of 2; `GET /events` p95 58 → 245 ms | query budget (pytest, k6, CI gate) |
| [Missing index](docs/problems/missing-index.md) | `missing_index` | `GET /events` p95 58 → **2,620 ms**; throughput -77% | index check (pytest), latency gate at realistic data size |
| [Memory leak](docs/problems/memory-leak.md) | `memory_leak` | grows 16.4 MB/min against 1.1 MB/min fixed; latency looks normal | soak test growth *rate*, buffer-size metric |
| [No page limit](docs/problems/no-page-limit.md) | `no_page_limit` | seat map p95 41 → 379 ms; slows every endpoint | pytest, Postman (OWASP API4), k6 budgets |
| [Double booking](docs/problems/race-condition.md) | `race` | 40 of 50 buyers get the same seat; normal load tests see **nothing** | 50-buyer contention test (pytest and k6) |
| [Cache stampede](docs/problems/cache-stampede.md) | `cache_stampede` | 310 report recomputes instead of 8; latency looks normal | recompute counter (pytest and k6 flash crowd) |
| [Two holders, one seat](docs/problems/hold-race.md) | `hold_race` | 2 to 11 of 20 buyers hold the same seat | 20-holder contention test, 5 rounds (pytest) |
| [Overselling the last item](docs/problems/oversell.md) | `oversell` | 10 to 15 of 30 buyers get the last shirt; stock still reads 0 | 30-buyer contention test (pytest) |
| [One-use code used many times](docs/problems/promo-race.md) | `promo_race` | a single-use code is used up to 20 times; its counter still reads 1 | 20-buyer contention test (pytest) |
| [Unaudited support lookups](docs/problems/unaudited-lookup.md) | `unaudited_lookup` | support can read any buyer's orders and leave no record; every response still looks right | audit-log test (pytest) |
| [Double refund](docs/problems/double-refund.md) | `double_refund` | 10 cancels at once all succeed: 10 refunds, and 40 shirts back in stock for an order of 4 | 10-cancel contention test (pytest) |
| [Flag only hidden in the website](docs/problems/unenforced-flag.md) | `unenforced_flag` | with the shop flag off, the website hides it but the API still sells products to anyone who calls it | flag-off tests that call the API directly (pytest) |
| [Receipt sent inside the request](docs/problems/receipt-in-request.md) | `receipt_in_request` | with the mail server down, 10 of 10 orders fail with 500 instead of 0; healthy mail hides it | mail-outage test (pytest) |
| [Migrations run on every start](docs/problems/migrations-every-start.md) | `migrations_every_start` | a deploy during a slow query blocks every read of `orders`, `seats` and `users` until it times out (3 s), instead of under 1 s | restart test (pytest) |
| [Sign-in tells who has an account](docs/problems/login-enumeration.md) | `login_enumeration` | a failed sign-in says "No account with that email" or "Wrong password", and an unknown email answers 4x faster; both are still 401 | same-response and timing tests (pytest) |
| [Signing out doesn't end the session](docs/problems/session-survives-logout.md) | `session_survives_logout` | sign-out returns 204 and the app looks signed out, but a copy of the token keeps working for 12 hours | reuse-after-sign-out test (pytest, and k6 for every buyer) |

Thirteen of the sixteen don't show up in a normal load test at all. Each page explains which kind of test does catch it, and why.

## The tests

| Layer | Tool | What it checks |
|---|---|---|
| API | pytest + httpx against a live server | Behavior of every endpoint, including the unhappy paths |
| Security | pytest | OWASP API Top 10: broken object-level auth, auth, mass assignment, rate limits, admin-only functions, bad input |
| Authorization matrix | pytest | Every route, as every role (anonymous, wrong key, wrong token, buyer, another buyer, support, admin), against one written policy. A new route without a rule fails the build. See [docs/authorization.md](docs/authorization.md). |
| Webhooks | pytest | Signed partner webhooks from an outbox: retries, replay protection, and SSRF defences (public addresses only, checked at send time, pinned against DNS rebinding). See [docs/webhooks.md](docs/webhooks.md). |
| Waitlist | pytest | Released seats go to sold-out events' waitlists in order, with offers that expire, fair under concurrent cancellations. See [docs/waitlist.md](docs/waitlist.md). |
| Contract and fuzzing | [Schemathesis](https://schemathesis.readthedocs.io/) | Every response matches the OpenAPI spec, for generated valid *and* invalid requests |
| Sign-in | pytest (`tests/api/test_auth.py`, 41 tests) | Functional, happy path, negative, and security cases for email and password sign-in. See [Sign in](#sign-in) |
| Card checkout | pytest (`tests/api/test_payments.py`), Schemathesis, Postman, k6 | Test cards only; every decline and refusal says why; shipping rules; the card number is never stored or echoed; card testing is cut off. See [Card checkout](#card-checkout) |
| Concurrency | pytest, 50 threads on a barrier | 50 buyers, 1 seat: exactly 1 succeeds |
| Failure handling | pytest, with a locked table and an unreachable database | A lock fails fast with `503`, an outage is `503` with `Retry-After`, `/ready` follows the database. Fault injection against the deployed stack is in [resilience-lab](https://github.com/Kurtis-H/resilience-lab) |
| End to end | Postman collection run by Newman | A tester's walkthrough with 93 assertions, including sign-in and card checkout |
| Consumer contracts | [Pact](https://docs.pact.io/) | Replays the contracts [booking-web](https://github.com/Kurtis-H/booking-web) and [booking-mobile](https://github.com/Kurtis-H/booking-mobile) record, so a change that would break either app fails here first |
| Load | k6 | Smoke, load, stress, spike, soak, race and flash-crowd scenarios. The traffic mix covers all 17 endpoints a buyer or support agent uses (browsing, flags, holds, the shop, quotes, orders, cancels, support lookups, the chatbot), each with a p95 threshold and a query budget |
| Regression gate | `perf/compare.py` | Fails CI if queries per request rise at all, p95 latency more than doubles (judged on endpoints with at least 500 requests in the baseline, where p95 is stable; the rest still have k6's absolute p95 thresholds), or an endpoint under load is missing from the baseline. The baseline is the median of 12 CI runs (`--merge`), since p95 on shared runners varies about 4x between runs; query counts were identical in all 12 |
| Self-check | `scripts/prove_problems.py` | Each problem's test passes when fixed **and fails when the problem is on** |
| Monitoring | Prometheus + Grafana | Dashboard with a panel for each problem; k6 streams its own metrics in |

Every response carries an `X-DB-Queries` header. Query counts don't change with machine speed, so they make a noise-free performance gate. N+1 shows up as a number, not a hunch.

## Run it

Needs Python 3.11+, Postgres 16 and [k6](https://grafana.com/docs/k6/latest/set-up/install-k6/).

```bash
pip install -e ".[dev]"
export DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/booking

pytest                                   # everything except load tests (~15 s)
python scripts/prove_problems.py         # each test catches its problem

EVENTS=1000 SEATS=1000 scripts/serve.sh  # seed 1M seats and start the API
k6 run perf/k6/load.js                   # in another terminal

PERF_BUGS=missing_index scripts/serve.sh # same again with a problem on
k6 run perf/k6/load.js
python -m perf.compare results/load.json --baseline perf/baseline.json
```

Or the whole lab with dashboards, using Docker:

```bash
docker compose up -d                             # API, Postgres, Prometheus, Grafana
docker compose run --rm k6                       # load test, streaming into Prometheus
open http://localhost:3000                       # "Booking API" dashboard
PERF_BUGS=n_plus_one docker compose up -d api    # switch a problem on and watch
```

### Load scenarios

| Script | Shape | Passes when |
|---|---|---|
| `smoke.js` | 1 user, 30 s | Everything works and is inside budget |
| `load.js` | ramp to 50 users, hold 2 min | Per-endpoint p95 and query budgets hold; feeds the CI gate |
| `stress.js` | 50 → 300 users in steps | Errors < 2% and query budgets hold. Latency is reported, not judged: one worker bends at ~240 req/s (p95 ~1 s at 300 users, 0 errors) |
| `spike.js` | 10 → 300 users in 10 s and back | Nothing fails; reads stay under ~1.5 s p95 on one worker |
| `soak.js` | 30 users, 30 min (`SOAK_DURATION`) | Memory grows < 5 MB/min after warm-up |
| `race.js` | 50 users buy one seat at the same instant | Exactly 1 wins |
| `hot_event.js` | 100 users on one event's stats | Report computed once per cache window |
| `checkout.js` | buyers pay by test card at 20/s (half for seats, half for merch shipped to an address), while one buyer card tests at 10/s | Order p95 < 500 ms; every order paid, with only the brand and last four digits shown; the card tester gets at most 5 cards checked and none approved after |
| `login.js` | buyers sign in, use the session and sign out at 20/s, while an attacker guesses one account's password at 20/s | Sign-in p95 < 500 ms; every session works and is dead after sign-out; at most 5 guesses are ever checked and none succeed. On 2 cores, sign-in holds about 40/s before slowing (Argon2 is slow on purpose) |

The traffic mix (`perf/k6/lib/traffic.js`) is 60% browsing, 25% stats on popular events and 15% buying. The seat-map request deliberately leaves `limit` off, like many real front ends do.

## CI

Every push and pull request runs:

* **test (3.11 / 3.12 / 3.13):** ruff, mypy, all pytest suites with 80% coverage required, pip-audit
* **Every problem is real and caught:** `prove_problems.py`
* **Deploys don't take the API down:** squawk on the migrations (and proof it catches a risky one), and the previous version and this one serving the same database
* **Query plans stay fast:** the plan gate, and proof it fails without the seat index
* **Test impact:** on main, builds the map of which tests run which lines; on pull requests, runs first only the tests the diff can affect
* **Consumer contracts (Pact):** checks out the apps' `pacts/`, replays every interaction against the real API, then runs `scripts/prove_contracts.py` once per app: three breaking changes (a renamed field, 400 instead of 409, 403 instead of 404) must fail both contracts, a change to a field no app uses must fail neither, and dropping seat labels from orders must fail booking-web's contract but not booking-mobile's (the mobile app copes without them)
* **Postman collection (Newman)**
* **Load tests and regression gate:** seeds 1,000,000 seats, runs smoke, load, race, flash-crowd, sign-in-under-attack and card-checkout-under-card-testing scenarios, posts the gate table to the job summary, then **switches the missing index on and checks the gate fails**
* **Grafana and Prometheus stack:** starts the Docker stack, checks the API is scraped, the dashboard loads and k6 metrics arrive
* **CodeQL** on the Python, the k6 JavaScript and the workflows; Dependabot for pip, Actions and Docker

## Layout

```
app/            FastAPI app, models, cache, rate limiters, key hashing, seed data
  main.py       create_app: what the routes share, and the request middleware
  routes/       one module per area: events, orders, holds, the shop, sign-in, flags,
                support, ops. Search app/ for settings.has( to see each problem next to its fix
  api_common.py response shapes, metrics, and helpers the routes share
  context.py    what create_app hands each area's routes
  mail.py       receipt and cancellation emails, and the outbox sender
  tracing.py    OpenTelemetry spans for requests and SQL
  flags.py      feature flags and their per-buyer rollout
  payments.py   the fake card processor: test cards only, nothing kept but brand and last four
  rules.py      business rules shared by the API and the mail sender
tests/api/      live-server tests: functional, security, pentest fixes, concurrency, failure
                handling, OpenAPI contract, consumer contracts (Pact), problems, email,
                tracing, feature flags, card checkout
tests/unit/     config, cache, rate limiter, regression gate, flag rollout buckets, card rules,
                test impact selection
perf/k6/        k6 scenarios and the shared traffic mix
perf/compare.py the regression gate; perf/baseline.json is its baseline
deploy/         migrations.sql (generated, for squawk) and the accepted squawk findings
perf/plans.py   the query plan gate; perf/plans.json is its baseline
scripts/        prove_problems.py and prove_contracts.py (each check must fail when it should),
                serve.sh for running the API locally, screenshots.py for the pictures above,
                impact.py and impact_eval.py for test impact analysis, lint_migrations.py
                and rolling_deploy.py for deploys
postman/        Newman collection and environment
monitoring/     Prometheus config, the provisioned Grafana dashboard and its Jaeger data source
docs/           one write-up per problem, plus findings.md, testing-login.md, payments.md and idempotency.md
```

## Venue layouts

An event is either one block of seats at one price (`seats` and `price_cents`, row `S`) or a venue layout: up to 4 `sections` front to back, each a price tier with up to 6 rows of up to 40 seats.

```json
{"name": "Jazz night", "venue": "The Grand", "starts_at": "2027-03-02T02:00:00Z",
 "time_zone": "America/Denver",
 "sections": [{"name": "Orchestra", "rows": 4, "seats_per_row": 20, "price_cents": 9000},
              {"name": "Balcony",   "rows": 3, "seats_per_row": 16, "price_cents": 4500}]}
```

Rows are lettered on across sections (Orchestra A to D, Balcony E to G), skipping I and O, so a label like `E-7` names one seat. Every seat comes back with its `section`, `row` and `number`. The limits are set so that every layout the spec allows fits, which keeps the OpenAPI spec the whole contract: Schemathesis found the first version accepting bodies in the spec that the API then refused. Seats from before layouts are migrated in place at startup, with row and number read back out of their labels.

## Time zones

`starts_at` is an instant, sent in UTC. Shown in the viewer's own zone, a 7 PM show in Utah read as 9 PM to a buyer in New York, with nothing to say which zone it was. Every event now has its venue's `time_zone` (one of the 7 US IANA zones, `America/Denver` unless set), the apps show times in it with the zone named, and the receipt prints its cancellation deadline the same way, such as `Mon 31 May 2027, 1:00 PM MDT` (it said `19:00 UTC`).

`tests/api/test_time_zones.py` checks both sides of each daylight saving change (2:30 AM on 14 March 2027 never happens; 1:30 AM on 7 November happens twice, MDT then MST), that a deadline 24 hours before a Sunday event after the spring change is 6 PM on Saturday rather than 7, and that upgrading keeps every existing event unchanged and gives it the default zone. The column is added with a constant default, which Postgres stores in the catalog without rewriting the table.

## Seat holds

A buyer can hold up to 10 seats for 10 minutes (`HOLD_SECONDS`), so no one else can buy them while they decide:

| Request | What it does |
|---|---|
| `PUT /events/{id}/hold` `{"seat_ids": [...]}` | Hold these seats, replacing any you already hold for the event, and restart the timer |
| `GET /events/{id}/hold` | The seats you hold and when the hold ends (`404` if none) |
| `DELETE /events/{id}/hold` | Let them go. Safe to repeat |

* **Who sees the hold:** held seats are listed with `?status=held` and left out of the available seats and counts, for everyone. The holder buys them with `POST /orders` as usual. Anyone else gets `409` "held by another buyer".
* **Limits:** the per-buyer limit counts what you own plus what you hold.
* **Expiry:** a hold just stops counting once it expires, so there's no clean-up job to fail.
* **Where holds are stored:** in their own small table, not on the seats. Counting available seats stays an index-only scan, which the event list's performance depends on.
* **Cost:** each order makes one extra query (7 to 8) to check holds.

**Checking holds can't be folded into the seat lock.** It's tempting to join the holds into the `SELECT ... FOR UPDATE` that locks the seats and save the query. But under READ COMMITTED, a query that waited for a lock re-checks only the locked rows, so it misses a hold another buyer committed meanwhile. I tried it: with the join, 3 to 5 of 20 buyers holding one seat at the same instant all "won", and `test_twenty_buyers_hold_one_seat_at_once_exactly_one_gets_it` failed. The check now runs as its own statement after the lock, and a second race test pits a hold against an order 10 times.

## Model-based testing

Hypothesis plays two buyers through random sequences of holds, releases, orders and cancels, and after every step checks the API against a simple model: no seat sold twice, sold seats match live orders, stock never negative, totals and refunds add up. To prove it can fail, a second test plants four logic bugs in the running API, one at a time, and the model catches all four. A failure shrinks to its shortest steps to reproduce, such as "buyer 0 holds seat 1, then buyer 1 buys it". See [docs/model-based-testing.md](docs/model-based-testing.md).

## Deploys without downtime

The API migrates its schema on start, and a restart used to run every migration again: harmless changes, but each `ALTER TABLE` still took an exclusive lock. With a slow query running, a deploy queued every request on `orders`, `seats` and `users` behind it; a test reproduces that. Now each migration runs once and is recorded, new ones give up after 2 seconds instead of queueing, and the seat index is built `CONCURRENTLY`. [squawk](https://squawkhq.com) lints the migration SQL, and a rolling-deploy check runs the previous version and this one on the same database at once. See [docs/zero-downtime.md](docs/zero-downtime.md).
## Query plan gate

`perf/plans.py` seeds 100,000 seats, captures the SQL the API really runs during nine journeys, runs EXPLAIN on each statement and fails on a sequential scan of a big table or a plan more than twice as costly as the baseline. On its first run it found that the event list scanned every seat in the table to count the 20 events on the page; counting per event with the index took it from 16 ms to 6.5 ms. CI also proves it fails when the seat index is lost. See [docs/query-plans.md](docs/query-plans.md).

## Test impact analysis

`scripts/impact.py` maps every test to the lines of app code it runs (coverage with per-test contexts, so lines the in-process server runs count for the test that sent the request), then picks only the tests a diff can affect. Anything it can't see into, such as `conftest.py`, dependencies or a module-level change, selects every test. To check it, `scripts/impact_eval.py` planted 15 random bugs: the selection caught all 15, in 95 seconds against 1,118 for the full suite. It also found three planted bugs the full pytest suite missed: two were real test gaps, now closed, and one is caught by CI's `prove_problems.py` instead. On main CI builds the map; on pull requests it runs the impacted tests first. See [docs/test-impact.md](docs/test-impact.md).

## No secrets in logs, traces or errors

`tests/api/test_no_pii.py` runs a whole session through the API (a card checkout approved, declined and malformed in each field, a password sign-up and wrong logins, bad keys, support and admin lookups) with every logger at DEBUG and spans recorded in memory, then searches every log record, span attribute and event, and error body for the card number, its middle digits, the CVC, the password, the email, the street, and every API key used. The last four digits are allowed. Removing the handler that strips sent values from 422 answers makes it fail.

## DAST: OWASP ZAP

`.github/workflows/dast.yml` runs ZAP's API scan against the running API on every pull request and weekly: it reads the OpenAPI spec, calls every operation (with a buyer's key, so authenticated routes are covered) and runs ZAP's passive and active rules. Any alert not triaged in [`.zap/rules.tsv`](.zap/rules.tsv) fails the build. The first scan found responses without `X-Content-Type-Options: nosniff` or `Cross-Origin-Resource-Policy`; every response now has both (`tests/api/test_security_headers.py`). Its "PII disclosure" alert was the public test card numbers in the API's own docs, and is triaged with that reason.

## Backward compatibility

Phones keep old versions of the mobile apps, so the API may add but never take away. Every pull request exports its OpenAPI spec and its base's (`scripts/export_openapi.py`, no server or database needed) and [oasdiff](https://github.com/oasdiff/oasdiff) fails the build on a removed endpoint, field or enum value, a field made required, or a changed type. The Pact contracts check the narrower set of fields the apps actually use. See [docs/compatibility.md](docs/compatibility.md).

## Mutation testing

[mutmut](https://github.com/boxed/mutmut) changes the card checks, order references and email code one small edit at a time and runs their tests against each change; a change no test notices is a gap. A weekly and per-PR workflow fails below a 95% score (482 of 499 killed; the rest can't change behavior, such as an email header in another case). The first run found that a card's `repr` could show 12 digits of the number and still pass its test, and that the email sender's loop could be broken three ways unnoticed. See [docs/mutation-testing.md](docs/mutation-testing.md).

## Shop and promo codes

Besides seats, the API sells add-ons for an event (parking, drink vouchers, a program) and merch (a T-shirt, a poster, a tote bag), with optional limited stock and a per-order maximum. One order can have seats, products or both, and one promo code.

| Request | What it does |
|---|---|
| `GET /events/{id}/products` | An event's add-ons, with how many are left |
| `GET /products` | Merch, 50 at a time (`?limit=` up to 100). A `Link: <...>; rel="next"` header points to the next page; both apps follow it |
| `POST /quote` | What a basket costs with a promo code applied, without buying it |
| `POST /orders` `{"seat_ids": [...], "products": [{"product_id": 7, "quantity": 2}], "promo_code": "WELCOME10"}` | Buy it. The order shows seats, products, the discount and the code |
| `POST /admin/products`, `POST /admin/promo-codes` | Add products and codes (admins only) |

The rules, each with a test:

* **Merch is paged by id, not offset.** The list keeps its old shape, so older clients still work, and the `Link` header gives the next page. Paging by id means merch added mid-way through is never skipped or repeated, and the server reads one row ahead, so there's no empty last page. The contract fuzzer found that a cursor past the 32-bit id column caused a 500 error, so it's now bounded.
* **Prices come from the server.** An order that sends its own `price_cents` is refused (422), along with zero or negative quantities.
* **Add-ons need a ticket.** Parking for an event needs a seat at that event, in the same order or one you've already bought.
* **Stock can't be oversold.** Product rows are locked before stock is checked, and 30 buyers racing for the last shirt get exactly one shirt.
* **Promo codes.** A code takes a percentage or a fixed amount off, on seats, products or everything. It can have a minimum order, an expiry and a use limit. Codes are case-insensitive.
  * A percentage is rounded down to the cent, so 10% of $33.33 is $3.33, never more than promised.
  * A fixed amount never takes off more than what it applies to.
  * A use limit holds under a race: 20 buyers with a single-use code get exactly one discount.
* **Quotes don't drift from orders.** A quote prices the basket with the same code as the order, and a test places the order and checks the totals match.
* **A failed order takes nothing.** Stock, seats and promo uses only change if the whole order succeeds.

Demo codes in the seed data: `WELCOME10` (10% off everything), `SEATS20` (20% off seats), `SHOP5` ($5 off add-ons and merch over $20) and `EXPIRED`.

**The fakes price like the API.** Both apps' component tests run against fake backends, and a fake that prices a promo code differently would let a wrong total pass. [contracts/pricing-cases.json](contracts/pricing-cases.json) holds 13 cases on the seeded codes (rounding, case, scope, the minimum at and one cent under, a fixed amount larger than what it applies to, expired and unknown codes). `tests/unit/test_pricing_cases.py` checks the API against them, and [booking-web](https://github.com/Kurtis-H/booking-web) and [booking-mobile](https://github.com/Kurtis-H/booking-mobile) check their fakes against a copy that their CI keeps identical to this one. On the first run the web fake failed two cases (it had no `SEATS20`) and the mobile fake six (it counted the minimum on products only, ignored what a code applies to, and could take off more than the products cost).

An order of seats alone costs no extra queries: the product and promo lookups only run when an order has them. Rows are locked in one order everywhere (seats, the buyer, products, then the promo code), so orders and holds can't deadlock.

**The fuzzer found two crashes on the first run.** Product and event ids are 32-bit in Postgres, but the request schema allowed up to 2^53, so a large id made the database fail (500) instead of answering 404. Schemathesis generated exactly that id within seconds.

## Cancel and refund

A buyer can cancel an order for a full refund until 24 hours before its earliest event. An order of merch only has no deadline. Each order shows its deadline as `cancel_by`, and its `status`, `cancelled_at` and `refund_cents`.

| Request | What it does |
|---|---|
| `POST /orders/{id}/cancel` | Cancel your own order |
| `POST /support/orders/{reference}/cancel` `{"reason": "..."}` | Support cancels for a buyer, with a reason kept in the audit log. Support may cancel after the deadline, as a goodwill exception |

The rules, each with a test:

* **Everything comes back.** The seats go back on sale, products back in stock (unlimited stock stays unlimited), and a promo code's use is given back, so a single-use code can be used again.
* **Once.** A second cancel answers 409. Ten cancels at the same instant give one refund: the order row is locked first, and stock and promo counts change with one `UPDATE ... SET stock = stock + n` each, never read-then-write.
* **Cancelled orders stop counting.** They no longer count toward the 10-seat limit, and their seats no longer let a buyer buy parking or drinks for that event.
* **Add-ons can't be stranded.** If a buyer's only seats at an event are in the order being cancelled, but their parking for it is in another order, the cancel is refused with the other order's reference: "Cancel that order first."
* **No deadlocks.** Cancelling locks rows in the same order as buying (the order, then seats, products and the promo code).
* **Support cancels are audited, refused ones too.** A refused cancel is recorded with the reason and why it was refused. Reasons must be plain text: the fuzzer found that a NUL byte in a reason made the audit insert fail with a 500.

Showing the deadline costs no extra queries. The queries that load an order's seats and products join their events, and placing an order gets the start times from the query that locks the seats (`FOR UPDATE OF seats`, so the events aren't locked). A first version made one more query per order, and the k6 query budget for `POST /orders` failed it in CI. The one case that still needs its own query is an order of add-ons for an event where the buyer's seats are in an earlier order.

## Card checkout

Orders can be paid by card, with a shipping address for merch, through a fake card processor that only takes **test cards** such as 4242 4242 4242 4242. All of it is in **[docs/payments.md](docs/payments.md)**: the test cards, the rules, and how each is tested.

* **Only test cards.** Any other number is refused before the processor is called, so a real card is never charged.
* **Nothing kept but the brand and last four.** The number, expiry and security code are never stored, logged or repeated back, not even in a 422. FastAPI's default 422 repeats the invalid value, so this API's handler drops it for every field, passwords included.
* **A refused card changes nothing.** A declined card, or the processor failing (502), places no order: the seats stay for sale and no stock is taken.
* **Card testing is cut off.** After 5 refused cards, every card a buyer tries is refused with 429 for a while, including a good one, so a list of stolen numbers can't be checked. The k6 checkout test found a race in the first version, 8 cards checked against a limit of 5, because attempts in flight all passed the check before any refusal was counted. Each attempt now holds a token from the start ([details](docs/payments.md#a-race-the-load-test-found)).
* **A retry never buys twice.** Send an `Idempotency-Key` with an order and a retry with the same key returns the first order instead of charging again; four identical requests at once place one order ([docs/idempotency.md](docs/idempotency.md)).
* **Rolled out behind a flag.** `card_checkout` makes a card part of every order, so unlike the other flags it starts off. An admin turns it on once the clients send cards.

## Support console

Support staff help buyers with their orders. They have a role of their own, separate from admins, and every lookup they make is recorded.

| Request | What it does |
|---|---|
| `GET /support/orders/{reference}` | Any buyer's order, by the reference on their receipt, with who the buyer is |
| `GET /support/buyers/{id}` | A buyer's 20 most recent orders and the seats they hold right now |
| `GET /admin/support-audit?actor_id=` | Every lookup: who, what, when, and whether it was found (admins only) |

* **References, not ids.** Every order gets a reference such as `BK-7Q4M-2X9C`. It's random, so one reference doesn't lead to the next, and it leaves out 0, 1, I, L and O, which are easy to misread. Support can type it in any case, with or without spaces and dashes.
* **Least privilege.** Support can use these two lookups and nothing else: every `/admin` route answers them 403. Buyers get 403 from the console, even for their own orders. Staff accounts aren't buyers, so looking up a colleague answers 404.
* **No lookup without a record.** The audit row is written and committed before any data is returned, so if it can't be written the lookup fails. Misses are recorded too, because a run of misses is what guessing looks like. Odd input is stored safely: a NUL byte would otherwise make Postgres refuse the row.
* **Support can't read their own trail.** Only admins read the audit log, so it can't be checked or worked around by the people it records.

The seed data has a support account, `key-support`. Existing databases are migrated in place: older orders get references in the same format.

## Support chatbot

`POST /chat` answers a signed-in buyer's questions from the help center and their own orders. It assumes the model can be tricked, so the safety rules are in code: the model only ever sees the caller's own orders, and every reply is checked before it's sent for the system prompt, another buyer's order reference, emails, card numbers, and numbers or promises the help center doesn't contain. The tests prove it with a **hostile model** that obeys every instruction: each attack gets nothing out. It runs on deterministic rules by default, or on a free local model through Ollama (`CHAT_MODEL=ollama:llama3.1`). A quality eval checks the answers are right, not just safe: 32 questions on a tuning set and 16 held out, graded as correct, wrong, refused or made up. Search fixes took the tuning set from 24 to 32 of 32, but the held-out set scored 9 of 16, which shows how far keyword rules generalize. Details, the eval sets and the limits: **[docs/chatbot.md](docs/chatbot.md)**.

## Sign in

Buyers and support staff sign in with an email and a password:

```bash
curl -s localhost:8000/auth/login -H 'Content-Type: application/json' \
  -d '{"email": "user1@example.test", "password": "booking-demo-password"}'
# {"token": "...", "expires_at": "...", "user": {"id": 1, ...}}
curl -s localhost:8000/orders -H "Authorization: Bearer $TOKEN"
```

Every seeded account uses `booking-demo-password`; support is `support@example.test`. API keys (`X-API-Key`) still work, for test tools and scripts.

| Endpoint | Does |
|---|---|
| `POST /auth/signup` | Starts a sign-up (`202`, the same answer whether or not the email has an account). A new address is emailed a confirmation link; one with an account gets a note saying so. `400` with the reason if the password breaks a rule |
| `POST /auth/signup/confirm` | Finishes a sign-up with the emailed token: makes the account and signs you in (`201`). The token works once, for 24 hours (`SIGNUP_LINK_HOURS`); `400` otherwise |
| `POST /auth/login` | Starts a 12-hour session. Wrong email or wrong password: the same `401` |
| `GET /auth/me` | Who is signed in |
| `POST /auth/logout` | Ends the session on the server (`204`); the token stops working at once |
| `POST /auth/password` | Changes the password (needs the current one) and ends every other session |

**[How I'd test a login](docs/testing-login.md)**: the answer to the most common QA interview question, with every case linked to its test here, in the apps and in the pentest.

How it's built, and the test for each choice:

| Choice | Why | Tested by |
|---|---|---|
| Argon2id, 19 MiB, 2 passes (OWASP's minimum); rehashed at sign-in when the cost goes up | A stolen database is slow to crack | `test_only_hashes_are_stored`, `test_an_old_cheaper_hash_is_upgraded_at_sign_in` |
| 12 to 128 characters, not a common password, not your email; spaces and any characters count (NIST 800-63B: length over composition rules) | Length is what makes a password strong | `test_weak_passwords_are_refused_with_the_reason`, `test_length_limits_are_inclusive`, `test_passwords_keep_spaces_and_any_characters` |
| One message for a wrong email or password, and a dummy hash check for unknown emails | No list of who has an account, by message or by timing | [login_enumeration](docs/problems/login-enumeration.md) |
| 5 wrong passwords per account and address, then one more every 3 minutes (`429` with `Retry-After`, even for the right password); unknown emails count too. Counted per account *and* address, so the guesser is locked out, not the owner | Brute force on one account, without letting anyone lock an owner out (pentest BP-12) | `test_too_many_wrong_passwords_lock_that_account_for_a_while`, `test_an_attacker_cant_lock_the_owner_out`, `login.js` under load |
| 100 wrong passwords per account per hour, from all addresses together | Guessing spread over many addresses | `test_guessing_spread_over_many_addresses_is_still_stopped` |
| 30 failures per address per minute | Password spraying: one guess at many accounts | `test_one_address_trying_many_accounts_is_throttled` |
| 20 sign-ups per address per hour (a password the rules refuse doesn't count; a taken email does) | Keeps sign-up from flooding inboxes with confirmation emails | `test_one_address_can_only_make_so_many_accounts` |
| Random 32-byte token; only its SHA-256 is stored; checked against the server on every request; ended sessions deleted at the user's next sign-in | A database leak doesn't hand out sessions; sign-out really ends them | [session_survives_logout](docs/problems/session-survives-logout.md), `test_a_session_ends_when_it_expires` |
| A bearer token, not a cookie | No cross-site request forgery to defend against | |
| `Cache-Control: no-store` on every sign-in and signed-in response | A shared computer's cache doesn't keep tokens or account pages | `test_nothing_about_a_session_is_cached` |
| Emails compared without case or surrounding spaces; control characters refused | `A@B.test` is `a@b.test`; a NUL byte used to crash Postgres with a `500` (found by the contract fuzzing) | `test_email_ignores_case_and_spaces`, `test_control_characters_in_an_email_are_rejected_not_a_crash` |

## Security

A penetration test of this API and booking-web is written up in [booking-pentest](https://github.com/Kurtis-H/booking-pentest), and these fixes came out of it:

| Finding | Fix | Setting |
|---|---|---|
| One account could buy every seat of an event (BP-02) | A buyer may hold at most 10 seats per event, across orders. The buyer's row is locked during the check, so parallel orders can't slip past it. This adds 2 queries to `POST /orders` (5 to 7; seat holds later added one more, to 8) | `MAX_SEATS_PER_BUYER` (0 turns it off) |
| Failed sign-ins were never throttled (BP-03) | After 30 wrong keys in a minute from one address, every key from it gets `429` with `Retry-After`. It's checked before the lookup, so a right guess can't be told apart while blocked | `AUTH_FAILURES_PER_MINUTE` (0 turns it off) |
| Keys were stored in plain text (BP-06) | Only SHA-256 hashes are stored. An existing database is migrated in place at startup | |
| Authenticated responses could be cached (BP-08) | `Cache-Control: no-store` on every response to a request with a key | |
| Seat holds could be renewed forever (BP-09) | However often a buyer renews, their holds on one event end 20 minutes after their first hold. Then holding seats for that event is refused (`409` with `Retry-After`) for a 10-minute cooling-off, though they can still buy. Releasing doesn't reset the clock | `HOLD_MAX_SECONDS`, `HOLD_COOLDOWN_SECONDS` (0 turns it off) |
| Promo codes could be guessed without limit (BP-10) | After 5 refused codes (unknown, expired or used up) in 10 minutes, every code from that buyer gets `429` with `Retry-After`. It's checked before the lookup, so a right guess can't be told apart while blocked. Codes that work don't count | `PROMO_FAILURES_PER_WINDOW`, `PROMO_FAILURE_WINDOW_SECONDS` |

Accepted for the lab, with the reasons in the report: no limit on anonymous reads (BP-04, which the load tests need), and the public `/metrics` and `X-DB-Queries` (BP-05, which the performance gates read). Predictable seed keys (BP-01) are fixed: the seed issues random keys unless a test asks for the demo keys by name.

## Email receipts

Each paid order gets a receipt by email, and each cancelled order a cancellation email with its refund. Set `SMTP_HOST` (and `SMTP_PORT`, default 25) to turn email on; seeded buyers have addresses like `user7@example.test`.

Email never holds up an order. The order row is the outbox: it records which emails are still owed, and a background sender delivers them every `MAIL_INTERVAL_SECONDS` (2), so a mail server that's down only delays receipts. See [Receipt sent inside the request](docs/problems/receipt-in-request.md) for what happens otherwise.

The rules, each tested against a real SMTP server (aiosmtpd) in the test process:

* **One receipt per order**, with the reference, each seat and product, any discount, the total and the cancel deadline.
* **None for an order that failed.** The sender only sees committed orders.
* **Once, with two senders running.** Each claims rows with `FOR UPDATE SKIP LOCKED`.
* **Orders go through while mail is down**, and the receipt arrives once when it's back.
* **A buyer with no address** leaves the outbox without an email, rather than being retried forever.
* **Turning email on doesn't email the past.** The migration marks existing orders as already sent.

The receipt test found a bug before merge: the cancel deadline was printed in the database's time zone with "UTC" after it, so a buyer was told 13:00 UTC for a deadline of 19:00 UTC. Times are now converted to UTC first.

`emails_sent_total{kind}` and `email_failures_total` are on `/metrics`.

## Feature flags

Three features can be turned off or rolled out to a share of buyers: `shop` (buying products), `promo_codes` and `card_checkout` (paying by card; see [Card checkout](#card-checkout)). The first two start on, and card checkout starts off. The flags are defined in code ([app/flags.py](app/flags.py)); admins change them but can't invent new ones.

| Request | What it does |
|---|---|
| `GET /flags` | Which features are on for you. Send your key for your own answer; without one, a feature counts as on only at 100% |
| `GET /admin/flags` | Each flag's state and rollout |
| `PUT /admin/flags/{name}` `{"enabled": true, "rollout_percent": 20}` | Turn a flag on or off, or roll it out |

The rules, each with a test:

* **Sticky rollout.** A buyer's bucket is a hash of the flag's name and their id, so their answer never flips, in any API process. Raising the percent only adds buyers, and each flag picks its own buyers.
* **The API enforces flags**, not just the website. With the shop off for a buyer, an order or quote with products is refused 403, in memory before any query. See [Flag only hidden in the website](docs/problems/unenforced-flag.md).
* **Every change is on record.** A change and its audit row commit together, in the same log as support lookups (`GET /admin/support-audit`): who, which flag, and what it changed from and to. Found missing in pentest round 3 ([BP-11](https://github.com/Kurtis-H/booking-pentest/blob/main/REPORT.md)).
* **Free to check.** Flags are kept in memory and re-read every `FLAGS_REFRESH_SECONDS` (5). A change applies at once in the process that made it, and within the refresh in the others (tested with two apps).

## Tracing

Set `OTEL_EXPORTER_OTLP_ENDPOINT` (the compose stack points it at Jaeger) and each request becomes a trace: a span for the request, named by route (`GET /orders/{order_id}`), with a child span for every SQL query. Open Jaeger at http://localhost:16686, or the Jaeger data source in Grafana. Every response then carries `X-Trace-Id`, so a slow request found in a k6 run or a bug report can be looked up directly. A caller's W3C `traceparent` header is continued, so a trace started elsewhere runs on through the API.

The N+1 problem is easy to see in a trace: `GET /events` shows 2 query spans when fixed, and a ladder of 22 identical `SELECT seats` spans with `n_plus_one` on. A test (`catches_n_plus_one`) reads the spans and fails on the ladder.

Traces are often kept longer and shown to more people than the database, so they hold less, and a test checks each rule:

* **No SQL values.** Statements are recorded with their placeholders (`%(hash)s`), never the values: those include API key hashes and buyers' details.
* **No headers or bodies.** No API key or buyer input; only the method, the route template (not the ids in the path) and the status.
* **A bad `traceparent` is ignored**, starting a new trace rather than failing the request.

Tracing is off when the endpoint isn't set, and costs nothing then. On, it added 0.3 to 0.8 ms at the median to a `GET /events` of 5.5 ms (500 requests, in process). CI starts the stack and checks that Jaeger receives a trace of a request with its queries.

## Resilience

[resilience-lab](https://github.com/Kurtis-H/resilience-lab) runs this API with its database failing on purpose (with Toxiproxy), and these fixes came out of it:

| Finding | Fix | Setting |
|---|---|---|
| A locked table stalled requests until the lock was released (RL-01) | Every connection gets `lock_timeout` and `statement_timeout`, set by Postgres at connect time, so they cost no queries. A request that hits one gets `503` in seconds, and its thread and connection are free again | `DB_LOCK_TIMEOUT_MS` (3000), `DB_STATEMENT_TIMEOUT_MS` (10000), `DB_CONNECT_TIMEOUT_S` (5) |
| A database outage returned a bare 500 (RL-02) | Database connection errors and timeouts are answered `503` with `Retry-After: 5`, in the usual JSON error format, and counted in `db_unavailable_total`. For `POST /orders`, the message says to check your orders first, since the failure may have come after the order was saved | |
| Nothing reported a database outage (RL-03) | `GET /ready` checks the database and answers `503` when it can't reach it. `/health` stays liveness only: the process is up | |

## Notes

* `python -m app.seed` issues random API keys and writes them to an owner-only `seed-keys.json`. The predictable demo keys (`key-admin`, `key-user-1` ...) are issued only with `--demo-keys`, which the test suites and `scripts/serve.sh` ask for. Only the keys' hashes are stored either way.
* The payment provider and the heavy reporting query are stand-ins (`PAYMENT_DELAY_MS`, `STATS_DELAY_MS`) so the timing problems behave the way they do in real systems.
* Single-flight caching is per process. With several workers you'd want it in a shared cache (Redis, for example).
