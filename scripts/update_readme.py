#!/usr/bin/env python3
"""
Autonomous GitHub Profile Telemetry & S-Tier SVG Dashboard Generator
for rahuljaiswal11-max (Zero external dependencies — Python 3 stdlib only).

Data sources (strictly NO fabricated metrics):
  1. GitHub REST API — repositories, language bytes, commit counts,
     14-day/recent commit activity & cross-repo engineering logs.
  2. Deduplicated local DSA repo audit across 100-Days-DSA,
     Codeforces-Solutions, and DSA.
  3. Optional LeetCode GraphQL API via LEETCODE_USERNAME env var.
  4. Optional Codeforces REST API via CODEFORCES_HANDLE env var.
  5. Optional WakaTime API via WAKATIME_API_KEY env var.
  6. Preserves Issue-Ops interactive state (`interactions`: telemetry pings
     & sanitized guestbook entries) stored inside data/stats.json.

Outputs:
  - data/stats.json & mirrored docs/data/stats.json (for GitHub Pages 3D HUD)
  - assets/{banner,divider,progress,leetcode,activity,guestbook,footer,
            preview-osteology,preview-eyetext,preview-nextext,preview-signbridge}
            -{dark,light}.svg (+ dark defaults)
  - Auto-synced <!-- STATS:START --> and <!-- LOGS:START --> blocks in README.md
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
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

USERNAME = "rahuljaiswal11-max"
PROFILE_REPO = "rahuljaiswal11-max"
PAGES_URL = f"https://{USERNAME}.github.io/{PROFILE_REPO}/"
DSA_SYNC_REPOS = ["Codeforces-Solutions", "DSA"]
DSA_LEETHUB_REPO = "100-Days-DSA"
LOG_REPOS = [
    "osteology-hud",
    "eyetext-ai",
    "NexText-AI",
    "Test-Aircanvas-project-3",
    "100-Days-DSA",
    "Codeforces-Solutions",
]

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
DATA_DIR = ROOT / "data"
DOCS_DATA_DIR = ROOT / "docs" / "data"
STATS_PATH = DATA_DIR / "stats.json"
DOCS_STATS_PATH = DOCS_DATA_DIR / "stats.json"
README_PATH = ROOT / "README.md"
DOCS_INDEX_PATH = ROOT / "docs" / "index.html"

PALETTES = {
    "dark": {
        "bg0": "#09090B",
        "bg1": "#0D1117",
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


def fmt_bytes(num_bytes: int) -> str:
    if num_bytes >= 1_000_000:
        return f"{num_bytes / 1_000_000:.2f} MB"
    if num_bytes >= 1_000:
        return f"{num_bytes / 1_000:.1f} KB"
    return f"{num_bytes} B"


def fmt_month_year(ym: str) -> str:
    try:
        return dt.datetime.strptime(ym, "%Y-%m").strftime("%b %Y").upper()
    except Exception:
        return ym


def default_interactions() -> dict[str, Any]:
    return {
        "telemetry_pings": 0,
        "last_ping_at": "",
        "last_ping_by": "",
        "guestbook": [],
    }


def load_cached_stats() -> dict[str, Any]:
    if STATS_PATH.exists():
        try:
            return json.loads(STATS_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def gh_get_json(endpoint: str, with_headers: bool = False) -> Any:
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
        return int(m.group(1)) if m else len(data)
    except Exception:
        return 0


def fetch_leetcode_profile(username: str) -> dict[str, Any]:
    """Query public LeetCode GraphQL API. Returns configured=False if unset or missing."""
    handle = username.strip()
    if not handle:
        return {"configured": False, "handle": "", "status": "UNLINKED"}

    query = """
    query getUserProfile($username: String!) {
      matchedUser(username: $username) {
        username
        profile { ranking }
        submitStats: submitStatsGlobal {
          acSubmissionNum { difficulty count }
        }
        userCalendar { streak totalActiveDays }
      }
      userContestRanking(username: $username) {
        rating
        globalRanking
        attendedContestsCount
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"username": handle}}).encode("utf-8")
    req = urllib.request.Request(
        "https://leetcode.com/graphql",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Referer": f"https://leetcode.com/{handle}/",
            "User-Agent": "Mozilla/5.0 (compatible; GitHubProfileTelemetry/2.0)",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        mu = (body.get("data") or {}).get("matchedUser")
        if not mu:
            return {"configured": False, "handle": handle, "status": "NOT_FOUND"}

        ac_map = {
            row["difficulty"].lower(): int(row["count"])
            for row in (mu.get("submitStats") or {}).get("acSubmissionNum", [])
            if "difficulty" in row and "count" in row
        }
        cal = mu.get("userCalendar") or {}
        contest = (body.get("data") or {}).get("userContestRanking") or {}
        return {
            "configured": True,
            "handle": mu.get("username") or handle,
            "status": "LIVE",
            "total_solved": ac_map.get("all", 0),
            "easy": ac_map.get("easy", 0),
            "medium": ac_map.get("medium", 0),
            "hard": ac_map.get("hard", 0),
            "streak": int(cal.get("streak") or 0),
            "active_days": int(cal.get("totalActiveDays") or 0),
            "ranking": int((mu.get("profile") or {}).get("ranking") or 0),
            "contest_rating": round(float(contest["rating"]), 1) if contest.get("rating") is not None else None,
            "contest_attended": int(contest.get("attendedContestsCount") or 0),
        }
    except Exception as exc:
        return {"configured": False, "handle": handle, "status": f"ERROR:{type(exc).__name__}"}


def fetch_codeforces_profile(handle: str) -> dict[str, Any]:
    """Query public Codeforces REST API. Returns configured=False if unset or missing."""
    h = handle.strip()
    if not h:
        return {"configured": False, "handle": "", "status": "UNLINKED"}

    try:
        enc = urllib.parse.quote(h)
        req_info = urllib.request.Request(
            f"https://codeforces.com/api/user.info?handles={enc}",
            headers={"User-Agent": "GitHubProfileTelemetry/2.0"},
        )
        with urllib.request.urlopen(req_info, timeout=15) as resp:
            info_body = json.loads(resp.read().decode("utf-8"))
        if info_body.get("status") != "OK" or not info_body.get("result"):
            return {"configured": False, "handle": h, "status": "NOT_FOUND"}
        u = info_body["result"][0]

        solved = 0
        try:
            req_st = urllib.request.Request(
                f"https://codeforces.com/api/user.status?handle={enc}&from=1&count=1000",
                headers={"User-Agent": "GitHubProfileTelemetry/2.0"},
            )
            with urllib.request.urlopen(req_st, timeout=15) as resp:
                st_body = json.loads(resp.read().decode("utf-8"))
            if st_body.get("status") == "OK":
                ac_ids = set()
                for sub in st_body.get("result", []):
                    if sub.get("verdict") == "OK":
                        prob = sub.get("problem") or {}
                        ac_ids.add(f"{prob.get('contestId', '')}-{prob.get('index', '')}")
                solved = len(ac_ids)
        except Exception:
            solved = 0

        return {
            "configured": True,
            "handle": u.get("handle") or h,
            "status": "LIVE",
            "rating": int(u["rating"]) if "rating" in u else None,
            "max_rating": int(u["maxRating"]) if "maxRating" in u else None,
            "rank": str(u.get("rank") or "unrated"),
            "max_rank": str(u.get("maxRank") or "unrated"),
            "solved_count": solved,
        }
    except Exception as exc:
        return {"configured": False, "handle": h, "status": f"ERROR:{type(exc).__name__}"}


def fetch_wakatime_summary(api_key: str) -> dict[str, Any]:
    """Optional WakaTime 7-day summary. Requires WAKATIME_API_KEY env var."""
    key = api_key.strip()
    if not key:
        return {"configured": False, "status": "UNLINKED", "total_seconds": 0, "languages": []}

    auth = base64.b64encode(f"{key}:".encode("utf-8")).decode("ascii")
    req = urllib.request.Request(
        "https://wakatime.com/api/v1/users/current/stats/last_7_days",
        headers={"Authorization": f"Basic {auth}", "User-Agent": "GitHubProfileTelemetry/2.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        data = body.get("data") or {}
        langs = [
            {
                "name": str(l.get("name", "")),
                "hours": round(float(l.get("total_seconds", 0)) / 3600.0, 2),
                "pct": round(float(l.get("percent", 0)), 1),
            }
            for l in (data.get("languages") or [])[:5]
        ]
        return {
            "configured": True,
            "status": "LIVE",
            "human_readable_total": str(data.get("human_readable_total_including_other_language") or ""),
            "total_seconds": int(data.get("total_seconds_including_other_language") or 0),
            "languages": langs,
        }
    except Exception as exc:
        return {"configured": False, "status": f"ERROR:{type(exc).__name__}", "total_seconds": 0, "languages": []}


def collect_recent_logs_and_velocity() -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    """Collect real recent commits across flagship repos + 14-day commit velocity."""
    logs: list[dict[str, str]] = []
    daily_counts: dict[str, int] = {}

    today = dt.date.today()
    for offset in range(13, -1, -1):
        day = (today - dt.timedelta(days=offset)).isoformat()
        daily_counts[day] = 0

    for repo in LOG_REPOS:
        try:
            commits = gh_get_json(f"repos/{USERNAME}/{repo}/commits?per_page=10")
            if not isinstance(commits, list):
                continue
            for idx, c in enumerate(commits):
                commit_obj = c.get("commit") or {}
                author_date = ((commit_obj.get("author") or {}).get("date") or "")[:10]
                if author_date in daily_counts:
                    daily_counts[author_date] += 1
                if idx < 2:
                    msg = (commit_obj.get("message") or "").splitlines()[0].strip()
                    if msg.startswith("chore(stats):"):
                        continue
                    logs.append(
                        {
                            "repo": repo,
                            "sha": (c.get("sha") or "")[:7],
                            "date": author_date,
                            "message": msg[:92],
                            "url": c.get("html_url") or f"https://github.com/{USERNAME}/{repo}",
                        }
                    )
        except Exception:
            continue

    logs.sort(key=lambda x: x["date"], reverse=True)
    velocity = [{"date": d, "commits": daily_counts[d]} for d in sorted(daily_counts.keys())]
    return logs[:8], velocity


def collect_dsa_stats() -> dict[str, Any]:
    seen_norms: set[str] = set()
    difficulty = {"easy": 0, "medium": 0, "hard": 0, "basic": 0}
    sources: dict[str, dict[str, Any]] = {}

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
        synced = list((st.get("syncedProblems") or {}).keys())
        overlap_count = sum(1 for p in synced if normalize_problem_title(p) in seen_norms)
        if overlap_count == 0:
            for k in ("easy", "medium", "hard", "basic"):
                difficulty[k] += int(dc.get(k, 0))
            for p in synced:
                seen_norms.add(normalize_problem_title(p))
        else:
            for p in synced:
                seen_norms.add(normalize_problem_title(p))

    dsa100_lang_counts = {"C++": 0, "Java": 0, "Python": 0}
    dsa100_folders = 0
    try:
        tree_obj = gh_get_json(f"repos/{USERNAME}/{DSA_LEETHUB_REPO}/git/trees/main?recursive=1")
        folders: dict[str, list[str]] = {}
        for item in tree_obj.get("tree", []):
            path = item.get("path", "")
            if item.get("type") == "blob" and "/" in path:
                folder, fname = path.split("/", 1)
                if re.match(r"^\d+-", folder):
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


def collect_stats(prev: dict[str, Any]) -> dict[str, Any]:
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
    recent_logs, commit_velocity = collect_recent_logs_and_velocity()

    # Optional external platform APIs (never invent data if unlinked)
    lc_user = os.environ.get("LEETCODE_USERNAME", "")
    cf_user = os.environ.get("CODEFORCES_HANDLE", "")
    waka_key = os.environ.get("WAKATIME_API_KEY", "")

    platforms = {
        "leetcode": fetch_leetcode_profile(lc_user) if lc_user else prev.get("platforms", {}).get("leetcode", {"configured": False, "handle": "", "status": "UNLINKED"}),
        "codeforces": fetch_codeforces_profile(cf_user) if cf_user else prev.get("platforms", {}).get("codeforces", {"configured": False, "handle": "", "status": "UNLINKED"}),
        "wakatime": fetch_wakatime_summary(waka_key) if waka_key else prev.get("platforms", {}).get("wakatime", {"configured": False, "status": "UNLINKED", "total_seconds": 0, "languages": []}),
    }

    interactions = prev.get("interactions") or default_interactions()
    if not isinstance(interactions.get("guestbook"), list):
        interactions["guestbook"] = []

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
        "created_at": (user.get("created_at") or "2026-04")[:7],
        "pages_url": PAGES_URL,
        "languages": languages,
        "dsa": dsa,
        "platforms": platforms,
        "commit_velocity_14d": commit_velocity,
        "recent_logs": recent_logs,
        "interactions": interactions,
        "repositories": repo_rows,
    }


def ensure_defaults(stats: dict[str, Any]) -> dict[str, Any]:
    stats.setdefault("pages_url", PAGES_URL)
    stats.setdefault("platforms", {
        "leetcode": {"configured": False, "handle": "", "status": "UNLINKED"},
        "codeforces": {"configured": False, "handle": "", "status": "UNLINKED"},
        "wakatime": {"configured": False, "status": "UNLINKED", "total_seconds": 0, "languages": []},
    })
    stats.setdefault("commit_velocity_14d", [])
    stats.setdefault("recent_logs", [])
    stats.setdefault("interactions", default_interactions())
    return stats


def build_banner_svg(stats: dict[str, Any], theme: str) -> str:
    p = PALETTES[theme]
    pings = int((stats.get("interactions") or {}).get("telemetry_pings", 0))
    chips = [
        ("REPOS", f"{stats['project_repos']} PROJECTS"),
        ("COMMITS", f"{stats['total_commits']} TOTAL"),
        ("DSA", f"{stats['dsa']['unique_total']} UNIQUE"),
        ("PINGS", f"#{pings:04d} LIVE"),
        ("3D HUD", "PAGES READY ↗"),
    ]
    chip_xml = []
    x = 56
    chip_w_map = [146, 148, 138, 138, 174]
    for idx, ((label, val), w) in enumerate(zip(chips, chip_w_map)):
        accent = [p["blue"], p["cyan"], p["violet"], p["emerald"], p["cyan"]][idx % 5]
        chip_xml.append(
            f"""
    <g transform="translate({x}, 228)">
      <rect width="{w}" height="40" rx="8" fill="{p['chip_bg']}" fill-opacity="0.94" stroke="{accent if idx == 4 else p['chip_border']}" stroke-width="1"/>
      <rect x="0" y="10" width="2.5" height="20" rx="1.25" fill="{accent}" opacity="0.95"/>
      <text x="14" y="16" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="9" font-weight="600" letter-spacing="1.2" fill="{p['text_muted']}">{esc(label)}</text>
      <text x="14" y="31" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" font-weight="700" letter-spacing="0.4" fill="{accent if idx == 4 else p['text_primary']}">{esc(val)}</text>
    </g>"""
        )
        x += w + 12

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 310" width="100%" role="img" aria-label="Rahul Jaiswal — Autonomous Developer Dashboard Banner">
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

    <!-- Rotating holographic command reticle -->
    <g transform="translate(1042, 162)" opacity="0.62">
      <circle r="92" fill="none" stroke="{p['blue']}" stroke-width="0.9" stroke-opacity="0.32" stroke-dasharray="4 8">
        <animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="40s" repeatCount="indefinite"/>
      </circle>
      <circle r="66" fill="none" stroke="{p['violet']}" stroke-width="0.9" stroke-opacity="0.38" stroke-dasharray="2 10">
        <animateTransform attributeName="transform" type="rotate" from="360" to="0" dur="26s" repeatCount="indefinite"/>
      </circle>
      <polygon points="0,-42 36,-21 36,21 0,42 -36,21 -36,-21" fill="none" stroke="{p['cyan']}" stroke-width="1.1" opacity="0.65">
        <animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="30s" repeatCount="indefinite"/>
      </polygon>
      <line x1="-104" y1="0" x2="104" y2="0" stroke="{p['grid']}" stroke-width="0.8"/>
      <line x1="0" y1="-104" x2="0" y2="104" stroke="{p['grid']}" stroke-width="0.8"/>
      <circle r="4" fill="{p['cyan']}">
        <animate attributeName="r" values="3;5.5;3" dur="2.6s" repeatCount="indefinite"/>
        <animate attributeName="opacity" values="1;0.4;1" dur="2.6s" repeatCount="indefinite"/>
      </circle>
      <text x="0" y="114" text-anchor="middle" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="9" letter-spacing="1.4" fill="{p['text_muted']}">TELEMETRY LOCK</text>
    </g>

    <rect x="-360" y="8" width="360" height="2.5" fill="url(#scan-{theme})">
      <animate attributeName="x" from="-360" to="1200" dur="5.0s" repeatCount="indefinite"/>
    </rect>
  </g>

  <rect x="8.5" y="8.5" width="1183" height="293" rx="18" fill="none" stroke="{p['card_border']}" stroke-width="1.2"/>
  <path d="M 28 46 L 28 28 L 46 28" fill="none" stroke="{p['blue']}" stroke-width="2" stroke-linecap="round"/>
  <path d="M 1154 28 L 1172 28 L 1172 46" fill="none" stroke="{p['cyan']}" stroke-width="2" stroke-linecap="round"/>
  <path d="M 28 264 L 28 282 L 46 282" fill="none" stroke="{p['violet']}" stroke-width="2" stroke-linecap="round"/>
  <path d="M 1154 282 L 1172 282 L 1172 264" fill="none" stroke="{p['blue']}" stroke-width="2" stroke-linecap="round"/>

  <g transform="translate(56, 56)">
    <circle cx="5" cy="-4" r="4" fill="{p['emerald']}">
      <animate attributeName="opacity" values="1;0.35;1" dur="2.1s" repeatCount="indefinite"/>
    </circle>
    <text x="18" y="0" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" font-weight="600" letter-spacing="1.8" fill="{p['text_secondary']}">SYS.ONLINE  //  {esc(USERNAME.upper())}  //  ACTIVE SINCE {esc(fmt_month_year(stats['created_at']))}</text>
  </g>

  <!-- Launch Interactive 3D HUD Pill Badge -->
  <g transform="translate(888, 36)">
    <rect width="256" height="28" rx="14" fill="{p['chip_bg']}" stroke="{p['cyan']}" stroke-width="1.1"/>
    <circle cx="16" cy="14" r="3.5" fill="{p['cyan']}">
      <animate attributeName="opacity" values="1;0.3;1" dur="1.8s" repeatCount="indefinite"/>
    </circle>
    <text x="28" y="18" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.2" font-weight="700" letter-spacing="1.0" fill="{p['cyan']}">LAUNCH INTERACTIVE 3D HUD ↗</text>
  </g>

  <rect x="56" y="76" width="840" height="1" fill="url(#accent-{theme})" opacity="0.5"/>
  <text x="56" y="148" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="56" font-weight="800" letter-spacing="-1.2" fill="{p['text_primary']}">{esc(stats['name'])}<tspan fill="url(#accent-{theme})">.</tspan></text>
  <text x="56" y="184" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="13.8" font-weight="600" letter-spacing="2.1" fill="{p['blue']}">COMPUTER VISION  <tspan fill="{p['text_muted']}">·</tspan>  AR / HUD SYSTEMS  <tspan fill="{p['text_muted']}">·</tspan>  APPLIED ML  <tspan fill="{p['text_muted']}">·</tspan>  ALGORITHMS</text>
  <text x="56" y="208" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="13.8" fill="{p['text_secondary']}">Autonomous engineering telemetry, Issue-Ops guestbook, real cross-repo logs &amp; Three.js WebGL command center.</text>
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
    bar_x, bar_w = 40, 656
    seg_xml = []
    cx = float(bar_x)
    for lang in langs:
        color = p[LANG_COLOR_KEYS.get(lang["name"], "blue")]
        w = max(2.0, (lang["bytes"] / total_bytes) * bar_w)
        seg_xml.append(f'<rect x="{cx:.1f}" y="82" width="{w:.1f}" height="12" fill="{color}"/>')
        cx += w

    rows_xml = []
    row_y = 122
    for idx, lang in enumerate(langs):
        color = p[LANG_COLOR_KEYS.get(lang["name"], "blue")]
        pct = lang["pct"]
        target_w = max(4.0, (pct / 100.0) * 360.0)
        rows_xml.append(
            f"""
    <g transform="translate(40, {row_y})">
      <circle cx="5" cy="5" r="4" fill="{color}"/>
      <text x="18" y="9" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12" font-weight="600" fill="{p['text_primary']}">{esc(lang['name'])}</text>
      <rect x="128" y="1" width="360" height="8" rx="4" fill="{p['bar_track']}"/>
      <rect x="128" y="1" width="{target_w:.1f}" height="8" rx="4" fill="{color}">
        <animate attributeName="width" from="0" to="{target_w:.1f}" dur="0.9s" begin="{idx * 0.08:.2f}s" fill="freeze"/>
      </rect>
      <text x="656" y="9" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" fill="{p['text_secondary']}">{pct:.2f}% · {esc(fmt_bytes(lang['bytes']))}</text>
    </g>"""
        )
        row_y += 28

    kpis = [
        ("PUBLIC REPOS", f"{stats['project_repos']}", "active projects", p["blue"]),
        ("TOTAL COMMITS", f"{stats['total_commits']}", "verified on main", p["cyan"]),
        ("STARS / FORKS", f"{stats['total_stars']} / {stats['total_forks']}", "community signal", p["violet"]),
        ("CODE VOLUME", fmt_bytes(stats["total_code_bytes"]), f"{len(stats['languages'])} languages", p["emerald"]),
    ]
    kpi_xml = []
    for (kx, ky), (label, val, sub, accent) in zip([(752, 82), (964, 82), (752, 186), (964, 186)], kpis):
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
    <clipPath id="stack-clip-{theme}"><rect x="40" y="82" width="656" height="12" rx="6"/></clipPath>
    <linearGradient id="card-grad-{theme}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{p['bg1']}"/>
      <stop offset="100%" stop-color="{p['bg0']}"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="1184" height="294" rx="16" fill="url(#card-grad-{theme})" stroke="{p['card_border']}" stroke-width="1.2"/>
  <line x1="724" y1="30" x2="724" y2="280" stroke="{p['card_border']}" stroke-width="1" stroke-dasharray="3 5"/>
  <text x="40" y="46" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.8" fill="{p['blue']}">01 // LANGUAGE TELEMETRY</text>
  <text x="696" y="46" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" fill="{p['text_muted']}">EXCL. PROFILE REPO</text>
  <text x="40" y="66" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="13" fill="{p['text_secondary']}">Byte-weighted source distribution across all {stats['project_repos']} engineering repositories</text>
  <rect x="40" y="82" width="656" height="12" rx="6" fill="{p['bar_track']}"/>
  <g clip-path="url(#stack-clip-{theme})">{"".join(seg_xml)}</g>
  {"".join(rows_xml)}
  <text x="752" y="46" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.8" fill="{p['violet']}">02 // ACCOUNT METRICS</text>
  <text x="1160" y="46" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" fill="{p['text_muted']}">LIVE API</text>
  <text x="752" y="66" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="13" fill="{p['text_secondary']}">Verified GitHub REST snapshot · {esc(stats['latest_push'])}</text>
  {"".join(kpi_xml)}
</svg>
"""


def build_leetcode_svg(stats: dict[str, Any], theme: str) -> str:
    p = PALETTES[theme]
    dsa = stats["dsa"]
    platforms = stats.get("platforms") or {}
    lc = platforms.get("leetcode") or {}
    cf = platforms.get("codeforces") or {}

    if lc.get("configured"):
        easy, medium, hard, basic = lc.get("easy", 0), lc.get("medium", 0), lc.get("hard", 0), 0
        total_solved = lc.get("total_solved", easy + medium + hard)
        source_label = f"LEETCODE GRAPHQL LIVE · @{lc.get('handle', '')}"
        lc_badge = f"RATING {lc['contest_rating']}" if lc.get("contest_rating") else f"STREAK {lc.get('streak', 0)}d"
    else:
        diff = dsa["difficulty"]
        easy, medium, hard, basic = diff.get("easy", 0), diff.get("medium", 0), diff.get("hard", 0), diff.get("basic", 0)
        total_solved = dsa["unique_total"]
        source_label = "DEDUPLICATED ACROSS 3 GITHUB REPOS"
        lc_badge = "SET LEETCODE_USERNAME"

    cf_badge = (
        f"RATING {cf['rating']} ({cf['rank']})" if cf.get("configured") and cf.get("rating")
        else (f"SOLVED {cf.get('solved_count', 0)}" if cf.get("configured") else "SET CODEFORCES_HANDLE")
    )

    denom = max(1, total_solved)
    r = 68
    c = 2 * 3.141592653589793 * r
    e_len = (easy / denom) * c
    m_len = (medium / denom) * c
    h_len = (hard / denom) * c
    b_len = (basic / denom) * c

    bar_xml = []
    by = 98
    for idx, (label, count, color) in enumerate([
        ("EASY", easy, p["emerald"]),
        ("MEDIUM", medium, p["amber"]),
        ("HARD", hard, p["rose"]),
        ("CF BASIC", basic, p["blue"]),
    ]):
        pct = (count / denom) * 100
        tw = max(4.0, (count / denom) * 330.0) if count else 0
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

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 282" width="100%" role="img" aria-label="Multi-Platform Competitive Programming Telemetry">
  <defs>
    <linearGradient id="dsa-bg-{theme}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{p['bg1']}"/>
      <stop offset="100%" stop-color="{p['bg0']}"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="1184" height="266" rx="16" fill="url(#dsa-bg-{theme})" stroke="{p['card_border']}" stroke-width="1.2"/>
  <line x1="842" y1="32" x2="842" y2="250" stroke="{p['card_border']}" stroke-width="1" stroke-dasharray="3 5"/>

  <text x="40" y="46" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.8" fill="{p['cyan']}">03 // MULTI-PLATFORM DSA &amp; CP TELEMETRY</text>
  <text x="818" y="46" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="9.5" fill="{p['text_muted']}">{esc(source_label)}</text>
  <text x="40" y="66" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="13" fill="{p['text_secondary']}">Merged LeetCode, Codeforces &amp; GitHub DSA repositories (zero fabrication, zero double-counting)</text>

  <g transform="translate(154, 164)">
    <circle r="{r}" fill="none" stroke="{p['bar_track']}" stroke-width="12"/>
    <circle r="{r}" fill="none" stroke="{p['emerald']}" stroke-width="12" stroke-dasharray="{e_len:.2f} {c:.2f}" stroke-dashoffset="0" transform="rotate(-90)"/>
    <circle r="{r}" fill="none" stroke="{p['amber']}" stroke-width="12" stroke-dasharray="{m_len:.2f} {c:.2f}" stroke-dashoffset="{-e_len:.2f}" transform="rotate(-90)"/>
    <circle r="{r}" fill="none" stroke="{p['rose']}" stroke-width="12" stroke-dasharray="{h_len:.2f} {c:.2f}" stroke-dashoffset="{-(e_len + m_len):.2f}" transform="rotate(-90)"/>
    <circle r="{r}" fill="none" stroke="{p['blue']}" stroke-width="12" stroke-dasharray="{b_len:.2f} {c:.2f}" stroke-dashoffset="{-(e_len + m_len + h_len):.2f}" transform="rotate(-90)"/>
    <text y="-2" text-anchor="middle" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="38" font-weight="800" fill="{p['text_primary']}">{total_solved}</text>
    <text y="20" text-anchor="middle" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10" font-weight="600" letter-spacing="1.4" fill="{p['text_muted']}">UNIQUE SOLVED</text>
  </g>
  {"".join(bar_xml)}

  <text x="870" y="46" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.6" fill="{p['violet']}">LIVE CONNECTORS</text>
  <text x="870" y="66" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="12.5" fill="{p['text_secondary']}">Optional API sync via repo variables</text>

  <g transform="translate(870, 92)">
    <rect width="294" height="58" rx="10" fill="{p['chip_bg']}" stroke="{p['emerald'] if lc.get('configured') else p['chip_border']}" stroke-width="1"/>
    <text x="16" y="22" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10" font-weight="700" letter-spacing="1.2" fill="{p['amber']}">LEETCODE GRAPHQL</text>
    <text x="278" y="22" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="9.5" fill="{p['emerald'] if lc.get('configured') else p['text_muted']}">{esc(lc.get('status', 'UNLINKED'))}</text>
    <text x="16" y="44" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" font-weight="700" fill="{p['text_primary']}">{esc(lc_badge)}</text>
  </g>

  <g transform="translate(870, 162)">
    <rect width="294" height="58" rx="10" fill="{p['chip_bg']}" stroke="{p['cyan'] if cf.get('configured') else p['chip_border']}" stroke-width="1"/>
    <text x="16" y="22" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10" font-weight="700" letter-spacing="1.2" fill="{p['blue']}">CODEFORCES REST</text>
    <text x="278" y="22" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="9.5" fill="{p['cyan'] if cf.get('configured') else p['text_muted']}">{esc(cf.get('status', 'UNLINKED'))}</text>
    <text x="16" y="44" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" font-weight="700" fill="{p['text_primary']}">{esc(cf_badge)}</text>
  </g>

  <text x="870" y="246" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10" fill="{p['text_muted']}">100-DAYS-DSA: C++ {dsa['dsa100_languages'].get('C++', 0)} · JAVA {dsa['dsa100_languages'].get('Java', 0)} · PY {dsa['dsa100_languages'].get('Python', 0)}</text>
</svg>
"""


def build_activity_svg(stats: dict[str, Any], theme: str) -> str:
    """Real 14-day commit velocity chart + optional WakaTime 7-day summary."""
    p = PALETTES[theme]
    vel = stats.get("commit_velocity_14d") or []
    if not vel:
        today = dt.date.today()
        vel = [{"date": (today - dt.timedelta(days=i)).isoformat(), "commits": 0} for i in range(13, -1, -1)]
    max_c = max((d["commits"] for d in vel), default=1) or 1
    total_14d = sum(d["commits"] for d in vel)

    bars_xml = []
    bx = 44
    bw = 36
    gap = 12
    base_y = 186
    max_h = 90
    for idx, d in enumerate(vel):
        c = d["commits"]
        h = max(4.0, (c / max_c) * max_h) if c > 0 else 3.0
        col = p["cyan"] if c >= max_c * 0.65 and c > 0 else (p["blue"] if c > 0 else p["bar_track"])
        day_lbl = d["date"][-2:]
        bars_xml.append(
            f"""
    <g transform="translate({bx}, 0)">
      <rect x="0" y="{base_y - h:.1f}" width="{bw}" height="{h:.1f}" rx="5" fill="{col}" opacity="{0.95 if c > 0 else 0.65}"/>
      {f'<text x="{bw/2:.0f}" y="{base_y - h - 6:.1f}" text-anchor="middle" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="9.5" font-weight="700" fill="{p["text_primary"]}">{c}</text>' if c > 0 else ''}
      <text x="{bw/2:.0f}" y="{base_y + 16}" text-anchor="middle" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="9.5" fill="{p['text_muted']}">{esc(day_lbl)}</text>
    </g>"""
        )
        bx += bw + gap

    waka = (stats.get("platforms") or {}).get("wakatime") or {}
    if waka.get("configured"):
        right_title = f"WAKATIME 7D · {waka.get('human_readable_total', '')}"
        w_rows = []
        wy = 104
        for lang in waka.get("languages", [])[:4]:
            lw = max(4.0, (lang.get("pct", 0) / 100.0) * 260.0)
            w_rows.append(
                f'<text x="764" y="{wy}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" fill="{p["text_primary"]}">{esc(lang["name"])}</text>'
                f'<text x="1156" y="{wy}" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" fill="{p["text_secondary"]}">{lang["hours"]}h ({lang["pct"]}%)</text>'
                f'<rect x="764" y="{wy+6}" width="392" height="6" rx="3" fill="{p["bar_track"]}"/>'
                f'<rect x="764" y="{wy+6}" width="{lw * (392.0/260.0):.1f}" height="6" rx="3" fill="{p["violet"]}"/>'
            )
            wy += 32
        right_body = "".join(w_rows)
    else:
        right_title = "OPTIONAL WAKATIME HEATMAP"
        right_body = f"""
    <g transform="translate(764, 96)">
      <rect width="392" height="92" rx="10" fill="{p['chip_bg']}" stroke="{p['chip_border']}" stroke-width="1"/>
      <text x="18" y="30" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="700" fill="{p['violet']}">STATUS: UNLINKED (SECRET NOT SET)</text>
      <text x="18" y="53" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="12.5" fill="{p['text_secondary']}">Add WAKATIME_API_KEY in GitHub Repo Secrets to stream</text>
      <text x="18" y="71" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="12.5" fill="{p['text_secondary']}">verified 7-day VS Code deep-work hours automatically.</text>
    </g>"""

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 226" width="100%" role="img" aria-label="14-Day Commit Velocity and WakaTime Activity">
  <defs>
    <linearGradient id="act-bg-{theme}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{p['bg1']}"/>
      <stop offset="100%" stop-color="{p['bg0']}"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="1184" height="210" rx="16" fill="url(#act-bg-{theme})" stroke="{p['card_border']}" stroke-width="1.2"/>
  <line x1="734" y1="28" x2="734" y2="198" stroke="{p['card_border']}" stroke-width="1" stroke-dasharray="3 5"/>
  <text x="40" y="44" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.8" fill="{p['emerald']}">04 // 14-DAY COMMIT VELOCITY</text>
  <text x="706" y="44" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" font-weight="700" fill="{p['cyan']}">{total_14d} COMMITS</text>
  <text x="40" y="64" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="12.5" fill="{p['text_secondary']}">Recent activity sampled across 6 flagship repositories</text>
  {"".join(bars_xml)}
  <text x="764" y="44" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="700" letter-spacing="1.6" fill="{p['violet']}">{esc(right_title)}</text>
  <text x="764" y="64" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="12.5" fill="{p['text_secondary']}">Zero fake hours — rendered only from live API data</text>
  {right_body}
</svg>
"""


def build_guestbook_svg(stats: dict[str, Any], theme: str) -> str:
    """Interactive Issue-Ops Guestbook & Telemetry Ping terminal SVG."""
    p = PALETTES[theme]
    inter = stats.get("interactions") or default_interactions()
    pings = int(inter.get("telemetry_pings", 0))
    entries = list(inter.get("guestbook") or [])[-3:]
    last_by = inter.get("last_ping_by") or "awaiting first visitor"

    if entries:
        lines_xml = []
        ly = 112
        for e in reversed(entries):
            handle = str(e.get("user", "anon"))[:22]
            msg = str(e.get("message", "ping"))[:58]
            date = str(e.get("date", ""))[:10]
            lines_xml.append(
                f'<text x="58" y="{ly}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" fill="{p["emerald"]}">$</text>'
                f'<text x="74" y="{ly}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" font-weight="700" fill="{p["cyan"]}">@{esc(handle)}</text>'
                f'<text x="278" y="{ly}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11.5" fill="{p["text_primary"]}">{esc(msg)}</text>'
                f'<text x="1142" y="{ly}" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" fill="{p["text_muted"]}">{esc(date)}</text>'
            )
            ly += 24
        body_xml = "".join(lines_xml)
    else:
        body_xml = (
            f'<text x="58" y="122" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12" fill="{p["emerald"]}">$</text>'
            f'<text x="74" y="122" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="12" fill="{p["text_secondary"]}">terminal ready — click &quot;Sign Guestbook&quot; or &quot;Run Telemetry Ping&quot; below to trigger Issue-Ops!</text>'
            f'<text x="74" y="148" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" fill="{p["text_muted"]}">github-actions sanitizes payload -&gt; updates data/stats.json -&gt; regenerates SVGs -&gt; closes issue automatically</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 188" width="100%" role="img" aria-label="Interactive Issue-Ops Terminal and Guestbook">
  <rect x="8" y="8" width="1184" height="172" rx="16" fill="{p['bg1']}" stroke="{p['card_border']}" stroke-width="1.2"/>
  <rect x="8" y="8" width="1184" height="36" rx="16" fill="{p['chip_bg']}"/>
  <rect x="8" y="28" width="1184" height="16" fill="{p['chip_bg']}"/>
  <line x1="8" y1="44" x2="1192" y2="44" stroke="{p['card_border']}" stroke-width="1"/>
  <circle cx="30" cy="26" r="5" fill="{p['rose']}"/>
  <circle cx="48" cy="26" r="5" fill="{p['amber']}"/>
  <circle cx="66" cy="26" r="5" fill="{p['emerald']}"/>
  <text x="86" y="30" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="600" letter-spacing="1.2" fill="{p['text_secondary']}">rahul@telemetry-hud:~/issue-ops</text>
  <text x="1164" y="30" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" font-weight="700" fill="{p['cyan']}">PINGS: #{pings:04d}  ·  LAST: {esc(last_by)}</text>
  <rect x="34" y="64" width="1132" height="98" rx="10" fill="{p['bg0']}" stroke="{p['chip_border']}" stroke-width="1"/>
  <text x="58" y="88" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10" font-weight="700" letter-spacing="1.4" fill="{p['violet']}">LIVE GUESTBOOK BUFFER (LATEST 3 OF 10 ROLLING)</text>
  {body_xml}
</svg>
"""


def build_preview_card(title: str, tag: str, subtitle: str, motif: str, accent_key: str, theme: str) -> str:
    """Compact high-precision animated SVG preview schematic for 2x2 Flagship Systems grid."""
    p = PALETTES[theme]
    acc = p[accent_key]
    if motif == "face":
        graphic = (
            f'<ellipse cx="470" cy="105" rx="46" ry="56" fill="none" stroke="{acc}" stroke-width="1.3" opacity="0.7"/>'
            f'<circle cx="452" cy="92" r="9" fill="none" stroke="{p["cyan"]}" stroke-width="1.2"/>'
            f'<circle cx="488" cy="92" r="9" fill="none" stroke="{p["cyan"]}" stroke-width="1.2"/>'
            f'<line x1="420" y1="68" x2="520" y2="68" stroke="{p["cyan"]}" stroke-width="1.5" opacity="0.85">'
            f'<animate attributeName="y1" values="55;155;55" dur="3.4s" repeatCount="indefinite"/>'
            f'<animate attributeName="y2" values="55;155;55" dur="3.4s" repeatCount="indefinite"/></line>'
            f'<path d="M 412 52 L 412 40 L 424 40 M 516 40 L 528 40 L 528 52 M 412 158 L 412 170 L 424 170 M 516 170 L 528 170 L 528 158" fill="none" stroke="{acc}" stroke-width="1.8"/>'
        )
    elif motif == "eye":
        graphic = (
            f'<path d="M 404 105 Q 470 56 536 105 Q 470 154 404 105 Z" fill="none" stroke="{acc}" stroke-width="1.4"/>'
            f'<circle cx="470" cy="105" r="28" fill="none" stroke="{p["cyan"]}" stroke-width="1.2" stroke-dasharray="5 5">'
            f'<animateTransform attributeName="transform" type="rotate" from="0 470 105" to="360 470 105" dur="22s" repeatCount="indefinite"/></circle>'
            f'<circle cx="470" cy="105" r="10" fill="{p["cyan"]}" opacity="0.75">'
            f'<animate attributeName="r" values="8;12;8" dur="2.5s" repeatCount="indefinite"/></circle>'
            f'<text x="470" y="164" text-anchor="middle" font-family="ui-monospace, Menlo, monospace" font-size="9" fill="{p["emerald"]}">100% SYN. MATCH</text>'
        )
    elif motif == "ml":
        graphic = (
            f'<rect x="404" y="68" width="128" height="14" rx="4" fill="{p["bar_track"]}"/>'
            f'<rect x="404" y="68" width="124" height="14" rx="4" fill="{p["emerald"]}"/>'
            f'<rect x="404" y="96" width="128" height="14" rx="4" fill="{p["bar_track"]}"/>'
            f'<rect x="404" y="96" width="113" height="14" rx="4" fill="{acc}"/>'
            f'<rect x="404" y="124" width="128" height="14" rx="4" fill="{p["bar_track"]}"/>'
            f'<rect x="404" y="124" width="106" height="14" rx="4" fill="{p["violet"]}"/>'
            f'<text x="468" y="162" text-anchor="middle" font-family="ui-monospace, Menlo, monospace" font-size="9" fill="{p["emerald"]}">97.25% TEST ACC</text>'
        )
    else:
        graphic = (
            f'<circle cx="470" cy="118" r="12" fill="{p["chip_bg"]}" stroke="{acc}" stroke-width="1.6"/>'
            f'<line x1="470" y1="106" x2="442" y2="70" stroke="{p["cyan"]}" stroke-width="1.5"/>'
            f'<line x1="470" y1="106" x2="462" y2="56" stroke="{p["emerald"]}" stroke-width="1.5"/>'
            f'<line x1="470" y1="106" x2="482" y2="58" stroke="{p["blue"]}" stroke-width="1.5"/>'
            f'<line x1="470" y1="106" x2="504" y2="74" stroke="{p["violet"]}" stroke-width="1.5"/>'
            f'<circle cx="442" cy="70" r="4" fill="{p["cyan"]}"/>'
            f'<circle cx="462" cy="56" r="4" fill="{p["emerald"]}"/>'
            f'<circle cx="482" cy="58" r="4" fill="{p["blue"]}"/>'
            f'<circle cx="504" cy="74" r="4" fill="{p["violet"]}"/>'
            f'<text x="470" y="164" text-anchor="middle" font-family="ui-monospace, Menlo, monospace" font-size="9" fill="{p["text_muted"]}">21 LANDMARKS</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 580 198" width="100%" role="img" aria-label="{esc(title)} Preview Card">
  <defs>
    <pattern id="pg-{motif}-{theme}" width="24" height="24" patternUnits="userSpaceOnUse">
      <path d="M 24 0 L 0 0 0 24" fill="none" stroke="{p['grid']}" stroke-width="0.6" stroke-opacity="0.35"/>
    </pattern>
  </defs>
  <rect x="4" y="4" width="572" height="190" rx="14" fill="{p['bg1']}" stroke="{p['card_border']}" stroke-width="1.2"/>
  <rect x="4" y="4" width="572" height="190" rx="14" fill="url(#pg-{motif}-{theme})"/>
  <rect x="28" y="4" width="68" height="2.5" rx="1.25" fill="{acc}"/>
  <text x="28" y="42" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10" font-weight="700" letter-spacing="1.6" fill="{acc}">{esc(tag)}</text>
  <text x="28" y="82" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="28" font-weight="800" fill="{p['text_primary']}">{esc(title)}</text>
  <text x="28" y="114" font-family="ui-sans-serif, -apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="12.5" fill="{p['text_secondary']}">{esc(subtitle)}</text>
  <rect x="28" y="140" width="154" height="28" rx="6" fill="{p['chip_bg']}" stroke="{acc}" stroke-width="1"/>
  <text x="105" y="158" text-anchor="middle" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10" font-weight="700" fill="{acc}">INSPECT SYSTEM ↗</text>
  {graphic}
</svg>
"""


def build_footer_svg(stats: dict[str, Any], theme: str) -> str:
    p = PALETTES[theme]
    pings = int((stats.get("interactions") or {}).get("telemetry_pings", 0))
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
  <text x="36" y="42" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="11" font-weight="600" letter-spacing="1.4" fill="{p['text_secondary']}">{esc(USERNAME.upper())} // AUTONOMOUS HUD · PING #{pings:04d}</text>
  <text x="1164" y="42" text-anchor="end" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" font-size="10.5" letter-spacing="1.2" fill="{p['text_muted']}">AUTO-SYNCED VIA GITHUB ACTIONS · {esc(stats['latest_push'])}</text>
</svg>
"""


def write_and_validate_svg(path: Path, content: str) -> None:
    ET.fromstring(content)
    path.write_text(content, encoding="utf-8")


def generate_assets(stats: dict[str, Any]) -> list[Path]:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    main_builders = {
        "banner": lambda t: build_banner_svg(stats, t),
        "divider": build_divider_svg,
        "progress": lambda t: build_progress_svg(stats, t),
        "leetcode": lambda t: build_leetcode_svg(stats, t),
        "activity": lambda t: build_activity_svg(stats, t),
        "guestbook": lambda t: build_guestbook_svg(stats, t),
        "footer": lambda t: build_footer_svg(stats, t),
        "preview-osteology": lambda t: build_preview_card("Osteology HUD", "AR / GLSL / 478-PT", "Real-time facial telemetry & shaders", "face", "cyan", t),
        "preview-eyetext": lambda t: build_preview_card("EyeText AI", "CORNEAL OCR / ANDROID", "Reflection extraction & CameraX ML Kit", "eye", "blue", t),
        "preview-nextext": lambda t: build_preview_card("NexText-AI", "MULTILINGUAL NLP", "EN / HI / Hinglish spam classifier", "ml", "emerald", t),
        "preview-signbridge": lambda t: build_preview_card("SignBridge AI", "MEDIAPIPE GESTURES", "63-feature Random Forest pose model", "hand", "violet", t),
    }

    for name, fn in main_builders.items():
        dark_svg = fn("dark")
        light_svg = fn("light")
        for suffix, svg in (("-dark.svg", dark_svg), ("-light.svg", light_svg), (".svg", dark_svg)):
            out = ASSETS_DIR / f"{name}{suffix}"
            write_and_validate_svg(out, svg)
            written.append(out)
    return written


def replace_marker_block(content: str, start_tag: str, end_tag: str, body: str) -> str:
    if start_tag not in content or end_tag not in content:
        return content
    block = f"{start_tag}\n{body}\n{end_tag}"
    return re.sub(re.escape(start_tag) + r".*?" + re.escape(end_tag), lambda _: block, content, flags=re.S)


def build_stats_markdown_table(stats: dict[str, Any]) -> str:
    rows = [
        "| Repository | Primary | Commits | Stars | Forks | Last Push |",
        "| :--- | :--- | :---: | :---: | :---: | :---: |",
    ]
    for r in stats["repositories"]:
        rows.append(
            f"| [`{r['name']}`]({r['url']}) | `{r['primary_language'] or '—'}` | {r['commits']} | {r['stars']} | {r['forks']} | `{r['pushed_at']}` |"
        )
    d = stats["dsa"]["difficulty"]
    summary = (
        f"> **Verified Snapshot (`{stats['latest_push']}`):** "
        f"`{stats['project_repos']}` project repositories · "
        f"`{stats['total_commits']}` total commits · "
        f"`{fmt_bytes(stats['total_code_bytes'])}` across `{len(stats['languages'])}` languages · "
        f"`{stats['dsa']['unique_total']}` unique DSA problems "
        f"(`{d['easy']}` Easy / `{d['medium']}` Medium / `{d['hard']}` Hard / `{d['basic']}` CF Basic)"
    )
    return summary + "\n\n" + "\n".join(rows)


def build_logs_markdown(stats: dict[str, Any]) -> str:
    logs = stats.get("recent_logs") or []
    if not logs:
        return "_No recent cross-repo commits fetched yet._"
    rows = [
        "| Date | Repository | Commit | Summary |",
        "| :---: | :--- | :---: | :--- |",
    ]
    for l in logs[:8]:
        safe_msg = l["message"].replace("|", "\\|")
        rows.append(
            f"| `{l['date']}` | [`{l['repo']}`](https://github.com/{USERNAME}/{l['repo']}) | [`{l['sha']}`]({l['url']}) | {safe_msg} |"
        )
    return "\n".join(rows)


def update_readme_blocks(stats: dict[str, Any]) -> bool:
    if not README_PATH.exists():
        return False
    original = README_PATH.read_text(encoding="utf-8")
    updated = replace_marker_block(original, "<!-- STATS:START -->", "<!-- STATS:END -->", build_stats_markdown_table(stats))
    updated = replace_marker_block(updated, "<!-- LOGS:START -->", "<!-- LOGS:END -->", build_logs_markdown(stats))
    if updated != original:
        README_PATH.write_text(updated, encoding="utf-8")
        return True
    return False


def mirror_docs_stats(stats: dict[str, Any]) -> None:
    DOCS_DATA_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_STATS_PATH.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")


def validate_all() -> None:
    for p in (STATS_PATH, DOCS_STATS_PATH):
        if not p.exists():
            raise SystemExit(f"ERROR: Missing required JSON file: {p}")
        data = json.loads(p.read_text(encoding="utf-8"))
        for key in ("username", "repositories", "languages", "dsa", "interactions"):
            if key not in data:
                raise SystemExit(f"ERROR: Missing key '{key}' in {p}")
    svgs = sorted(ASSETS_DIR.glob("*.svg"))
    if not svgs:
        raise SystemExit("ERROR: No SVG assets found in assets/")
    for svg in svgs:
        ET.parse(svg)
    if not DOCS_INDEX_PATH.exists() or DOCS_INDEX_PATH.stat().st_size < 500:
        raise SystemExit("ERROR: docs/index.html is missing or incomplete.")
    print(f"Validated {len(svgs)} SVG assets (strict XML), stats JSON mirrors, and docs/index.html.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Autonomous GitHub profile telemetry & SVG dashboard generator.")
    parser.add_argument("--offline", action="store_true", help="Regenerate SVGs and README using cached data/stats.json.")
    parser.add_argument("--validate-only", action="store_true", help="Validate SVGs, JSON mirrors, and docs/index.html.")
    args = parser.parse_args()

    if args.validate_only:
        validate_all()
        return

    prev = ensure_defaults(load_cached_stats())
    if args.offline:
        if not prev:
            raise SystemExit("ERROR: --offline requested but data/stats.json does not exist.")
        stats = prev
    else:
        try:
            stats = ensure_defaults(collect_stats(prev))
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            STATS_PATH.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
        except Exception as exc:
            print(f"WARNING: Live API fetch failed ({exc}); using cached data/stats.json.", file=sys.stderr)
            if not prev:
                raise
            stats = prev

    mirror_docs_stats(stats)
    written = generate_assets(stats)
    readme_changed = update_readme_blocks(stats)
    print(
        f"Generated {len(written)} SVG assets; repos={stats['project_repos']}, "
        f"commits={stats['total_commits']}, dsa={stats['dsa']['unique_total']}, "
        f"logs={len(stats.get('recent_logs', []))}, pings={stats['interactions']['telemetry_pings']}, "
        f"readme_updated={readme_changed}."
    )


if __name__ == "__main__":
    main()
