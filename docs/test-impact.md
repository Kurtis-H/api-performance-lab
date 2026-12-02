# Test impact analysis

The full suite takes about two and a half minutes. Most changes touch a few lines
that a handful of tests run. `scripts/impact.py` works out which tests those are
and runs only them, and `scripts/impact_eval.py` checks that doing so still
catches real bugs.

## How it picks tests

1. **Build a map** on every push to main. The suite runs once with
   `--cov-context=test`, so coverage records which test ran each line of `app/`.
   The test server runs inside the test process, so lines run while serving a
   request count for the test that sent it. The JUnit report adds how long each
   test takes. The map is about 570 KB and is kept as a CI artifact.

   ```
   pytest -q --cov=app --cov-context=test --junitxml=junit.xml
   python scripts/impact.py map --coverage .coverage --junit junit.xml --out impact-map.json
   ```

2. **Select tests** for a pull request from `git diff` against the commit the map
   was built on:

   * tests that ran a changed or deleted line of app code;
   * for added lines, the tests that ran any line of the function they land in
     (a new line has no coverage of its own yet);
   * every test in a changed test file;
   * **every test** when the change is something the map can't see into: shared
     test setup (`conftest.py`), anything outside `app/` (dependencies, config,
     tooling), a module-level change (imports, constants, a new class), a new
     function no test has run yet, changed lines no test runs, or a map built on
     a different commit from the one being diffed against.

   Each pick comes with its reason, such as
   `app/shop.py: 4 tests ran the changed code`. Documentation-only changes select
   nothing.

   ```
   python scripts/impact.py select --map impact-map.json --base origin/main
   ```

The rule is to over-select rather than miss. When in doubt, it runs everything.

## Does it still catch bugs?

`impact_eval.py` plants one small bug at a time on a line some test runs: a flipped
comparison (`==` to `!=`, `>` to `>=`), `and` to `or`, or a `raise` removed. It
picks them at random with a fixed seed, so the run can be repeated. For each one:

* the full suite runs, stopping at the first failure. If it doesn't fail, the
  mutant is skipped, because no selection could catch it;
* then only the selected tests run.

Results from 15 mutants (`--seed 2026`):

| Mutant | Tests selected | Caught | Full suite to first failure | Selected tests |
|---|---:|:-:|---:|---:|
| `routes/auth.py:264` | 2 | yes | 6.3 s | 2.7 s |
| `api_common.py:462` | 81 | yes | 10.4 s | 3.6 s |
| `api_common.py:371` join `==` to `!=` | 18 | yes | 11.1 s | 4.2 s |
| `config.py:60` | 3 | yes | 153.1 s | 2.7 s |
| `help_center.py:95` `>` to `>=` | 37 | yes | 162.8 s | 31.2 s |
| `routes/orders.py:202` raise removed | 3 | yes | 111.5 s | 26.8 s |
| `config.py:147` raise removed | 1 | yes | 137.7 s | 0.7 s |
| `routes/orders.py:510` `and` to `or` | 24 | yes | 107.9 s | 1.7 s |
| `api_common.py:237` raise removed | 12 | yes | 16.0 s | 5.4 s |
| `chat.py:244` `and` to `or` | 1 | yes | 137.1 s | 0.9 s |
| `routes/auth.py:223` | 2 | yes | 3.5 s | 2.2 s |
| `payments.py:104` | 38 | yes | 109.8 s | 6.4 s |
| `routes/auth.py:272` | 1 | yes | 5.6 s | 2.4 s |
| `shop.py:149` `==` to `!=` | 1 | yes | 136.5 s | 2.5 s |
| `routes/orders.py:201` `!=` to `==` | 123 | yes | 8.3 s | 2.1 s |
| **Total** | median 3 | **15 of 15** | **1,117.6 s** | **95.5 s** |

**The selection caught all 15 bugs the full suite caught, in 91% less time.**
That comparison flatters the full suite: it stopped at the first failure, so it
often ran well under its full 150 seconds. A clean pull request has no first
failure, so there the full suite always pays the whole run.

The biggest selection (123 tests) came from the seat-count check every order goes
through. The two slow selections (27 to 31 seconds) each included a load-style
test that runs for a while on its own.

## What it found besides

Three mutants were skipped because **the full pytest suite didn't catch them
either**. Each one was followed up:

* `flags.py:128`: the flag cache starts a refresh thread when its interval is
  `> 0`. Changed to `>= 0`, a refresh of 0 would reload the flags from the
  database in a tight loop instead of turning refreshing off, and nothing
  noticed. **Closed:** `test_a_refresh_of_zero_loads_the_flags_once_and_never_polls`.
* `api_common.py:431`: a hold counts while `expires_at > now()`. Changed to
  `>=`, a seat stays held for the instant it should come free, and nothing
  noticed. No test through the API can land on that exact instant, so the new
  test checks the rule inside one transaction, where `now()` stands still.
  **Closed:** `test_a_hold_ends_at_its_expiry_instant_not_a_moment_after`.
* `routes/orders.py:266`: the guard that skips the promo-code lock when the
  `promo_race` switch is on. Changed `and` to `or`, the code would lock anyway,
  so the switch would no longer open the race. That isn't a gap: CI's
  `prove_problems.py` turns each switch on and requires its race test to fail,
  and with this mutant the race test passes, so that job fails. The evaluation
  only ran pytest, so it couldn't see it.

Both new tests pass on the real code and fail with their mutant in place.

## Limits

* **Coverage is the whole picture of "affects".** A change that matters without
  running differently (a new migration, a changed SQL index, a timing change)
  isn't seen line by line. Settings and migrations fall back to the full suite
  for this reason.
* **The map ages.** It's built on main's latest commit. If main has moved on
  since, the diff includes main's newer changes too, so the selection only grows.
* **Random and concurrent tests.** A test that only sometimes reaches a line is
  only sometimes in the map. The model-based test uses a fixed seed partly so the
  map stays stable.
* **Main still runs everything.** Selection is for quick feedback on pull
  requests. Every push to main runs the full suite, which is also how the map is
  rebuilt.

## In CI

* `impact-map` (push to main): runs the suite with contexts, builds the map and
  uploads it as the `impact-map` artifact.
* `impacted` (pull requests): downloads main's latest map, selects, runs only
  those tests and writes the selection and its reasons to the job summary. With
  no map yet, it says so in the summary and leaves the pull request to the full
  test jobs.

The full test jobs still run on pull requests and still decide whether it can
merge. `impacted` is there for a fast first answer, and to show the selection and
its time next to the full run.
