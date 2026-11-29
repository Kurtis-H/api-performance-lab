# Receipt sent inside the request

**Switch on:** `PERF_BUGS=receipt_in_request` (with `SMTP_HOST` set)  
**Caught by:** `test_orders_still_go_through_while_the_mail_server_is_down` (pytest)

## What goes wrong

The order emails its receipt before it commits:

```python
save(order)
smtp.send_message(receipt(order))  # waits on the mail server
commit()
```

Email now sits in the order's path. A mail server that is down fails the order: the buyer sees an error and the seats go back on sale. A slow one holds the order's database transaction, and its row locks on the seats, open for as long as the mail server takes. If the commit fails after the email was sent, the buyer gets a receipt for an order that doesn't exist.

None of this shows up while the mail server is healthy, which in a test environment is always.

## How it's caught

The test runs the API with `SMTP_HOST` pointing at a port with nothing listening, places an order, then starts a mail server on that port. The order must succeed (201, in under 2 seconds), and its receipt must arrive exactly once after the mail server comes back.

Ten buyers ordering while the mail server is down, 5 runs:

| | Fixed | Receipt in request |
|---|---:|---:|
| Orders that succeeded | 10, 10, 10, 10, 10 | 0, 0, 0, 0, 0 |
| Orders that failed with 500 | 0, 0, 0, 0, 0 | 10, 10, 10, 10, 10 |

## The fix

An outbox ([app/mail.py](../../app/mail.py)). Placing an order only commits the order; the order row records that its receipt is owed (`receipt_sent_at` is null). A background sender claims owed rows with `FOR UPDATE SKIP LOCKED`, sends, and marks them sent in the same transaction. If the mail server is down, the receipts wait and go out when it's back.

* Orders don't wait on email, and an order that rolled back never gets one: the sender only sees committed rows.
* Several API processes can each run a sender. A row one sender is sending is skipped by the others, so each receipt goes once (tested with two senders at once).
* Placing an order costs no extra queries: the outbox is a column on the order row, not a separate table.

The one way to send twice is a crash after the mail server accepted an email but before the row was marked. That's "at least once", the usual trade for email: a duplicate receipt is better than a missing one.
