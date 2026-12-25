"""Ask the agent a question from the terminal.

    python agent_cli.py "3 nearest cabs to Vijay Nagar"
    python agent_cli.py                      (interactive; empty line to quit)

The API server must be running (CAB_API_URL, default http://127.0.0.1:8000).
"""
import os
import sys

import httpx

from agent import RuleBasedModel, run_agent


def ask(text, client):
    result = run_agent(text, RuleBasedModel(), client)
    for line in result.trace:
        print("   .", line)
    print(result.answer)


def main():
    base = os.environ.get("CAB_API_URL", "http://127.0.0.1:8000")
    with httpx.Client(base_url=base, timeout=5.0) as client:
        if len(sys.argv) > 1:
            ask(" ".join(sys.argv[1:]), client)
            return
        while True:
            text = input("you> ").strip()
            if not text:
                break
            ask(text, client)


if __name__ == "__main__":
    main()
