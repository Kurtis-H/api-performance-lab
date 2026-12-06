# Mutation testing

Coverage says a line ran; it doesn't say a test would notice if the line were
wrong. Mutation testing checks that: [mutmut](https://github.com/boxed/mutmut)
makes one small change at a time (a `>` to `>=`, a string emptied, a call
dropped) and runs the tests against each. A test failing "kills" the mutant; a
mutant every test passes is a gap.

## What runs

| Code | Tests |
| --- | --- |
| `app/payments.py` (card checks, the fake processor) | `tests/unit/`, `tests/api/test_payments.py` |
| `app/reference.py` (order references) | `tests/unit/` |
| `app/mail.py` (receipts, sign-up emails, the sender loop) | `tests/unit/`, `tests/api/test_email.py`, `tests/api/test_signup.py` |

Configured in `pyproject.toml` (`[tool.mutmut]`). The workflow
`.github/workflows/mutation.yml` runs weekly, on demand, and on pull requests
that touch this code or its tests, and fails below a **95%** score
(`scripts/mutation_score.py`). 499 mutants take about 5 minutes.

    mutmut run
    python scripts/mutation_score.py --floor 95
    mutmut show <name>        # the change a survivor made

## What it found

The first run (Dec 5, 2026): 393 of 398 tested mutants killed, and 101 with no
test configured (the sign-up emails). Adding `test_signup.py` and four new tests
brought it to 482 killed of 499.

* **A card's `repr` could show 12 digits.** Changing `number[-4:]` to
  `number[+4:]` made `Card(****424242424242)`, and the test passed: it checked
  that the whole number and `****4242` didn't and did appear. The test now
  requires exactly `Card(****4242)` and no run of 5 or more digits.
* **The email sender's loop was untested.** Its condition could be inverted
  three ways without a failure: a full batch not followed straight away by the
  next, a short batch polled instead of waiting, `stop()` not ending a drain.
  `tests/unit/test_mail_sender.py` drives the loop with a stand-in outbox.
* **A failed send was logged without its traceback**, or could be, unnoticed.
  The test now checks the exception is attached.
* **The sender thread had to be a daemon** so it never keeps the API from
  exiting; nothing checked.

## Survivors that can't matter

Equivalent mutants: the change can't alter what the code does. The 95% floor
allows for them.

* Email header names in another case (`subject`, `SUBJECT`): headers are
  case-insensitive.
* SQL keywords in lower case.
* `d >= 9` for `d > 9` in the Luhn check: a doubled digit is even, so it's never 9.
* A thread name, a metric label, or a sentence's capitalization in an email,
  where no test reads the exact text.
