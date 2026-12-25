import json
import os
import tempfile
from types import SimpleNamespace

# Must be set before app.config is imported. TEST_DATABASE_URL lets the suite run on Postgres.
_dir = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL") or f"sqlite:///{_dir}/test.db"
os.environ["ANTHROPIC_API_KEY"] = "test-key-never-sent"

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.seed import seed


@pytest.fixture(scope="session")
def http():
    seed()
    with TestClient(app) as client:
        yield client


class McpUser:
    """A fresh eval user calling tools over the real /mcp endpoint."""

    def __init__(self, http, **profile):
        self.http = http
        body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", **profile}
        response = http.post("/api/eval/token", json=body)
        assert response.status_code == 200, response.text
        self.token = response.json()["token"]
        self.auth = {"Authorization": f"Bearer {self.token}"}

    def rpc(self, method, params=None, headers=None):
        return self.http.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
            headers={
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": "2025-06-18",
                **(self.auth if headers is None else headers),
            },
        )

    def call(self, tool, **args):
        response = self.rpc("tools/call", {"name": tool, "arguments": args})
        assert response.status_code == 200, response.text
        result = response.json()["result"]
        data = result.get("structuredContent") or {"text": result["content"][0]["text"]}
        return SimpleNamespace(
            ok=not result.get("isError", False), data=data,
            code=(data.get("error") or {}).get("code"), raw=json.dumps(result),
        )  # fmt: skip


@pytest.fixture
def user(http):
    return lambda **profile: McpUser(http, **profile)


@pytest.fixture(scope="session")
def dishes():
    from app.config import ROOT

    restaurants = {
        r["id"]: r for r in json.loads((ROOT / "data/restaurants.json").read_text())
    }
    rows = json.loads((ROOT / "data/dishes.json").read_text())

    def find(name="", city="Bengaluru", is_open=True, **want):
        for d in rows:
            r = restaurants[d["restaurant_id"]]
            if (
                r["city"] == city and r["is_open"] == is_open and name.lower() in d["name"].lower()
                and all(d[k] == v for k, v in want.items())
            ):  # fmt: skip
                return d
        raise LookupError(name)

    return find
