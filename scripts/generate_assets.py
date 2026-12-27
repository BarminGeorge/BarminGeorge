#!/usr/bin/env python3
"""Generate the static SVG cards used by the BarminGeorge profile README.

The script uses only the Python standard library. It reads public profile data
through the GitHub GraphQL API (a token is required) and renders:

    assets/banner.svg
    assets/dashboard-dark.svg
    assets/dashboard-light.svg

Run locally:
    GITHUB_TOKEN=... python scripts/generate_assets.py
"""

from __future__ import annotations

import base64
import html
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

LOGIN = os.environ.get("PROFILE_LOGIN", "BarminGeorge")
DISPLAY_NAME = os.environ.get("PROFILE_NAME", "George Barmin")
TAGLINE = "AI agents · backend · distributed systems"
API_URL = "https://api.github.com/graphql"

FONT = "-apple-system, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# Jupyter notebooks from ML coursework would otherwise dominate the chart.
EXCLUDED_LANGUAGES = {"Jupyter Notebook"}
TOP_LANGUAGES = 6

FALLBACK_COLORS = {
    "C#": "#178600",
    "TypeScript": "#3178c6",
    "Shell": "#89e051",
    "Python": "#3572A5",
    "HTML": "#e34c26",
    "Go": "#00ADD8",
    "JavaScript": "#f1e05a",
    "CSS": "#563d7c",
    "ShaderLab": "#222c37",
    "HLSL": "#aace60",
    "Dockerfile": "#384d54",
    "Makefile": "#427819",
    "PLpgSQL": "#336790",
    "Go Template": "#00ADD8",
}

DARK = {
    "bg": "#0d1117",
    "panel": "#161b22",
    "border": "#30363d",
    "track": "#21262d",
    "divider": "#21262d",
    "text": "#e6edf3",
    "muted": "#8b949e",
    "faint": "#6e7681",
    "accent": "#7aa2f7",
    "accent2": "#bb9af7",
    "heat": ["#21262d", "#1f3a5f", "#2d5aa0", "#4f86e8", "#a5c8ff"],
    "other": "#6e7681",
    "icons": ["#7aa2f7", "#3fb950", "#bb9af7", "#f0883e"],
}

LIGHT = {
    "bg": "#ffffff",
    "panel": "#f6f8fa",
    "border": "#d0d7de",
    "track": "#eaeef2",
    "divider": "#e1e4e8",
    "text": "#1f2328",
    "muted": "#656d76",
    "faint": "#8c959f",
    "accent": "#0969da",
    "accent2": "#8250df",
    "heat": ["#ebedf0", "#cfe0ff", "#9dbdfa", "#5b8def", "#2b5fd9"],
    "other": "#8c959f",
    "icons": ["#0969da", "#1a7f37", "#8250df", "#bc4c00"],
}

QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    name
    avatarUrl
    location
    createdAt
    followers { totalCount }
    contributionsCollection {
      totalCommitContributions
      totalIssueContributions
      totalPullRequestContributions
      totalPullRequestReviewContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            contributionCount
            date
            weekday
          }
        }
      }
    }
    repositories(first: 100, privacy: PUBLIC, isFork: false, ownerAffiliations: OWNER) {
      totalCount
      nodes {
        name
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name color }
          }
        }
      }
    }
  }
}
"""


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def num(value: int) -> str:
    return f"{value:,}"


def request(url: str, token: str | None = None, payload: dict | None = None, raw: bool = False):
    headers = {"User-Agent": "BarminGeorge-profile-readme", "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"bearer {token}"
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=40) as resp:
        body = resp.read()
        if raw:
            return body, resp.headers.get("Content-Type", "image/png")
        return json.loads(body.decode("utf-8"))


def fetch_profile(token: str) -> dict:
    try:
        result = request(API_URL, token=token, payload={"query": QUERY, "variables": {"login": LOGIN}})
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise SystemExit(f"GitHub GraphQL request failed ({exc.code}): {detail}") from exc
    if result.get("errors"):
        raise SystemExit(f"GitHub GraphQL errors: {result['errors']}")
    user = (result.get("data") or {}).get("user")
    if not user:
        raise SystemExit(f"GitHub user {LOGIN!r} was not found")
    return user


def fetch_avatar(url: str) -> tuple[str | None, str]:
    if not url:
        return None, "image/png"
    separator = "&" if "?" in url else "?"
    try:
        body, content_type = request(f"{url}{separator}s=240", raw=True)
    except Exception as exc:  # noqa: BLE001 - banner falls back to initials
        print(f"warning: could not download avatar: {exc}", file=sys.stderr)
        return None, "image/png"
    mime = content_type.split(";")[0].strip()
    if not mime.startswith("image/"):
        mime = "image/png"
    return base64.b64encode(body).decode("ascii"), mime


def collect_stats(user: dict) -> dict:
    contributions = user["contributionsCollection"]
    calendar = contributions["contributionCalendar"]
    weeks = calendar["weeks"]

    days = [day for week in weeks for day in week["contributionDays"]]
    days.sort(key=lambda day: day["date"])

    longest = current = 0
    for day in days:
        if day["contributionCount"] > 0:
            current += 1
            longest = max(longest, current)
        else:
            current = 0

    best = max(days, key=lambda day: day["contributionCount"]) if days else None
    best_date = ""
    if best:
        parsed = datetime.strptime(best["date"], "%Y-%m-%d")
        best_date = f"{MONTHS[parsed.month - 1]} {parsed.day}"

    # Aggregate languages across owned public repositories.
    languages: dict[str, dict] = {}
    for repo in user["repositories"]["nodes"]:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            if name in EXCLUDED_LANGUAGES:
                continue
            entry = languages.setdefault(
                name,
                {"size": 0, "color": edge["node"].get("color") or FALLBACK_COLORS.get(name, "#8b949e")},
            )
            entry["size"] += edge["size"]

    total_bytes = sum(entry["size"] for entry in languages.values()) or 1
    ordered = sorted(languages.items(), key=lambda item: item[1]["size"], reverse=True)
    top = ordered[:TOP_LANGUAGES]
    rest_bytes = total_bytes - sum(entry["size"] for _, entry in top)

    lang_rows = [
        {"name": name, "size": entry["size"], "color": entry["color"], "pct": entry["size"] / total_bytes * 100}
        for name, entry in top
    ]
    if rest_bytes > 0:
        lang_rows.append({"name": "Other", "size": rest_bytes, "color": None, "pct": rest_bytes / total_bytes * 100})

    # Heat levels by quartiles of non-zero days so outliers don't flatten the map.
    counts = sorted(day["contributionCount"] for day in days if day["contributionCount"] > 0)
    if counts:
        q1 = counts[len(counts) // 4]
        q2 = counts[len(counts) // 2]
        q3 = counts[(len(counts) * 3) // 4]
    else:
        q1 = q2 = q3 = 0

    def level(count: int) -> int:
        if count <= 0:
            return 0
        if count <= q1:
            return 1
        if count <= q2:
            return 2
        if count <= q3:
            return 3
        return 4

    return {
        "total": calendar["totalContributions"],
        "commits": contributions["totalCommitContributions"],
        "prs": contributions["totalPullRequestContributions"],
        "reviews": contributions["totalPullRequestReviewContributions"],
        "issues": contributions["totalIssueContributions"],
        "weeks": weeks,
        "days": days,
        "active_days": sum(1 for day in days if day["contributionCount"] > 0),
        "longest_streak": longest,
        "best_count": best["contributionCount"] if best else 0,
        "best_date": best_date,
        "languages": lang_rows,
        "repo_count": user["repositories"]["totalCount"],
        "level": level,
    }


def stacked_bar(x: float, y: float, width: float, height: float, rows: list[dict], pal: dict, clip_id: str) -> list[str]:
    parts = [
        f'<clipPath id="{clip_id}"><rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{height / 2}"/></clipPath>',
        f'<g clip-path="url(#{clip_id})">',
        f'<rect x="{x}" y="{y}" width="{width}" height="{height}" fill="{pal["track"]}"/>',
    ]
    cursor = x
    last_index = len(rows) - 1
    for index, row in enumerate(rows):
        seg = row["pct"] / 100 * width
        draw = seg - 2 if index != last_index else seg
        if draw > 0.3:
            color = row["color"] or pal["other"]
            parts.append(
                f'<rect x="{cursor:.2f}" y="{y}" width="{draw:.2f}" height="{height}" fill="{color}"/>'
            )
        cursor += seg
    parts.append("</g>")
    return parts


def tile_icon(kind: str, color: str) -> str:
    stroke = f'fill="none" stroke="{color}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"'
    if kind == "contributions":
        return (
            f'<g fill="{color}">'
            '<rect x="1" y="9.2" width="3.2" height="5.8" rx="1"/>'
            '<rect x="6.4" y="5.6" width="3.2" height="9.4" rx="1"/>'
            '<rect x="11.8" y="2" width="3.2" height="13" rx="1"/>'
            "</g>"
        )
    if kind == "commits":
        return (
            f'<circle cx="8" cy="8" r="3.1" {stroke}/>'
            f'<path d="M1 8h3.9M11.1 8H15" {stroke}/>'
        )
    if kind == "prs":
        return (
            f'<circle cx="4" cy="3.6" r="1.9" {stroke}/>'
            f'<circle cx="4" cy="12.4" r="1.9" {stroke}/>'
            f'<circle cx="11.8" cy="12.4" r="1.9" {stroke}/>'
            f'<path d="M4 5.5v4.9M11.8 10.5V6.6a2.8 2.8 0 0 0-2.8-2.8H7.6" {stroke}/>'
            f'<path d="M8.9 2.1 7.1 3.8l1.8 1.7" {stroke}/>'
        )
    # code reviews
    return (
        f'<path d="M1.2 8S3.8 3.5 8 3.5 14.8 8 14.8 8 12.2 12.5 8 12.5 1.2 8 1.2 8Z" {stroke}/>'
        f'<circle cx="8" cy="8" r="2.1" fill="{color}"/>'
    )


def render_dashboard(stats: dict, pal: dict, theme: str) -> str:
    W, H = 900, 628
    P = 28
    GAP = 16
    content_w = W - 2 * P
    out: list[str] = []

    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'role="img" aria-labelledby="title-{theme} desc-{theme}" font-family="{FONT}">'
    )
    out.append(f'<title id="title-{theme}">BarminGeorge — GitHub activity ({theme})</title>')
    out.append(
        f'<desc id="desc-{theme}">'
        f'{num(stats["total"])} contributions in the last year, {num(stats["commits"])} commits, '
        f'{num(stats["prs"])} pull requests, {num(stats["reviews"])} code reviews, '
        f'top languages and a contribution heatmap.</desc>'
    )
    out.append(f'<rect width="{W}" height="{H}" fill="{pal["bg"]}"/>')
    out.append(f'<g fill="{pal["text"]}" font-family="{FONT}">')

    # ── Row 1: stat tiles ──────────────────────────────────────────────
    tiles = [
        ("contributions", num(stats["total"]), "contributions"),
        ("commits", num(stats["commits"]), "commits"),
        ("prs", num(stats["prs"]), "pull requests"),
        ("reviews", num(stats["reviews"]), "code reviews"),
    ]
    ty, th = P, 92
    tw = (content_w - 3 * GAP) / 4
    for index, (kind, value, label) in enumerate(tiles):
        tx = P + index * (tw + GAP)
        color = pal["icons"][index]
        out.append(
            f'<rect x="{tx:.2f}" y="{ty}" width="{tw:.2f}" height="{th}" rx="18" '
            f'fill="{pal["panel"]}" stroke="{pal["border"]}" stroke-width="1"/>'
        )
        bx, by = tx + tw - 50, ty + 16
        out.append(f'<rect x="{bx:.2f}" y="{by}" width="34" height="34" rx="10" fill="{color}" fill-opacity="0.14"/>')
        out.append(f'<g transform="translate({bx + 9:.2f} {by + 9})">{tile_icon(kind, color)}</g>')
        out.append(f'<text x="{tx + 18:.2f}" y="{ty + 51}" font-size="31" font-weight="700" letter-spacing="-0.6">{esc(value)}</text>')
        out.append(f'<text x="{tx + 18:.2f}" y="{ty + 75}" font-size="12.5" font-weight="500" fill="{pal["muted"]}">{esc(label)}</text>')

    # ── Row 2: languages + activity rhythm ────────────────────────────
    y2, h2 = P + th + GAP, 224
    lw = 418
    lx = P
    out.append(
        f'<rect x="{lx}" y="{y2}" width="{lw}" height="{h2}" rx="18" '
        f'fill="{pal["panel"]}" stroke="{pal["border"]}" stroke-width="1"/>'
    )
    out.append(f'<text x="{lx + 20}" y="{y2 + 35}" font-size="15.5" font-weight="600">Top languages</text>')
    out.append(f'<text x="{lx + lw - 20}" y="{y2 + 35}" font-size="11.5" text-anchor="end" fill="{pal["faint"]}">by code volume</text>')
    out.extend(stacked_bar(lx + 20, y2 + 52, lw - 40, 12, stats["languages"], pal, f"bar-{theme}"))

    rows = stats["languages"]
    col_w = (lw - 40) / 2
    for index, row in enumerate(rows):
        col = 0 if index < 4 else 1
        line = index if col == 0 else index - 4
        cx = lx + 20 + col * col_w
        baseline = y2 + 96 + line * 29
        color = row["color"] or pal["other"]
        out.append(f'<circle cx="{cx + 5:.2f}" cy="{baseline - 4.5:.2f}" r="4.5" fill="{color}"/>')
        out.append(f'<text x="{cx + 18:.2f}" y="{baseline}" font-size="13.5" font-weight="500">{esc(row["name"])}</text>')
        out.append(
            f'<text x="{cx + col_w - 8:.2f}" y="{baseline}" font-size="12.5" text-anchor="end" '
            f'fill="{pal["muted"]}">{row["pct"]:.1f}%</text>'
        )

    rx = P + lw + GAP
    rw = content_w - lw - GAP
    out.append(
        f'<rect x="{rx}" y="{y2}" width="{rw}" height="{h2}" rx="18" '
        f'fill="{pal["panel"]}" stroke="{pal["border"]}" stroke-width="1"/>'
    )
    out.append(f'<text x="{rx + 20}" y="{y2 + 35}" font-size="15.5" font-weight="600">Activity</text>')
    out.append(f'<text x="{rx + rw - 20}" y="{y2 + 35}" font-size="11.5" text-anchor="end" fill="{pal["faint"]}">last 12 months</text>')
    out.append(f'<line x1="{rx + 20}" y1="{y2 + 50}" x2="{rx + rw - 20}" y2="{y2 + 50}" stroke="{pal["divider"]}" stroke-width="1"/>')

    def rhythm_row(label: str, value: str, unit: str, baseline: float) -> None:
        out.append(f'<text x="{rx + 20}" y="{baseline}" font-size="13.5" font-weight="500" fill="{pal["muted"]}">{esc(label)}</text>')
        out.append(
            f'<text x="{rx + rw - 20}" y="{baseline}" font-size="15.5" text-anchor="end">'
            f'<tspan font-weight="700" fill="{pal["accent"]}">{esc(value)}</tspan>'
            f'<tspan font-weight="500" fill="{pal["muted"]}">{esc(unit)}</tspan></text>'
        )

    days_word = "day" if stats["longest_streak"] == 1 else "days"
    rhythm_row("longest streak", str(stats["longest_streak"]), f" {days_word}", y2 + 87)
    out.append(f'<line x1="{rx + 20}" y1="{y2 + 108}" x2="{rx + rw - 20}" y2="{y2 + 108}" stroke="{pal["divider"]}" stroke-width="1"/>')
    rhythm_row("active days", str(stats["active_days"]), f" / {len(stats['days'])}", y2 + 145)
    out.append(f'<line x1="{rx + 20}" y1="{y2 + 166}" x2="{rx + rw - 20}" y2="{y2 + 166}" stroke="{pal["divider"]}" stroke-width="1"/>')
    rhythm_row("best day", num(stats["best_count"]), f" on {stats['best_date']}" if stats["best_date"] else "", y2 + 203)

    # ── Row 3: contribution heatmap ───────────────────────────────────
    y3, h3 = y2 + h2 + GAP, 224
    out.append(
        f'<rect x="{P}" y="{y3}" width="{content_w}" height="{h3}" rx="18" '
        f'fill="{pal["panel"]}" stroke="{pal["border"]}" stroke-width="1"/>'
    )
    out.append(f'<text x="{P + 20}" y="{y3 + 35}" font-size="15.5" font-weight="600">Contribution activity</text>')
    out.append(
        f'<text x="{P + content_w - 20}" y="{y3 + 35}" font-size="11.5" text-anchor="end" fill="{pal["faint"]}">'
        f'{num(stats["total"])} contributions · last 12 months</text>'
    )

    weeks = stats["weeks"]
    n_weeks = len(weeks)
    cell = 12.0
    grid_left = P + 48
    grid_right = P + content_w - 20
    grid_top = y3 + 68
    gap_x = (grid_right - grid_left - cell * n_weeks) / max(n_weeks - 1, 1)
    pitch = cell + gap_x
    grid_bottom = grid_top + 7 * cell + 6 * gap_x

    # Month labels: label a column whenever the month of its first day changes.
    last_label_col = -10
    prev_month = None
    for wi, week in enumerate(weeks):
        week_days = week["contributionDays"]
        if not week_days:
            continue
        first_date = datetime.strptime(week_days[0]["date"], "%Y-%m-%d")
        month = first_date.month
        if month != prev_month and wi - last_label_col >= 3:
            x = grid_left + wi * pitch
            out.append(
                f'<text x="{x:.2f}" y="{grid_top - 9}" font-size="10.5" fill="{pal["muted"]}">'
                f'{MONTHS[month - 1]}</text>'
            )
            last_label_col = wi
        prev_month = month

    # Weekday labels (Mon / Wed / Fri).
    for weekday, label in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        y = grid_top + weekday * pitch + cell * 0.82
        out.append(
            f'<text x="{grid_left - 9}" y="{y:.2f}" font-size="10.5" text-anchor="end" '
            f'fill="{pal["muted"]}">{label}</text>'
        )

    level = stats["level"]
    for wi, week in enumerate(weeks):
        for day in week["contributionDays"]:
            weekday = day["weekday"]
            x = grid_left + wi * pitch
            y = grid_top + weekday * pitch
            fill = pal["heat"][level(day["contributionCount"])]
            out.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{cell}" height="{cell}" rx="3" fill="{fill}"/>')

    # Legend: Less [][][][][] More
    legend_y = grid_bottom + 19
    sq = 11.0
    sq_step = 16.0
    more_right = grid_right
    sq_start = more_right - 34 - 5 * sq_step + (sq_step - sq)
    out.append(f'<text x="{sq_start - 8:.2f}" y="{legend_y + sq - 1:.2f}" font-size="11" text-anchor="end" fill="{pal["faint"]}">Less</text>')
    for i in range(5):
        out.append(
            f'<rect x="{sq_start + i * sq_step:.2f}" y="{legend_y:.2f}" width="{sq}" height="{sq}" rx="2.5" fill="{pal["heat"][i]}"/>'
        )
    out.append(f'<text x="{more_right}" y="{legend_y + sq - 1:.2f}" font-size="11" text-anchor="end" fill="{pal["faint"]}">More</text>')

    out.append("</g>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def render_banner(avatar_b64: str | None, avatar_mime: str, location: str) -> str:
    W, H = 900, 220
    out: list[str] = []
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'role="img" aria-labelledby="banner-title banner-desc" font-family="{FONT}">'
    )
    out.append('<title id="banner-title">George Barmin — @BarminGeorge</title>')
    out.append('<desc id="banner-desc">Profile banner: George Barmin, @BarminGeorge, AI agents · backend · distributed systems.</desc>')
    out.append(
        """<defs>
  <clipPath id="card"><rect width="900" height="220" rx="24"/></clipPath>
  <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#0a0f1e"/>
    <stop offset="0.55" stop-color="#111a3a"/>
    <stop offset="1" stop-color="#1c1542"/>
  </linearGradient>
  <radialGradient id="glowBlue" cx="50%" cy="50%" r="50%">
    <stop offset="0" stop-color="#7aa2f7" stop-opacity="0.55"/>
    <stop offset="1" stop-color="#7aa2f7" stop-opacity="0"/>
  </radialGradient>
  <radialGradient id="glowViolet" cx="50%" cy="50%" r="50%">
    <stop offset="0" stop-color="#bb9af7" stop-opacity="0.45"/>
    <stop offset="1" stop-color="#bb9af7" stop-opacity="0"/>
  </radialGradient>
  <linearGradient id="ring" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#7aa2f7"/>
    <stop offset="0.5" stop-color="#bb9af7"/>
    <stop offset="1" stop-color="#7dcfff"/>
  </linearGradient>
  <pattern id="grid" width="36" height="36" patternUnits="userSpaceOnUse">
    <path d="M36 0H0V36" fill="none" stroke="#ffffff" stroke-opacity="0.04" stroke-width="1"/>
  </pattern>
  <clipPath id="avatarClip"><circle cx="94" cy="110" r="50"/></clipPath>
  <style>
    .orbA{animation:driftA 11s ease-in-out infinite}
    .orbB{animation:driftB 13s ease-in-out infinite}
    .tw{animation:twinkle 3.4s ease-in-out infinite}
    .tw2{animation:twinkle 4.2s ease-in-out infinite;animation-delay:-1.4s}
    .tw3{animation:twinkle 3.8s ease-in-out infinite;animation-delay:-2.2s}
    @keyframes driftA{0%,100%{transform:translate(0,0)}50%{transform:translate(-26px,14px)}}
    @keyframes driftB{0%,100%{transform:translate(0,0)}50%{transform:translate(22px,-18px)}}
    @keyframes twinkle{0%,100%{opacity:.15}50%{opacity:.95}}
  </style>
</defs>"""
    )
    out.append('<g clip-path="url(#card)">')
    out.append('<rect width="900" height="220" fill="url(#bg)"/>')
    out.append('<rect width="900" height="220" fill="url(#grid)"/>')
    out.append('<circle class="orbA" cx="760" cy="10" r="230" fill="url(#glowBlue)"/>')
    out.append('<circle class="orbB" cx="560" cy="235" r="210" fill="url(#glowViolet)"/>')

    # Sparkles
    for cx, cy, r, cls in (
        (628, 40, 1.7, "tw"),
        (688, 176, 1.4, "tw2"),
        (836, 158, 1.8, "tw3"),
        (548, 58, 1.2, "tw2"),
        (506, 188, 1.3, "tw"),
        (866, 88, 1.2, "tw3"),
    ):
        out.append(f'<circle class="{cls}" cx="{cx}" cy="{cy}" r="{r}" fill="#dbe4ff"/>')

    # Avatar with gradient ring
    out.append('<circle cx="94" cy="110" r="55" fill="#0f1730" stroke="url(#ring)" stroke-width="3"/>')
    if avatar_b64:
        out.append(
            f'<image x="44" y="60" width="100" height="100" clip-path="url(#avatarClip)" '
            f'preserveAspectRatio="xMidYMid slice" href="data:{avatar_mime};base64,{avatar_b64}"/>'
        )
    else:
        out.append('<circle cx="94" cy="110" r="50" fill="#1c2750"/>')
        out.append(
            '<text x="94" y="121" text-anchor="middle" font-size="34" font-weight="700" fill="#dbe4ff">GB</text>'
        )

    # Text block
    out.append(f'<text x="172" y="99" font-size="46" font-weight="700" letter-spacing="-0.8" fill="#ffffff">{esc(DISPLAY_NAME)}</text>')
    out.append(f'<text x="174" y="131" font-size="17" font-weight="600" fill="#8ab4ff">@{esc(LOGIN)}</text>')
    out.append(f'<text x="174" y="161" font-size="15.5" font-weight="500" fill="#a9b6d3">{esc(TAGLINE)}</text>')

    # Location pill
    place = location or "Singapore"
    pill_w = 30 + len(place) * 7.1
    pill_x = 872 - pill_w
    out.append(
        f'<rect x="{pill_x:.1f}" y="38" width="{pill_w:.1f}" height="34" rx="17" '
        'fill="#ffffff" fill-opacity="0.06" stroke="#ffffff" stroke-opacity="0.14" stroke-width="1"/>'
    )
    out.append(
        f'<g transform="translate({pill_x + 14:.1f} 47)">'
        '<path d="M7 1.2a4.3 4.3 0 0 0-4.3 4.3c0 3.1 4.3 7.3 4.3 7.3s4.3-4.2 4.3-7.3A4.3 4.3 0 0 0 7 1.2Z" '
        'fill="none" stroke="#9db7ff" stroke-width="1.4"/>'
        '<circle cx="7" cy="5.5" r="1.5" fill="#9db7ff"/></g>'
    )
    out.append(
        f'<text x="{pill_x + 34:.1f}" y="59.5" font-size="13.5" font-weight="500" fill="#dbe4ff">{esc(place)}</text>'
    )

    out.append("</g>")
    out.append(
        '<rect x="0.75" y="0.75" width="898.5" height="218.5" rx="23.25" fill="none" '
        'stroke="#ffffff" stroke-opacity="0.10" stroke-width="1.5"/>'
    )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def write_asset(name: str, content: str) -> None:
    target = ASSETS / name
    with open(target, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    print(f"wrote {target.relative_to(ROOT)} ({len(content.encode('utf-8')):,} bytes)")


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        raise SystemExit("Set GITHUB_TOKEN (or GH_TOKEN) to a GitHub token with public read access.")

    user = fetch_profile(token)
    stats = collect_stats(user)
    avatar_b64, avatar_mime = fetch_avatar(user.get("avatarUrl", ""))

    ASSETS.mkdir(parents=True, exist_ok=True)
    write_asset("banner.svg", render_banner(avatar_b64, avatar_mime, (user.get("location") or "").strip()))
    write_asset("dashboard-dark.svg", render_dashboard(stats, DARK, "dark"))
    write_asset("dashboard-light.svg", render_dashboard(stats, LIGHT, "light"))

    print(
        f"profile: {user['login']} | contributions={stats['total']} commits={stats['commits']} "
        f"prs={stats['prs']} reviews={stats['reviews']} active_days={stats['active_days']} "
        f"longest_streak={stats['longest_streak']} best={stats['best_count']} ({stats['best_date']})"
    )
    print("languages: " + ", ".join(f"{row['name']} {row['pct']:.1f}%" for row in stats["languages"]))


if __name__ == "__main__":
    main()
