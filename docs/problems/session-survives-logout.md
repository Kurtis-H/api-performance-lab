# Signing out doesn't end the session

**Switch on:** `PERF_BUGS=session_survives_logout`  
**Caught by:** `test_signing_out_ends_the_session_on_the_server` (pytest), and the load test checks it for every buyer (`perf/k6/login.js`)

## What goes wrong

Sign-out answers `204`, and the app throws its copy of the token away, so every screen looks signed out. The server never revokes the session:

```python
@app.post("/auth/logout", status_code=204)
def logout(token):
    pass  # session row left alone: the token works for another 12 hours
```

Any other copy of the token still works: one left on a shared or library computer, written to a log, or taken by malicious script before the sign-out. "I signed out" means nothing. A UI test sees the sign-in page come back and passes.

## How it's caught

The test signs in and signs out, then uses the same token again, as anyone who copied it would. It expects `401 Your session has ended. Please sign in again.` on a real endpoint (`GET /orders`), not only on `/auth/me`. Signing out twice must still be `204`, so a double click doesn't show an error. A token the server never issued gets `401`.

The k6 login test repeats the same check for every buyer under load, so a race between ending a session and reading it would show up too.

## The fix

Sessions live on the server. The token is 32 random bytes; the database keeps only its SHA-256 hash. Each request looks the session up and checks it isn't revoked or expired, in the same query that loads the user. Sign-out sets `revoked_at`. Changing a password revokes every other session too, so someone who knew the old password is signed out everywhere.
