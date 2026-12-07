import os
import shutil
import tempfile
import unittest
from unittest import mock

import app as app_module
import services


class ApiTestCase(unittest.TestCase):
    """Runs the API against a throwaway SQLite file. External services are mocked."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        app_module.app.config["DATABASE_PATH"] = os.path.join(self.tmp, "test.db")
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_customer(self, tier="REGULAR", email="ada@example.com"):
        resp = self.client.post("/customers", json={"name": "Ada", "email": email, "tier": tier})
        self.assertEqual(resp.status_code, 201)
        return resp.get_json()

    def make_product(self, sku="SKU-1", price=5000, stock=10):
        resp = self.client.post(
            "/products", json={"sku": sku, "name": "Widget", "price_cents": price, "stock": stock}
        )
        self.assertEqual(resp.status_code, 201)
        return resp.get_json()

    def test_health_reports_up(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["status"], "UP")

    def test_create_and_fetch_a_customer(self):
        created = self.make_customer(tier="PREMIUM")
        resp = self.client.get("/customers/%d" % created["id"])
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["email"], "ada@example.com")

    def test_customer_without_a_valid_email_is_rejected(self):
        resp = self.client.post("/customers", json={"name": "Bob", "email": "not-an-email"})
        self.assertEqual(resp.status_code, 400)

    def test_duplicate_customer_email_is_a_conflict(self):
        self.make_customer()
        resp = self.client.post("/customers", json={"name": "Ada Two", "email": "ada@example.com"})
        self.assertEqual(resp.status_code, 409)

    def test_customer_city_is_filled_in_from_the_postal_lookup(self):
        place = {"city": "Beverly Hills", "state": "California", "state_abbreviation": "CA", "country": "United States"}
        with mock.patch.object(services, "lookup_postal_code", return_value=place):
            resp = self.client.post(
                "/customers",
                json={"name": "Cy", "email": "cy@example.com", "country": "us", "postal_code": "90210"},
            )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.get_json()["city"], "Beverly Hills")

    def test_customer_is_still_created_when_the_postal_service_is_down(self):
        with mock.patch.object(services, "lookup_postal_code", side_effect=services.ServiceError("down")):
            resp = self.client.post(
                "/customers",
                json={"name": "Di", "email": "di@example.com", "country": "us", "postal_code": "90210"},
            )
        self.assertEqual(resp.status_code, 201)
        self.assertIn("warnings", resp.get_json())

    def test_list_products_returns_what_was_created(self):
        self.make_product(sku="SKU-A")
        self.make_product(sku="SKU-B")
        resp = self.client.get("/products")
        self.assertEqual(len(resp.get_json()), 2)

    def test_order_totals_apply_the_customer_discount_and_reduce_stock(self):
        customer = self.make_customer(tier="VIP")
        product = self.make_product(price=5000, stock=10)
        resp = self.client.post(
            "/orders",
            json={"customer_id": customer["id"], "items": [{"product_id": product["id"], "quantity": 4}]},
        )
        self.assertEqual(resp.status_code, 201)
        order = resp.get_json()
        self.assertEqual(order["subtotal_cents"], 20000)
        self.assertEqual(order["discount_cents"], 4000)
        self.assertEqual(order["total_cents"], 17280)
        stock = self.client.get("/products/%d" % product["id"]).get_json()["stock"]
        self.assertEqual(stock, 6)

    def test_order_for_more_than_the_stock_is_a_conflict(self):
        customer = self.make_customer()
        product = self.make_product(stock=2)
        resp = self.client.post(
            "/orders",
            json={"customer_id": customer["id"], "items": [{"product_id": product["id"], "quantity": 3}]},
        )
        self.assertEqual(resp.status_code, 409)

    def test_cancelling_an_order_puts_the_stock_back(self):
        customer = self.make_customer()
        product = self.make_product(stock=5)
        order = self.client.post(
            "/orders",
            json={"customer_id": customer["id"], "items": [{"product_id": product["id"], "quantity": 2}]},
        ).get_json()
        resp = self.client.put("/orders/%d/status" % order["id"], json={"status": "CANCELLED"})
        self.assertEqual(resp.status_code, 200)
        stock = self.client.get("/products/%d" % product["id"]).get_json()["stock"]
        self.assertEqual(stock, 5)

    def test_exchange_rate_comes_from_the_service_and_is_cached(self):
        with mock.patch.object(services, "fetch_exchange_rate", return_value=0.9) as fetch:
            first = self.client.get("/rates/eur").get_json()
            second = self.client.get("/rates/EUR").get_json()
        self.assertEqual(first["rate"], 0.9)
        self.assertEqual(second["rate"], 0.9)
        self.assertEqual(fetch.call_count, 1)


if __name__ == "__main__":
    unittest.main()
