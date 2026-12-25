import os
os.environ["DRIVERS_KEY"] = "drivers_test"   # must be set BEFORE importing store/api

import httpx
import pytest
from fastapi.testclient import TestClient

import store
from agent import MAX_K, RuleBasedModel, Step, run_agent
from api import app
from places import PLACES, find_place

api_client = TestClient(app)


class SpyClient:
    """Wraps a client and counts how many API calls the agent really made."""
    def __init__(self, inner):
        self.inner, self.calls = inner, 0

    def get(self, *args, **kwargs):
        self.calls += 1
        return self.inner.get(*args, **kwargs)


class DeadClient:
    def get(self, *args, **kwargs):
        raise httpx.ConnectError("connection refused")


@pytest.fixture(autouse=True)
def clean_store():
    store.r.delete(store.KEY)
    yield
    store.r.delete(store.KEY)


def put_driver(driver_id, lat, lon):
    assert api_client.put(f"/drivers/{driver_id}/location", json={"lat": lat, "lon": lon}).status_code == 200


# ---------------------------------------------------------------- places

def test_every_place_is_inside_indore():
    for name, (lat, lon) in PLACES.items():
        assert 22.5 < lat < 22.9 and 75.7 < lon < 76.0, name


def test_find_place_prefers_the_longest_match_and_ignores_case():
    assert find_place("Cab near VIJAY NAGAR please")[0] == "vijay nagar"
    assert find_place("somewhere else entirely") is None


# ---------------------------------------------------------------- the stand-in model

@pytest.mark.parametrize("text, k", [
    ("3 nearest cabs to Rajwada", 3),
    ("closest 5 drivers near Palasia", 5),
    ("find me two cabs at the airport", 2),
    ("nearest cab to Rajwada", 3),            # default
    ("show 50 nearest drivers to Rajwada", 50),   # the model passes it on; validation is the guard
])
def test_model_reads_place_and_count(text, k):
    step = RuleBasedModel().next_step([{"role": "user", "content": text}])
    assert step.tool_name == "find_nearest_drivers"
    assert step.tool_args["k"] == k


def test_model_reads_explicit_coordinates():
    step = RuleBasedModel().next_step([{"role": "user", "content": "2 nearest cabs to 22.75, 75.89"}])
    assert step.tool_args == {"lat": 22.75, "lon": 75.89, "k": 2}


# ---------------------------------------------------------------- the whole loop

def test_end_to_end_lists_the_nearest_drivers_in_order():
    lat, lon = PLACES["vijay nagar"]
    for i in range(6):
        put_driver(f"d{i}", lat + i * 0.002, lon)
    spy = SpyClient(api_client)
    result = run_agent("3 nearest cabs to Vijay Nagar", RuleBasedModel(), spy)
    assert spy.calls == 1
    assert result.answer.startswith("The 3 nearest drivers to Vijay Nagar: d0 (")
    assert result.answer.index("d0") < result.answer.index("d1") < result.answer.index("d2")
    assert "d3" not in result.answer
    assert result.trace[0].startswith("tool call: find_nearest_drivers")


def test_single_driver_uses_singular_wording():
    put_driver("only", *PLACES["rajwada"])
    result = run_agent("nearest cab to Rajwada, just 1", RuleBasedModel(), api_client)
    assert "The 1 nearest driver to Rajwada: only (" in result.answer


def test_no_drivers_is_reported_plainly():
    result = run_agent("nearest cab to Palasia", RuleBasedModel(), api_client)
    assert result.answer == "No drivers found near Palasia right now."


def test_unknown_place_asks_instead_of_guessing():
    spy = SpyClient(api_client)
    result = run_agent("get me a cab to the moon", RuleBasedModel(), spy)
    assert spy.calls == 0
    assert "Which area" in result.answer and "rajwada" in result.answer


def test_off_topic_text_makes_no_api_call():
    spy = SpyClient(api_client)
    result = run_agent("what is the weather", RuleBasedModel(), spy)
    assert spy.calls == 0
    assert "nearest drivers" in result.answer


def test_too_many_drivers_is_rejected_before_the_api_is_called():
    spy = SpyClient(api_client)
    result = run_agent("show 50 nearest drivers to Rajwada", RuleBasedModel(), spy)
    assert spy.calls == 0                      # the API would have accepted 50; the agent did not
    assert f"1 to {MAX_K}" in result.answer
    assert any(line.startswith("rejected arguments") for line in result.trace)


# ---------------------------------------------------------------- a misbehaving model

class BadCoordsModel:
    def next_step(self, messages):
        if messages[-1]["role"] == "user":
            return Step(tool_name="find_nearest_drivers", tool_args={"lat": 999, "lon": 75.8, "k": 3})
        return Step(text="gave up: " + messages[-1]["content"]["error"])


class WrongToolModel:
    def next_step(self, messages):
        if messages[-1]["role"] == "user":
            return Step(tool_name="delete_all_drivers", tool_args={})
        return Step(text=messages[-1]["content"]["error"])


class NeverStopsModel:
    def next_step(self, messages):
        return Step(tool_name="find_nearest_drivers", tool_args={"lat": 22.7, "lon": 75.8, "k": 1})


def test_impossible_latitude_from_the_model_never_reaches_the_api():
    spy = SpyClient(api_client)
    result = run_agent("anything", BadCoordsModel(), spy)
    assert spy.calls == 0
    assert "lat" in result.answer


def test_unknown_tool_is_refused():
    spy = SpyClient(api_client)
    result = run_agent("anything", WrongToolModel(), spy)
    assert spy.calls == 0
    assert result.answer == "unknown tool 'delete_all_drivers'"


def test_a_model_that_never_stops_is_cut_off():
    spy = SpyClient(api_client)
    result = run_agent("anything", NeverStopsModel(), spy, max_steps=3)
    assert spy.calls == 3
    assert "could not finish" in result.answer
    assert result.trace[-1] == "stopped after 3 steps"


# ---------------------------------------------------------------- the API misbehaving

def test_api_down_gives_a_friendly_answer_not_a_crash():
    result = run_agent("nearest cab to Rajwada", RuleBasedModel(), DeadClient())
    assert "could not be reached" in result.answer
    assert "ConnectError" in result.answer


def test_api_error_status_is_reported(monkeypatch):
    # Redis failing makes the real API return 503; the agent should say so.
    import redis
    monkeypatch.setattr(store, "nearest", lambda *a, **k: (_ for _ in ()).throw(redis.exceptions.ConnectionError("down")))
    result = run_agent("nearest cab to Rajwada", RuleBasedModel(), api_client)
    assert "status 503" in result.answer
