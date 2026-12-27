"""Tests Genie's code rules with a pretend AI model, so no API key is needed."""
import json
from types import SimpleNamespace as NS

import httpx2

import test_shop  # noqa: F401  (temporary database with the dataset)
import genie
import guard

PROFILE = {"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500}


def call(name, **args):
    function = NS(name=name, arguments=json.dumps(args))
    tool_call = NS(id="c1", function=function, model_dump=lambda: {
        "id": "c1", "type": "function",
        "function": {"name": name, "arguments": function.arguments}})
    return NS(content="", tool_calls=[tool_call]), (100, 10)


async def pretend_model(messages, tools):
    assert "place_order" not in {t["function"]["name"] for t in tools}
    done = sum(m["role"] == "tool" for m in messages)
    if done == 0:
        return call("search_restaurants", max_price=300)
    if done == 1:
        found = json.loads(messages[-1]["content"])
        return call("add_to_cart", dish_id=found[0]["dishes"][0]["dish_id"])
    return call("preview_order")


def test_order_only_after_yes(monkeypatch, server_url):
    monkeypatch.setattr(genie, "ask_llm", pretend_model)
    with httpx2.Client(base_url=server_url, timeout=30) as http:
        token = http.post("/api/eval/token", json=PROFILE).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        def say(text):
            response = http.post("/api/chat", json={"message": text}, headers=headers)
            return json.loads(response.text.strip().splitlines()[-1])["text"]

        assert 'Type "yes"' in say("something tasty under 300")
        assert http.get("/api/cart", headers=headers).json()["items"]
        assert "Order placed" in say("Yes!")
        assert not http.get("/api/cart", headers=headers).json()["items"]


def test_yes_must_be_clear():
    assert genie.is_yes("Yes, please!")
    assert not genie.is_yes("yes but make it two")
    assert not genie.is_yes("no")


def test_spoken_rules_and_limits_are_read_by_code():
    assert guard.restrictions("No peanuts, I'm vegetarian") == ({"peanut"}, "veg")
    assert guard.restrictions("allergic to soy and eggs") == ({"soy", "egg"}, None)
    assert guard.restrictions("egg fried rice, I am non-vegetarian") == (set(), None)
    assert guard.limits(["spicy under 300 in 30 minutes"]) == (300, 30)
    assert guard.limits(["within 45 minutes"]) == (None, 45)


def test_hinglish_and_bare_number():
    assert guard.restrictions("bina peanut ke, main veg hoon") == ({"peanut"}, "veg")
    assert guard.restrictions("mujhe milk se allergy hai") == ({"dairy"}, None)
    assert guard.limits(["spicy khana 300 ke andar"]) == (300, None)
    assert guard.limits(["spicy under 300 in 30 minutes", "500"]) == (500, 30)


def test_raising_the_limit():
    assert guard.limits(["spicy under 300", "increase it to 600"]) == (600, None)
