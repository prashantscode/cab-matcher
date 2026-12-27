import os
os.environ["DRIVERS_KEY"] = "drivers_test"   # must be set BEFORE importing store/api

import json

import httpx
import pytest
from fastapi.testclient import TestClient

import store
from agent import TOOLS, ModelError, Step, run_agent
from api import app
from gemini_model import GeminiModel, clean_schema, tool_declarations, to_gemini_contents
from list_models import list_models
from places import PLACES

SECRET = "SECRET-KEY-123"
api_client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_store():
    store.r.delete(store.KEY)
    yield
    store.r.delete(store.KEY)


def fake_gemini(handler):
    """A GeminiModel whose HTTP calls go to `handler(request) -> httpx.Response`, not the internet."""
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GeminiModel(SECRET, "test-model", client=client, sleep=lambda seconds: None)


def reply(parts, status=200):
    return httpx.Response(status, json={"candidates": [{"content": {"role": "model", "parts": parts},
                                                        "finishReason": "STOP"}]})


def call_part(name, args, signature=None):
    part = {"functionCall": {"name": name, "args": args}}
    if signature:
        part["thoughtSignature"] = signature
    return part


USER = [{"role": "user", "content": "3 nearest cabs to Vijay Nagar"}]


# ---------------------------------------------------------------- what we send

def test_request_shape_and_key_in_header_not_url():
    seen = {}

    def handler(request):
        seen["url"], seen["headers"], seen["body"] = str(request.url), request.headers, json.loads(request.content)
        return reply([{"text": "ok"}])

    fake_gemini(handler).next_step(USER)
    assert seen["url"] == "https://generativelanguage.googleapis.com/v1beta/models/test-model:generateContent"
    assert seen["headers"]["x-goog-api-key"] == SECRET
    assert SECRET not in seen["url"]
    body = seen["body"]
    assert body["contents"] == [{"role": "user", "parts": [{"text": "3 nearest cabs to Vijay Nagar"}]}]
    assert "lookup_place" in body["systemInstruction"]["parts"][0]["text"]
    names = [d["name"] for d in body["tools"][0]["functionDeclarations"]]
    assert names == ["lookup_place", "find_nearest_drivers", "book_driver"]


def test_schema_is_cleaned_to_what_gemini_accepts():
    banned = {"title", "$defs", "default", "anyOf", "additionalProperties"}

    def keys(node):
        if isinstance(node, dict):
            for k, v in node.items():
                yield k
                yield from keys(v)
        elif isinstance(node, list):
            for v in node:
                yield from keys(v)

    decls = tool_declarations()[0]["functionDeclarations"]
    assert not banned & set(keys(decls))
    nearest = next(d for d in decls if d["name"] == "find_nearest_drivers")
    assert nearest["parameters"]["properties"]["k"]["maximum"] == 10
    assert nearest["parameters"]["required"] == ["lat", "lon"]
    assert clean_schema({"title": "x", "type": "object"}) == {"type": "object"}


def test_history_is_converted_and_thought_signature_is_echoed_back():
    signed = call_part("lookup_place", {"name": "Vijay Nagar"}, signature="SIG-A")
    messages = USER + [
        {"role": "assistant", "tool_call": {"name": "lookup_place", "arguments": {"name": "Vijay Nagar"}}, "raw": signed},
        {"role": "tool", "name": "lookup_place", "content": {"name": "Vijay Nagar", "lat": 22.7533, "lon": 75.8937}},
    ]
    contents = to_gemini_contents(messages)
    assert contents[1] == {"role": "model", "parts": [signed]}
    assert contents[1]["parts"][0]["thoughtSignature"] == "SIG-A"
    assert contents[2] == {"role": "user", "parts": [{"functionResponse": {
        "name": "lookup_place", "response": {"name": "Vijay Nagar", "lat": 22.7533, "lon": 75.8937}}}]}


# ---------------------------------------------------------------- what we read back

def test_function_call_becomes_a_tool_step_and_keeps_the_raw_part():
    part = call_part("lookup_place", {"name": "Rajwada"}, signature="SIG-A")
    step = fake_gemini(lambda r: reply([{"text": "thinking...", "thought": True}, part])).next_step(USER)
    assert (step.tool_name, step.tool_args) == ("lookup_place", {"name": "Rajwada"})
    assert step.raw == part


def test_text_answer_skips_thought_parts():
    step = fake_gemini(lambda r: reply([{"text": "hidden", "thought": True}, {"text": "Hello "}, {"text": "there."}])).next_step(USER)
    assert step.tool_name is None
    assert step.text == "Hello there."


# ---------------------------------------------------------------- things going wrong

@pytest.mark.parametrize("status, expected", [
    (429, "rate limit"),
    (403, "API key"),
    (401, "API key"),
    (404, "list_models.py"),
    (500, "HTTP 500"),
    (503, "overloaded"),
])
def test_http_errors_become_clear_model_errors_without_leaking_the_key(status, expected):
    model = fake_gemini(lambda r: httpx.Response(status, json={"error": {"message": f"bad {SECRET}"}} if status == 500 else {}))
    with pytest.raises(ModelError) as e:
        model.next_step(USER)
    assert expected in str(e.value)
    if status != 500:
        assert SECRET not in str(e.value)


def test_api_error_message_is_included_for_a_400():
    model = fake_gemini(lambda r: httpx.Response(400, json={"error": {"message": "Missing thought_signature"}}))
    with pytest.raises(ModelError, match="Missing thought_signature"):
        model.next_step(USER)


def test_network_failure_is_a_model_error():
    def handler(request):
        raise httpx.ConnectError("no route")
    with pytest.raises(ModelError, match="ConnectError"):
        fake_gemini(handler).next_step(USER)


def test_blocked_prompt_and_empty_answers_are_model_errors():
    blocked = fake_gemini(lambda r: httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}))
    with pytest.raises(ModelError, match="SAFETY"):
        blocked.next_step(USER)
    empty = fake_gemini(lambda r: reply([]))
    with pytest.raises(ModelError, match="empty"):
        empty.next_step(USER)
    notjson = fake_gemini(lambda r: httpx.Response(200, text="<html>"))
    with pytest.raises(ModelError, match="not JSON"):
        notjson.next_step(USER)


def test_an_empty_key_is_refused_up_front():
    with pytest.raises(ValueError):
        GeminiModel("")


# ---------------------------------------------------------------- the whole loop with a scripted Gemini

def test_full_two_tool_conversation_sends_signatures_back_each_time():
    lat, lon = PLACES["vijay nagar"]
    for i in range(5):
        api_client.put(f"/drivers/d{i}/location", json={"lat": lat + i * 0.002, "lon": lon})
    requests_seen = []

    def handler(request):
        body = json.loads(request.content)
        requests_seen.append(body["contents"])
        n = len(requests_seen)
        if n == 1:
            return reply([call_part("lookup_place", {"name": "Vijay Nagar"}, "SIG-A")])
        if n == 2:
            return reply([call_part("find_nearest_drivers", {"lat": lat, "lon": lon, "k": 3}, "SIG-B")])
        return reply([{"text": "Closest are d0, d1 and d2."}])

    result = run_agent("3 nearest cabs to Vijay Nagar", fake_gemini(handler), api_client)

    assert result.answer == "Closest are d0, d1 and d2."
    assert result.api_calls == 1
    assert len(requests_seen) == 3
    # Request 2 must carry signature A, request 3 must carry A and B, plus the tool results.
    third = requests_seen[2]
    signatures = [p.get("thoughtSignature") for c in third for p in c["parts"] if "functionCall" in p]
    assert signatures == ["SIG-A", "SIG-B"]
    responses = [p["functionResponse"]["name"] for c in third for p in c["parts"] if "functionResponse" in p]
    assert responses == ["lookup_place", "find_nearest_drivers"]
    assert result.trace[1].startswith("tool result: Vijay Nagar at (22.7533")
    assert result.trace[3] == "tool result: 3 drivers"


def test_unknown_place_from_lookup_goes_back_to_the_model_as_an_error():
    calls = []

    def handler(request):
        calls.append(json.loads(request.content)["contents"])
        if len(calls) == 1:
            return reply([call_part("lookup_place", {"name": "Atlantis"}, "SIG-A")])
        return reply([{"text": "I only know a few places."}])

    result = run_agent("cab near Atlantis", fake_gemini(handler), api_client)
    assert result.api_calls == 0
    last_response = calls[1][-1]["parts"][0]["functionResponse"]["response"]
    assert "unknown place 'Atlantis'" in last_response["error"] and "rajwada" in last_response["error"]
    assert result.answer == "I only know a few places."


def test_hallucinated_arguments_from_the_llm_never_reach_the_api():
    def handler(request):
        return reply([call_part("find_nearest_drivers", {"lat": 22.7, "lon": 75.8, "k": 500}, "SIG-A")])

    result = run_agent("give me everything", fake_gemini(handler), api_client, max_steps=2)
    assert result.api_calls == 0
    assert any(line.startswith("rejected arguments") for line in result.trace)


def test_model_error_becomes_a_friendly_answer_not_a_crash():
    model = fake_gemini(lambda r: httpx.Response(429, json={}))
    result = run_agent("nearest cab to Rajwada", model, api_client)
    assert "could not answer right now" in result.answer and "rate limit" in result.answer
    assert SECRET not in result.answer and not any(SECRET in line for line in result.trace)


def test_lookup_place_arguments_are_validated_too():
    class Model:
        def next_step(self, messages):
            if messages[-1]["role"] == "user":
                return Step(tool_name="lookup_place", tool_args={"name": ""})
            return Step(text=messages[-1]["content"]["error"])
    result = run_agent("x", Model(), api_client)
    assert result.answer.startswith("invalid arguments (name:")


# ---------------------------------------------------------------- list_models

def test_list_models_keeps_only_text_generating_gemini_models_and_follows_pages():
    pages = {
        None: {"models": [
            {"name": "models/gemini-b", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/embedding-001", "supportedGenerationMethods": ["embedContent"]},
        ], "nextPageToken": "p2"},
        "p2": {"models": [
            {"name": "models/gemini-a", "supportedGenerationMethods": ["generateContent", "countTokens"]},
            {"name": "models/gemini-tts", "supportedGenerationMethods": ["predict"]},
        ]},
    }
    client = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json=pages[r.url.params.get("pageToken")])))
    assert list_models(client, SECRET) == ["gemini-a", "gemini-b"]


# ---------------------------------------------------------------- retries

def retrying_model(statuses, waits, headers=None):
    """A model whose server answers with `statuses` in order (then 200 'ok'), recording each pause."""
    calls = []

    def handler(request):
        calls.append(request)
        status = statuses[len(calls) - 1] if len(calls) <= len(statuses) else 200
        if status == 200:
            return reply([{"text": "ok"}])
        return httpx.Response(status, json={}, headers=headers or {})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GeminiModel(SECRET, "test-model", client=client, sleep=waits.append), calls


def test_a_busy_server_is_retried_and_then_succeeds():
    waits = []
    model, calls = retrying_model([503, 503], waits)
    assert model.next_step(USER).text == "ok"
    assert len(calls) == 3
    assert waits == [1.0, 3.0]


def test_gives_up_after_three_attempts_with_a_clear_message():
    waits = []
    model, calls = retrying_model([503, 503, 503, 503], waits)
    with pytest.raises(ModelError, match="overloaded"):
        model.next_step(USER)
    assert len(calls) == 3
    assert len(waits) == 2


def test_rate_limit_is_retried_too_and_retry_after_is_respected_but_capped():
    waits = []
    model, calls = retrying_model([429, 429], waits, headers={"retry-after": "7"})
    assert model.next_step(USER).text == "ok"
    assert waits == [7.0, 7.0]
    waits2 = []
    model2, _ = retrying_model([429, 200], waits2, headers={"retry-after": "600"})
    model2.next_step(USER)
    assert waits2 == [10.0]


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_mistakes_on_our_side_are_not_retried(status):
    waits = []
    model, calls = retrying_model([status, status, status], waits)
    with pytest.raises(ModelError):
        model.next_step(USER)
    assert len(calls) == 1 and waits == []


def test_network_errors_are_retried_then_reported():
    attempts = []

    def handler(request):
        attempts.append(1)
        raise httpx.ConnectTimeout("slow")

    waits = []
    model = GeminiModel(SECRET, "m", client=httpx.Client(transport=httpx.MockTransport(handler)), sleep=waits.append)
    with pytest.raises(ModelError, match="ConnectTimeout"):
        model.next_step(USER)
    assert len(attempts) == 3 and waits == [1.0, 3.0]
