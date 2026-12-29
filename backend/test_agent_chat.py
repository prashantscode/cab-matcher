import os
os.environ["DRIVERS_KEY"] = "drivers_test"   # must be set BEFORE importing store/api

import pytest
from fastapi.testclient import TestClient

import api
import store
from agent import ModelError, RuleBasedModel
from api import app, get_agent_model, get_tool_client
from gemini_model import GeminiModel
from places import PLACES

client = TestClient(app)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    def wipe():
        store.r.delete(store.KEY)
        for key in store.r.scan_iter(f"{store.KEY}:*"):
            store.r.delete(key)
    wipe()
    # The agent talks to the API through a client. In tests that client calls the app in-process.
    app.dependency_overrides[get_tool_client] = lambda: TestClient(app)
    app.dependency_overrides[get_agent_model] = lambda: RuleBasedModel()
    yield
    app.dependency_overrides.clear()
    wipe()


def put(driver_id, lat, lon):
    assert client.put(f"/drivers/{driver_id}/location", json={"lat": lat, "lon": lon}).status_code == 200


def busy_keys():
    return list(store.r.scan_iter(f"{store.KEY}:busy:*"))


def chat(message):
    return client.post("/agent/chat", json={"message": message})


def test_a_search_question_is_answered_with_drivers():
    lat, lon = PLACES["vijay nagar"]
    for i in range(3):
        put(f"d{i}", lat + 0.001 * (i + 1), lon)
    res = chat("2 nearest cabs to Vijay Nagar")
    body = res.json()
    assert res.status_code == 200
    assert body["answer"].startswith("The 2 nearest drivers to Vijay Nagar: d0 (")
    assert body["model"] == "rule-based"
    assert body["pending_booking"] is None
    assert body["trace"][0].startswith("tool call: find_nearest_drivers")


def test_a_booking_request_only_proposes_and_books_nothing():
    lat, lon = PLACES["palasia"]
    put("d0", lat + 0.001, lon)
    body = chat("book a cab from Palasia").json()
    assert body["pending_booking"] == {"lat": lat, "lon": lon}
    assert "confirm" in body["answer"].lower()
    assert busy_keys() == []                                   # nothing was booked by the chat
    assert client.get("/nearest", params={"lat": lat, "lon": lon}).json()["found"] == 1


def test_confirming_is_a_normal_booking_made_by_the_page_not_by_the_agent():
    lat, lon = PLACES["palasia"]
    put("d0", lat + 0.001, lon)
    pending = chat("book a cab from Palasia").json()["pending_booking"]
    booking = client.post("/bookings", json=pending)
    assert booking.status_code == 201 and booking.json()["driver_id"] == "d0"


def test_unknown_place_asks_where_you_are():
    body = chat("get me a cab to the moon").json()
    assert "Which area" in body["answer"] and body["pending_booking"] is None


def test_message_is_validated():
    assert chat("").status_code == 422
    assert chat("x" * 501).status_code == 422
    assert client.post("/agent/chat", json={}).status_code == 422


def test_a_failing_model_gives_a_friendly_answer_not_a_500():
    class Broken:
        model = "broken-model"

        def next_step(self, messages):
            raise ModelError("quota reached")

    app.dependency_overrides[get_agent_model] = lambda: Broken()
    res = chat("nearest cab to Rajwada")
    assert res.status_code == 200
    assert "quota reached" in res.json()["answer"]
    assert res.json()["model"] == "broken-model"


def test_model_choice_depends_on_the_api_key(monkeypatch):
    app.dependency_overrides.clear()
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    get_agent_model.cache_clear()
    assert isinstance(get_agent_model(), RuleBasedModel)

    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("GEMINI_MODEL", "my-model")
    get_agent_model.cache_clear()
    model = get_agent_model()
    assert isinstance(model, GeminiModel) and model.model == "my-model"
    get_agent_model.cache_clear()
