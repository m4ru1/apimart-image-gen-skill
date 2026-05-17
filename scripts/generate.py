#!/usr/bin/env python3
"""
APIMart image generation with cost estimation, async polling, and usage logging.

Uses only the Python standard library — no pip install needed.

Examples:
    python generate.py --prompt "A fox in snow, watercolor" --model nano-banana-pro
    python generate.py --prompt "Banner" --model seedream-4-5 --size 16:9
    python generate.py --prompt "_" --model nano-banana --n 100 --dry-run
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# ---------- Configuration ----------

API_BASE = os.environ.get("APIMART_BASE_URL", "https://api.apimart.ai").rstrip("/")
SKILL_DIR = Path(__file__).resolve().parent.parent
PRICING_FILE = SKILL_DIR / "references" / "pricing.json"
USAGE_LOG = Path(
    os.environ.get(
        "APIMART_USAGE_LOG",
        str(Path.home() / ".apimart-image" / "usage.jsonl"),
    )
).expanduser()

VALID_RATIOS = {
    "auto", "1:1", "16:9", "9:16", "4:3", "3:4",
    "21:9", "9:21", "3:2", "2:3", "4:1", "8:1", "1:8",
}

# Exit codes: 0 ok, 1 generic, 2 config error, 3 api error, 4 moderation, 5 timeout
EXIT_OK = 0
EXIT_GENERIC = 1
EXIT_CONFIG = 2
EXIT_API = 3
EXIT_MODERATION = 4
EXIT_TIMEOUT = 5


# ---------- Pricing helpers ----------

def load_pricing() -> dict:
    if not PRICING_FILE.exists():
        raise FileNotFoundError(f"Pricing file not found: {PRICING_FILE}")
    with PRICING_FILE.open() as f:
        return json.load(f)


def resolve_model(name: str, pricing: dict) -> tuple[str, str, dict]:
    """Resolve a user-given model name to (skill_id, api_id, entry)."""
    name_norm = name.lower().strip().replace("_", "-").replace(" ", "-")
    models = pricing["models"]
    if name_norm in models:
        m = models[name_norm]
        return name_norm, m["api_id"], m
    for skill_id, entry in models.items():
        if name_norm == entry["api_id"].lower():
            return skill_id, entry["api_id"], entry
        for alias in entry.get("aliases", []):
            if name_norm == alias.lower():
                return skill_id, entry["api_id"], entry
    known = sorted(models.keys())
    raise ValueError(
        f"Unknown model '{name}'. Known: {', '.join(known)}.\n"
        f"Edit {PRICING_FILE} to add a new model."
    )


def estimate_cost(entry: dict, resolution: str | None, n: int) -> float:
    base = entry["price"]
    overrides = entry.get("resolution_overrides", {}) or {}
    if resolution and resolution in overrides:
        base = overrides[resolution]
    return round(base * n, 4)


# ---------- HTTP helpers (stdlib only) ----------

def http_request(method: str, url: str, headers=None, data=None, timeout=120):
    headers = dict(headers or {})
    headers.setdefault("User-Agent", "ApimartImageSkill/1.0")
    body_bytes = None
    if data is not None and isinstance(data, dict):
        body_bytes = json.dumps(data).encode("utf-8")
        headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body_bytes, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8")
            return resp.status, (json.loads(text) if text else {})
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(text)
        except json.JSONDecodeError:
            return e.code, {"raw": text}


def submit_task(api_key, api_id, prompt, size, n, resolution=None, extra=None):
    payload = {"model": api_id, "prompt": prompt, "n": n, "size": size}
    if resolution:
        payload["resolution"] = resolution
    if extra:
        for k, v in extra.items():
            if v is not None:
                payload[k] = v
    url = f"{API_BASE}/v1/images/generations"
    status, body = http_request(
        "POST", url,
        headers={"Authorization": f"Bearer {api_key}"},
        data=payload,
    )
    if status != 200:
        # Detect moderation rejection patterns
        text = json.dumps(body).lower()
        if "moderat" in text or "policy" in text or "flagged" in text:
            raise ModerationError(f"Prompt rejected by content moderation: {body}")
        raise APIError(f"APIMart submit failed (HTTP {status}): {body}")
    code = body.get("code", status)
    if code != 200:
        raise APIError(f"APIMart returned code {code}: {body}")
    data = body.get("data")
    if isinstance(data, list) and data:
        return data[0].get("task_id") or data[0].get("id")
    if isinstance(data, dict):
        return data.get("task_id") or data.get("id")
    raise APIError(f"Unexpected submit response shape: {body}")


def poll_task(api_key, task_id, max_wait_s=300, poll_interval_s=2):
    url = f"{API_BASE}/v1/tasks/{task_id}"
    headers = {"Authorization": f"Bearer {api_key}"}
    deadline = time.time() + max_wait_s
    last_status = None
    while time.time() < deadline:
        status, body = http_request("GET", url, headers=headers)
        if status != 200:
            raise APIError(f"Task poll failed (HTTP {status}): {body}")
        data = body.get("data") or {}
        s = data.get("status")
        if s != last_status:
            print(f"  status: {s}", file=sys.stderr)
            last_status = s
        if s == "completed":
            return data
        if s in ("failed", "rejected", "error"):
            text = json.dumps(body).lower()
            if "moderat" in text or "policy" in text:
                raise ModerationError(f"Task {s} (moderation): {body}")
            raise APIError(f"Task {s}: {body}")
        time.sleep(poll_interval_s)
    raise TimeoutError(f"Task {task_id} did not complete within {max_wait_s}s")


def extract_image_urls(task_data: dict) -> list[str]:
    result = task_data.get("result") or {}
    images = result.get("images") or []
    urls = []
    for img in images:
        u = img.get("url")
        if isinstance(u, list):
            urls.extend(x for x in u if x)
        elif isinstance(u, str) and u:
            urls.append(u)
        # Some endpoints may return b64_json — not handled here, downloads only.
    return urls


def download(url: str, dest_path: Path, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "ApimartImageSkill/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        dest_path.write_bytes(resp.read())


# ---------- Custom exceptions ----------

class APIError(RuntimeError):
    pass


class ModerationError(RuntimeError):
    pass


# ---------- Misc helpers ----------

def append_usage(record: dict):
    USAGE_LOG.parent.mkdir(parents=True, exist_ok=True)
    with USAGE_LOG.open("a") as f:
        f.write(json.dumps(record) + "\n")


def confirm(msg: str) -> bool:
    if not sys.stdin.isatty():
        # non-interactive: refuse by default; agent should pass --yes
        return False
    try:
        ans = input(f"{msg} [y/N]: ").strip().lower()
        return ans in {"y", "yes"}
    except EOFError:
        return False


def normalize_size(s: str) -> str:
    s = s.strip().lower()
    # If user passed pixels like 1024x1024, suggest the equivalent ratio.
    if "x" in s and ":" not in s:
        try:
            w, h = (int(p) for p in s.split("x", 1))
            from math import gcd
            g = gcd(w, h) or 1
            ratio = f"{w // g}:{h // g}"
            print(
                f"NOTE: APIMart rejects pixel sizes like '{s}'. "
                f"Translating to ratio '{ratio}'.",
                file=sys.stderr,
            )
            s = ratio
        except ValueError:
            pass
    return s


# ---------- Main ----------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Generate images via APIMart with cost estimation and usage logging.",
    )
    p.add_argument("--prompt", required=True, help="Text prompt for the image.")
    p.add_argument("--model", default=None, help="Model name (default from pricing.json).")
    p.add_argument("--size", default="1:1",
                   help="Aspect ratio: 1:1, 16:9, 9:16, 4:3, 3:4, 21:9, 4:1, 8:1, auto. "
                        "Pixel sizes like 1024x1024 are rejected by APIMart.")
    p.add_argument("--resolution", default=None,
                   help="Resolution: 1K, 2K, 4K (only for models that support it).")
    p.add_argument("--n", type=int, default=1, help="Number of images to generate.")
    p.add_argument("--output-dir", default=os.getcwd(), help="Where to save images (default: current working directory).")
    p.add_argument("--filename-prefix", default=None,
                   help="Prefix for saved files (default: timestamp).")
    p.add_argument("--yes", "-y", action="store_true", help="Skip confirmation prompts.")
    p.add_argument("--dry-run", action="store_true",
                   help="Estimate cost only, no API call.")
    p.add_argument("--json", action="store_true",
                   help="Print final result as a JSON line on stdout (in addition to logs on stderr).")
    p.add_argument("--max-wait", type=int, default=300,
                   help="Max seconds to wait for completion (default 300).")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    # Load pricing
    try:
        pricing = load_pricing()
    except Exception as e:
        print(f"ERROR: cannot load pricing: {e}", file=sys.stderr)
        return EXIT_CONFIG

    # Resolve model
    model_name = args.model or pricing.get("default_model", "nano-banana-pro")
    try:
        skill_id, api_id, entry = resolve_model(model_name, pricing)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return EXIT_CONFIG

    # Validate size
    size = normalize_size(args.size)
    if size not in VALID_RATIOS and size != "auto":
        print(
            f"WARNING: '{size}' is not a known aspect ratio. "
            f"Known: {sorted(VALID_RATIOS)}. Sending anyway, but APIMart may reject it.",
            file=sys.stderr,
        )

    # Validate resolution
    resolution = args.resolution
    if resolution:
        resolution = resolution.upper()
        if not entry.get("supports_resolution", False):
            print(
                f"WARNING: model '{skill_id}' may not support a resolution parameter. "
                f"Sending anyway.",
                file=sys.stderr,
            )

    # Cost estimate
    cost = estimate_cost(entry, resolution, args.n)
    threshold = pricing.get("confirmation_threshold_usd", 0.10)
    verified = entry.get("verified", False)

    # Print plan to stderr (so --json stdout stays clean)
    print("=== APIMart image generation ===", file=sys.stderr)
    print(f"  Model:       {skill_id}  (api: {api_id})", file=sys.stderr)
    print(f"  Size:        {size}", file=sys.stderr)
    if resolution:
        print(f"  Resolution:  {resolution}", file=sys.stderr)
    print(f"  Count:       {args.n}", file=sys.stderr)
    cost_label = f"${cost:.4f} USD"
    if not verified:
        cost_label += "  (price NOT verified — check apimart.ai/model)"
    print(f"  Est. cost:   {cost_label}", file=sys.stderr)
    print(f"  Prompt:      {args.prompt[:100]}{'...' if len(args.prompt) > 100 else ''}",
          file=sys.stderr)

    summary = {
        "model": skill_id,
        "api_id": api_id,
        "size": size,
        "resolution": resolution,
        "n": args.n,
        "estimated_cost_usd": cost,
        "verified_pricing": verified,
        "prompt": args.prompt,
    }

    if args.dry_run:
        print("\n(dry-run: no API call made)", file=sys.stderr)
        if args.json:
            print(json.dumps({"dry_run": True, **summary}))
        return EXIT_OK

    # Need API key past this point
    api_key = os.environ.get("APIMART_API_KEY")
    if not api_key:
        print(
            "\nERROR: APIMART_API_KEY is not set in the environment.\n"
            "  export APIMART_API_KEY='sk-...'\n"
            "Get your key at https://apimart.ai/keys",
            file=sys.stderr,
        )
        return EXIT_CONFIG

    # Confirmation
    needs_confirm = (cost > threshold) or (args.n > 4)
    if needs_confirm and not args.yes:
        reason = []
        if cost > threshold:
            reason.append(f"cost ${cost:.4f} > ${threshold:.2f} threshold")
        if args.n > 4:
            reason.append(f"n={args.n} > 4")
        print(f"\nConfirmation needed: {'; '.join(reason)}", file=sys.stderr)
        if not confirm("Proceed?"):
            print("Aborted.", file=sys.stderr)
            return EXIT_OK

    # Submit
    print("\nSubmitting to APIMart...", file=sys.stderr)
    t0 = time.time()
    try:
        task_id = submit_task(api_key, api_id, args.prompt, size, args.n, resolution)
    except ModerationError as e:
        print(f"\nMODERATION: {e}", file=sys.stderr)
        return EXIT_MODERATION
    except APIError as e:
        print(f"\nAPI ERROR: {e}", file=sys.stderr)
        return EXIT_API

    print(f"  Task ID: {task_id}", file=sys.stderr)
    print(f"  Polling (every 2s, max {args.max_wait}s)...", file=sys.stderr)

    try:
        data = poll_task(api_key, task_id, max_wait_s=args.max_wait)
    except ModerationError as e:
        print(f"\nMODERATION: {e}", file=sys.stderr)
        return EXIT_MODERATION
    except TimeoutError as e:
        print(f"\nTIMEOUT: {e}", file=sys.stderr)
        return EXIT_TIMEOUT
    except APIError as e:
        print(f"\nAPI ERROR: {e}", file=sys.stderr)
        return EXIT_API

    elapsed = round(time.time() - t0, 1)
    print(f"  Completed in {elapsed}s", file=sys.stderr)

    urls = extract_image_urls(data)
    if not urls:
        print(f"\nWARNING: completed but no image URLs returned. Raw: {data}",
              file=sys.stderr)
        return EXIT_API

    # Download
    out_dir = Path(args.output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = args.filename_prefix or datetime.now().strftime("%Y%m%d-%H%M%S")
    saved = []
    for i, url in enumerate(urls):
        # Best-effort extension
        path_part = url.split("?", 1)[0]
        ext = path_part.rsplit(".", 1)[-1].lower()
        if not ext or len(ext) > 5 or "/" in ext:
            ext = "png"
        fname = f"{prefix}-{skill_id}-{i}.{ext}"
        dest = out_dir / fname
        try:
            download(url, dest)
            saved.append(str(dest))
            print(f"  Saved: {dest}", file=sys.stderr)
        except Exception as e:
            print(f"  WARNING: download failed for {url}: {e}", file=sys.stderr)

    # Log usage
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "task_id": task_id,
        "model": skill_id,
        "api_id": api_id,
        "size": size,
        "resolution": resolution,
        "n": args.n,
        "estimated_cost_usd": cost,
        "elapsed_s": elapsed,
        "prompt_preview": args.prompt[:200],
        "prompt_len": len(args.prompt),
        "saved_files": saved,
    }
    append_usage(record)

    print(
        f"\n✓ Done. {len(saved)} file(s), {elapsed}s, est ${cost:.4f} USD.",
        file=sys.stderr,
    )
    print(f"  Usage logged: {USAGE_LOG}", file=sys.stderr)

    if args.json:
        out = {**summary, "task_id": task_id, "elapsed_s": elapsed,
               "saved_files": saved}
        print(json.dumps(out))

    return EXIT_OK


if __name__ == "__main__":
    try:
        sys.exit(main() or 0)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        sys.exit(130)
    except Exception as e:
        print(f"UNEXPECTED ERROR: {e.__class__.__name__}: {e}", file=sys.stderr)
        sys.exit(EXIT_GENERIC)
