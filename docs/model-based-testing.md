# Model-based testing

**Test:** [`tests/api/test_model.py`](../tests/api/test_model.py)

Example tests check the sequences someone thought of: hold a seat, buy it, cancel it. The bugs that slip through tend to live in sequences nobody wrote down, like a hold, then a release, then the other buyer's order, then a cancel.

So Hypothesis plays two buyers against a fresh event with 6 seats and a poster with 3 in stock. Each run is a random sequence of up to 15 steps:

| Step | What the model expects |
|---|---|
| hold some seats | 409 if any is sold or held by the other buyer; otherwise the buyer's hold is now exactly these seats |
| release the hold | 204, and nothing held |
| buy seats and posters | 409 if a seat is sold or held by the other buyer, or the posters exceed the stock or the 2-per-order limit; otherwise 201, and the total is the seats plus the posters |
| cancel an order | 200 for its owner; 404 for the other buyer |
| cancel it again | 409, every time |

After every step, the model checks the API against itself:

* the seats the API says are sold are exactly the seats in orders that aren't cancelled, and no seat is in two of them;
* the poster's stock is 3 minus what live orders bought, and never negative;
* every order reports the total and cancelled state the model expects.

Fifty sequences run on every pull request. They're derandomized, so a failure in CI fails the same way on a laptop. The test runs its own copy of the API in the test process, on the shared database, with the rate limit off (two buyers make thousands of requests).

## Does it find bugs?

The model was written from the rules above, not from the code. To check it can fail, a second test switches off one check in the running API at a time (a planted bug) and requires the model to catch it:

| Planted bug | Caught |
|---|---|
| An order ignores another buyer's hold | yes |
| An order sells a seat that's already sold | yes |
| A hold takes seats another buyer holds | yes |
| A hold takes a seat that's already sold | yes |

When a rule fails, Hypothesis shrinks the sequence to the shortest one that still fails. For the first bug, out of 50 random sequences of up to 15 steps, it came down to:

```
state = Booking()
state.hold(picks=[0], who=0)
state.buy(merch=0, picks=[0], who=1)
AssertionError: bought [4001] and 0 posters, but seats [4001] were taken: {"id":168, ... "status":"paid"}
```

Buyer 0 holds seat 1, then buyer 1 buys it anyway. That's a bug report with its own steps to reproduce.

## What it doesn't cover

The steps run one at a time, so this finds logic bugs, not races. The switchable problems that are races (`race`, `hold_race`, `oversell`, `promo_race`, `double_refund`) have their own concurrency tests that fire requests at the same instant. The model also leaves out hold expiry, promo codes and card checkout, which have their own tests.
