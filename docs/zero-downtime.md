# Deploys that don't take the API down

The API migrates its own schema when it starts (`init_db` in `app/db.py`). In a
rolling deploy the new version starts, and migrates, while the old one is still
serving. Three things can turn that into an outage, and each has a check.

## 1. A restart queued every request behind a lock

**Found:** `init_db` ran every migration again on every start. Each one is
written to be safe to rerun (`ADD COLUMN IF NOT EXISTS`, `CREATE INDEX IF NOT
EXISTS`), so nothing changed, but each still takes its lock. An `ALTER TABLE`
needs an exclusive lock even when it does nothing.

So if a slow query (a report, a backup, a long transaction) was reading `orders`
when a new version started, its `ALTER TABLE orders` waited for that query, and
every ordinary request on `orders` queued behind the `ALTER`. A routine restart
became an outage for as long as the slow query ran.

`tests/api/test_migrations.py` reproduces it: one connection holds a read on a
table, the app restarts, and a plain `SELECT ... FROM <table> LIMIT 1` must finish
within a second. Before the fix it waited out its 3-second timeout on `orders`,
`seats` and `users`.

**Fixed:**

- **Each migration runs once.** Its name goes in a `schema_migrations` table, and
  a restart runs only migrations not recorded there. A routine restart takes no
  locks at all.
- **A new migration gives up rather than queueing.** Migrations run on their own
  connection with `lock_timeout = 2s` and `statement_timeout = 5min`. If a new
  migration can't get its lock in 2 seconds, the start fails, the old version
  keeps serving, and the start is retried; requests wait at most those 2 seconds,
  not until the slow query ends. A test holds the lock, leaves one migration
  pending, and checks both halves: the start fails in under 5 seconds, and the
  migration runs on the next start.
- **The seat index is built `CONCURRENTLY`,** and only when it's missing or
  invalid, so building it never blocks writes.

The old behavior stays available as problem `migrations_every_start`
(`PERF_BUGS=migrations_every_start`), and `prove_problems.py` requires the
restart test to fail with it on.

## 2. A risky migration shouldn't get to a live database

`scripts/lint_migrations.py` runs the migrations on a scratch database, records
the SQL each one sends to `deploy/migrations.sql` (with the session's lock and
statement timeouts at the top), and runs [squawk](https://squawkhq.com) on it.
squawk flags what blocks a live table: an index built without `CONCURRENTLY`, a
`SET NOT NULL` that scans the table under an exclusive lock, and so on.

Five findings are in migrations that already ran. Each is in
`deploy/squawk-accepted.txt` with the reason it was acceptable then and what a new
migration should do instead. Any other finding fails CI, and
`lint_migrations.py --self-test` adds a migration with a plain `CREATE INDEX` on
`orders` and requires it to be caught. Rules about how new tables are typed
(`prefer-bigint-over-int`, `prefer-text-field`, `prefer-identity`) are excluded;
they aren't about locking.

## 3. The old version must keep working on the new schema

`scripts/rolling_deploy.py` is a rolling deploy in miniature:

1. this version migrates and seeds a fresh database;
2. the previous version (CI checks out the base of the change) starts on it;
3. both serve at once, and each runs a buyer journey: browse, read seats, hold,
   buy, read the order;
4. each reads the order the other one sold.

`--break` renames `orders.total_cents` first, as a contract step shipped in the
same deploy as its expand step, and CI requires the check to fail. It does: the
previous version can't write orders.

One thing building it showed: renaming `discount_cents` instead didn't break the
previous version. Its own startup migrations re-ran `ADD COLUMN IF NOT EXISTS
discount_cents` and quietly put the column back. The check now renames a column
no migration re-adds.

## Limits

- A database that already exists, with no `schema_migrations` table yet, runs
  every migration once more on its first start after this change, with the lock
  timeout, and records them. Pick a quiet moment for that one deploy.
- squawk reads SQL, not intent: it can't tell a small table from a big one, which
  is why accepted findings carry a reason.
- The rolling check covers the buyer journey, not every endpoint.
