"""Print the Gemini models your API key can use for text generation.

    export GEMINI_API_KEY=...        (see the Day 9 steps for a safe way to type it)
    python list_models.py

Pick a name from the list and run:  export GEMINI_MODEL=<name>
"""
import os
import sys

import httpx

from gemini_model import BASE_URL


def list_models(client, api_key):
    names, token = [], None
    while True:
        params = {"pageSize": 200}
        if token:
            params["pageToken"] = token
        res = client.get(f"{BASE_URL}/models", params=params, headers={"x-goog-api-key": api_key})
        if res.status_code != 200:
            raise RuntimeError(f"HTTP {res.status_code}")
        data = res.json()
        for m in data.get("models", []):
            name = m.get("name", "").removeprefix("models/")
            if name.startswith("gemini") and "generateContent" in m.get("supportedGenerationMethods", []):
                names.append(name)
        token = data.get("nextPageToken")
        if not token:
            return sorted(names)


def main():
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        sys.exit("GEMINI_API_KEY is not set.")
    try:
        with httpx.Client(timeout=30.0) as client:
            for name in list_models(client, key):
                print(name)
    except (httpx.HTTPError, RuntimeError) as e:
        sys.exit(f"Could not list models: {e}")


if __name__ == "__main__":
    main()