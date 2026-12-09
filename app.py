"""Legacy orders service: a small Flask + SQLite backend.

Customers, products and orders with full CRUD, plus two free external
services (exchange rates and postal code lookup).

Run:  python app.py        (listens on $PORT, default 8000)
"""
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone

from flask import Flask, g, jsonify, request

import db
import pricing
import services

app = Flask(__name__)
app.config["DATABASE_PATH"] = os.environ.get("DATABASE_PATH", "orders.db")
app.config["TAX_RATE"] = float(os.environ.get("TAX_RATE", "0.08"))
app.config["RATE_CACHE_MINUTES"] = int(os.environ.get("RATE_CACHE_MINUTES", "60"))

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def now_iso():
    return datetime.now(timezone.utc).replace(tzinfo=None).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_db():
    if "db" not in g:
        g.db = db.connect(app.config["DATABASE_PATH"])
    return g.db


@app.teardown_appcontext
def close_db(exc):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def error(message, status):
    return jsonify({"error": message}), status


# ---------------------------------------------------------------- health

@app.route("/health", methods=["GET"])
def health():
    get_db().execute("SELECT 1")
    return jsonify({"status": "UP"})


# ------------------------------------------------------------- customers

@app.route("/customers", methods=["GET"])
def list_customers():
    rows = db.fetch_all(get_db(), "SELECT * FROM customers ORDER BY id")
    return jsonify(rows)


@app.route("/customers", methods=["POST"])
def create_customer():
    body = request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()
    email = (body.get("email") or "").strip()
    tier = body.get("tier", "REGULAR")
    if not name:
        return error("name is required", 400)
    if not EMAIL_RE.match(email):
        return error("a valid email is required", 400)
    if tier not in pricing.DISCOUNT_RATES:
        return error("unknown tier: %s" % tier, 400)

    country = body.get("country")
    postal_code = body.get("postal_code")
    city = state = None
    warnings = []
    if country and postal_code:
        try:
            place = services.lookup_postal_code(country, postal_code)
        except services.ServiceError as e:
            print("postal lookup failed: %s" % e)
            place = None
            warnings.append("postal lookup unavailable, city and state not filled in")
        else:
            if place is None:
                return error("unknown postal code", 400)
            city, state = place["city"], place["state_abbreviation"]

    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO customers (name, email, tier, country, postal_code, city, state, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (name, email, tier, country, postal_code, city, state, now_iso()),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        return error("a customer with this email already exists", 409)
    customer = db.fetch_one(conn, "SELECT * FROM customers WHERE id = ?", (cur.lastrowid,))
    if warnings:
        customer["warnings"] = warnings
    return jsonify(customer), 201


@app.route("/customers/<int:customer_id>", methods=["GET"])
def get_customer(customer_id):
    customer = db.fetch_one(get_db(), "SELECT * FROM customers WHERE id = ?", (customer_id,))
    if customer is None:
        return error("customer not found", 404)
    return jsonify(customer)


@app.route("/customers/<int:customer_id>", methods=["PUT"])
def update_customer(customer_id):
    conn = get_db()
    existing = db.fetch_one(conn, "SELECT * FROM customers WHERE id = ?", (customer_id,))
    if existing is None:
        return error("customer not found", 404)
    body = request.get_json(silent=True) or {}
    name = (body.get("name") or existing["name"]).strip()
    tier = body.get("tier", existing["tier"])
    if tier not in pricing.DISCOUNT_RATES:
        return error("unknown tier: %s" % tier, 400)
    conn.execute("UPDATE customers SET name = ?, tier = ? WHERE id = ?", (name, tier, customer_id))
    conn.commit()
    return jsonify(db.fetch_one(conn, "SELECT * FROM customers WHERE id = ?", (customer_id,)))


@app.route("/customers/<int:customer_id>", methods=["DELETE"])
def delete_customer(customer_id):
    conn = get_db()
    if db.fetch_one(conn, "SELECT id FROM customers WHERE id = ?", (customer_id,)) is None:
        return error("customer not found", 404)
    has_orders = db.fetch_one(conn, "SELECT id FROM orders WHERE customer_id = ?", (customer_id,))
    if has_orders:
        return error("customer has orders and cannot be deleted", 409)
    conn.execute("DELETE FROM customers WHERE id = ?", (customer_id,))
    conn.commit()
    return "", 204


# -------------------------------------------------------------- products

@app.route("/products", methods=["GET"])
def list_products():
    return jsonify(db.fetch_all(get_db(), "SELECT * FROM products ORDER BY id"))


@app.route("/products", methods=["POST"])
def create_product():
    body = request.get_json(silent=True) or {}
    sku = (body.get("sku") or "").strip()
    name = (body.get("name") or "").strip()
    price = body.get("price_cents")
    stock = body.get("stock", 0)
    if not sku or not name:
        return error("sku and name are required", 400)
    if not isinstance(price, int) or price < 0:
        return error("price_cents must be a non-negative integer", 400)
    if not isinstance(stock, int) or stock < 0:
        return error("stock must be a non-negative integer", 400)
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO products (sku, name, price_cents, stock, created_at) VALUES (?, ?, ?, ?, ?)",
            (sku, name, price, stock, now_iso()),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        return error("a product with this sku already exists", 409)
    return jsonify(db.fetch_one(conn, "SELECT * FROM products WHERE id = ?", (cur.lastrowid,))), 201


@app.route("/products/<int:product_id>", methods=["GET"])
def get_product(product_id):
    product = db.fetch_one(get_db(), "SELECT * FROM products WHERE id = ?", (product_id,))
    if product is None:
        return error("product not found", 404)
    return jsonify(product)


@app.route("/products/<int:product_id>", methods=["PUT"])
def update_product(product_id):
    conn = get_db()
    existing = db.fetch_one(conn, "SELECT * FROM products WHERE id = ?", (product_id,))
    if existing is None:
        return error("product not found", 404)
    body = request.get_json(silent=True) or {}
    name = (body.get("name") or existing["name"]).strip()
    price = body.get("price_cents", existing["price_cents"])
    stock = body.get("stock", existing["stock"])
    if not isinstance(price, int) or price < 0 or not isinstance(stock, int) or stock < 0:
        return error("price_cents and stock must be non-negative integers", 400)
    conn.execute(
        "UPDATE products SET name = ?, price_cents = ?, stock = ? WHERE id = ?",
        (name, price, stock, product_id),
    )
    conn.commit()
    return jsonify(db.fetch_one(conn, "SELECT * FROM products WHERE id = ?", (product_id,)))


@app.route("/products/<int:product_id>", methods=["DELETE"])
def delete_product(product_id):
    conn = get_db()
    if db.fetch_one(conn, "SELECT id FROM products WHERE id = ?", (product_id,)) is None:
        return error("product not found", 404)
    used = db.fetch_one(conn, "SELECT id FROM order_items WHERE product_id = ?", (product_id,))
    if used:
        return error("product is used by an order and cannot be deleted", 409)
    conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
    conn.commit()
    return "", 204


# ---------------------------------------------------------------- orders

def load_order(conn, order_id):
    order = db.fetch_one(conn, "SELECT * FROM orders WHERE id = ?", (order_id,))
    if order is None:
        return None
    order["items"] = db.fetch_all(
        conn, "SELECT product_id, quantity, unit_price_cents FROM order_items WHERE order_id = ? ORDER BY id",
        (order_id,),
    )
    return order


@app.route("/orders", methods=["POST"])
def create_order():
    body = request.get_json(silent=True) or {}
    conn = get_db()
    customer = db.fetch_one(conn, "SELECT * FROM customers WHERE id = ?", (body.get("customer_id"),))
    if customer is None:
        return error("customer not found", 404)
    items = body.get("items")
    if not items or not isinstance(items, list):
        return error("items must be a non-empty list", 400)

    lines = []
    for item in items:
        quantity = item.get("quantity")
        if not isinstance(quantity, int) or quantity <= 0:
            return error("quantity must be a positive integer", 400)
        product = db.fetch_one(conn, "SELECT * FROM products WHERE id = ?", (item.get("product_id"),))
        if product is None:
            return error("product %s not found" % item.get("product_id"), 404)
        if product["stock"] < quantity:
            return error("not enough stock for %s" % product["sku"], 409)
        lines.append((product, quantity))

    totals = pricing.calculate_order_totals(
        [(p["price_cents"], q) for p, q in lines], customer["tier"], app.config["TAX_RATE"]
    )
    stamp = now_iso()
    cur = conn.execute(
        "INSERT INTO orders (customer_id, status, subtotal_cents, discount_cents, tax_cents, total_cents, "
        "created_at, updated_at) VALUES (?, 'NEW', ?, ?, ?, ?, ?, ?)",
        (customer["id"], totals["subtotal_cents"], totals["discount_cents"], totals["tax_cents"],
         totals["total_cents"], stamp, stamp),
    )
    order_id = cur.lastrowid
    for product, quantity in lines:
        conn.execute(
            "INSERT INTO order_items (order_id, product_id, quantity, unit_price_cents) VALUES (?, ?, ?, ?)",
            (order_id, product["id"], quantity, product["price_cents"]),
        )
        conn.execute("UPDATE products SET stock = stock - ? WHERE id = ?", (quantity, product["id"]))
    conn.commit()
    return jsonify(load_order(conn, order_id)), 201


@app.route("/orders", methods=["GET"])
def list_orders():
    conn = get_db()
    customer_id = request.args.get("customer_id")
    if customer_id:
        rows = db.fetch_all(conn, "SELECT * FROM orders WHERE customer_id = ? ORDER BY id", (customer_id,))
    else:
        rows = db.fetch_all(conn, "SELECT * FROM orders ORDER BY id")
    return jsonify(rows)


@app.route("/orders/<int:order_id>", methods=["GET"])
def get_order(order_id):
    order = load_order(get_db(), order_id)
    if order is None:
        return error("order not found", 404)
    return jsonify(order)


@app.route("/orders/<int:order_id>/status", methods=["PUT"])
def update_order_status(order_id):
    conn = get_db()
    order = load_order(conn, order_id)
    if order is None:
        return error("order not found", 404)
    new_status = (request.get_json(silent=True) or {}).get("status")
    if new_status not in pricing.ORDER_STATUSES:
        return error("unknown status: %s" % new_status, 400)
    if not pricing.can_transition(order["status"], new_status):
        return error("cannot change status from %s to %s" % (order["status"], new_status), 409)
    if new_status == "CANCELLED":
        for item in order["items"]:
            conn.execute("UPDATE products SET stock = stock + ? WHERE id = ?", (item["quantity"], item["product_id"]))
    conn.execute("UPDATE orders SET status = ?, updated_at = ? WHERE id = ?", (new_status, now_iso(), order_id))
    conn.commit()
    return jsonify(load_order(conn, order_id))


@app.route("/orders/<int:order_id>", methods=["DELETE"])
def delete_order(order_id):
    conn = get_db()
    order = db.fetch_one(conn, "SELECT status FROM orders WHERE id = ?", (order_id,))
    if order is None:
        return error("order not found", 404)
    if order["status"] != "CANCELLED":
        return error("only cancelled orders can be deleted", 409)
    conn.execute("DELETE FROM orders WHERE id = ?", (order_id,))
    conn.commit()
    return "", 204


# ------------------------------------------------- external-service routes

def get_rate(conn, currency):
    """Returns (rate, stale). Uses the cache while it is fresh, falls back to
    a stale cached value if the service is down."""
    currency = currency.upper()
    cached = db.fetch_one(conn, "SELECT * FROM exchange_rates WHERE currency = ?", (currency,))
    if cached:
        fetched = datetime.strptime(cached["fetched_at"], "%Y-%m-%dT%H:%M:%SZ")
        if datetime.now(timezone.utc).replace(tzinfo=None) - fetched < timedelta(minutes=app.config["RATE_CACHE_MINUTES"]):
            return cached["rate"], False
    try:
        rate = services.fetch_exchange_rate(currency)
    except services.ServiceError:
        if cached:
            return cached["rate"], True
        raise
    conn.execute(
        "INSERT OR REPLACE INTO exchange_rates (currency, rate, fetched_at) VALUES (?, ?, ?)",
        (currency, rate, now_iso()),
    )
    conn.commit()
    return rate, False


@app.route("/rates/<currency>", methods=["GET"])
def exchange_rate(currency):
    try:
        rate, stale = get_rate(get_db(), currency)
    except services.ServiceError as e:
        return error(str(e), 502)
    return jsonify({"base": "USD", "currency": currency.upper(), "rate": rate, "stale": stale})


@app.route("/orders/<int:order_id>/converted", methods=["GET"])
def converted_order_total(order_id):
    conn = get_db()
    order = db.fetch_one(conn, "SELECT * FROM orders WHERE id = ?", (order_id,))
    if order is None:
        return error("order not found", 404)
    currency = request.args.get("currency", "EUR")
    try:
        rate, stale = get_rate(conn, currency)
    except services.ServiceError as e:
        return error(str(e), 502)
    return jsonify({
        "order_id": order_id,
        "total_usd": pricing.format_money(order["total_cents"]),
        "currency": currency.upper(),
        "total_converted": pricing.convert_amount(order["total_cents"], rate),
        "stale": stale,
    })


@app.route("/lookup/postal/<country>/<postal_code>", methods=["GET"])
def postal_lookup(country, postal_code):
    try:
        place = services.lookup_postal_code(country, postal_code)
    except services.ServiceError as e:
        return error(str(e), 502)
    if place is None:
        return error("unknown postal code", 404)
    return jsonify(place)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
