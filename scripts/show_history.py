#!/usr/bin/env python3
"""Show APIMart image-generation usage from the local log.

Reads ~/.apimart-image/usage.jsonl (or $APIMART_USAGE_LOG) and aggregates
costs by period and by model.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

USAGE_LOG = Path(
    os.environ.get(
        "APIMART_USAGE_LOG",
        str(Path.home() / ".apimart-image" / "usage.jsonl"),
    )
).expanduser()


def parse_iso(s: str):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def main() -> int:
    p = argparse.ArgumentParser(description="Show APIMart image usage history.")
    p.add_argument(
        "--period",
        choices=["day", "week", "month", "all"],
        default="month",
        help="Time window (default: month).",
    )
    p.add_argument("--model", default=None, help="Filter to a specific model.")
    p.add_argument("--json", action="store_true", help="Output JSON instead of a table.")
    p.add_argument("--limit", type=int, default=10,
                   help="Max recent records to show in detail (default 10, 0 to hide).")
    args = p.parse_args()

    if not USAGE_LOG.exists():
        msg = f"No usage log at {USAGE_LOG}. Generate some images first."
        if args.json:
            print(json.dumps({"error": msg}))
        else:
            print(msg)
        return 0

    now = datetime.now(timezone.utc)
    cutoff = None
    if args.period == "day":
        cutoff = now - timedelta(days=1)
    elif args.period == "week":
        cutoff = now - timedelta(days=7)
    elif args.period == "month":
        cutoff = now - timedelta(days=30)

    records = []
    skipped = 0
    with USAGE_LOG.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                skipped += 1
                continue
            ts = parse_iso(r.get("ts", ""))
            if cutoff and ts and ts < cutoff:
                continue
            if args.model and r.get("model") != args.model:
                continue
            records.append(r)

    by_model = defaultdict(lambda: {"calls": 0, "images": 0, "cost": 0.0})
    total = {"calls": 0, "images": 0, "cost": 0.0}
    for r in records:
        m = r.get("model", "unknown")
        by_model[m]["calls"] += 1
        by_model[m]["images"] += int(r.get("n", 1))
        by_model[m]["cost"] += float(r.get("estimated_cost_usd", 0))
        total["calls"] += 1
        total["images"] += int(r.get("n", 1))
        total["cost"] += float(r.get("estimated_cost_usd", 0))

    if args.json:
        print(json.dumps(
            {
                "period": args.period,
                "model_filter": args.model,
                "total": total,
                "by_model": dict(by_model),
                "record_count": len(records),
                "skipped_records": skipped,
                "log_path": str(USAGE_LOG),
            },
            indent=2,
        ))
        return 0

    # Human-readable
    print(f"=== APIMart image usage ({args.period}) ===")
    print(f"  Source: {USAGE_LOG}")
    if args.model:
        print(f"  Filter: model = {args.model}")
    if not records:
        print("  No matching records.")
        return 0
    print(f"  Calls:   {total['calls']}")
    print(f"  Images:  {total['images']}")
    print(f"  Cost:    ${total['cost']:.4f} USD  (estimated, from local pricing.json)")
    print()
    print("  By model:")
    print(f"  {'Model':<22} {'Calls':>6} {'Images':>7} {'Cost (USD)':>12}")
    print(f"  {'-'*22} {'-'*6} {'-'*7} {'-'*12}")
    for m, stats in sorted(by_model.items(), key=lambda kv: -kv[1]["cost"]):
        print(f"  {m:<22} {stats['calls']:>6} {stats['images']:>7} {stats['cost']:>12.4f}")

    if args.limit > 0:
        print()
        print(f"  Most recent {min(args.limit, len(records))} call(s):")
        for r in records[-args.limit:][::-1]:
            ts = r.get("ts", "")[:19].replace("T", " ")
            preview = (r.get("prompt_preview") or "")[:60]
            print(f"  {ts}  {r.get('model','?'):<18} "
                  f"n={r.get('n',1)}  ${float(r.get('estimated_cost_usd',0)):.4f}  "
                  f"\"{preview}\"")

    print()
    print("  NOTE: Cost is the *estimate* logged at generation time. "
          "Compare with check_balance.py for authoritative spend.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
