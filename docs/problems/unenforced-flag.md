# Flag only hidden in the website

**Switch on:** `PERF_BUGS=unenforced_flag`  
**Caught by:** `test_with_the_shop_off_products_cant_be_bought_but_seats_can`, `test_with_promo_codes_off_a_code_is_refused` (pytest)

## What goes wrong

A feature flag is turned off, say the shop during a stock problem, or promo codes after a code leaks. `GET /flags` reports it off and the website hides the shop, so every check through the website passes. But the API never checks the flag itself:

```python
@app.post("/orders")
def create_order(body, user):
    # no flag check: anyone calling the API directly still buys
    ...
```

Anyone who calls the API directly, with an old version of the app, a script, or a saved request, can still buy products or use a leaked code. Testing only through the UI can't see this: the UI is the one place the flag works.

## How it's caught

The tests turn the flag off, then call the API directly, the way a script would:

| With the flag off | Fixed | Unenforced |
|---|---|---|
| `POST /orders` with a product | 403, no queries beyond the key lookup | 201: the product is sold |
| `POST /quote` with a product | 403 | 200 |
| `POST /orders` with a promo code | 403 | the code is looked up and used |
| `POST /orders` with seats only | 201 | 201 |

## The fix

The API checks the flag for the buyer on every order and quote that uses the feature, before any query (`_check_flags` in [app/routes/orders.py](../../app/routes/orders.py)). The website still reads `GET /flags` to hide what's off, but that's for the buyer's convenience. The API is what enforces it.
