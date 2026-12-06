# Who may call what

`tests/api/test_authz_matrix.py` holds one policy that names every route and who may call it:

| Rule | Who |
|---|---|
| Public | anyone |
| Session | a signed-in session (a bearer token, not an API key) |
| Buyer | any signed-in user |
| Owner | the buyer who owns the order |
| Support | support staff or admins |
| Admin | admins |

The tests then call every route as each kind of caller and check the answer:

- **Every route has a rule.** The list comes from the app's own routes, not the OpenAPI spec, so routes left out of the spec (`/metrics`, `/ready`) can't be missed either. A new route fails the build until someone decides who may call it.
- **Signing in is required** where the rule says so. No credentials, a wrong key and a wrong token all get 401.
- **Roles are enforced.** A buyer gets 403 on support and admin routes. Support staff get 403 on admin routes. Admins can use the support console.
- **Other people's orders are invisible.** Another buyer, support staff and admins all get 404, never 403, on a buyer's own order routes, so an id doesn't confirm that an order exists. The order is checked afterwards, to prove a refused cancel didn't cancel it. Staff work from the support console, which is audited.
- **Allowed calls get through.** They answer something other than 401 or 403.

Every probe is harmless. Write bodies carry an unknown field, which every write model refuses with a 422, and ids point at nothing.

## What it found

**An anonymous caller could see the password change form's fields.** `POST /auth/password` read the session inside the handler, after FastAPI had already validated the body. A caller who wasn't signed in got a 422 that listed the fields, instead of a 401. The session check is now a dependency (`signed_in_session`), and FastAPI runs dependencies before it reads the body.
