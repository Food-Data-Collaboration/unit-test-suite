#!/usr/bin/env python3
"""Fetch versioned JSON-LD context(s) and snapshot allowlist / deprecated lists.

Used as a helper for the Postman suite (postman/DFC-v2...). The live suite itself
fetches {{contextUrl}} at runtime; this script just snapshots for offline review
and for embedding fallback minima in the collection.

Usage:
  python scripts/fetch_context_allowlist.py
  python scripts/fetch_context_allowlist.py --contexts https://w3id.org/dfc/ontology/context/context_2.0.0.json --out postman/context-allowlist.v2.json
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from urllib.request import urlopen

DEFAULT_CONTEXTS = [
    "https://w3id.org/dfc/ontology/context/context_2.0.0.json",
    "https://w3id.org/dfc/ontology/context/context_1.16.0.json",
]

DEPRECATED_V2 = [
    "dfc-b:Enterprise",
    "https://static.datafoodconsortium.org",
    "http://static.datafoodconsortium.org",
]

def fetch_allowlist(url: str) -> tuple[list[str], dict]:
    with urlopen(url, timeout=20) as r:
        data = json.loads(r.read().decode("utf-8"))
    ctx = data.get("@context", data)
    contexts = ctx if isinstance(ctx, list) else [ctx]
    merged: dict = {}
    for c in contexts:
        if isinstance(c, dict):
            merged.update(c)
        elif isinstance(c, str):
            # remote context URL string — not expanded here
            merged[c] = c
    allowlist = sorted(merged.keys())
    return allowlist, data

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--contexts", nargs="*", default=DEFAULT_CONTEXTS)
    ap.add_argument("--out", type=Path, default=Path("postman/context-allowlist.snapshot.json"))
    args = ap.parse_args()
    out: dict = {}
    for url in args.contexts:
        try:
            allowlist, raw = fetch_allowlist(url)
            out[url] = {"allowlist": allowlist, "allowlist_count": len(allowlist), "sample_terms": allowlist[:20]}
            if "2.0.0" in url:
                out[url]["deprecated"] = DEPRECATED_V2
            print(f"{url}: {len(allowlist)} terms, deprecated {len(out[url].get('deprecated', []))}")
        except Exception as e:
            print(f"Failed {url}: {e}")
            out[url] = {"error": str(e)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.out}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
