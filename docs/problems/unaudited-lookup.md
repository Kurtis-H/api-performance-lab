# Unaudited support lookups

**Switch on:** `PERF_BUGS=unaudited_lookup`  
**Caught by:** `test_every_lookup_is_audited_hits_and_misses` (pytest)

## What goes wrong

The support console returns any buyer's order, but no audit row is written:

```python
def support_find_order(reference, staff, session):
    order = find(reference)
    # audit(session, staff, "order_lookup", reference, found)  <- missing
    return order
```

Every response is still correct, so functional tests, the fuzzer and load tests all pass. What's lost is the record of who looked at whose data. Without it, nobody can answer "who viewed this customer's order?", and someone working through references one by one leaves no trace.

## How it's caught

The test makes four lookups as one support account: an order typed in lower case, an unknown reference, input with a NUL byte in it, and a buyer. Then, as an admin, it reads the audit log and expects exactly those four rows, in order:

| Action | Target | Found |
|---|---|---|
| order_lookup | the reference, as stored (`BK-...`), not as typed | yes |
| order_lookup | `BK-2222-2222` | no |
| order_lookup | `badinput` (the NUL byte removed) | no |
| buyer_lookup | the buyer's id | yes |

With the problem switched on, the log has none of them and the test fails.

## The fix

Write the audit row in the same transaction as the lookup and commit it before returning anything. A failed write fails the request, so data is never returned without a record. Misses are kept as well as hits, and only admins can read the log.
