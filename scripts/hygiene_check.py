#!/usr/bin/env python3
"""Deterministic Brand & Safety Gate for No Overnight Millions social content.

Checks every brief.json before rendering or publishing:
- 0 em dashes
- 0 banned AI-slop / guru words
- 0 book-leak or legal-publisher strings
- Slide word count discipline (<= 55 words)
"""

import json
import re
import sys
from pathlib import Path

BANNED_WORDS = [
    "delve",
    "tapestry",
    "testament",
    "seamlessly",
    "seamless",
    "unlock",
    "elevate",
    "cutting-edge",
    "revolutionary",
    "game-changer",
    "leverage",
    "harness",
    "supercharge",
    "skyrocket",
    "synergy",
    "zero to hero",
    "crush it",
    "hustle",
    "10x overnight",
    "secret hack",
    "passive income while you sleep",
    "hunger halt",
    "northwood roasters",
    "prominentehaare",
]


def collect_strings(obj, path=""):
    items = []
    if isinstance(obj, str):
        items.append((path, obj))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            items.extend(collect_strings(v, f"{path}.{k}" if path else k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            items.extend(collect_strings(v, f"{path}[{i}]"))
    return items


def validate_brief(brief_path: Path) -> list[str]:
    errors = []
    data = json.loads(brief_path.read_text(encoding="utf-8"))

    for path, text in collect_strings(data):
        if "\u2014" in text:
            errors.append(f"EM_DASH found at {path}: {text[:80]}")
        low = text.lower()
        for word in BANNED_WORDS:
            if re.search(rf"\b{re.escape(word)}\b", low):
                errors.append(f"BANNED_TERM '{word}' found at {path}: {text[:80]}")

    for i, slide in enumerate(data.get("instagram", {}).get("slides", []), start=1):
        combined = " ".join(
            str(slide.get(k, "")) for k in ("eyebrow", "headline", "body", "stat")
        )
        wc = len(combined.split())
        if wc > 55:
            errors.append(f"SLIDE_{i}_TOO_DENSE ({wc} words > 55 max)")

    return errors


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: hygiene_check.py <path/to/brief.json>")
        sys.exit(2)
    errs = validate_brief(Path(sys.argv[1]))
    if errs:
        print("HYGIENE CHECK FAILED:")
        for e in errs:
            print("  -", e)
        sys.exit(1)
    print("HYGIENE CHECK PASSED (0 em dashes, 0 banned terms, clean density)")
