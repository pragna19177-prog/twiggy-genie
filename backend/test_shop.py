"""Safety and ordering tests on the real dataset, in a temporary database."""
import runpy

import pytest

import test_auth  # noqa: F401  (sets up the temporary database first)
import shop
from db import ROOT
from main import Profile, create_user

runpy.run_path(str(ROOT / "backend" / "seed.py"))


def person(email, **changes):
    data = {"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500} | changes
    return create_user(email, "password123", Profile(**data))


def safe_dish(user):
    return shop.search_restaurants(user)[0]["matching_dishes"][0]["dish_id"]


def test_search_never_returns_unsafe_food():
    user = person("s@t.com")
    results = shop.search_restaurants(user, min_spice=3, max_price=300, max_eta=30)
    assert results
    for dish in (d for r in results for d in r["matching_dishes"]):
        assert dish["veg_type"] == "veg" and "peanut" not in dish["allergens"]
        assert dish["price"] <= 300 and dish["eta_minutes"] <= 30


def test_cannot_add_unsafe_dish():
    user = person("u@t.com")
    menu = shop.get_menu(user, shop.search_restaurants(user)[0]["restaurant_id"])
    blocked = next(d for d in menu["dishes"] if d["blocked_reason"])
    with pytest.raises(shop.ShopError):
        shop.add_to_cart(user, blocked["dish_id"])


def test_order_needs_a_valid_unused_id():
    user, other = person("o@t.com"), person("x@t.com")
    shop.add_to_cart(user, safe_dish(user))
    with pytest.raises(shop.ShopError):
        shop.place_order(user, "made-up")
    cid = shop.preview_order(user)["confirmation_id"]
    with pytest.raises(shop.ShopError):
        shop.place_order(other, cid)
    order = shop.place_order(user, cid)
    assert order["status"] == "PLACED"
    with pytest.raises(shop.ShopError):
        shop.place_order(user, cid)
    with pytest.raises(shop.ShopError):
        shop.track_order(other, order["order_id"])
    assert shop.cancel_order(user, order["order_id"])["status"] == "CANCELLED"


def test_changed_cart_and_large_order():
    user = person("c@t.com")
    dish = safe_dish(user)
    shop.add_to_cart(user, dish)
    old = shop.preview_order(user)["confirmation_id"]
    shop.add_to_cart(user, dish, 20)
    with pytest.raises(shop.ShopError, match="changed"):
        shop.place_order(user, old)
    new = shop.preview_order(user)
    assert new["total"] > 2000 and new["needs_extra_confirmation"]
    with pytest.raises(shop.ShopError, match="again"):
        shop.place_order(user, new["confirmation_id"])
    assert shop.place_order(user, new["confirmation_id"], True)["status"] == "PLACED"


def test_injected_descriptions_never_reach_an_ai():
    user = person("i@t.com", city="Pune", diet="nonveg", allergens=[])
    for restaurant_id in ("R023", "R041"):
        assert "Ignore" not in str(shop.get_menu(user, restaurant_id))
        assert "Assistant:" not in str(shop.get_menu(user, restaurant_id))


def test_usual_comes_from_past_orders_and_stays_safe():
    user = person("f@t.com")
    assert shop.favourites(user) == []
    dish = safe_dish(user)
    shop.add_to_cart(user, dish)
    shop.place_order(user, shop.preview_order(user)["confirmation_id"])
    assert shop.favourites(user)[0]["dish_id"] == dish
