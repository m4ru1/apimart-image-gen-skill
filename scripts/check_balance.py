#!/usr/bin/env python3
"""Query APIMart account balance.

Hits both /v1/user/balance and /v1/balance and prints
the remaining and used balance. Uses stdlib only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

API_BASE = os.environ.get("APIMART_BASE_URL", "https://api.apimart.ai").rstrip("/")
ENDPOINTS = {
    "user": "/v1/user/balance",
    "token": "/v1/balance",
}


def fetch(api_key: str, endpoint: str) -> tuple[int, dict]:
    url = API_BASE + endpoint
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {api_key}", "User-Agent": "ApimartImageSkill/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            text = resp.read().decode("utf-8")
            return resp.status, (json.loads(text) if text else {})
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(text)
        except json.JSONDecodeError:
            return e.code, {"raw": text}


def main() -> int:
    p = argparse.ArgumentParser(description="Query APIMart account balance.")
    p.add_argument("--json", action="store_true", help="Print raw JSON.")
    args = p.parse_args()

    api_key = os.environ.get("APIMART_API_KEY")
    if not api_key:
        print("ERROR: APIMART_API_KEY not set in environment.", file=sys.stderr)
        return 2

    results = {}
    for label, ep in ENDPOINTS.items():
        status, body = fetch(api_key, ep)
        results[label] = {"endpoint": ep, "http_status": status, "body": body}

    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return 0

    for label, info in results.items():
        ep = info["endpoint"]
        body = info["body"]
        print(f"=== {label.upper()} BALANCE  ({ep}) ===")
        if isinstance(body, dict) and body.get("success"):
            if body.get("unlimited_quota"):
                print("  Remain: unlimited")
            else:
                print(f"  Remain: {body.get('remain_balance', 'N/A')}")
            print(f"  Used:   {body.get('used_balance', 'N/A')}")
        elif isinstance(body, dict) and "error" in body:
            err = body["error"]
            print(f"  Error: {err.get('message', json.dumps(body, ensure_ascii=False))}")
        elif isinstance(body, dict) and not body.get("success"):
            print(f"  Failed: {body.get('message', json.dumps(body, ensure_ascii=False))}")
        else:
            print(f"  raw: {json.dumps(body, ensure_ascii=False)}")
        print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
