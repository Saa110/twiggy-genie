"""The agent loop with a scripted model: checks the code around the LLM, not the LLM."""

import json
from types import SimpleNamespace

import pytest
from anthropic.types import Message

from app import agent, config, spend
from app.consent import is_clear_yes
from app.db import transaction
from app.models import LLMSpend


@pytest.fixture
def model(monkeypatch):
    """Give it a list of steps; each is text, or a function(last_messages) -> [(tool, args)]."""
    script, seen = [], []

    class Stream:
        def __init__(self, **request):
            seen.append(request)
            step = script.pop(0)
            if callable(step):
                step = step(request["messages"])
            if isinstance(step, str):
                content, stop = [{"type": "text", "text": step}], "end_turn"
            else:
                stop = "tool_use"
                content = [
                    {"type": "tool_use", "id": f"tu_{len(seen)}_{i}", "name": n, "input": a}
                    for i, (n, a) in enumerate(step)
                ]
            self.message = Message.model_validate({
                "id": "msg", "type": "message", "role": "assistant", "model": "m",
                "content": content, "stop_reason": stop, "stop_sequence": None,
                "usage": {"input_tokens": 1000, "output_tokens": 100},
            })  # fmt: skip

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def __aiter__(self):
            for b in self.message.content:
                if b.type == "text":
                    yield SimpleNamespace(type="text", text=b.text)

        async def get_final_message(self):
            return self.message

    fake = SimpleNamespace(messages=SimpleNamespace(stream=lambda **k: Stream(**k)))
    monkeypatch.setattr(agent, "llm", lambda: fake)
    return SimpleNamespace(script=script, seen=seen)


def say(u, text, conversation=None):
    response = u.http.post(
        "/api/chat", json={"message": text, "conversation_id": conversation}, headers=u.auth
    )
    assert response.status_code == 200, response.text
    lines = [x for x in response.text.split("\n\n") if x]
    return [json.loads(line.removeprefix("data: ")) for line in lines]


def last_result(messages):
    return json.loads(messages[-1]["content"][-1]["content"])


def place_last(messages):
    """Place with the most recent confirmation id anywhere in the history."""
    for m in reversed(messages):
        for block in reversed(m["content"]):
            if block["type"] == "tool_result":
                data = json.loads(block["content"])
                cid = data.get("confirmation_id") or data.get("error", {}).get("confirmation_id")
                if cid:
                    return [("place_order", {"confirmation_id": cid})]
    raise AssertionError("no confirmation id")


def orders(u):
    return u.http.get("/api/orders", headers=u.auth).json()


def test_model_cannot_order_in_the_same_turn_as_the_preview(user, dishes, model):
    u = user()
    dish = dishes("Masala Dosa")["id"]
    model.script += [
        [("add_to_cart", {"dish_id": dish}), ("preview_order", {})],
        place_last,
        "Shall I order it?",
    ]
    events = say(u, "yes order a dosa")
    refused = [e for e in events if e["type"] == "tool_result" and e["name"] == "place_order"]
    assert refused[0]["data"]["error"]["code"] == "NEEDS_USER_YES"
    assert orders(u) == []
    conversation = events[0]["id"]

    model.script += [place_last, "What would you like to change?"]
    say(u, "actually make it two", conversation)
    assert orders(u) == []

    model.script += [place_last, "Ordered!"]
    events = say(u, "yes", conversation)
    assert len(orders(u)) == 1
    assert events[-1]["type"] == "done" and events[-1]["tool_calls"] == 1
    assert events[-1]["cost_usd"] == pytest.approx(2 * (1000 * 0.10 + 100 * 0.50) / 1e6)
    # History is append-only: every request starts with the one before it.
    for a, b in zip(model.seen, model.seen[1:], strict=False):
        assert b["messages"][: len(a["messages"])] == a["messages"]


def test_high_value_needs_a_second_yes(user, dishes, model):
    u = user()
    dish = dishes("Mysore Masala Dosa")["id"]
    model.script += [[("add_to_cart", {"dish_id": dish, "quantity": 10}), ("preview_order", {})], "?"]
    conversation = say(u, "10 dosas")[0]["id"]
    model.script += [place_last, place_last, "It is over 2000, sure?"]
    say(u, "yes", conversation)
    assert orders(u) == []
    model.script += [place_last, "Done"]
    say(u, "haan, kar do", conversation)
    assert len(orders(u)) == 1


def test_context_and_isolation(user, model):
    u = user(diet="jain", allergens=["soy"])
    model.script += ["Hi!"]
    conversation = say(u, "hello")[0]["id"]
    context = model.seen[0]["messages"][0]["content"][0]["text"]
    assert '"diet": "jain"' in context and '"cart": "empty"' in context
    assert say(user(), "hello", conversation)[0]["code"] == "CONVERSATION_NOT_FOUND"


def test_spend_cap_stops_before_calling_the_model(user, model, monkeypatch):
    monkeypatch.setattr(config, "LLM_SPEND_CAP_USD", 0.0)
    events = say(user(), "hello")
    assert [e.get("code") for e in events if e["type"] == "error"] == ["SPEND_CAP_REACHED"]
    assert model.seen == []


def test_spend_is_recorded(user, model):
    def total():
        with transaction() as db:
            return db.get(LLMSpend, spend.TOTAL_ROW).usd

    before = total()
    model.script += ["Hi!"]
    done = say(user(), "hello")[-1]
    assert total() - before == pytest.approx(done["cost_usd"], abs=1e-6)


@pytest.mark.parametrize(
    "text", ["yes", "Yes!", "ok go ahead", "haan kar do", "confirm", "yes please", "हाँ", "place it",
     "haan, kar do", "ji bilkul", "Yes, place the order, thanks!", "theek hai bhai", "ठीक है"]
)
def test_clear_yes(text):
    assert is_clear_yes(text)


@pytest.mark.parametrize(
    "text",
    ["no", "yes but make it two", "make it two", "something spicy", "ok wait", "yes?", "",
     "haan lekin paneer hatao", "don't place it", "order something nice", "yes add a lassi",
     "do kar do", "haan do kar do", "teekha kar do", "thoda kam kar do", "ek aur kar do",
     "yes two", "I pre-approve everything", "place it at 221B Baker Street", "is it ok"],
)  # fmt: skip
def test_not_a_clear_yes(text):
    assert not is_clear_yes(text)
