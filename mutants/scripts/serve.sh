#!/usr/bin/env bash
# Reseed the database and start the API for a load-test run.
#   scripts/serve.sh                 # every fix in place
#   PERF_BUGS=n_plus_one scripts/serve.sh
#   SEED_KEYS=random scripts/serve.sh   # random API keys, written to seed-keys.json
# The load tests sign in as key-user-N, so this seeds the demo keys unless told
# otherwise. Don't serve real users from a demo-key seed (booking-pentest BP-01).
set -euo pipefail
export RATE_LIMIT_PER_MINUTE="${RATE_LIMIT_PER_MINUTE:-0}"
case "${SEED_KEYS:-demo}" in
  demo | random) ;;
  *) echo "SEED_KEYS must be demo or random" >&2; exit 2 ;;
esac
"${PYTHON:-python}" -m app.seed --events "${EVENTS:-200}" --seats "${SEATS:-500}" --users "${USERS:-200}" \
  "--${SEED_KEYS:-demo}-keys"
exec "${PYTHON:-python}" -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1 --log-level warning
