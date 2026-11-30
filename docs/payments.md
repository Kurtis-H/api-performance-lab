# Card checkout

Orders can be paid by card, with a shipping address for merch. The card processor is a fake one (`app/payments.py`). From the API's side it behaves like a real one: approvals, declines, an outage, and a delay for the round trip. But it only knows **test card numbers**, so a real card is never charged and never kept.

## Test cards

Any future expiry date works. The security code is 3 digits, or 4 for American Express.

| Card number | Brand | Result |
|---|---|---|
| 4242 4242 4242 4242 | Visa | Approved |
| 5555 5555 5555 4444 | Mastercard | Approved |
| 3782 822463 10005 | American Express | Approved |
| 6011 1111 1111 1117 | Discover | Approved |
| 4000 0000 0000 0002 | Visa | 402: declined |
| 4000 0000 0000 9995 | Visa | 402: insufficient funds |
| 4000 0000 0000 0127 | Visa | 402: incorrect security code |
| 4000 0000 0000 0069 | Visa | 402: expired card |
| 4000 0000 0000 0119 | Visa | 502: the processor failed; nothing is charged |

Any other number is refused with 400, before the processor is called: "This demo only takes test cards".

## Placing an order

```http
POST /orders
X-API-Key: key-user-1

{
  "products": [{"product_id": 61, "quantity": 1}],
  "payment": {"number": "4242 4242 4242 4242", "exp_month": 12, "exp_year": 2030, "cvc": "123"},
  "shipping_address": {
    "name": "Ada Lovelace", "line1": "1 Main St", "city": "Eagle Mountain",
    "state": "UT", "postal_code": "84005"
  }
}
```

The order comes back with how it was paid and where it's going:

```json
"payment": {"brand": "visa", "last4": "4242"},
"shipping_address": {"name": "Ada Lovelace", "line1": "1 Main St", "line2": null,
                     "city": "Eagle Mountain", "state": "UT", "postal_code": "84005", "country": "US"}
```

### The rules

- **Required card:** a card is required whenever card checkout is on for you. Without one, the API answers 400 "Add a card to pay with."
- **Shipping:** only merch is shipped. An order with merch needs an address, and an order without merch must not have one. Each case gets a 400 that says which.
- **Card checks:** checked in memory before any query, each with a 400 that says what's wrong:
  - 12 to 19 ASCII digits; spaces and dashes are ignored
  - the Luhn checksum
  - on the test-card list
  - not expired, and no more than 20 years out
  - a 3-digit security code, or 4 digits for American Express
- **Address checks:** US only, a two-letter state code (states, DC and the territories) and a 5- or 9-digit ZIP. Every line must be printable text with something besides spaces in it, with no line breaks or control characters (422). That includes Unicode's own line breaks (U+2028, U+2029 and next line, U+0085) and the C1 controls, not only CR and LF: the pentest found those got through ([BP-15](https://github.com/Kurtis-H/booking-pentest/blob/main/REPORT.md)). An address goes on labels and into emails, where a line break could forge a line.
- **Declines:** a declined card, or a processor failure, places no order. The seats stay for sale, no stock is taken, and no promo code use is counted.
- **Quotes:** a quote takes no card. Its schema has no card or address fields, so sending them is a 422.

## What's kept of a card

The brand, the last four digits, and the processor's charge id (`ch_test_...`). Never the full number, the expiry or the security code. Each of these protections is checked by a test in `tests/api/test_payments.py`:

- **Database:** no column holds the number or code. The test dumps every order and audit row as text and searches it.
- **Error messages:** no message, decline or refusal ever repeats the number that was sent.
- **Validation errors:** FastAPI's 422 repeats each invalid value ("input") by default. This API's 422 handler drops it for every field, so a mistyped card number or password isn't sent back, or into a log or proxy that records responses.
- **Memory:** the in-memory `Card` prints as `Card(****4242)`, so a traceback or debug log can't show it.

The fuzzer checks this too. `test_orders_match_their_contract_with_card_checkout_on` fails if any response contains the card number from its request.

## Card testing

Card testing is fraud where someone runs a list of stolen card numbers through a checkout, one by one, to find the ones that work. Here, after **5 refused cards** (invalid, not a test card, or declined) a buyer's cards are all refused with **429** for up to 15 minutes, including a good one. That way, a number tried after the limit isn't confirmed either way. The limit is per buyer, so it doesn't affect anyone else.

`CARD_FAILURES_PER_WINDOW` and `CARD_FAILURE_WINDOW_SECONDS` set it; `CARD_FAILURES_PER_WINDOW=0` turns it off.

### A race the load test found

The first version checked whether a buyer was blocked, called the processor, and counted the refusal when it came back. The k6 checkout test runs a card tester at 10 tries a second, and with CI's 50 ms processor delay it got **8 cards checked against a limit of 5**. Several tries were in flight at once, and each one passed the "blocked?" check before any refusal was counted.

Now every card attempt takes a token when it starts, and gets it back unless the card is refused. The limit therefore bounds attempts in flight, not only finished ones. `test_card_testing_limit_holds_when_cards_are_tried_at_once` sends 12 declined cards at the same moment through a slow processor: the old code let all 12 through, and the fixed code checks at most 5. Approved cards and orders that fail for other reasons, such as a sold seat, a missing address or a processor outage, give their token back, so they never count against a buyer.

## Rolling it out: the `card_checkout` flag

A card is required whenever card checkout is on. Turning it on everywhere at once would break every client that doesn't send one yet, so `card_checkout` is the one flag that **starts off**. An admin rolls it out once the clients are ready, to a percentage of buyers or to everyone:

```http
PUT /admin/flags/card_checkout
{"enabled": true, "rollout_percent": 100}
```

With it off, orders work as they always have. Sending a card is then refused with 403, like any other feature that's switched off. Clients read `GET /flags` and show the card and address fields only when `card_checkout` is true.

## Tested at every level

| Level | What | Where |
|---|---|---|
| Unit | Luhn, expiry edges, the card never printing its number, every decline card | `tests/unit/test_payments.py` |
| API | Every test card, every refusal and its message, shipping rules, the flag on and off, nothing stored or echoed, card testing cut off per buyer | `tests/api/test_payments.py` |
| Fuzzing | Orders fuzzed with card checkout on; every 400 must give a reason, and no response may repeat the card number | `tests/api/test_contract.py` |
| Contract | The web and mobile apps' card orders, verified against this API with the "card checkout is on" provider state | `tests/api/test_consumer_contracts.py` |
| Postman | Checkout end to end through the collection | `postman/`, folder "Card checkout" |
| Load | Card orders at 20 a second with one buyer card testing at the same time: the budget holds, and the tester gets 5 cards checked and nothing more | `perf/k6/checkout.js` |

## Paying outside the locks

An order locks its seats, then its products' stock rows and its promo code, and writes everything in one transaction. The first version took the payment with all of those locked. The payment is the slowest step (50 ms in CI, often far more with a real processor), so buyers of the same product waited in line behind each other's payments: k6 with 20 buyers on one poster got at most **17 orders a second, p95 1.85 s**.

Now products and the promo code are priced from plain reads, the payment is taken, and only then are their rows locked, checked again and written. Seats stay locked through the payment: they're unique, so the only buyer kept waiting is one who would lose that seat anyway, and they aren't charged. It costs two queries per shop order (the shop budget went from 7 to 9).

Three things keep it correct:

* **A price that moved is refused.** If the locked total differs from what was charged (an admin changed a price, or the promo code was used up), the order fails with 409 and the charge is voided.
* **Every failure after a charge voids it.** Any error between the payment and the commit voids the charge (`payments_total{outcome="voided"}`), so no one pays for an order that doesn't exist.
* **Nothing is charged for $0.** An order made free by a 100% promo code skips the processor, which would refuse a $0 charge; the order records no card.

The planted `oversell` and `promo_race` problems skip the second lock, so the payment sits between their check and their write, the window their race tests need.
