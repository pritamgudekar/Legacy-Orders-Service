"""Pricing and order rules. Pure functions, no I/O."""

DISCOUNT_RATES = {
    "REGULAR": 0.0,
    "PREMIUM": 0.10,
    "VIP": 0.20,
}

ORDER_STATUSES = ("NEW", "PAID", "SHIPPED", "CANCELLED")

ALLOWED_TRANSITIONS = {
    "NEW": ("PAID", "CANCELLED"),
    "PAID": ("SHIPPED", "CANCELLED"),
    "SHIPPED": (),
    "CANCELLED": (),
}


def discount_rate(tier):
    if tier not in DISCOUNT_RATES:
        raise ValueError("unknown customer tier: %s" % tier)
    return DISCOUNT_RATES[tier]


def apply_discount(amount_cents, tier):
    """Returns the discount (in cents) for an amount."""
    return int(amount_cents * discount_rate(tier) + 0.5)


def calculate_order_totals(lines, tier, tax_rate):
    """lines is a list of (unit_price_cents, quantity) pairs.

    Tax is charged on the discounted amount.
    """
    subtotal = 0
    for unit_price, quantity in lines:
        subtotal += unit_price * quantity
    discount = apply_discount(subtotal, tier)
    taxable = subtotal - discount
    tax = int(taxable * tax_rate + 0.5)
    return {
        "subtotal_cents": subtotal,
        "discount_cents": discount,
        "tax_cents": tax,
        "total_cents": taxable + tax,
    }


def convert_amount(amount_cents, rate):
    """Converts cents in the base currency to a decimal amount in another currency."""
    return round(amount_cents / 100.0 * rate, 2)


def can_transition(current, new):
    return new in ALLOWED_TRANSITIONS.get(current, ())


def format_money(amount_cents):
    return "$%d.%02d" % (amount_cents // 100, amount_cents % 100)
