#!/usr/bin/env python3
"""
Automated GitHub Profile Telemetry & SVG Dashboard Generator
for rahuljaiswal11-max (Vercel / Linear / Raycast / Cyberpunk Minimalism).

Uses ONLY the Python 3 standard library so CI requires zero extra pip packages.
- Queries live GitHub REST API data (with GITHUB_TOKEN when available).
- Deduplicates LeetCode / Codeforces problems across 100-Days-DSA,
  Codeforces-Solutions, and DSA (never double-counts).
- Generates dark & light adaptive animated SVG assets in assets/.
- Updates the <!-- STATS:START --> ... <!-- STATS:END --> block in README.md.
- Writes data/stats.json deterministically so GitHub Actions commits ONLY
  when real repository metrics change.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

USERNAME = "rahuljaiswal11-max"
PROFILE_REPO = "rahuljaiswal11-max"
DSA_SYNC_REPOS = ["Codeforces-Solutions", "DSA"]
DSA_LEETHUB_REPO = "100-Days-DSA"

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
DATA_DIR = ROOT / "data"
STATS_PATH = DATA_DIR / "stats.json"
README_PATH = ROOT / "README.md"

PALETTES = {
    "dark": {
        "bg0": "#09090B",
        "bg1": "#0D1117",
        "card": "#11161F",
        "card_border": "#1F2937",
        "grid": "#1E293B",
        "grid_opacity": "0.35",
        "text_primary": "#F8FAFC",
        "text_secondary": "#94A3B8",
        "text_muted": "#64748B",
        "blue": "#38BDF8",
        "cyan": "#22D3EE",
        "violet": "#818CF8",
        "emerald": "#34D399",
        "amber": "#FBBF24",
        "rose": "#FB7185",
        "bar_track": "#1E293B",
        "chip_bg": "#0F172A",
        "chip_border": "#1E293B",
        "glow_opacity": "0.22",
    },
    "light": {
        "bg0": "#FFFFFF",
        "bg1": "#F8FAFC",
        "card": "#FFFFFF",
        "card_border": "#CBD5E1",
        "grid": "#CBD5E1",
        "grid_opacity": "0.45",
        "text_primary": "#0F172A",
        "text_secondary": "#475569",
        "text_muted": "#64748B",
        "blue": "#0284C7",
        "cyan": "#0891B2",
        "violet": "#4F46E5",
        "emerald": "#059669",
        "amber": "#D97706",
        "rose": "#E11D48",
        "bar_track": "#E2E8F0",
        "chip_bg": "#F1F5F9",
        "chip_border": "#CBD5E1",
        "glow_opacity": "0.14",
    },
}

LANG_COLOR_KEYS = {
    "Python": "blue",
    "TypeScript": "cyan",
    "JavaScript": "amber",
    "HTML": "rose",
    "CSS": "violet",
    "C++": "emerald",
    "Kotlin": "violet",
    "Java": "amber",
}


def esc(text: Any) -> str:
    return html.escape(str(text), quote=True)


def gh_get_json(endpoint: str, with_headers: bool = False) -> Any:
    """Fetch JSON from GitHub REST API via urllib (supports GITHUB_TOKEN),
    falling back to `gh api` when running locally with the gh CLI proxy."""
    url = f"https://api.github.com/{endpoint.lstrip('/')}"
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USERNAME}-dashboard-updater",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if with_headers:
                return data, dict(resp.headers.items())
            return data
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError):
        # Local fallback via gh CLI when available
        cmd = ["gh", "api"]
        if with_headers:
            cmd.append("-i")
        cmd.append(endpoint.lstrip("/"))
        raw = subprocess.check_output(cmd, timeout=25, stderr=subprocess.DEVNULL).decode("utf-8")
        if with_headers:
            parts = re.split(r"\r?\n\r?\n", raw, maxsplit=1)
            hdr_text = parts[0]
            body_text = parts[1] if len(parts) > 1 else "[]"
            hdr_dict: dict[str, str] = {}
            for line in hdr_text.splitlines()[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    hdr_dict[k.strip()] = v.strip()
            return json.loads(body_text), hdr_dict
        return json.loads(raw)


def normalize_problem_title(name: str) -> str:
    cleaned = re.sub(r"^(LeetCode|Codeforces)_", "", name)
    return "".join(ch.lower() for ch in cleaned if ch.isalnum())


def decode_gh_content(endpoint: str) -> str:
    obj = gh_get_json(endpoint)
    return base64.b64decode(obj["content"]).decode("utf-8", errors="replace")


def count_commits(owner: str, repo: str, default_branch: str) -> int:
    try:
        data, headers = gh_get_json(
            f"repos/{owner}/{repo}/commits?sha={default_branch}&per_page=1",
            with_headers=True,
        )
        if not isinstance(data, list) or len(data) == 0:
            return 0
        link = headers.get("Link") or headers.get("link") or ""
        m = re.search(r'[?&]page=(\d+)>;\s*rel="last"', link)
        if m:
            return int(m.group(1))
        return len(data)
    except Exception:
        return 0


def collect_dsa_stats() -> dict[str, Any]:
    """Deduplicate problems across Syncode repos and 100-Days-DSA."""
    seen_norms: set[str] = set()
    difficulty = {"easy": 0, "medium": 0, "hard": 0, "basic": 0}
    sources: dict[str, dict[str, Any]] = {}

    # 1) Syncode repos with stats.json
    for repo in DSA_SYNC_REPOS:
        try:
            raw = decode_gh_content(f"repos/{USERNAME}/{repo}/contents/stats.json")
            st = json.loads(raw)
        except Exception:
            continue

        dc = st.get("difficultyCounts", {})
        sources[repo] = {
            "total": int(st.get("totalSolved", 0)),
            "easy": int(dc.get("easy", 0)),
            "medium": int(dc.get("medium", 0)),
            "hard": int(dc.get("hard", 0)),
            "basic": int(dc.get("basic", 0)),
            "max_streak": int(st.get("maxStreak", 0)),
        }
        # Only add difficulties from non-overlapping problems across synced repos
        synced = list((st.get("syncedProblems") or {}).keys())
        overlap_count = sum(1 for p in synced if normalize_problem_title(p) in seen_norms)
        if overlap_count == 0:
            for k in ("easy", "medium", "hard", "basic"):
                difficulty[k] += int(dc.get(k, 0))
            for p in synced:
                seen_norms.add(normalize_problem_title(p))
        else:
            for p in synced:
                norm = normalize_problem_title(p)
                if norm not in seen_norms:
                    seen_norms.add(norm)

    # 2) 100-Days-DSA (LeetHub v2 folders)
    dsa100_lang_counts = {"C++": 0, "Java": 0, "Python": 0}
    dsa100_folders = 0
    try:
        tree_obj = gh_get_json(f"repos/{USERNAME}/{DSA_LEETHUB_REPO}/git/trees/main?recursive=1")
        folders: dict[str, list[str]] = {}
        for item in tree_obj.get("tree", []):
            path = item.get("path", "")
            if item.get("type") == "blob" and "/" in path:
                folder, fname = path.split("/", 1)
                folders.setdefault(folder, []).append(fname)

        dsa100_folders = len(folders)
        for folder, files in folders.items():
            for f in files:
                if f.endswith(".cpp"):
                    dsa100_lang_counts["C++"] += 1
                elif f.endswith(".java"):
                    dsa100_lang_counts["Java"] += 1
                elif f.endswith(".py"):
                    dsa100_lang_counts["Python"] += 1

            slug_title = folder.split("-", 1)[1] if "-" in folder else folder
            norm = normalize_problem_title(slug_title)
            if norm not in seen_norms:
                seen_norms.add(norm)
                # Look up exact Difficulty badge in problem README.md
                diff_key = None
                try:
                    readme_txt = decode_gh_content(
                        f"repos/{USERNAME}/{DSA_LEETHUB_REPO}/contents/{folder}/README.md"
                    )
                    m = re.search(r"Difficulty-(Easy|Medium|Hard)", readme_txt, re.I)
                    if m:
                        diff_key = m.group(1).lower()
                except Exception:
                    diff_key = None
                if diff_key in ("easy", "medium", "hard"):
                    difficulty[diff_key] += 1
    except Exception:
        pass

    sources[DSA_LEETHUB_REPO] = {
        "folders": dsa100_folders,
        "languages": dsa100_lang_counts,
    }

    return {
        "unique_total": sum(difficulty.values()),
        "difficulty": difficulty,
        "sources": sources,
        "dsa100_languages": dsa100_lang_counts,
        "dsa100_folders": dsa100_folders,
    }


def collect_stats() -> dict[str, Any]:
    user = gh_get_json(f"users/{USERNAME}")
    repos_raw = gh_get_json(f"users/{USERNAME}/repos?per_page=100&sort=updated")

    lang_totals: dict[str, int] = {}
    repo_rows: list[dict[str, Any]] = []
    total_stars = 0
    total_forks = 0
    total_commits = 0
    latest_push = ""

    for r in repos_raw:
        name = r["name"]
        if r.get("fork"):
            continue
        default_branch = r.get("default_branch") or "main"
        stars = int(r.get("stargazers_count", 0))
        forks = int(r.get("forks_count", 0))
        pushed_at = r.get("pushed_at") or ""
        if pushed_at > latest_push:
            latest_push = pushed_at

        try:
            langs = gh_get_json(f"repos/{USERNAME}/{name}/languages")
        except Exception:
            langs = {}

        # Exclude the profile dashboard repo itself from language bytes so portfolio reflects actual engineering work
        if name != PROFILE_REPO:
            total_stars += stars
            total_forks += forks
            for k, v in langs.items():
                lang_totals[k] = lang_totals.get(k, 0) + int(v)
            commits = count_commits(USERNAME, name, default_branch)
            total_commits += commits
            repo_rows.append(
                {
                    "name": name,
                    "description": r.get("description") or "",
                    "url": r.get("html_url"),
                    "primary_language": r.get("language") or "—",
                    "stars": stars,
                    "forks": forks,
                    "commits": commits,
                    "size_kb": int(r.get("size", 0)),
                    "pushed_at": pushed_at[:10] if pushed_at else "—",
                }
            )

    repo_rows.sort(key=lambda x: (x["pushed_at"], x["stars"], x["commits"]), reverse=True)
    total_bytes = sum(lang_totals.values())
    languages = [
        {
            "name": k,
            "bytes": v,
            "pct": round((v / total_bytes) * 100, 2) if total_bytes else 0.0,
        }
        for k, v in sorted(lang_totals.items(), key=lambda kv: -kv[1])
    ]

    dsa = collect_dsa_stats()
    created_year_month = (user.get("created_at") or "2026-04")[:7]

    return {
        "username": USERNAME,
        "name": user.get("name") or "Rahul Jaiswal",
        "followers": int(user.get("followers", 0)),
        "following": int(user.get("following", 0)),
        "public_repos_total": int(user.get("public_repos", len(repos_raw))),
        "project_repos": len(repo_rows),
        "total_stars": total_stars,
        "total_forks": total_forks,
        "total_commits": total_commits,
        "total_code_bytes": total_bytes,
        "latest_push": latest_push[:10] if latest_push else dt.date.today().isoformat(),
        "created_at": created_year_month,
        "languages": languages,
        "dsa": dsa,
        "repositories": repo_rows,
    }


def fmt_bytes(num_bytes: int) -> str:
    if num_bytes >= 1_000_000:
        return f"{num_bytes / 1_000_000:.2f} MB"
    if num_bytes >= 1_000:
        return f"{num_bytes / 1_000:.1f} KB"
    return f"{num_bytes} B"


def fmt_month_year(ym: str) -> str:
    try:
        d = dt.datetime.strptime(ym, "%Y-%m")
        return d.strftime("%b %Y").upper()
    except Exception:
        return ym


def build_banner_svg(stats: dict[str, Any], theme: str) -> str:
    p = PALETTES[theme]
    code_size = fmt_bytes(stats["total_code_bytes"])
    chips = [
        ("REPOS", f"{stats['project_repos']} PROJECTS"),
        ("COMMITS", f"{stats['total_commits']} TOTAL"),
        ("DSA", f"{stats['dsa']['unique_total']} UNIQUE"),
        ("CODEBASE", code_size),
        ("STACK", "PY · TS · JS · C++ · KT"),
    ]

    chip_xml = []
    x = 56
    chip_w_map = [146, 148, 138, 154, 212]
    for idx, ((label, val), w) in enumerate(zip(chips, chip_w_map)):
        accent = [p["blue"], p["cyan"], p["violet"], p["emerald"], p["blue"]][idx % 5]
        chip_xml.append(
            f"""
    <g transform="translate({x}, 228)">
      <rect width="{w}" height="40" rx="8" fill="{p['chip_bg']}" fill-opacity="0.92" stroke="{p['chip_border']}" stroke-width="1"/>
      <rect x="0" y="10" width="2.5" height="20" rx="1.25" fill="{accent}" opacity="0.9"/>
      <text x="14" y="16" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="9" font-weight="600" letter-spacing="1.2" fill="{p['text_muted']}">{esc(label)}</text>
      <text x="14" y="31" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" font-weight="700" letter-spacing="0.4" fill="{p['text_primary']}">{esc(val)}</text>
    </g>"""
        )
        x += w + 12

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 310" width="100%" role="img" aria-label="Rahul Jaiswal — Developer Dashboard Banner">
  <defs>
    <linearGradient id="bg-{theme}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{p['bg0']}"/>
      <stop offset="55%" stop-color="{p['bg1']}"/>
      <stop offset="100%" stop-color="{p['bg0']}"/>
    </linearGradient>
    <linearGradient id="accent-{theme}" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{p['blue']}"/>
      <stop offset="50%" stop-color="{p['cyan']}"/>
      <stop offset="100%" stop-color="{p['violet']}"/>
    </linearGradient>
    <radialGradient id="glow-l-{theme}" cx="0.18" cy="0.22" r="0.52">
      <stop offset="0%" stop-color="{p['blue']}" stop-opacity="{p['glow_opacity']}"/>
      <stop offset="100%" stop-color="{p['blue']}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="glow-r-{theme}" cx="0.86" cy="0.72" r="0.48">
      <stop offset="0%" stop-color="{p['violet']}" stop-opacity="{p['glow_opacity']}"/>
      <stop offset="100%" stop-color="{p['violet']}" stop-opacity="0"/>
    </radialGradient>
    <pattern id="grid-{theme}" width="40" height="40" patternUnits="userSpaceOnUse">
      <path d="M 40 0 L 0 0 0 40" fill="none" stroke="{p['grid']}" stroke-width="0.8" stroke-opacity="{p['grid_opacity']}"/>
    </pattern>
    <linearGradient id="scan-{theme}" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{p['cyan']}" stop-opacity="0"/>
      <stop offset="50%" stop-color="{p['cyan']}" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="{p['violet']}" stop-opacity="0"/>
    </linearGradient>
    <clipPath id="frame-{theme}">
      <rect x="8" y="8" width="1184" height="294" rx="18"/>
    </clipPath>
  </defs>

  <g clip-path="url(#frame-{theme})">
    <rect width="1200" height="310" fill="url(#bg-{theme})"/>
    <rect width="1200" height="310" fill="url(#grid-{theme})"/>
    <rect width="1200" height="310" fill="url(#glow-l-{theme})"/>
    <rect width="1200" height="310" fill="url(#glow-r-{theme})"/>

    <!-- Subtle radar / crosshair geometry on right -->
    <g transform="translate(1048, 162)" opacity="0.55">
      <circle r="92" fill="none" stroke="{p['blue']}" stroke-width="0.9" stroke-opacity="0.3" stroke-dasharray="4 8">
        <animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="42s" repeatCount="indefinite"/>
      </circle>
      <circle r="66" fill="none" stroke="{p['violet']}" stroke-width="0.9" stroke-opacity="0.35" stroke-dasharray="2 10">
        <animateTransform attributeName="transform" type="rotate" from="360" to="0" dur="28s" repeatCount="indefinite"/>
      </circle>
      <circle r="38" fill="none" stroke="{p['cyan']}" stroke-width="1" stroke-opacity="0.45"/>
      <line x1="-104" y1="0" x2="104" y2="0" stroke="{p['grid']}" stroke-width="0.8"/>
      <line x1="0" y1="-104" x2="0" y2="104" stroke="{p['grid']}" stroke-width="0.8"/>
      <polygon points="0,-14 12,7 -12,7" fill="none" stroke="{p['cyan']}" stroke-width="1.2" opacity="0.85"/>
      <circle r="4" fill="{p['cyan']}">
        <animate attributeName="r" values="3;5.5;3" dur="2.8s" repeatCount="indefinite"/>
        <animate attributeName="opacity" values="1;0.45;1" dur="2.8s" repeatCount="indefinite"/>
      </circle>
      <text x="0" y="114" text-anchor="middle" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="9" letter-spacing="1.4" fill="{p['text_muted']}">TELEMETRY LOCK</text>
    </g>

    <!-- Animated top beam -->
    <rect x="-360" y="8" width="360" height="2.5" fill="url(#scan-{theme})">
      <animate attributeName="x" from="-360" to="1200" dur="5.2s" repeatCount="indefinite"/>
    </rect>
  </g>

  <!-- Outer glassmorphic border -->
  <rect x="8.5" y="8.5" width="1183" height="293" rx="18" fill="none" stroke="{p['card_border']}" stroke-width="1.2"/>

  <!-- Precision corner L-brackets -->
  <path d="M 28 46 L 28 28 L 46 28" fill="none" stroke="{p['blue']}" stroke-width="2" stroke-linecap="round"/>
  <path d="M 1154 28 L 1172 28 L 1172 46" fill="none" stroke="{p['cyan']}" stroke-width="2" stroke-linecap="round"/>
  <path d="M 28 264 L 28 282 L 46 282" fill="none" stroke="{p['violet']}" stroke-width="2" stroke-linecap="round"/>
  <path d="M 1154 282 L 1172 282 L 1172 264" fill="none" stroke="{p['blue']}" stroke-width="2" stroke-linecap="round"/>

  <!-- Top telemetry status line -->
  <g transform="translate(56, 56)">
    <circle cx="5" cy="-4" r="4" fill="{p['emerald']}">
      <animate attributeName="opacity" values="1;0.35;1" dur="2.1s" repeatCount="indefinite"/>
    </circle>
    <text x="18" y="0" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" font-weight="600" letter-spacing="1.8" fill="{p['text_secondary']}">SYS.ONLINE  //  {esc(USERNAME.upper())}  //  ACTIVE SINCE {esc(fmt_month_year(stats['created_at']))}</text>
  </g>

  <!-- Top-right sync stamp -->
  <text x="1144" y="56" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" letter-spacing="1.4" fill="{p['text_muted']}">LAST PUSH · {esc(stats['latest_push'])}</text>

  <!-- Accent hairline -->
  <rect x="56" y="76" width="840" height="1" fill="url(#accent-{theme})" opacity="0.5"/>

  <!-- Hero title -->
  <text x="56" y="148" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="56" font-weight="800" letter-spacing="-1.2" fill="{p['text_primary']}">{esc(stats['name'])}<tspan fill="url(#accent-{theme})">.</tspan></text>

  <!-- Geometric tagline -->
  <text x="56" y="184" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="14" font-weight="600" letter-spacing="2.2" fill="{p['blue']}">COMPUTER VISION  <tspan fill="{p['text_muted']}">·</tspan>  AR / HUD SYSTEMS  <tspan fill="{p['text_muted']}">·</tspan>  APPLIED ML  <tspan fill="{p['text_muted']}">·</tspan>  ALGORITHMS</text>
  <text x="56" y="208" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="14" fill="{p['text_secondary']}">Engineering real-time facial telemetry, corneal OCR, multilingual ML pipelines &amp; clean C++/Java/Python solutions.</text>

  <!-- Live telemetry chips -->
  {"".join(chip_xml)}
</svg>
"""


def build_divider_svg(theme: str) -> str:
    p = PALETTES[theme]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 24" width="100%" role="presentation">
  <defs>
    <linearGradient id="div-line-{theme}" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{p['card_border']}" stop-opacity="0"/>
      <stop offset="25%" stop-color="{p['blue']}" stop-opacity="0.55"/>
      <stop offset="50%" stop-color="{p['cyan']}" stop-opacity="0.85"/>
      <stop offset="75%" stop-color="{p['violet']}" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="{p['card_border']}" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="div-pulse-{theme}" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{p['cyan']}" stop-opacity="0"/>
      <stop offset="50%" stop-color="{p['cyan']}" stop-opacity="1"/>
      <stop offset="100%" stop-color="{p['violet']}" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <line x1="20" y1="12" x2="1180" y2="12" stroke="url(#div-line-{theme})" stroke-width="1"/>
  <rect x="-240" y="10.75" width="240" height="2.5" rx="1.25" fill="url(#div-pulse-{theme})">
    <animate attributeName="x" from="-240" to="1200" dur="4.4s" repeatCount="indefinite"/>
  </rect>
  <polygon points="600,6 606,12 600,18 594,12" fill="{p['bg0']}" stroke="{p['cyan']}" stroke-width="1.4"/>
</svg>
"""


def build_progress_svg(stats: dict[str, Any], theme: str) -> str:
    p = PALETTES[theme]
    langs = stats["languages"][:6]
    total_bytes = stats["total_code_bytes"] or 1
    top_total = sum(l["bytes"] for l in langs)
    other_bytes = max(0, total_bytes - top_total)

    # Stacked bar segments
    bar_x = 40
    bar_w = 656
    seg_xml = []
    cx = bar_x
    for idx, lang in enumerate(langs):
        color = p[LANG_COLOR_KEYS.get(lang["name"], "blue")]
        w = max(2.0, (lang["bytes"] / total_bytes) * bar_w)
        if idx == len(langs) - 1 and other_bytes == 0:
            w = max(2.0, (bar_x + bar_w) - cx)
        seg_xml.append(f'<rect x="{cx:.1f}" y="82" width="{w:.1f}" height="12" fill="{color}"/>')
        cx += w
    if other_bytes > 0 and cx < bar_x + bar_w:
        seg_xml.append(
            f'<rect x="{cx:.1f}" y="82" width="{(bar_x + bar_w) - cx:.1f}" height="12" fill="{p["text_muted"]}" opacity="0.5"/>'
        )

    # Individual animated language progress bars
    rows_xml = []
    row_y = 122
    for idx, lang in enumerate(langs):
        color = p[LANG_COLOR_KEYS.get(lang["name"], "blue")]
        pct = lang["pct"]
        target_w = max(4.0, (pct / 100.0) * 360.0)
        delay = f"{idx * 0.08:.2f}s"
        rows_xml.append(
            f"""
    <g transform="translate(40, {row_y})">
      <circle cx="5" cy="5" r="4" fill="{color}"/>
      <text x="18" y="9" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12" font-weight="600" fill="{p['text_primary']}">{esc(lang['name'])}</text>
      <rect x="128" y="1" width="360" height="8" rx="4" fill="{p['bar_track']}"/>
      <rect x="128" y="1" width="{target_w:.1f}" height="8" rx="4" fill="{color}">
        <animate attributeName="width" from="0" to="{target_w:.1f}" dur="0.9s" begin="{delay}" fill="freeze"/>
      </rect>
      <text x="656" y="9" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" fill="{p['text_secondary']}">{pct:.2f}% · {esc(fmt_bytes(lang['bytes']))}</text>
    </g>"""
        )
        row_y += 28

    # Right panel KPI tiles (real verified data)
    kpis = [
        ("PUBLIC REPOS", f"{stats['project_repos']}", "active projects", p["blue"]),
        ("TOTAL COMMITS", f"{stats['total_commits']}", "verified on main", p["cyan"]),
        ("STARS / FORKS", f"{stats['total_stars']} / {stats['total_forks']}", "community signal", p["violet"]),
        ("CODE VOLUME", fmt_bytes(stats["total_code_bytes"]), f"{len(stats['languages'])} languages", p["emerald"]),
    ]
    kpi_xml = []
    positions = [(752, 82), (964, 82), (752, 186), (964, 186)]
    for (kx, ky), (label, val, sub, accent) in zip(positions, kpis):
        kpi_xml.append(
            f"""
    <g transform="translate({kx}, {ky})">
      <rect width="196" height="88" rx="10" fill="{p['chip_bg']}" stroke="{p['chip_border']}" stroke-width="1"/>
      <rect x="14" y="0" width="44" height="2" rx="1" fill="{accent}"/>
      <text x="16" y="26" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10" font-weight="600" letter-spacing="1.2" fill="{p['text_muted']}">{esc(label)}</text>
      <text x="16" y="56" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="25" font-weight="800" fill="{p['text_primary']}">{esc(val)}</text>
      <text x="16" y="75" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10" fill="{p['text_secondary']}">{esc(sub)}</text>
    </g>"""
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 310" width="100%" role="img" aria-label="Language Breakdown and Repository Telemetry">
  <defs>
    <clipPath id="stack-clip-{theme}">
      <rect x="40" y="82" width="656" height="12" rx="6"/>
    </clipPath>
    <linearGradient id="card-grad-{theme}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{p['bg1']}"/>
      <stop offset="100%" stop-color="{p['bg0']}"/>
    </linearGradient>
  </defs>

  <rect x="8" y="8" width="1184" height="294" rx="16" fill="url(#card-grad-{theme})" stroke="{p['card_border']}" stroke-width="1.2"/>
  <line x1="724" y1="30" x2="724" y2="280" stroke="{p['card_border']}" stroke-width="1" stroke-dasharray="3 5"/>

  <!-- Left header -->
  <text x="40" y="46" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.8" fill="{p['blue']}">01 // LANGUAGE TELEMETRY</text>
  <text x="696" y="46" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" fill="{p['text_muted']}">EXCL. PROFILE REPO</text>
  <text x="40" y="66" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="13" fill="{p['text_secondary']}">Byte-weighted source distribution across all {stats['project_repos']} engineering repositories</text>

  <!-- Stacked horizontal distribution bar -->
  <rect x="40" y="82" width="656" height="12" rx="6" fill="{p['bar_track']}"/>
  <g clip-path="url(#stack-clip-{theme})">
    {"".join(seg_xml)}
  </g>

  <!-- Per-language animated bars -->
  {"".join(rows_xml)}

  <!-- Right header -->
  <text x="752" y="46" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.8" fill="{p['violet']}">02 // ACCOUNT METRICS</text>
  <text x="1160" y="46" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" fill="{p['text_muted']}">LIVE API</text>
  <text x="752" y="66" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="13" fill="{p['text_secondary']}">Verified GitHub REST snapshot · {esc(stats['latest_push'])}</text>

  {"".join(kpi_xml)}
</svg>
"""


def build_leetcode_svg(stats: dict[str, Any], theme: str) -> str:
    p = PALETTES[theme]
    dsa = stats["dsa"]
    total = max(1, dsa["unique_total"])
    diff = dsa["difficulty"]
    easy = diff.get("easy", 0)
    medium = diff.get("medium", 0)
    hard = diff.get("hard", 0)
    basic = diff.get("basic", 0)
    langs = dsa.get("dsa100_languages", {"C++": 0, "Java": 0, "Python": 0})

    # Ring geometry (radius 68, circumference ~427.26)
    r = 68
    c = 2 * 3.141592653589793 * r
    e_len = (easy / total) * c
    m_len = (medium / total) * c
    h_len = (hard / total) * c
    b_len = (basic / total) * c

    bars = [
        ("EASY", easy, p["emerald"]),
        ("MEDIUM", medium, p["amber"]),
        ("HARD", hard, p["rose"]),
        ("CF BASIC", basic, p["blue"]),
    ]
    bar_xml = []
    by = 98
    for idx, (label, count, color) in enumerate(bars):
        pct = (count / total) * 100
        tw = max(4.0, (count / total) * 330.0) if count else 0
        bar_xml.append(
            f"""
    <g transform="translate(300, {by})">
      <text x="0" y="10" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" font-weight="700" letter-spacing="1" fill="{color}">{esc(label)}</text>
      <rect x="92" y="2" width="330" height="9" rx="4.5" fill="{p['bar_track']}"/>
      <rect x="92" y="2" width="{tw:.1f}" height="9" rx="4.5" fill="{color}">
        <animate attributeName="width" from="0" to="{tw:.1f}" dur="0.85s" begin="{idx * 0.1:.2f}s" fill="freeze"/>
      </rect>
      <text x="518" y="10" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12" font-weight="700" fill="{p['text_primary']}">{count} <tspan font-weight="400" fill="{p['text_muted']}">({pct:.0f}%)</tspan></text>
    </g>"""
        )
        by += 36

    # Language pills for 100-Days-DSA
    lang_pills = []
    lx = 870
    for lname, accent in [("C++", p["emerald"]), ("Java", p["amber"]), ("Python", p["blue"])]:
        cnt = langs.get(lname, 0)
        lang_pills.append(
            f"""
    <g transform="translate({lx}, 102)">
      <rect width="90" height="68" rx="10" fill="{p['chip_bg']}" stroke="{p['chip_border']}" stroke-width="1"/>
      <rect x="20" y="0" width="50" height="2" rx="1" fill="{accent}"/>
      <text x="45" y="28" text-anchor="middle" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" font-weight="600" fill="{p['text_muted']}">{esc(lname)}</text>
      <text x="45" y="53" text-anchor="middle" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="22" font-weight="800" fill="{p['text_primary']}">{cnt}</text>
    </g>"""
        )
        lx += 102

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 264" width="100%" role="img" aria-label="Deduplicated Competitive Programming and DSA Stats">
  <defs>
    <linearGradient id="dsa-bg-{theme}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{p['bg1']}"/>
      <stop offset="100%" stop-color="{p['bg0']}"/>
    </linearGradient>
  </defs>

  <rect x="8" y="8" width="1184" height="248" rx="16" fill="url(#dsa-bg-{theme})" stroke="{p['card_border']}" stroke-width="1.2"/>
  <line x1="842" y1="32" x2="842" y2="232" stroke="{p['card_border']}" stroke-width="1" stroke-dasharray="3 5"/>

  <!-- Header -->
  <text x="40" y="46" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.8" fill="{p['cyan']}">03 // ALGORITHMS &amp; COMPETITIVE PROGRAMMING TELEMETRY</text>
  <text x="818" y="46" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10" fill="{p['text_muted']}">DEDUPLICATED ACROSS 3 REPOS</text>
  <text x="40" y="66" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="13" fill="{p['text_secondary']}">Unique solved problems merged from 100-Days-DSA · Codeforces-Solutions · DSA (zero double-counting)</text>

  <!-- Donut ring -->
  <g transform="translate(154, 158)">
    <circle r="{r}" fill="none" stroke="{p['bar_track']}" stroke-width="12"/>
    <circle r="{r}" fill="none" stroke="{p['emerald']}" stroke-width="12"
            stroke-dasharray="{e_len:.2f} {c:.2f}" stroke-dashoffset="0" transform="rotate(-90)"/>
    <circle r="{r}" fill="none" stroke="{p['amber']}" stroke-width="12"
            stroke-dasharray="{m_len:.2f} {c:.2f}" stroke-dashoffset="{-e_len:.2f}" transform="rotate(-90)"/>
    <circle r="{r}" fill="none" stroke="{p['rose']}" stroke-width="12"
            stroke-dasharray="{h_len:.2f} {c:.2f}" stroke-dashoffset="{-(e_len + m_len):.2f}" transform="rotate(-90)"/>
    <circle r="{r}" fill="none" stroke="{p['blue']}" stroke-width="12"
            stroke-dasharray="{b_len:.2f} {c:.2f}" stroke-dashoffset="{-(e_len + m_len + h_len):.2f}" transform="rotate(-90)"/>
    <text y="-2" text-anchor="middle" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="38" font-weight="800" fill="{p['text_primary']}">{dsa['unique_total']}</text>
    <text y="20" text-anchor="middle" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10" font-weight="600" letter-spacing="1.4" fill="{p['text_muted']}">UNIQUE SOLVED</text>
  </g>

  <!-- Difficulty bars -->
  {"".join(bar_xml)}

  <!-- Right panel: 100-Days-DSA language mix -->
  <text x="870" y="46" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.6" fill="{p['violet']}">100-DAYS-DSA</text>
  <text x="870" y="66" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="13" fill="{p['text_secondary']}">{dsa['dsa100_folders']} problem folders by language</text>
  {"".join(lang_pills)}

  <g transform="translate(870, 186)">
    <rect width="294" height="44" rx="8" fill="{p['chip_bg']}" stroke="{p['chip_border']}" stroke-width="1"/>
    <text x="14" y="18" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="9.5" letter-spacing="1.1" fill="{p['text_muted']}">SYNCED SOURCES</text>
    <text x="14" y="34" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" font-weight="600" fill="{p['cyan']}">CF-Solutions ({dsa['sources'].get('Codeforces-Solutions', {}).get('total', 0)}) · DSA ({dsa['sources'].get('DSA', {}).get('total', 0)})</text>
  </g>
</svg>
"""


def build_footer_svg(stats: dict[str, Any], theme: str) -> str:
    p = PALETTES[theme]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 74" width="100%" role="presentation">
  <defs>
    <linearGradient id="ft-line-{theme}" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{p['blue']}" stop-opacity="0"/>
      <stop offset="35%" stop-color="{p['blue']}" stop-opacity="0.7"/>
      <stop offset="50%" stop-color="{p['cyan']}" stop-opacity="0.95"/>
      <stop offset="65%" stop-color="{p['violet']}" stop-opacity="0.7"/>
      <stop offset="100%" stop-color="{p['violet']}" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="ft-scan-{theme}" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{p['cyan']}" stop-opacity="0"/>
      <stop offset="50%" stop-color="{p['cyan']}" stop-opacity="0.9"/>
      <stop offset="100%" stop-color="{p['violet']}" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="1184" height="58" rx="12" fill="{p['bg1']}" stroke="{p['card_border']}" stroke-width="1"/>
  <rect x="8" y="8" width="1184" height="2" rx="1" fill="url(#ft-line-{theme})"/>
  <rect x="-260" y="8" width="260" height="2" fill="url(#ft-scan-{theme})">
    <animate attributeName="x" from="-260" to="1200" dur="5.8s" repeatCount="indefinite"/>
  </rect>
  <text x="36" y="42" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="600" letter-spacing="1.4" fill="{p['text_secondary']}">{esc(USERNAME.upper())} // END OF TRANSMISSION</text>
  <text x="1164" y="42" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" letter-spacing="1.2" fill="{p['text_muted']}">AUTO-SYNCED VIA GITHUB ACTIONS · {esc(stats['latest_push'])}</text>
</svg>
"""


def write_and_validate_svg(path: Path, content: str) -> None:
    ET.fromstring(content)  # Strict XML verification
    path.write_text(content, encoding="utf-8")


def generate_assets(stats: dict[str, Any]) -> list[Path]:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    builders = {
        "banner": build_banner_svg,
        "divider": build_divider_svg,
        "progress": build_progress_svg,
        "leetcode": build_leetcode_svg,
        "footer": build_footer_svg,
    }
    for name, fn in builders.items():
        if name == "divider":
            dark_svg = fn("dark")
            light_svg = fn("light")
        else:
            dark_svg = fn(stats, "dark")
            light_svg = fn(stats, "light")

        for suffix, svg in (("-dark.svg", dark_svg), ("-light.svg", light_svg), (".svg", dark_svg)):
            out = ASSETS_DIR / f"{name}{suffix}"
            write_and_validate_svg(out, svg)
            written.append(out)
    return written


def build_stats_markdown_table(stats: dict[str, Any]) -> str:
    rows = [
        "| Repository | Primary | Commits | Stars | Forks | Last Push |",
        "| :--- | :--- | :---: | :---: | :---: | :---: |",
    ]
    for r in stats["repositories"]:
        name_md = f"[`{r['name']}`]({r['url']})"
        lang = r["primary_language"] or "—"
        rows.append(
            f"| {name_md} | `{lang}` | {r['commits']} | {r['stars']} | {r['forks']} | `{r['pushed_at']}` |"
        )
    dsa = stats["dsa"]
    d = dsa["difficulty"]
    summary = (
        f"> **Verified Snapshot (`{stats['latest_push']}`):** "
        f"`{stats['project_repos']}` project repositories · "
        f"`{stats['total_commits']}` total commits · "
        f"`{fmt_bytes(stats['total_code_bytes'])}` across `{len(stats['languages'])}` languages · "
        f"`{dsa['unique_total']}` unique DSA problems "
        f"(`{d['easy']}` Easy / `{d['medium']}` Medium / `{d['hard']}` Hard / `{d['basic']}` CF Basic)"
    )
    return summary + "\n\n" + "\n".join(rows)


def update_readme_stats_block(stats: dict[str, Any]) -> bool:
    if not README_PATH.exists():
        return False
    content = README_PATH.read_text(encoding="utf-8")
    start_tag = "<!-- STATS:START -->"
    end_tag = "<!-- STATS:END -->"
    if start_tag not in content or end_tag not in content:
        return False
    block = f"{start_tag}\n{build_stats_markdown_table(stats)}\n{end_tag}"
    updated = re.sub(
        re.escape(start_tag) + r".*?" + re.escape(end_tag),
        lambda _: block,
        content,
        flags=re.S,
    )
    if updated != content:
        README_PATH.write_text(updated, encoding="utf-8")
        return True
    return False


def validate_all_svgs() -> None:
    svgs = sorted(ASSETS_DIR.glob("*.svg"))
    if not svgs:
        raise SystemExit("ERROR: No SVG assets found in assets/")
    for svg in svgs:
        ET.parse(svg)
    print(f"Validated {len(svgs)} SVG assets (strict XML).")


def main() -> None:
    parser = argparse.ArgumentParser(description="Update GitHub profile dashboard telemetry and SVGs.")
    parser.add_argument("--offline", action="store_true", help="Regenerate SVGs using cached data/stats.json.")
    parser.add_argument("--validate-only", action="store_true", help="Validate existing SVGs and data/stats.json.")
    args = parser.parse_args()

    if args.validate_only:
        if not STATS_PATH.exists():
            raise SystemExit("ERROR: data/stats.json is missing.")
        json.loads(STATS_PATH.read_text(encoding="utf-8"))
        validate_all_svgs()
        print("Validation passed.")
        return

    if args.offline:
        if not STATS_PATH.exists():
            raise SystemExit("ERROR: --offline requested but data/stats.json does not exist.")
        stats = json.loads(STATS_PATH.read_text(encoding="utf-8"))
    else:
        try:
            stats = collect_stats()
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            STATS_PATH.write_text(json.dumps(stats, indent=2, sort_keys=False) + "\n", encoding="utf-8")
        except Exception as exc:
            print(f"WARNING: Live GitHub API fetch failed ({exc}); falling back to cached data/stats.json.", file=sys.stderr)
            if not STATS_PATH.exists():
                raise
            stats = json.loads(STATS_PATH.read_text(encoding="utf-8"))

    written = generate_assets(stats)
    readme_changed = update_readme_stats_block(stats)
    print(
        f"Generated {len(written)} SVG assets; "
        f"repos={stats['project_repos']}, commits={stats['total_commits']}, "
        f"dsa_unique={stats['dsa']['unique_total']}, readme_updated={readme_changed}."
    )


if __name__ == "__main__":
    main()
