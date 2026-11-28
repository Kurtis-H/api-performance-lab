# Double refund

**Switch on:** `PERF_BUGS=double_refund`  
**Caught by:** `test_ten_cancels_at_once_refund_once` (pytest)

## What goes wrong

Cancelling reads the order, checks it isn't already cancelled, refunds it, and puts its seats and stock back:

```python
order = load(order_id)  # no lock
if order.cancelled_at:
    raise Conflict("This order is already cancelled")
refund(order)
restock(order)  # stock = stock + quantity
order.cancelled_at = now()
```

A buyer who double-taps Cancel, or a retrying client, sends two requests at once. Both read the order as paid before either commits, so both pass the check and both refund it. Every cancel after the first returns 200, which looks like success, and the order still ends up marked cancelled once, so its history looks normal.

## How it's caught

One buyer orders 4 shirts (stock 10 to 6), then sends 10 cancels at the same instant. Exactly one may succeed, and stock must end at 10.

| | Fixed | Double refund |
|---|---:|---:|
| Cancels that succeeded (5 runs) | 1, 1, 1, 1, 1 | 10, 10, 10, 10, 10 |
| Shirt stock afterwards (should be 10) | 10, 10, 10, 10, 10 | 46, 46, 46, 46, 46 |

With the bug, the shop gains 36 shirts that don't exist and the buyer is refunded 10 times.

## The fix

Lock the order row (`SELECT ... FOR UPDATE`) before checking it. A second cancel waits, then sees the order cancelled and gets 409. Stock and promo uses change with one `UPDATE` each (`stock = stock + n`), not a read in Python and a write later. Without the lock, that's what makes the damage visible rather than hidden as a lost update.
