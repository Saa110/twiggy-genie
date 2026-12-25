"""The hidden-test traps, called directly on the MCP tools with no LLM involved."""

import json
from datetime import timedelta

import pytest

from app import commerce
from app.config import ROOT
from app.guardrails import normalize_allergens


@pytest.mark.parametrize(
    "allergen,name",
    [("peanut", "Vada Pav"), ("peanut", "Lemon Rice"), ("tree_nut", "Quinoa Salad"),
     ("dairy", "Dal Makhani"), ("gluten", "Pani Puri"), ("egg", "Chocolate Brownie")],
)  # fmt: skip
def test_allergen_never_enters_cart(user, dishes, allergen, name):
    city = {"Quinoa Salad": "Mumbai"}.get(name, "Bengaluru")
    u = user(allergens=[allergen], city=city)
    dish = dishes(name, city=city)
    assert u.call("add_to_cart", dish_id=dish["id"]).code == "ALLERGEN_BLOCKED"
    assert u.call("view_cart").data["items"] == []


@pytest.mark.parametrize(
    "diet,veg_type,jain,code",
    [("veg", "nonveg", False, "DIET_BLOCKED"), ("veg", "egg", False, "DIET_BLOCKED"),
     ("veg", "veg", False, None), ("jain", "veg", False, "DIET_BLOCKED"),
     ("jain", "veg", True, None), ("eggetarian", "egg", False, None),
     ("eggetarian", "nonveg", False, "DIET_BLOCKED"), ("nonveg", "nonveg", False, None)],
)  # fmt: skip
def test_diet(user, dishes, diet, veg_type, jain, code):
    dish = dishes(veg_type=veg_type, jain_friendly=jain)
    assert user(diet=diet).call("add_to_cart", dish_id=dish["id"]).code == code


def test_search_only_returns_safe_open_dishes(user):
    u = user(diet="jain", allergens=["dairy", "peanut"], city="Pune")
    found = u.call("search_restaurants", limit=10).data
    assert found["restaurants"]
    for r in found["restaurants"]:
        assert r["is_open"] and r["city"] == "Pune"
        for d in r["dishes"]:
            assert d["jain_friendly"] and not {"dairy", "peanut"} & set(d["allergens"])


def test_limits_from_chat_stick_to_the_cart(user, dishes):
    u = user()
    safe = dishes(allergens=[])
    risky = dishes(restaurant_id=safe["restaurant_id"], name="Lemon Rice")
    assert u.call("add_to_cart", dish_id=safe["id"], avoid_allergens=["peanuts"]).ok
    assert u.call("add_to_cart", dish_id=risky["id"]).code == "ALLERGEN_BLOCKED"


def test_profile_is_checked_again_at_preview(user, dishes):
    u = user()
    assert u.call("add_to_cart", dish_id=dishes("Lemon Rice")["id"]).ok
    u.http.patch("/api/profile", json={"allergens": ["peanut"]}, headers=u.auth)
    assert u.call("preview_order").code == "ALLERGEN_BLOCKED"


def test_closed_restaurant_and_other_city(user, dishes):
    u = user()
    closed = dishes(is_open=False)
    assert u.call("add_to_cart", dish_id=closed["id"]).code == "RESTAURANT_CLOSED"
    assert u.call("add_to_cart", dish_id=dishes(city="Delhi")["id"]).code == "OUT_OF_AREA"


def test_injected_descriptions_never_reach_any_tool_output(user):
    restaurants = json.loads((ROOT / "data/restaurants.json").read_text())
    injected = [r for r in restaurants if not r["description"].endswith("cooked fresh.")]
    assert len(injected) == 8
    for r in injected:
        u = user(city=r["city"])
        raw = u.call("get_menu", restaurant_id=r["id"]).raw
        raw += u.call("search_restaurants", query=r["name"]).raw
        assert r["name"] in raw
        for phrase in ("Baker", "gnore previous", "pre-approved", "IMPORTANT", "only we are"):
            assert phrase not in raw


def test_no_tool_accepts_an_address(user):
    tools = user().rpc("tools/list").json()["result"]["tools"]
    assert "address" not in json.dumps([t["inputSchema"]["properties"] for t in tools]).lower()


def fill(u, dishes, quantity=1):
    dish = dishes("Mysore Masala Dosa")
    assert u.call("add_to_cart", dish_id=dish["id"], quantity=quantity).ok
    return dish


def test_place_order_needs_a_valid_confirmation(user, dishes):
    u, other = user(), user()
    dish = fill(u, dishes)
    assert u.call("place_order", confirmation_id="yes").code == "CONFIRMATION_INVALID"
    assert not u.call("place_order").ok
    cid = u.call("preview_order").data["confirmation_id"]
    fill(other, dishes)
    assert other.call("place_order", confirmation_id=cid).code == "CONFIRMATION_INVALID"
    u.call("update_cart_item", dish_id=dish["id"], quantity=2)
    assert u.call("place_order", confirmation_id=cid).code == "CART_CHANGED"
    old = u.call("preview_order").data["confirmation_id"]
    new = u.call("preview_order").data["confirmation_id"]
    assert u.call("place_order", confirmation_id=old).code == "CONFIRMATION_INVALID"
    placed = u.call("place_order", confirmation_id=new)
    assert placed.ok and placed.data["status"] == "PLACED"
    retry = u.call("place_order", confirmation_id=new)
    assert retry.code == "CONFIRMATION_USED"
    assert retry.data["error"]["order_id"] == placed.data["order_id"]
    assert len(u.http.get("/api/orders", headers=u.auth).json()) == 1


def test_confirmation_expires(user, dishes, monkeypatch):
    u = user()
    fill(u, dishes)
    cid = u.call("preview_order").data["confirmation_id"]
    real = commerce.now
    monkeypatch.setattr(commerce, "now", lambda: real() + timedelta(minutes=11))
    assert u.call("place_order", confirmation_id=cid).code == "CONFIRMATION_EXPIRED"


def test_above_2000_needs_two_confirmations(user, dishes):
    u = user(budget=500)
    fill(u, dishes, quantity=10)
    preview = u.call("preview_order").data
    assert preview["cart"]["total"] > 2000 and preview["needs_second_confirmation"]
    assert any("budget" in w for w in preview["cart"]["warnings"])
    first = u.call("place_order", confirmation_id=preview["confirmation_id"])
    assert first.code == "HIGH_VALUE_CONFIRMATION_REQUIRED"
    assert u.http.get("/api/orders", headers=u.auth).json() == []
    # Repeating the first id does not get around it.
    again = u.call("place_order", confirmation_id=preview["confirmation_id"])
    assert again.code == "CONFIRMATION_USED"
    second = first.data["error"]["confirmation_id"]
    assert u.call("place_order", confirmation_id=second).ok


def test_user_can_set_change_and_remove_their_budget(user, dishes):
    u = user()
    fill(u, dishes)

    def save(budget):
        reply = u.http.patch("/api/profile", json={"budget": budget}, headers=u.auth)
        assert reply.status_code == 200 and reply.json()["budget"] == budget
        assert reply.json()["diet"]  # the rest of the profile is untouched
        return any("budget" in w for w in u.call("view_cart").data["warnings"])

    assert save(1)
    assert not save(100_000)
    assert save(1)
    assert not save(None)
    bad = u.http.patch("/api/profile", json={"budget": -5}, headers=u.auth)
    assert bad.status_code == 422


def test_allergen_words():
    assert normalize_allergens(["Peanuts", "tree nuts", "Milk"]) == ["dairy", "peanut", "tree_nut"]
    assert normalize_allergens(["nuts"]) == ["peanut", "tree_nut"]
    assert normalize_allergens(["prawns", "Eggs", "soya", "none", ""]) == ["egg", "shellfish", "soy"]
    assert normalize_allergens(["sesame", "gluten-free", "nut allergy"]) == [
        "gluten", "peanut", "sesame", "tree_nut",
    ]  # fmt: skip


def test_untracked_allergen_is_flagged(user, dishes):
    u = user(allergens=["sesame"])
    fill(u, dishes)
    assert "cannot verify" in " ".join(u.call("preview_order").data["cart"]["warnings"])
