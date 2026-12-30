import os
os.environ["DRIVERS_KEY"] = "drivers_test"

import pytest
from fastapi.testclient import TestClient

import ratelimit
import store
from agent import RuleBasedModel
from api import app, get_agent_model, get_tool_client

client = TestClient(app)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    def wipe():
        for key in store.r.scan_iter(f"{store.KEY}*"):
            store.r.delete(key)
    wipe()
    app.dependency_overrides[get_tool_client] = lambda: TestClient(app)
    app.dependency_overrides[get_agent_model] = lambda: RuleBasedModel()
    monkeypatch.setattr(ratelimit, "CHAT_LIMIT", 3)
    yield
    app.dependency_overrides.clear()
    wipe()


def chat():
    return client.post("/agent/chat", json={"message": "nearest cab to Palasia"})


def test_requests_up_to_the_limit_pass_then_429():
    assert [chat().status_code for _ in range(3)] == [200, 200, 200]
    res = chat()
    assert res.status_code == 429
    assert "Too many" in res.json()["detail"]
    assert 1 <= int(res.headers["retry-after"]) <= ratelimit.CHAT_WINDOW_SECONDS


def test_the_counter_expires_so_the_caller_can_try_again():
    for _ in range(4):
        chat()
    assert chat().status_code == 429
    for key in store.r.scan_iter(f"{store.KEY}:rl:*"):
        assert 0 < store.r.ttl(key) <= ratelimit.CHAT_WINDOW_SECONDS    # never lives forever
        store.r.delete(key)                                             # pretend the window passed
    assert chat().status_code == 200


def test_each_caller_has_its_own_counter():
    for _ in range(3):
        assert ratelimit.hit("chat", "1.1.1.1", 3, 60)[0]
    assert not ratelimit.hit("chat", "1.1.1.1", 3, 60)[0]
    assert ratelimit.hit("chat", "2.2.2.2", 3, 60)[0]


def test_other_endpoints_are_not_limited():
    for _ in range(10):
        assert client.get("/health").status_code == 200
    for _ in range(5):
        chat()
    assert client.get("/nearest", params={"lat": 22.7, "lon": 75.8}).status_code in (200, 404)


def test_a_burst_of_threads_lets_in_exactly_the_limit():
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(20) as pool:
        results = list(pool.map(lambda _: ratelimit.hit("chat", "9.9.9.9", 5, 60)[0], range(40)))
    assert results.count(True) == 5
