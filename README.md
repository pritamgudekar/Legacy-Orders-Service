# Legacy Orders Service

A small Python backend with a database, used as a realistic legacy codebase
to try the FA Test Harness against. Flask + raw SQLite, no ORM, flat module
layout, `%`-style string formatting and pinned older dependencies.

## What it does

- **Customers, products and orders** with full CRUD, stored in SQLite.
- **Order rules:** tier discounts (REGULAR 0%, PREMIUM 10%, VIP 20%), tax on
  the discounted amount, stock checks, stock restored on cancel, and a status
  workflow (NEW -> PAID -> SHIPPED, or CANCELLED).
- **Two free external services, no API key needed:**
  - Exchange rates, https://open.er-api.com (cached in the database for 60
    minutes, falls back to the last cached rate if the service is down).
  - Postal code lookup, https://api.zippopotam.us (fills in a customer's city
    and state when a country and postal code are given).

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py            # http://127.0.0.1:8000
```

Settings (all optional, see `.env.example`): `PORT`, `DATABASE_PATH`,
`TAX_RATE`, `RATE_CACHE_MINUTES`. The SQLite file and tables are created on
first request.

## Run the tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests use a throwaway database and mock both external services, so they
run offline.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness and database check |
| GET, POST | `/customers` | List, create (looks up city/state from the postal code) |
| GET, PUT, DELETE | `/customers/<id>` | Read, update name or tier, delete (409 if it has orders) |
| GET, POST | `/products` | List, create |
| GET, PUT, DELETE | `/products/<id>` | Read, update, delete (409 if used by an order) |
| GET, POST | `/orders` | List (optional `?customer_id=`), create with items |
| GET, DELETE | `/orders/<id>` | Read, delete (cancelled orders only) |
| PUT | `/orders/<id>/status` | Move through the status workflow |
| GET | `/orders/<id>/converted?currency=EUR` | Order total in another currency |
| GET | `/rates/<currency>` | USD exchange rate (cached) |
| GET | `/lookup/postal/<country>/<code>` | Postal code lookup |

Example:

```bash
curl -X POST localhost:8000/customers -H 'Content-Type: application/json' \
  -d '{"name":"Ada","email":"ada@example.com","tier":"VIP","country":"us","postal_code":"90210"}'
```

## Known gaps (on purpose)

This project is meant to have untested code, so a test harness has something
to find. The existing tests do not cover: updating or deleting customers,
updating or deleting products, deleting orders, the converted-total endpoint,
the postal lookup endpoint, `convert_amount`, `format_money`, and the real
HTTP calls in `services.py`.

## Legacy traits

- One flat module per concern, no package, no application factory.
- Raw SQL strings, `print` for logging, `%` string formatting.
- `datetime.utcnow()` and Flask 2.2 / Werkzeug 2.2 (deprecation warnings on
  current Python are expected).
- SQLite file as the database. A modernization could move it to PostgreSQL.

Tested with Python 3.13.
