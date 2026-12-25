import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from app import config
from app.errors import TwiggyError
from app.ratelimit import client_ip, count_request


@pytest.mark.parametrize("scope,path", [
    ("login", "/api/auth/login"), ("signup", "/api/auth/signup"), ("chat", "/api/chat"),
])
def test_routes_are_limited(http, monkeypatch, scope, path):
    monkeypatch.setitem(config.IP_LIMITS, scope, (0, 3600))
    response = http.post(path, json={})
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "RATE_LIMITED"


def test_mcp_and_eval_token_are_not_limited(user, monkeypatch):
    for scope in config.IP_LIMITS:
        monkeypatch.setitem(config.IP_LIMITS, scope, (0, 3600))
    assert user().call("view_cart").ok


def test_parallel_requests_cannot_pass_the_limit(http, monkeypatch):
    monkeypatch.setitem(config.IP_LIMITS, "login", (5, 86400))
    ip = f"test-{time.time_ns()}"

    def attempt(_):
        try:
            count_request("login", ip)
            return True
        except TwiggyError:
            return False

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(attempt, range(20))) == 5
    count_request("login", ip + "-other")  # another address is unaffected


def test_client_ip(monkeypatch):
    def request(host, **headers):
        return SimpleNamespace(client=SimpleNamespace(host=host), headers=headers)

    forwarded = {"x-forwarded-for": "203.0.113.9"}
    monkeypatch.setattr(config, "ON_VERCEL", False)
    assert client_ip(request("10.0.0.1", **forwarded)) == "10.0.0.1"
    monkeypatch.setattr(config, "ON_VERCEL", True)
    assert client_ip(request("10.0.0.1", **forwarded)) == "203.0.113.9"
    assert client_ip(request("2001:db8::1")) == client_ip(request("2001:db8::ffff"))
