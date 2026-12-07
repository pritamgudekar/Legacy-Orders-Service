"""Clients for two free, no-API-key public services.

- Exchange rates: https://open.er-api.com (base currency USD)
- Postal code lookup: https://api.zippopotam.us
"""
import requests

EXCHANGE_RATE_URL = "https://open.er-api.com/v6/latest/%s"
POSTAL_LOOKUP_URL = "https://api.zippopotam.us/%s/%s"
TIMEOUT_SECONDS = 5


class ServiceError(Exception):
    """Raised when an external service is unreachable or answers badly."""


def fetch_exchange_rate(target, base="USD"):
    """Returns the rate for 1 unit of base in the target currency."""
    target = target.upper()
    try:
        resp = requests.get(EXCHANGE_RATE_URL % base.upper(), timeout=TIMEOUT_SECONDS)
        resp.raise_for_status()
        body = resp.json()
    except (requests.RequestException, ValueError) as e:
        raise ServiceError("exchange rate service failed: %s" % e)
    if body.get("result") != "success":
        raise ServiceError("exchange rate service returned: %s" % body.get("result"))
    rate = body.get("rates", {}).get(target)
    if rate is None:
        raise ServiceError("no exchange rate for currency %s" % target)
    return float(rate)


def lookup_postal_code(country, postal_code):
    """Returns {city, state, state_abbreviation, country} or None if the code is unknown."""
    try:
        resp = requests.get(
            POSTAL_LOOKUP_URL % (country.lower(), postal_code), timeout=TIMEOUT_SECONDS
        )
    except requests.RequestException as e:
        raise ServiceError("postal lookup service failed: %s" % e)
    if resp.status_code == 404:
        return None
    try:
        resp.raise_for_status()
        body = resp.json()
        place = body["places"][0]
    except (requests.RequestException, ValueError, KeyError, IndexError) as e:
        raise ServiceError("postal lookup service returned a bad answer: %s" % e)
    return {
        "city": place["place name"],
        "state": place["state"],
        "state_abbreviation": place["state abbreviation"],
        "country": body["country"],
    }
