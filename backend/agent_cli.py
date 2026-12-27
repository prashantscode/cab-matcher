"""Ask the agent a question from the terminal.

    python agent_cli.py "3 nearest cabs to Vijay Nagar"          (rule-based stand-in model)
    python agent_cli.py "book a cab from Vijay Nagar"            (asks you to confirm first)
    python agent_cli.py --llm "3 nearest cabs to Vijay Nagar"    (real Gemini model)
    python agent_cli.py [--llm]                                  (interactive; empty line to quit)

The API server must be running (CAB_API_URL, default http://127.0.0.1:8000).
For --llm, set GEMINI_API_KEY (and optionally GEMINI_MODEL) in the environment.
"""
import os
import sys

import httpx

from agent import RuleBasedModel, run_agent
from gemini_model import DEFAULT_MODEL, GeminiModel


def build_model(use_llm):
    if not use_llm:
        return RuleBasedModel()
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        sys.exit("GEMINI_API_KEY is not set. See the Day 9 steps for how to set it safely.")
    name = os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)
    print(f"(using Gemini model: {name})")
    return GeminiModel(key, name)


def confirm_booking(tool_name, args):
    """Ask the person at the keyboard before a real booking is made."""
    try:
        answer = input(f"   ? Book the nearest free driver for ({args['lat']}, {args['lon']})? [y/N] ")
    except EOFError:                      # no keyboard (for example piped input): treat as "no"
        return False
    return answer.strip().lower() in ("y", "yes")


def ask(text, model, client):
    result = run_agent(text, model, client, confirm=confirm_booking)
    for line in result.trace:
        print("   .", line)
    print(result.answer)


def main():
    args = sys.argv[1:]
    use_llm = bool(args) and args[0] == "--llm"
    if use_llm:
        args = args[1:]
    model = build_model(use_llm)
    base = os.environ.get("CAB_API_URL", "http://127.0.0.1:8000")
    with httpx.Client(base_url=base, timeout=5.0) as client:
        if args:
            ask(" ".join(args), model, client)
            return
        while True:
            text = input("you> ").strip()
            if not text:
                break
            ask(text, model, client)


if __name__ == "__main__":
    main()
