import time

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

REQUIRED = {
    "search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order",
    "track_order", "cancel_order",
}  # fmt: skip


def test_tools_and_schemas(user):
    tools = {t["name"]: t for t in user().rpc("tools/list").json()["result"]["tools"]}
    assert set(tools) == REQUIRED | {"update_cart_item"}
    for t in tools.values():
        assert t["description"] and t["inputSchema"]["type"] == "object"
        assert t["outputSchema"]["properties"]


def test_mcp_needs_a_valid_token(user):
    u = user()
    for headers in ({}, {"Authorization": "Bearer nope"}, {"Authorization": u.token}):
        response = u.rpc("tools/list", headers=headers)
        assert response.status_code == 401 and "Bearer" in response.headers["www-authenticate"]


def test_official_client(http, user):
    """The SDK's own client, which also validates results against the output schemas."""
    token = user(diet="veg").token

    async def go():
        from app.main import app

        web = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), headers={"Authorization": f"Bearer {token}"}
        )
        async with web, Client(streamable_http_client("http://t/mcp", http_client=web)) as c:
            found = await c.call_tool("search_restaurants", {"query": "dosa"})
            dish = found.structured_content["restaurants"][0]["dishes"][0]
            added = await c.call_tool("add_to_cart", {"dish_id": dish["dish_id"]})
            blocked = await c.call_tool("place_order", {"confirmation_id": "x"})
            return added, blocked

    added, blocked = http.portal.call(go)
    assert not added.is_error and blocked.is_error


def test_eval_token_contract(http):
    ok = http.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "bangalore", "budget": 500},
    )
    assert ok.status_code == 200 and set(ok.json()) == {"token"}
    for bad in ({"diet": "keto", "city": "Pune"}, {"diet": "veg", "city": "Paris"}):
        assert http.post("/api/eval/token", json=bad).status_code == 400


def test_signup_login_profile_tokens(http):
    name = f"user{time.time_ns()}"  # the suite may run again on the same database
    body = {"email": f"{name.upper()}@Example.com", "password": "correct horse", "diet": "veg", "city": "Pune",
            "allergens": ["nuts"], "budget": 400}  # fmt: skip
    http.cookies.clear()
    created = http.post("/api/auth/signup", json=body)
    assert created.status_code == 201 and "password" not in created.text
    assert "HttpOnly" in created.headers["set-cookie"]
    assert http.post("/api/auth/signup", json=body).status_code == 409
    changed = http.patch("/api/profile", json={"diet": "jain", "address": "12 MG Road"}).json()
    assert changed["diet"] == "jain" and changed["allergens"] == ["peanut", "tree_nut"]
    token = http.post("/api/tokens", json={"label": "Cursor"}).json()
    assert token["token"].startswith("twg_mcp_")
    assert http.get("/api/tokens").json()[0]["token"] is None
    auth = {"Authorization": f"Bearer {token['token']}"}
    assert http.get("/api/cart", headers=auth).status_code == 200
    assert http.delete(f"/api/tokens/{token['id']}").status_code == 204
    assert http.post("/api/auth/logout").status_code == 204
    http.cookies.clear()
    assert http.get("/api/cart", headers=auth).status_code == 401
    assert http.get("/api/profile").status_code == 401
    wrong = {"email": f"{name}@example.com", "password": "wrong"}
    assert http.post("/api/auth/login", json=wrong).status_code == 401
    right = {"email": f"{name}@example.com", "password": "correct horse"}
    assert http.post("/api/auth/login", json=right).status_code == 200
    http.cookies.clear()


def test_a_confirmation_can_only_win_once(user, dishes):
    """Many parallel place_order calls with one id create exactly one order."""
    from concurrent.futures import ThreadPoolExecutor

    u = user()
    u.call("add_to_cart", dish_id=dishes("Masala Dosa")["id"])
    cid = u.call("preview_order").data["confirmation_id"]
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: _place(u, cid), range(8)))
    assert sum(results) == 1
    assert len(u.http.get("/api/orders", headers=u.auth).json()) == 1


def _place(u, cid):
    try:
        return u.call("place_order", confirmation_id=cid).ok
    except AssertionError:  # SQLite may answer "database is locked"; that is also not an order
        return False


