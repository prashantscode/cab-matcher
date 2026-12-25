"""Day 8: a tiny agent that turns a sentence into a call to the cab-matcher API.

The loop is the same one real LLM agents use:

    user text -> model decides -> (tool call -> we run it -> result back to model)* -> final answer

The model is a swappable part: anything with a next_step(messages) method.
Today that is RuleBasedModel, a plain-Python stand-in (NOT an LLM). Day 9 swaps in a
real one. The important rule is already here: whatever the model produces is
untrusted input, so we validate it before it touches the API.
"""
import re
from dataclasses import dataclass, field
from typing import Optional

import httpx
from pydantic import BaseModel, Field, ValidationError

from places import find_place, known_places

LAT_LIMIT = 85.05112878   # same limit as the API
MAX_K = 10                # the agent is stricter than the API (which allows 50)


class NearestArgs(BaseModel):
    """The arguments the model is allowed to pass to the tool."""
    lat: float = Field(ge=-LAT_LIMIT, le=LAT_LIMIT, description="Rider latitude")
    lon: float = Field(ge=-180, le=180, description="Rider longitude")
    k: int = Field(default=3, ge=1, le=MAX_K, description="How many drivers to return")


# What a real LLM would be shown: the tool's name, purpose and argument schema.
TOOLS = [{
    "name": "find_nearest_drivers",
    "description": "Find the k drivers closest to a point. Distances are in km.",
    "parameters": NearestArgs.model_json_schema(),
}]


@dataclass
class Step:
    """One decision from the model: either call a tool, or give the final answer."""
    tool_name: Optional[str] = None
    tool_args: Optional[dict] = None
    text: Optional[str] = None


@dataclass
class AgentResult:
    answer: str
    trace: list = field(default_factory=list)   # human-readable log of what happened
    api_calls: int = 0


# ---------------------------------------------------------------- the stand-in model

NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_NUM = r"(\d+|" + "|".join(NUMBER_WORDS) + r")"
_COORDS = re.compile(r"(-?\d{1,3}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)")
_INTENT = re.compile(r"\b(cab|cabs|driver|drivers|car|cars|ride|taxi|nearest|closest|book)\b", re.I)


def _to_int(word):
    return int(word) if word.isdigit() else NUMBER_WORDS[word.lower()]


def _parse_k(text):
    for pattern in (rf"\b{_NUM}\s+(?:nearest|closest)\b",
                    rf"\b(?:nearest|closest)\s+{_NUM}\b",
                    rf"\b{_NUM}\s+(?:cabs?|drivers?|cars?|taxis?)\b"):
        m = re.search(pattern, text, re.I)
        if m:
            return _to_int(m.group(1))
    return 3


class RuleBasedModel:
    """Stand-in for an LLM. Reads the conversation, returns the next Step.

    It uses regular expressions and a place list, so it only understands simple
    requests. A real LLM understands far more, which is why Day 9 replaces it.
    """

    def next_step(self, messages):
        last = messages[-1]
        if last["role"] == "user":
            return self._first_step(last["content"])
        if last["role"] == "tool":
            return self._after_tool(messages, last["content"])
        return Step(text="Sorry, I got confused.")

    def _first_step(self, text):
        coords = _COORDS.search(text)
        place = find_place(text)
        if coords:
            lat, lon = float(coords.group(1)), float(coords.group(2))
        elif place:
            _, lat, lon = place
        elif _INTENT.search(text):
            return Step(text="Which area are you in? I know: " + ", ".join(known_places()) + ".")
        else:
            return Step(text="I can find the nearest drivers to a place, for example: "
                             "'3 nearest cabs to Vijay Nagar'.")
        return Step(tool_name="find_nearest_drivers",
                    tool_args={"lat": lat, "lon": lon, "k": _parse_k(text)})

    def _after_tool(self, messages, result):
        if "error" in result:
            return Step(text="I could not do that: " + result["error"])
        drivers = result["drivers"]
        first = next(m for m in messages if m["role"] == "user")["content"]
        place = find_place(first)
        where = place[0].title() if place else "that point"
        if not drivers:
            return Step(text=f"No drivers found near {where} right now.")
        lines = ", ".join(f"{d['driver_id']} ({d['distance_km']} km)" for d in drivers)
        word = "driver" if len(drivers) == 1 else "drivers"
        return Step(text=f"The {len(drivers)} nearest {word} to {where}: {lines}.")


# ---------------------------------------------------------------- running the tool

def _run_tool(name, raw_args, client, result):
    """Validate the model's arguments, then call the API. Never raises."""
    if name != "find_nearest_drivers":
        return {"error": f"unknown tool '{name}'"}
    try:
        args = NearestArgs(**(raw_args or {}))
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
        result.trace.append(f"rejected arguments {raw_args}: {problems}")
        return {"error": f"invalid arguments ({problems}). I can look up 1 to {MAX_K} drivers."}
    try:
        result.api_calls += 1
        res = client.get("/nearest", params=args.model_dump())
    except httpx.HTTPError as e:
        return {"error": f"the dispatch service could not be reached ({type(e).__name__})"}
    if res.status_code != 200:
        return {"error": f"the dispatch service returned status {res.status_code}"}
    return res.json()


def run_agent(user_text, model, client, max_steps=4):
    """Run the loop. client is an httpx-style client already pointed at the API."""
    result = AgentResult(answer="")
    messages = [{"role": "user", "content": user_text}]
    for _ in range(max_steps):
        step = model.next_step(messages)
        if step.tool_name is None:
            result.answer = step.text or ""
            result.trace.append("final answer")
            return result
        result.trace.append(f"tool call: {step.tool_name}({step.tool_args})")
        messages.append({"role": "assistant", "tool_call": {"name": step.tool_name,
                                                              "arguments": step.tool_args}})
        tool_result = _run_tool(step.tool_name, step.tool_args, client, result)
        result.trace.append("tool result: " + (f"error: {tool_result['error']}" if "error" in tool_result
                                              else f"{tool_result['found']} drivers"))
        messages.append({"role": "tool", "name": step.tool_name, "content": tool_result})
    result.answer = "I could not finish that request. Please try rephrasing it."
    result.trace.append(f"stopped after {max_steps} steps")
    return result
