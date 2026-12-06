# Partner webhooks

Partners (a venue's own system, an accounting tool) hear about orders as they happen, instead of polling. An admin registers a URL, and every `order.placed` and `order.cancelled` is sent to it, signed.

| Call | What it does |
|---|---|
| `POST /admin/webhooks` | Register a URL and the events it wants. The signing secret is in this answer only. |
| `GET /admin/webhooks` | The active webhooks, without secrets. |
| `DELETE /admin/webhooks/{id}` | Stop sending. Deliveries not yet sent are dropped. |
| `GET /admin/webhooks/{id}/deliveries` | The latest deliveries and how each attempt went: status, error, attempts, next try. |

## What a partner receives

```
POST /their/hook
webhook-id: msg_3f2a...           the same on every retry: dedupe on it
webhook-timestamp: 1765000000
webhook-signature: v1,K5oZ...     base64 HMAC-SHA256 of "{id}.{timestamp}.{body}"

{"type":"order.placed","id":"msg_3f2a...","created_at":"...","data":
 {"order_id":42,"reference":"BK-7KQM-4XPA","total_cents":8000,"seats":2,"products":0}}
```

This is the [Standard Webhooks](https://www.standardwebhooks.com) format, so partners can use an existing library. `app/webhooks.py`'s `verify()` is the receiving side in 20 lines. It refuses a changed body, id or timestamp, a wrong secret, and anything more than 5 minutes old or early (a replay). The payload carries no personal data: no name, email, address or card.

## How it's sent

- **An outbox.** Placing or cancelling an order adds a delivery row in the order's own transaction. A partner is never told about an order that rolled back, and an order never waits on a partner. This costs one query per order and per cancel, and the k6 query budgets went up by one for each.
- **A dispatcher** sends due rows in the background, claiming them with `FOR UPDATE SKIP LOCKED`, so several API processes never send the same attempt.
- **Retries** after 10 s, 1 min, 5 min, 30 min, 2 h and 4 h, then it gives up and shows `gave_up_at`. A delivery is sent at least once, always with the same `webhook-id`.

## The URL is hostile (SSRF)

A webhook URL is the one thing an outsider sets that the server then calls, so it's treated as an attack on the server's own network:

- **https only**, and no user name or password in the URL.
- **Every address the name resolves to must be public**, checked when sending, not just when registering. That refuses loopback, private ranges, link-local (including the cloud metadata address, 169.254.169.254, where credentials live), carrier-grade NAT, and IPv4 written as IPv6.
- **The request goes to the address that was checked.** The name is kept for TLS (SNI) and the Host header, so a DNS answer that changes between the check and the request (DNS rebinding) can't point it inside.
- **Redirects are never followed.** A 302 to an internal address is a failed delivery, not a visit.

`WEBHOOK_ALLOW_PRIVATE=1` turns the address checks off, for tests and local demos only.

## Tests

`tests/unit/test_webhooks.py` (28) covers signing and verifying, tampering of each part, replays, several signatures during a key rotation, unsafe URLs, and 11 kinds of internal address behind a public-looking name.

`tests/api/test_webhooks.py` (12) runs a real receiver on localhost:

- An order arrives signed, with no personal data, and a cancellation follows.
- A failing partner is retried with backoff and the same id. One that never answers is given up on.
- A slow partner doesn't slow the order.
- A rolled-back order sends nothing.
- A redirect isn't followed, and with the production setting the localhost webhook is never sent to.

Turning off the address check in the dispatcher makes the last test fail.

While this was being built, the contract fuzzer found that the new routes answered 500 for an id too big for the database. That's the same bug class exploratory testing found in the web app the same day. The routes now refuse such ids with a 422, like every other id.
