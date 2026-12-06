# Safe retries: the Idempotency-Key header

A buyer whose connection drops right after paying can't tell whether the order
went through. If the app retries, or the buyer clicks Pay again, the API used to
place a second order and charge the card a second time. Nothing in the request
told the API that the two were the same purchase.

`POST /orders` now takes an `Idempotency-Key` header: any unique string per
purchase, 1 to 64 letters, digits, dashes or underscores (a UUID works). The
web and mobile apps make one when the buyer starts checkout and send it with
every try of that checkout.

| What arrives | What the API does |
| --- | --- |
| A new key | Places the order as usual |
| The same key and body again, after the order was placed | Returns that order (201, header `Idempotent-Replayed: true`). No second order, no second charge |
| The same key while the first request is still running | 409, "still being placed", with `Retry-After: 1` |
| The same key with a different body | 409: the key was reused by mistake |
| The same key after the first request failed (a declined card, a seat taken) | Places the order: a failure frees its key |
| The same key from another buyer | A separate order: keys belong to one buyer |
| No key | As before: two requests are two orders |
| A malformed key | 422, from the header's documented pattern |

## How it works

The key is claimed in the `order_requests` table, in its own commit, before
anything is checked or charged. The primary key is (buyer, key), so a second
request with the same key waits for the first claim to commit, then finds it.
The claim gets the order id in the same commit as the order, so there is never
an order without its claim or a claim pointing at a missing order. A request
that fails deletes its unfinished claim. Keys older than a day are removed the
next time that buyer sends one.

The body is compared by its sha256, so a key can't be reused to replay a
different purchase.

## Tests

`tests/api/test_idempotency.py`, with the payment slowed to 300 ms so repeats
overlap the first request:

* a retry with the same key returns the first order and charges once;
* four identical requests at once place one order and charge once; the rest get
  that order or a 409 with `Retry-After`;
* the same key with a different body is refused;
* a declined card frees the key, and the retry with a good card is placed;
* two buyers can use the same key;
* without a key, two purchases are two orders;
* malformed keys are refused.

All but the last two fail on the code before this change: the double-click test
placed four orders and charged four times.
