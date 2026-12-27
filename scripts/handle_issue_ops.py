#!/usr/bin/env python3
"""
Strict, injection-safe GitHub Issue-Ops handler for rahuljaiswal11-max.

Reads ONLY from environment variables (never interpolated into shell commands):
  - ISSUE_AUTHOR   (validated against GitHub username regex)
  - ISSUE_LABELS   (JSON array of label names)
  - ISSUE_TITLE    (sanitized)
  - ISSUE_BODY     (sanitized single-line message, max 60 chars)

Supports:
  - `telemetry-ping`: increments `interactions.telemetry_pings`
  - `guestbook-sign`: increments pings AND appends sanitized entry to
                      rolling 10-item `interactions.guestbook` buffer.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATS_PATH = ROOT / "data" / "stats.json"
HANDLE_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
SAFE_CHAR_RE = re.compile(r"[^A-Za-z0-9 .,!?:;_+@\-/#()]")
MAX_ENTRIES = 10
MAX_MSG_LEN = 60


def sanitize_handle(raw: str) -> str:
    candidate = raw.strip().lstrip("@")
    return candidate if HANDLE_RE.match(candidate) else "anonymous"


def sanitize_message(raw: str) -> str:
    # Strip markdown comments, HTML tags, URLs, and newlines
    cleaned = re.sub(r"<!--.*?-->", " ", raw, flags=re.S)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = re.sub(r"https?://\S+", " ", cleaned)
    # Use the first non-empty line that isn't a markdown heading/instruction
    lines = [
        ln.strip()
        for ln in cleaned.splitlines()
        if ln.strip() and not ln.strip().startswith(("#", ">", "<!--", "---"))
    ]
    picked = lines[0] if lines else "telemetry ping received"
    picked = SAFE_CHAR_RE.sub("", picked)
    picked = re.sub(r"\s+", " ", picked).strip()
    return (picked[:MAX_MSG_LEN] or "telemetry ping received")


def main() -> None:
    if not STATS_PATH.exists():
        raise SystemExit("ERROR: data/stats.json not found.")

    author = sanitize_handle(os.environ.get("ISSUE_AUTHOR", "anonymous"))
    try:
        labels = [str(l).lower().strip() for l in json.loads(os.environ.get("ISSUE_LABELS", "[]"))]
    except Exception:
        labels = []

    raw_body = os.environ.get("ISSUE_BODY", "")
    raw_title = os.environ.get("ISSUE_TITLE", "")
    message = sanitize_message(raw_body if raw_body.strip() else raw_title)

    is_guestbook = "guestbook-sign" in labels
    is_ping = "telemetry-ping" in labels
    if not is_guestbook and not is_ping:
        print("No supported Issue-Ops label found — skipping.")
        return

    stats = json.loads(STATS_PATH.read_text(encoding="utf-8"))
    inter = stats.setdefault(
        "interactions",
        {"telemetry_pings": 0, "last_ping_at": "", "last_ping_by": "", "guestbook": []},
    )
    now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    today = now_iso[:10]

    inter["telemetry_pings"] = int(inter.get("telemetry_pings", 0)) + 1
    inter["last_ping_at"] = now_iso
    inter["last_ping_by"] = f"@{author}"

    if is_guestbook:
        gb = list(inter.get("guestbook") or [])
        gb.append({"user": author, "message": message, "date": today})
        inter["guestbook"] = gb[-MAX_ENTRIES:]

    STATS_PATH.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")

    # Export safe summary line for workflow confirmation comment
    summary_path = os.environ.get("GITHUB_OUTPUT")
    action_label = "guestbook entry logged" if is_guestbook else "telemetry ping recorded"
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write(f"action={action_label}\n")
            fh.write(f"ping_count={inter['telemetry_pings']}\n")
            fh.write(f"safe_user={author}\n")
            fh.write(f"safe_message={message}\n")

    print(f"Issue-Ops OK: {action_label} by @{author} (ping #{inter['telemetry_pings']}).")


if __name__ == "__main__":
    main()
