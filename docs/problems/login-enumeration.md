# Sign-in tells who has an account

**Switch on:** `PERF_BUGS=login_enumeration`  
**Caught by:** `test_a_wrong_email_and_a_wrong_password_look_the_same` and `test_a_wrong_email_takes_as_long_as_a_wrong_password` (pytest)

## What goes wrong

A failed sign-in says which half was wrong, and an unknown email skips the password check:

```python
user = find_by_email(email)
if user is None:
    raise HTTPException(401, "No account with that email")   # answers in ~6 ms
if not verify(user.password_hash, password):
    raise HTTPException(401, "Wrong password")                # answers in ~24 ms
```

Both are still 401, so a status-code check passes, and real users find the messages helpful. To an attacker, they're a free list of which emails have accounts. The attacker then guesses passwords only for those, or sends targeted phishing ("we noticed a sign-in to your Booking account"). Even with the messages fixed, skipping the hash for unknown emails gives the same answer through timing: about 6 ms against about 24 ms.

## How it's caught

Two tests, one for each leak:

* **The message.** Sign in with a registered email and a wrong password, then with an email that has no account. The two responses must be identical: same status, same body (`Email or password is incorrect`).
* **The timing.** Take the median of 7 sign-ins of each kind. An unknown email must take at least 40% as long as a wrong password. The margin is wide on purpose, because shared CI runners are noisy. Without the dummy check, an unknown email answers in about a quarter of the time (6 ms against 24 ms), well outside it; with it, the two medians are within 1 ms.

## The fix

One message for both failures. When the email has no account, check the password against a dummy Argon2 hash anyway, so both paths do the same work. The throttles count failures for unknown emails too: if only real accounts could be locked, the lock itself would tell an attacker which emails exist.

Sign-up can't hide whether an email is taken: it has to say so (`409`). That's why sign-up has its own rate limit per address.
