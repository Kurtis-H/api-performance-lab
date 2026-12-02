# Query plan gate

`perf/plans.py` fails CI when a query the API runs gets a worse plan.

The query-count gate already catches extra queries. This catches a query that
stays the same in number but gets slow: an index dropped, or a query rewritten so
an index can't be used.

## How it works

1. **A production-sized dataset.** EXPLAIN on a small test table proves nothing:
   the planner rightly scans a few hundred rows. So it seeds its own database,
   `booking_plans`, with 200 events of 500 seats each, 100,000 seats, and runs
   `ANALYZE`.
2. **The real queries.** It runs nine journeys through the real API (browse
   events, an event page, available seats, hold seats, read the hold, buy, my
   orders, one order, the shop) and records every statement SQLAlchemy sends,
   with its parameters. A code change that alters a query changes what's checked.
3. **EXPLAIN each one** and compare with `perf/plans.json`:
   - a sequential scan on a table with more than 10,000 rows fails;
   - an estimated cost more than twice the baseline's fails.

```
python -m perf.plans check     # compare
python -m perf.plans record    # new baseline, after a reviewed change
```

## What it found

On its first run the gate failed on **browse events**. The list query counted
available seats by joining `seats` to the page of events and grouping:

```sql
FROM (SELECT * FROM events ORDER BY id LIMIT 20) e
LEFT JOIN seats s ON s.event_id = e.id AND s.status = 'available'
GROUP BY ...
```

The planner chose to hash-join against **all 100,000 seats** to find the 10,000
on the page, even with the `(event_id, status)` index there. The query got
slower as the table grew, however small the page.

Counting with a subquery per event lets each count use the index:

```sql
SELECT e.id, ...,
       (SELECT count(*) FROM seats s WHERE s.event_id = e.id AND s.status = 'available') - ...
FROM (SELECT * FROM events ORDER BY id LIMIT 20) e
```

Measured with `EXPLAIN ANALYZE` on the same data, five runs each:

| Query | Plan for seats | Execution time |
|---|---|---|
| join and group (before) | Seq Scan, 99,998 rows | 16.0 to 16.3 ms |
| subquery per event (after) | Bitmap Index Scan, 500 rows x 20 | 6.4 to 6.8 ms |

It's still one query for the page, so the N+1 check is unaffected. The
planner's *estimated* cost for the new query is higher (18,052 against 3,125),
while the measured time is lower. That's why the gate treats cost as a signal
relative to the baseline, and sequential scans on big tables as the hard rule.

## Proof it catches a lost index

CI runs the gate with `PERF_BUGS=missing_index`, the switch that drops the seat
index, and requires it to fail. It fails five ways:

```
FAIL  browse events: sequential scan on seats (100,000 rows)
FAIL  browse events: estimated cost 50,888, was 18,052 (more than 2x)
FAIL  event page: sequential scan on seats (100,000 rows)
FAIL  event page: estimated cost 2,544, was 901 (more than 2x)
FAIL  available seats: estimated cost 417, was 166 (more than 2x)
```

## Limits

- Plans depend on data shape. The seed is uniform; real data with skew (one huge
  event, many small ones) can plan differently.
- Only tables over 10,000 rows count as big. Here that's `seats`; orders and
  holds stay small in this dataset, so a regression there shows only as cost.
- Estimated cost isn't time. A real slowdown with the same plan shape needs the
  k6 runs to see it.
