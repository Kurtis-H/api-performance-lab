# Migrations run on every start

**Switch on:** `PERF_BUGS=migrations_every_start`  
**Caught by:** `test_a_restart_during_a_slow_query_doesnt_block_requests` (pytest, for `orders`, `seats` and `users`)

## What goes wrong

The app migrates its schema when it starts, and it ran every migration on every
start:

```python
def init_db(engine):
    create_tables()
    add_seat_layout()     # ALTER TABLE seats ADD COLUMN IF NOT EXISTS ...
    add_support()         # ALTER TABLE orders ... SET NOT NULL, CREATE UNIQUE INDEX ...
    ...                   # every one, every time, no lock timeout
```

Each migration is safe to rerun, so nothing changes, but each still takes its
lock, and `ALTER TABLE` takes an exclusive one even when it does nothing. If a
slow query is reading the table when a new version starts, the `ALTER` waits for
it, and every other query on that table waits behind the `ALTER`. A routine
deploy turns into an outage that lasts as long as the slow query.

## How it's caught

The test opens a transaction that reads the table and stays open, like a long
report. It restarts the app in a thread, then times an ordinary
`SELECT id FROM <table> LIMIT 1` with a 3-second statement timeout. It must finish
within a second.

| | Fixed | Migrations every start |
|---|---|---|
| a read of `orders` during the restart | under 1 s | canceled at 3 s |
| a read of `seats` | under 1 s | canceled at 3 s |
| a read of `users` | under 1 s | canceled at 3 s |

## The fix

Each migration runs once and is recorded in `schema_migrations`, so a restart
sends no DDL. A new migration runs with `lock_timeout = 2s`: if it can't get its
lock, the start fails and is retried while the old version keeps serving. See
[Deploys that don't take the API down](../zero-downtime.md).
