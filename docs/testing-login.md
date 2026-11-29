# How I'd test a login

"How would you test a login page?" is probably the most common QA interview question. This is my answer, and every case on it is a real test in this portfolio, linked below. The system is the booking platform's email and password sign-in: the API ([`app/auth.py`](../app/auth.py), [`app/routes/auth.py`](../app/routes/auth.py)), the [web app](https://github.com/Kurtis-H/booking-web) and the [Android app](https://github.com/Kurtis-H/booking-mobile).

## The short answer

> I'd start by asking what the login protects and what it promises: password rules, lockout, how long a session lasts, and whether there's single sign-on or two-factor. Then I'd test it in layers. First, does it work: the happy path and the obvious mistakes. Then the edges: lengths, case, spaces, odd characters. Then security, which is where a login usually fails: can I find out who has an account, can I guess passwords, can I use someone's session after they sign out, and can I lock someone else out. Then sessions, accessibility, and how it holds up under load, because password hashing is slow on purpose. Most of it gets automated at the API level, where it's fast and exact, with a few end-to-end checks through the real UI.

## Questions to ask first

| Question | Why it changes the tests | This system's answer |
|---|---|---|
| What are the password rules? | The boundaries to test | 12 to 128 characters, not a common password, not the email (NIST SP 800-63B: length, not composition rules) |
| What happens after wrong passwords? | Lockout, and whether it can be abused | 5 per account and address, then one every 3 minutes; 100 per account per hour from everywhere; 30 per address per minute |
| How long does a session last, and what ends it? | Expiry, sign-out and password-change tests | 12 hours; ended by sign-out and by a password change (other sessions) |
| Is the session a cookie or a token? | Cross-site request forgery vs. script access | A bearer token: no CSRF, but a script on the page could read it (accepted, BP-14) |
| Is there two-factor, SSO, "remember me", password reset? | More flows to test | Not yet; out of scope here, and I'd say so |

## 1. Functional: does it work

| Case | Expected | Test |
|---|---|---|
| Sign in with the right email and password | A session; the app goes back to where you were | API [`test_sign_in_with_the_seeded_demo_account`](../tests/api/test_auth.py), web [`sign-in.spec.ts`](https://github.com/Kurtis-H/booking-web/blob/main/e2e/sign-in.spec.ts) "go back where you came from" |
| Create an account | Signed in straight away | API `test_sign_up_signs_you_in`, web "create an account, then buy with it", Android "creates an account and signs you in" |
| The session works on other pages | `GET /orders` with the token is `200` | `test_sign_in_with_the_seeded_demo_account` |
| Sign out | Back to signed out | web and Android "signs out" tests |
| Change the password | Old one fails, new one works, this session stays | `test_changing_the_password_ends_every_other_session` |
| Support staff sign in | Reach the support console, not admin | `test_support_staff_sign_in_and_reach_the_console_but_not_admin` |
| Test tools still work | API keys accepted | `test_api_keys_still_work_for_test_tools` |
| Enter submits the form | Same as clicking Sign in | web "Enter submits the form" |

## 2. Negative and boundaries

| Case | Expected | Test |
|---|---|---|
| Wrong password | `401` "Email or password is incorrect" | `test_a_wrong_email_and_a_wrong_password_look_the_same` |
| Email with no account | The same `401` and message | same test |
| Empty email or password | Asked for both, before any request | web "asks for both fields", Android "asks for both fields before calling the API" |
| Password of 11, 12, 128, 129 characters | 11 and 129 refused with the reason; 12 and 128 accepted | `test_weak_passwords_are_refused_with_the_reason`, `test_length_limits_are_inclusive` |
| A common password, or the email as the password | `400` with the reason | same tests, `test_the_email_itself_is_not_a_password` |
| Email in another case, or with spaces around it | Same account | `test_email_ignores_case_and_spaces` |
| Spaces and non-Latin characters in the password | Kept exactly; trimming would be a bug | `test_passwords_keep_spaces_and_any_characters` |
| An email that already has an account | `409` "Sign in instead" | `test_an_email_can_only_be_registered_once` (and the first password still works) |
| Missing or extra fields, a 1,001-character password | `422`, before any hashing | `test_malformed_sign_ins_are_rejected_before_any_check` |
| A NUL byte or control character in the email | `422`, not a crash | `test_control_characters_in_an_email_are_rejected_not_a_crash` (found by contract fuzzing: it was a `500`) |
| The service can't be reached | A message, not a spinner forever | web "says so when the service can't be reached" |

## 3. Security

| Attack | Expected | Test |
|---|---|---|
| **Account enumeration by message** | Unknown email and wrong password get the same answer | `test_a_wrong_email_and_a_wrong_password_look_the_same`; planted bug [`login_enumeration`](problems/login-enumeration.md) proves the test catches it |
| **Account enumeration by timing** | Unknown email checked against a dummy hash, so it takes as long | `test_a_wrong_email_takes_as_long_as_a_wrong_password` |
| **Enumeration through sign-up** | Sign-up has to say "taken"; limited to 20 an hour per address | `test_one_address_can_only_make_so_many_accounts`; pentest BP-13 (accepted) |
| **Brute force on one account** | Locked after 5, even for the right password, so a right guess isn't confirmed | `test_too_many_wrong_passwords_lock_that_account_for_a_while` |
| **Locking someone else out** | The guesser is locked out, not the owner | `test_an_attacker_cant_lock_the_owner_out`; found by the pentest (BP-12) and fixed |
| **Guessing from many addresses** | A ceiling per account across addresses | `test_guessing_spread_over_many_addresses_is_still_stopped` |
| **Password spraying** (one password, many accounts) | `429` after 30 failures per address | `test_one_address_trying_many_accounts_is_throttled` |
| **Unknown emails counted too** | Otherwise the lock reveals which accounts exist | `test_unknown_emails_are_throttled_too` |
| **A forged `X-Forwarded-For`** | Doesn't dodge the address limit | [pentest control](https://github.com/Kurtis-H/booking-pentest/blob/main/tests/test_controls.py) |
| **SQL injection in the email** | Just a wrong email | `test_injection_in_the_email_is_just_a_wrong_email` |
| **Mass assignment** (`is_admin: true` in sign-up) | `422` | `test_malformed_sign_ins_are_rejected_before_any_check`, pentest control |
| **Passwords at rest** | Argon2id only; upgraded when the cost rises | `test_only_hashes_are_stored`, `test_an_old_cheaper_hash_is_upgraded_at_sign_in` |
| **Tokens at rest** | Only a SHA-256 hash in the database | `test_only_hashes_are_stored` |
| **Caching** | `Cache-Control: no-store` on sign-in and signed-in responses; no hash in any response | `test_nothing_about_a_session_is_cached` |
| **Demo credentials in the release app** | Not in the release APK | booking-mobile CI step on the release build |

## 4. Sessions

| Case | Expected | Test |
|---|---|---|
| Sign-out ends the session **on the server** | A copy of the token gets `401` | `test_signing_out_ends_the_session_on_the_server`; planted bug [`session_survives_logout`](problems/session-survives-logout.md); web and k6 check it too |
| Signing out twice | `204` both times (no error on a double click) | same test |
| A made-up token | `401` | `test_a_made_up_or_missing_token_is_401` |
| Session fixation | A token planted before sign-in never becomes the session | pentest control |
| Expiry | `401` after the session's time | `test_a_session_ends_when_it_expires` |
| Password change | Every other session ends | `test_changing_the_password_ends_every_other_session` |
| Two sessions at once | Independent: ending one leaves the other | `test_two_sessions_are_independent` |
| The app when a session ends elsewhere | Signed out, sent to sign in, told why | web "a session ended elsewhere", Android "a session ended elsewhere signs you out and says why" |
| A stored session that has expired | Not used | web "doesn't use a stored session that has expired" |

## 5. Usability and accessibility

| Case | Test |
|---|---|
| No WCAG 2.2 A/AA violations, with an error showing | web [`accessibility.spec.ts`](https://github.com/Kurtis-H/booking-web/blob/main/e2e/accessibility.spec.ts) |
| The error is announced and tied to the fields (`role="alert"`, `aria-invalid`, `aria-describedby`) | web component tests |
| The password rule is shown before you type | web and Android sign-up tests |
| Password managers work (`autocomplete="username"`, `current-password`, `new-password`; Android autofill hints) | web "works with the browser's password manager" |
| Fits a 320 px wide screen | web reflow test |
| Looks right | visual baselines (web) and goldens (Android) for sign-in and sign-up |

## 6. Performance and load

Password hashing is slow on purpose, so sign-in is the most CPU-hungry thing the API does. [`perf/k6/login.js`](../perf/k6/login.js) runs in CI:

* Buyers sign in, use the session and sign out at 20 a second; p95 must stay under 500 ms (it's about 25 ms on GitHub's runner).
* At the same time, an attacker guesses one account's password at 20 a second. At most 5 guesses are ever checked, none get in, and the buyers aren't slowed down.
* On 2 cores the API holds about 40 sign-ins a second before slowing. That's the number to plan capacity on, and why a hash cost change needs a load test.

## 7. Contracts and the other clients

The web and Android apps each record what they need from the sign-in endpoints as a [Pact](https://docs.pact.io/) contract (sign in, wrong password, sign up, taken email, a session on a buyer endpoint, sign out, an ended session). The API replays both on every change, so a change to sign-in that would break either app fails the API's own pull request first. The OpenAPI spec is fuzzed by Schemathesis, which is how the NUL-byte crash was found.

## What I'd add for a real product

* Two-factor authentication, and its recovery codes.
* Password reset: a single-use, short-lived link; the same answer whether or not the email exists; every session ended after a reset.
* Email verification on sign-up, which would also fix BP-13.
* A breached-password check against the full Pwned Passwords list (k-anonymity API) instead of a short list.
* A CAPTCHA or proof of work after a few failures, and an email to the owner when their account is being guessed at.
* Limits kept in a shared store (Redis) so they hold across several API processes.
* Alerts on a rise in failed sign-ins (the API already exports `login_failures_total`).
