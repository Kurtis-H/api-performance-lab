# Backward compatibility

The web app ships with the API, but the mobile apps don't: a phone keeps
whatever version it installed until its owner updates. So the API may add to
what it accepts and returns, but never take away.

## What's checked, and where

| Check | Catches | Where |
| --- | --- | --- |
| OpenAPI diff (oasdiff) | A removed endpoint, field or enum value; a field made required; a changed type | `No breaking API changes` job, every pull request |
| Consumer contracts (Pact) | Each app's real requests and the fields it reads, replayed against this API | `Consumer contracts (Pact)` job, contracts from each app's main |
| Contract fuzzing (Schemathesis) | The API answering outside its own spec | `tests/api/test_contract.py` |

The OpenAPI diff is the cheap, broad one: it knows nothing about which fields
an app reads, so it treats every published field as in use. The Pact contracts
are narrow and exact: they hold only what the apps really use.

## How the diff runs

`scripts/export_openapi.py` writes the spec without starting the server or a
database. CI writes it for the pull request and for its base commit (in a git
worktree), then oasdiff's action compares them and fails on any
error-level change. Nothing is uploaded: the action's review page and PR
comment are switched off.

## Making a breaking change anyway

Add the new shape next to the old one, ship the apps that use it, wait for old
versions to age out, then remove the old shape in its own pull request, which
this check will fail on purpose. Record the decision in that pull request.
Examples in this API: `/auth/register` was removed in three stages
(BP-13: sign-up with email confirmation first, then the old route deprecated,
then removed).
