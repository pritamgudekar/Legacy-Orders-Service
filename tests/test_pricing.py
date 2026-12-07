import pytest

import pricing


def test_regular_customer_gets_no_discount():
    assert pricing.apply_discount(10000, "REGULAR") == 0


def test_premium_customer_gets_ten_percent_discount():
    assert pricing.apply_discount(10000, "PREMIUM") == 1000


def test_vip_customer_gets_twenty_percent_discount():
    assert pricing.apply_discount(10000, "VIP") == 2000


def test_unknown_tier_is_rejected():
    with pytest.raises(ValueError):
        pricing.discount_rate("GOLD")


def test_order_totals_for_a_vip_customer():
    totals = pricing.calculate_order_totals([(5000, 2), (2500, 4)], "VIP", 0.08)
    assert totals["subtotal_cents"] == 20000
    assert totals["discount_cents"] == 4000
    assert totals["tax_cents"] == 1280
    assert totals["total_cents"] == 17280


def test_order_totals_for_an_empty_order_are_zero():
    totals = pricing.calculate_order_totals([], "REGULAR", 0.08)
    assert totals["total_cents"] == 0


def test_a_new_order_can_be_paid_or_cancelled():
    assert pricing.can_transition("NEW", "PAID")
    assert pricing.can_transition("NEW", "CANCELLED")


def test_a_shipped_order_cannot_change_status():
    assert not pricing.can_transition("SHIPPED", "CANCELLED")
