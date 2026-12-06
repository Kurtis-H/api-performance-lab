# The waitlist

When an event sells out, buyers can join a line. A seat that comes back goes to the front of the line first, held for that buyer for 10 minutes (`WAITLIST_OFFER_SECONDS`). If they don't buy it in time, or turn it down, it goes to the next buyer.

| Call | What it does |
|---|---|
| `PUT /events/{id}/waitlist` | Join. Only for a sold-out event (409 while seats are on sale). Safe to repeat: you keep your place. |
| `GET /events/{id}/waitlist` | Your place in line (`position`, 1 is next), your offer (`seat_id`, `seat_label`, `expires_at`), or how your last place ended (`bought`, `expired`, `left`). |
| `DELETE /events/{id}/waitlist` | Leave, or turn down an offer, which passes it on. |

An offer is an ordinary seat hold, so buying it is an ordinary `POST /orders`, and no one else can hold or buy the seat meanwhile.

## No background job

There's no timer process to fail or fall behind. `app/waitlist.py`'s `advance()` settles an event's line whenever something could have changed it, inside the transaction that changed it:

- **An order is cancelled.** Its seats go to the line before the cancel commits, so no one browsing can take them first.
- **Anyone holds or buys seats at an event with a line.** A seat whose hold or offer has run out reaches the line before the buyer asking can take it. If the buyer asking is next in line, they get it.
- **A buyer joins, checks or leaves the line.**

Every expiry is read from the database's clock, so a seat is never early or late for a line because the API servers' clocks disagree.

## Fair under load

`advance()` takes a transaction-level advisory lock per event, so two transactions can't give the same seat to two buyers or skip someone. Seats are locked in id order with `SKIP LOCKED`: a seat another transaction is buying or releasing is left for that transaction's own `advance()`, so the waitlist never waits on, or deadlocks with, an order.

## Tests

`tests/api/test_waitlist.py` moves time by back-dating the hold rows, which is the same as waiting, because every expiry is read from the database's clock:

- You can't join while seats are on sale, and buyers wait in the order they joined.
- A cancelled seat is offered by the cancellation itself, before anyone asks (read from the database, since any API call would settle the line). A stranger can't hold it or buy it, and buying it marks the place `bought`.
- An offer not taken in 10 minutes goes to the next buyer, and the first can't buy it late.
- Turning an offer down passes it on, and rejoining goes to the back.
- An ordinary hold that runs out reaches the line before a stranger who asks for the seat.
- Six orders cancelled at the same moment: the first six in line get one seat each, every seat once, and the rest move up.

Removing the hooks in cancelling and ordering makes four of these fail.
