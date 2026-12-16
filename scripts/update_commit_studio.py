#!/usr/bin/env python3
"""Auto-generate Neo-Brutalist COMMIT STUDIO SVG and live hero badges from GitHub stats."""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USERNAME = "ashishdhillon"
FONT = "'Inter', 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif"
MONO = "'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, monospace"


def _headers(is_api: bool = True) -> dict[str, str]:
    h = {"User-Agent": "ashishdhillon-commit-studio/1.0"}
    if is_api:
        h["Accept"] = "application/vnd.github+json"
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def fetch_text(url: str, is_api: bool = False) -> str:
    req = urllib.request.Request(url, headers=_headers(is_api))
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_json(url: str) -> dict | list:
    return json.loads(fetch_text(url, is_api=True))


def fetch_live_stats() -> dict:
    contrib_html = fetch_text(f"https://github.com/users/{USERNAME}/contributions", is_api=False)
    m_tot = re.search(r"([\d,]+)\s+contributions\s+in the last year", contrib_html)
    total_contribs = m_tot.group(1) if m_tot else "0"
    days = sorted(re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d)"', contrib_html))

    longest = cur = 0
    for _, lvl in days:
        if int(lvl) > 0:
            cur += 1
            longest = max(longest, cur)
        else:
            cur = 0

    cur_end = 0
    for _, lvl in reversed(days):
        if int(lvl) > 0:
            cur_end += 1
        elif cur_end == 0:
            continue
        else:
            break

    wd = [0] * 7
    for d, lvl in days:
        wd[datetime.strptime(d, "%Y-%m-%d").weekday()] += int(lvl)

    user = fetch_json(f"https://api.github.com/users/{USERNAME}")
    prs_merged = fetch_json(
        f"https://api.github.com/search/issues?q=author:{USERNAME}+type:pr+is:merged+-user:{USERNAME}&per_page=1"
    )
    prs_open = fetch_json(
        f"https://api.github.com/search/issues?q=author:{USERNAME}+type:pr+is:open+-user:{USERNAME}&per_page=1"
    )

    commits: list[dict] = []
    try:
        events = fetch_json(f"https://api.github.com/users/{USERNAME}/events/public?per_page=30")
        for ev in events:
            if ev.get("type") == "PushEvent":
                rn = ev["repo"]["name"].split("/")[-1]
                for c in ev.get("payload", {}).get("commits", []):
                    commits.append({
                        "repo": rn,
                        "sha": c["sha"][:7],
                        "msg": c["message"].splitlines()[0],
                        "at": ev["created_at"],
                    })
    except Exception:
        pass

    if len(commits) < 3:
        for rname in ["guardkit", "sdca-rag", "bharatid", "trident-terminal"]:
            try:
                cs = fetch_json(f"https://api.github.com/repos/{USERNAME}/{rname}/commits?per_page=1")
                if cs:
                    c = cs[0]
                    commits.append({
                        "repo": rname,
                        "sha": c["sha"][:7],
                        "msg": c["commit"]["message"].splitlines()[0],
                        "at": c["commit"]["author"]["date"],
                    })
            except Exception:
                pass

    return {
        "public_repos": user.get("public_repos", 0),
        "total_contribs": total_contribs,
        "longest_streak": longest,
        "current_streak": cur_end,
        "weekday_sums": wd,
        "oss_prs_merged": prs_merged.get("total_count", 0),
        "oss_prs_open": prs_open.get("total_count", 0),
        "recent_commits": commits[:3],
        "days": days,
    }


def _short_msg(msg: str, limit: int = 44) -> str:
    msg = re.sub(r"^Merge pull request #\d+ from [^/]+/", "merge: ", msg).strip()
    if len(msg) > limit:
        return msg[: limit - 1].rstrip() + "…"
    return msg


def _rel_time(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        delta = datetime.now(timezone.utc) - dt
        secs = max(0, int(delta.total_seconds()))
        if secs < 3600:
            return f"{max(1, secs // 60)}m ago"
        if secs < 86400:
            return f"{secs // 3600}h ago"
        return f"{secs // 86400}d ago"
    except Exception:
        return "recent"


def render_commit_studio(stats: dict) -> str:
    total_contribs = stats.get("total_contribs", "0")
    oss_merged = stats.get("oss_prs_merged", 0)
    oss_open = stats.get("oss_prs_open", 0)
    pub_repos = stats.get("public_repos", 0)
    cur_streak = stats.get("current_streak", 0)
    best_streak = stats.get("longest_streak", 0)
    wd = stats.get("weekday_sums", [1, 1, 1, 1, 1, 1, 1])
    days = stats.get("days", [])
    commits = stats.get("recent_commits", [])[:3]

    level_colors = {
        0: "#FDF7EE",
        1: "#4FD1C5",
        2: "#FFE55C",
        3: "#A388EE",
        4: "#FF6B6B",
    }

    recent_days = days[-238:] if len(days) >= 238 else days
    cols: list[list[tuple[str, int] | None]] = []
    if recent_days:
        first_dt = datetime.strptime(recent_days[0][0], "%Y-%m-%d")
        pad = (first_dt.weekday() + 1) % 7
        padded: list[tuple[str, int] | None] = [None] * pad + [(d, int(l)) for d, l in recent_days]
        for i in range(0, len(padded), 7):
            cols.append(padded[i : i + 7])

    heatmap_rects = []
    month_labels = []
    seen_months: set[tuple[int, int]] = set()
    cell = 15
    gap = 4
    start_x = 74
    start_y = 212
    for c_idx, col in enumerate(cols[:35]):
        x = start_x + c_idx * (cell + gap)
        for r_idx, item in enumerate(col):
            if item is None:
                continue
            d_str, lvl = item
            dt = datetime.strptime(d_str, "%Y-%m-%d")
            mk = (dt.year, dt.month)
            if r_idx == 0 and mk not in seen_months:
                seen_months.add(mk)
                month_labels.append(
                    f'<text x="{x}" y="198" class="t" font-size="11.5" font-weight="700" fill="#4B5563">{dt.strftime("%b")}</text>'
                )
            y = start_y + r_idx * (cell + gap)
            fill = level_colors.get(lvl, "#FDF7EE")
            stroke = "#1A1A1A" if lvl > 0 else "#D6CFC4"
            sw = "1.6" if lvl > 0 else "1.1"
            heatmap_rects.append(
                f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="3.5" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
            )

    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    bar_colors = ["#FF6B6B", "#A388EE", "#FFE55C", "#4FD1C5", "#FFD1D2", "#FFA96B", "#4FD1C5"]
    max_wd = max(max(wd), 1)
    bars_svg = []
    for i, val in enumerate(wd[:7]):
        bx = 796 + i * 50
        bh = max(14, int((val / max_wd) * 86))
        by = 286 - bh
        bars_svg.append(
            f'<rect x="{bx + 3}" y="{by + 3}" width="32" height="{bh}" rx="6" fill="#1A1A1A"/>'
            f'<rect x="{bx}" y="{by}" width="32" height="{bh}" rx="6" fill="{bar_colors[i]}" stroke="#1A1A1A" stroke-width="2.2"/>'
            f'<text x="{bx + 16}" y="305" class="t" font-size="11.5" font-weight="800" fill="#374151" text-anchor="middle">{day_names[i]}</text>'
        )

    commit_cards = []
    accent_dots = ["#4FD1C5", "#A388EE", "#FFE55C"]
    for idx, c in enumerate(commits):
        cy = 342 + idx * 54
        repo_esc = html.escape(str(c.get("repo", "repo")))
        sha_esc = html.escape(str(c.get("sha", "")))
        msg_esc = html.escape(_short_msg(str(c.get("msg", "")), 42))
        when_esc = html.escape(_rel_time(str(c.get("at", ""))))
        commit_cards.append(
            f'<rect x="794" y="{cy + 3}" width="356" height="44" rx="10" fill="#1A1A1A"/>'
            f'<rect x="790" y="{cy}" width="356" height="44" rx="10" fill="#FFFFFF" stroke="#1A1A1A" stroke-width="2.2"/>'
            f'<circle cx="808" cy="{cy + 22}" r="6" fill="{accent_dots[idx % 3]}" stroke="#1A1A1A" stroke-width="1.8"/>'
            f'<text x="822" y="{cy + 18}" class="t" font-size="12.5" font-weight="900" fill="#1A1A1A">{repo_esc}</text>'
            f'<text x="1136" y="{cy + 18}" class="m" font-size="10.5" font-weight="700" fill="#6B7280" text-anchor="end">{sha_esc} · {when_esc}</text>'
            f'<text x="822" y="{cy + 35}" class="m" font-size="11" font-weight="600" fill="#374151">{msg_esc}</text>'
        )

    ticker = html.escape(
        f"⚡ {total_contribs} CONTRIBUTIONS THIS YEAR  •  {oss_merged} OSS PRs MERGED  •  {oss_open} OPEN PRs  •  {pub_repos} REPOS  •  BUILDING IN PUBLIC ⚡"
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="536" viewBox="0 0 1200 536" role="img" aria-label="Commit Studio — Live GitHub Contributions, Weekly Rhythm and Recent Commits">
  <style>
    .t {{ font-family: {FONT}; }}
    .m {{ font-family: {MONO}; }}
    .blink {{ animation: blink 1.8s ease-in-out infinite; }}
    @keyframes blink {{ 0%,100% {{ opacity: 1; }} 50% {{ opacity: 0.35; }} }}
    @media (prefers-reduced-motion: reduce) {{ .blink {{ animation: none; }} }}
  </style>
  <rect width="1200" height="536" fill="#FFF9F0"/>

  <!-- Main Neo-Brutalist Web App Window -->
  <rect x="28" y="20" width="1152" height="500" rx="18" fill="#1A1A1A"/>
  <rect x="20" y="12" width="1152" height="500" rx="18" fill="#FFFFFF" stroke="#1A1A1A" stroke-width="3.2"/>

  <!-- Window Titlebar -->
  <path d="M20,30 Q20,12 38,12 L1154,12 Q1172,12 1172,30 L1172,56 L20,56 Z" fill="#FFFFFF" stroke="#1A1A1A" stroke-width="3.2"/>
  <circle cx="46" cy="34" r="6.5" fill="#FF6B6B" stroke="#1A1A1A" stroke-width="2"/>
  <circle cx="68" cy="34" r="6.5" fill="#FFE55C" stroke="#1A1A1A" stroke-width="2"/>
  <circle cx="90" cy="34" r="6.5" fill="#4FD1C5" stroke="#1A1A1A" stroke-width="2"/>
  <text x="596" y="39" class="t" font-size="15" font-weight="900" fill="#1A1A1A" text-anchor="middle" letter-spacing="1.2">COMMIT STUDIO</text>
  <circle class="blink" cx="1116" cy="34" r="5" fill="#4FD1C5" stroke="#1A1A1A" stroke-width="1.6"/>
  <text x="1128" y="38" class="m" font-size="11" font-weight="700" fill="#1A1A1A">LIVE</text>

  <!-- Tabs Bar -->
  <rect x="44" y="68" width="112" height="36" rx="10" fill="#FFE55C" stroke="#1A1A1A" stroke-width="2.6"/>
  <text x="100" y="91" class="t" font-size="13.5" font-weight="800" fill="#1A1A1A" text-anchor="middle">Heatmap</text>
  <text x="198" y="91" class="t" font-size="13.5" font-weight="700" fill="#4B5563" text-anchor="middle">Pulse</text>
  <text x="278" y="91" class="t" font-size="13.5" font-weight="700" fill="#4B5563" text-anchor="middle">Live Feed</text>

  <!-- Sunny Yellow Ticker Strip -->
  <rect x="20" y="106" width="1152" height="40" fill="#FFE55C" stroke="#1A1A1A" stroke-width="3"/>
  <text x="596" y="131" class="m" font-size="13" font-weight="800" fill="#1A1A1A" text-anchor="middle">{ticker}</text>

  <!-- Vertical Divider between Heatmap and Right Telemetry Column -->
  <line x1="766" y1="146" x2="766" y2="512" stroke="#1A1A1A" stroke-width="2.5"/>

  <!-- LEFT PANEL: Contribution Heatmap -->
  <text x="48" y="178" class="t" font-size="14" font-weight="900" fill="#1A1A1A" letter-spacing="0.4">CONTRIBUTION HEATMAP (LIVE)</text>
  {"".join(month_labels)}
  <text x="54" y="242" class="t" font-size="11.5" font-weight="700" fill="#4B5563">M</text>
  <text x="52" y="280" class="t" font-size="11.5" font-weight="700" fill="#4B5563">W</text>
  <text x="55" y="318" class="t" font-size="11.5" font-weight="700" fill="#4B5563">F</text>
  {"".join(heatmap_rects)}

  <!-- Legend -->
  <text x="48" y="382" class="t" font-size="12" font-weight="700" fill="#4B5563">Less</text>
  <rect x="86" y="370" width="14" height="14" rx="3" fill="#FDF7EE" stroke="#D6CFC4" stroke-width="1.2"/>
  <rect x="106" y="370" width="14" height="14" rx="3" fill="#4FD1C5" stroke="#1A1A1A" stroke-width="1.5"/>
  <rect x="126" y="370" width="14" height="14" rx="3" fill="#FFE55C" stroke="#1A1A1A" stroke-width="1.5"/>
  <rect x="146" y="370" width="14" height="14" rx="3" fill="#A388EE" stroke="#1A1A1A" stroke-width="1.5"/>
  <rect x="166" y="370" width="14" height="14" rx="3" fill="#FF6B6B" stroke="#1A1A1A" stroke-width="1.5"/>
  <text x="190" y="382" class="t" font-size="12" font-weight="700" fill="#4B5563">More</text>

  <!-- Summary Stat Pills under Heatmap -->
  <rect x="52" y="408" width="234" height="36" rx="10" fill="#1A1A1A"/>
  <rect x="48" y="404" width="234" height="36" rx="10" fill="#FFF9F0" stroke="#1A1A1A" stroke-width="2.2"/>
  <text x="165" y="427" class="m" font-size="12.5" font-weight="800" fill="#1A1A1A" text-anchor="middle">{html.escape(str(total_contribs))} contributions (1yr)</text>

  <rect x="302" y="408" width="186" height="36" rx="10" fill="#1A1A1A"/>
  <rect x="298" y="404" width="186" height="36" rx="10" fill="#4FD1C5" stroke="#1A1A1A" stroke-width="2.2"/>
  <text x="391" y="427" class="m" font-size="12.5" font-weight="800" fill="#1A1A1A" text-anchor="middle">🔥 {cur_streak}d streak (best {best_streak}d)</text>

  <rect x="504" y="408" width="236" height="36" rx="10" fill="#1A1A1A"/>
  <rect x="500" y="404" width="236" height="36" rx="10" fill="#FFD1D2" stroke="#1A1A1A" stroke-width="2.2"/>
  <text x="618" y="427" class="m" font-size="12.5" font-weight="800" fill="#1A1A1A" text-anchor="middle">🚀 {oss_merged} merged / {oss_open} open PRs</text>

  <text x="48" y="484" class="m" font-size="11.5" font-weight="600" fill="#6B7280">Auto-refreshed every 6h via GitHub Actions · Expand below for 3D Skyline &amp; Snake</text>

  <!-- RIGHT PANEL TOP: Weekly Commit Rhythm -->
  <text x="790" y="178" class="t" font-size="14" font-weight="900" fill="#1A1A1A">Weekly Commit Rhythm</text>
  <line x1="790" y1="288" x2="1146" y2="288" stroke="#1A1A1A" stroke-width="2"/>
  {"".join(bars_svg)}

  <!-- RIGHT PANEL BOTTOM: Recent Commits -->
  <text x="790" y="330" class="t" font-size="14" font-weight="900" fill="#1A1A1A">Recent Commits</text>
  {"".join(commit_cards)}
</svg>
"""


def update_hero_badges(hero_path: Path, stats: dict) -> None:
    if not hero_path.exists():
        return
    txt = hero_path.read_text()
    txt = re.sub(
        r"(<!-- STAT_REPOS_START -->.*?<text[^>]*>)(.*?)(</text>.*?<!-- STAT_REPOS_END -->)",
        lambda m: f"{m.group(1)}{stats.get('public_repos', 0)} Repos{m.group(3)}",
        txt,
        flags=re.S,
    )
    txt = re.sub(
        r"(<!-- STAT_PRS_START -->.*?<text[^>]*>)(.*?)(</text>.*?<!-- STAT_PRS_END -->)",
        lambda m: f"{m.group(1)}{stats.get('oss_prs_merged', 0)} OSS PRs{m.group(3)}",
        txt,
        flags=re.S,
    )
    hero_path.write_text(txt)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stats", help="Optional local JSON stats file instead of live GitHub fetch")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[1]
    stats = json.loads(Path(args.stats).read_text()) if args.stats else fetch_live_stats()

    out_svg = repo_root / "assets" / "neo-commit-studio.svg"
    out_svg.write_text(render_commit_studio(stats))
    update_hero_badges(repo_root / "assets" / "neo-hero.svg", stats)
    print(f"Updated {out_svg} ({stats.get('total_contribs')} contribs, {stats.get('oss_prs_merged')} merged OSS PRs)")


if __name__ == "__main__":
    main()
