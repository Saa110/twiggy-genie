from datetime import timedelta

import pytest

from app import commerce
from app.geo import delivery_fee, eta_minutes


@pytest.mark.parametrize(
    "subtotal,km,fee", [(100, 5, 25), (250, 5, 25), (251, 5, 0), (100, 0, 10), (249, 2.5, 18)]
)
def test_delivery_fee(subtotal, km, fee):
    assert delivery_fee(subtotal, km) == fee


def test_eta():
    assert eta_minutes(10, 25) == 70


def test_filters(user):
    u = user(diet="veg", allergens=["peanut"])
    data = u.call("search_restaurants", min_spice=3, max_total=300, max_eta_minutes=30, limit=10).data
    assert data["restaurants"]
    for r in data["restaurants"]:
        for d in r["dishes"]:
            assert d["spice_level"] >= 3 and d["total_for_one"] <= 300 and d["eta_minutes"] <= 30
            assert d["veg_type"] == "veg" and "peanut" not in d["allergens"]
    rated = u.call("search_restaurants", min_rating=4.5, cuisine="dessert", max_price=150).data
    for r in rated["restaurants"]:
        assert r["rating"] >= 4.5 and r["cuisine"] == "Desserts"
        assert all(d["price"] <= 150 for d in r["dishes"])


def test_impossible_requests_explain_themselves(user):
    soy = user(diet="veg", allergens=["soy"], city="Pune").call("search_restaurants", cuisine="Chinese")
    assert soy.data["restaurants"] == [] and "soy" in " ".join(soy.data["notes"])
    pune = user(city="Pune").call("search_restaurants", query="paneer biryani").data
    assert pune["restaurants"] == [] and "No restaurant in Pune" in pune["notes"][0]
    house = user().call("search_restaurants", query="Spice House 7").data
    assert house["restaurants"] == [] and "similar name" in " ".join(house["notes"])


def test_blocked_dishes_are_named(user):
    data = user(allergens=["egg"]).call("search_restaurants", query="egg fried rice").data
    assert data["restaurants"] == []
    assert any("Egg Fried Rice" in n and "contain egg" in n for n in data["notes"])


def test_near_misses(user):
    data = user(diet="veg").call("search_restaurants", query="masala dosa", max_price=50).data
    assert not data["restaurants"] and data["near_misses"][0]["missed"].startswith("price")


def test_cart_edits_and_one_restaurant(user, dishes):
    u = user()
    dosa = dishes("Masala Dosa")
    other = next(
        d for d in (dishes("Peanut Chikki"), dishes("Rasmalai"))
        if d["restaurant_id"] != dosa["restaurant_id"]
    )  # fmt: skip
    u.call("add_to_cart", dish_id=dosa["id"])
    assert u.call("add_to_cart", dish_id=dosa["id"]).data["items"][0]["quantity"] == 2
    assert u.call("add_to_cart", dish_id=other["id"]).code == "CART_RESTAURANT_CONFLICT"
    cart = u.call("update_cart_item", dish_id=dosa["id"], quantity=1).data
    assert cart["total"] == cart["subtotal"] + cart["delivery_fee"]
    assert cart["delivery_fee"] == 0 or cart["subtotal"] <= 250
    assert u.call("update_cart_item", dish_id=dosa["id"], quantity=0).data["items"] == []
    assert u.call("update_cart_item", dish_id=dosa["id"], quantity=1).code == "NOT_IN_CART"
    for bad in (0, -1, 51):
        assert u.call("add_to_cart", dish_id=dosa["id"], quantity=bad).code == "INVALID_QUANTITY"
    assert u.call("preview_order").code == "CART_EMPTY"


def test_order_lifecycle_and_cancel(user, dishes, monkeypatch):
    u = user()

    def order():
        u.call("add_to_cart", dish_id=dishes("Masala Dosa")["id"])
        cid = u.call("preview_order").data["confirmation_id"]
        return u.call("place_order", confirmation_id=cid).data["order_id"]

    oid = order()
    real = commerce.now
    seen = []
    for seconds in (0, 25, 60, 140, 250):
        monkeypatch.setattr(commerce, "now", lambda s=seconds: real() + timedelta(seconds=s))
        seen.append(u.call("track_order").data["status"])
    assert seen == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    assert u.call("cancel_order", order_id=oid).code == "CANNOT_CANCEL"
    monkeypatch.setattr(commerce, "now", real)
    oid = order()
    assert u.call("cancel_order", order_id=oid).data["status"] == "CANCELLED"
    assert u.call("cancel_order", order_id=oid).code == "CANNOT_CANCEL"
    assert user().call("track_order", order_id=oid).code == "ORDER_NOT_FOUND"
