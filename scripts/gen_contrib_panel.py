#!/usr/bin/env python3
"""Generate a compact contributions panel for the profile README.

One single SVG instead of four mismatched embeds: totals, commits, active
repos, stars, a 53-week heatmap and a language bar all live on one card.

Zero third-party dependencies (urllib + json only), so GitHub Actions can run
it with nothing installed.

Env:
  GITHUB_TOKEN / GH_TOKEN   required, token with read access to the user
  GH_LOGIN                  default: William-Trader
"""

import json
import os
import sys
import urllib.request
from collections import Counter
from datetime import date

LOGIN = os.environ.get("GH_LOGIN", "William-Trader")
OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "contrib")

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      totalRepositoriesWithContributedCommits
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount weekday } }
      }
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      totalCount
      nodes { name stargazerCount primaryLanguage { name } }
    }
  }
}
"""

LANG_COLORS = {
    "JavaScript": "#f1e05a",
    "TypeScript": "#3178c6",
    "Python": "#3572A5",
    "HTML": "#e34c26",
    "Shell": "#89e051",
    "CSS": "#563d7c",
    "Rust": "#dea584",
    "Go": "#00ADD8",
    "C++": "#f34b7d",
    "Java": "#b07219",
}

THEMES = {
    "dark": {
        "bg": "#0d1117",
        "border": "#30363d",
        "text": "#e6edf3",
        "muted": "#7d8590",
        "accent": "#39d353",
        "track": "#21262d",
        "heat": ["#1b222c", "#0e4429", "#006d32", "#26a641", "#39d353"],
    },
    "light": {
        "bg": "#ffffff",
        "border": "#d0d7de",
        "text": "#1f2328",
        "muted": "#656d76",
        "accent": "#1a7f37",
        "track": "#eaeef2",
        "heat": ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"],
    },
}

# --- layout ---------------------------------------------------------------
W, H = 840, 250
PAD = 24
RIGHT = W - PAD

HEAT_X0 = 300
HEAT_Y0 = 62
WEEKS = 53
# pitch is derived so the heatmap always ends exactly on the right padding,
# whatever number of weeks the API returns
PITCH = (RIGHT - HEAT_X0) / WEEKS
CELL = PITCH - 2.0

STATS = [
    ("总贡献", "total"),
    ("提交", "commits"),
    ("活跃仓库", "repos"),
    ("星标", "stars"),
]


def fetch_user():
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        sys.exit("missing GITHUB_TOKEN / GH_TOKEN")
    body = json.dumps({"query": QUERY, "variables": {"login": LOGIN}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": LOGIN,
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    if payload.get("errors"):
        sys.exit(f"GraphQL errors: {payload['errors']}")
    return payload["data"]["user"]


def esc(s):
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def build_metrics(user):
    coll = user["contributionsCollection"]
    cal = coll["contributionCalendar"]
    days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    days.sort(key=lambda d: d["date"])

    # current streak: walk backwards while count > 0
    current = 0
    for d in reversed(days):
        if d["contributionCount"] > 0:
            current += 1
        else:
            break

    best = run = 0
    for d in days:
        if d["contributionCount"] > 0:
            run += 1
            best = max(best, run)
        else:
            run = 0

    langs = Counter()
    for node in user["repositories"]["nodes"]:
        p = node.get("primaryLanguage")
        if p:
            langs[p["name"]] += 1

    return {
        "total": cal["totalContributions"],
        "commits": coll["totalCommitContributions"],
        "prs": coll["totalPullRequestContributions"],
        "issues": coll["totalIssueContributions"],
        "repos": coll["totalRepositoriesWithContributedCommits"],
        "stars": sum(n["stargazerCount"] for n in user["repositories"]["nodes"]),
        "public_repos": user["repositories"]["totalCount"],
        "weeks": cal["weeks"],
        "current_streak": current,
        "best_streak": best,
        "langs": langs,
        "start": days[0]["date"] if days else "",
        "end": days[-1]["date"] if days else "",
    }


def heat_levels(counts):
    peak = max(counts) if counts else 0
    if peak <= 0:
        return [1, 1, 1, 1]
    return [
        1,
        max(1, round(peak * 0.18)),
        max(2, round(peak * 0.4)),
        max(3, round(peak * 0.65)),
    ]


def heat_color(count, levels, palette):
    if count <= 0:
        return palette[0]
    for i, bound in enumerate(levels):
        if count <= bound:
            return palette[min(i + 1, 4)]
    return palette[4]


def text_on(hex_color):
    """Pick a label colour that stays legible on an arbitrary bar colour."""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    luminance = 0.299 * r + 0.587 * g + 0.114 * b
    return "#0d1117" if luminance > 145 else "#ffffff"


def build_svg(m, theme_name):
    t = THEMES[theme_name]
    counts = [d["contributionCount"] for w in m["weeks"] for d in w["contributionDays"]]
    levels = heat_levels(counts)

    out = []
    a = out.append

    a(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" role="img" '
        f'aria-label="Contribution panel for {esc(LOGIN)}">'
    )
    a(
        f'<style>text{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",'
        f'Helvetica,Arial,sans-serif}}</style>'
    )
    a(f'<rect width="{W}" height="{H}" rx="10" fill="{t["bg"]}"/>')
    a(
        f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="10" '
        f'fill="none" stroke="{t["border"]}" stroke-width="1"/>'
    )

    # header
    a(
        f'<text x="{PAD}" y="32" font-size="12.5" font-weight="700" '
        f'letter-spacing="1.4" fill="{t["muted"]}">CONTRIBUTIONS</text>'
    )
    a(
        f'<text x="{PAD + 132}" y="32" font-size="12" fill="{t["muted"]}">'
        f'· {esc(m["start"])} → {esc(m["end"])}</text>'
    )
    a(
        f'<text x="{RIGHT}" y="32" font-size="12" text-anchor="end" fill="{t["muted"]}">'
        f'<tspan fill="{t["accent"]}" font-weight="700">{m["total"]}</tspan>'
        f' contributions</text>'
    )
    a(f'<line x1="{PAD}" y1="46" x2="{RIGHT}" y2="46" stroke="{t["border"]}"/>')

    # big numbers, 2x2
    positions = [(PAD, 90, 108), (190, 90, 108), (PAD, 148, 166), (190, 148, 166)]
    for (label, key), (x, num_y, lab_y) in zip(STATS, positions):
        a(
            f'<text x="{x}" y="{num_y}" font-size="30" font-weight="700" '
            f'fill="{t["text"]}">{m[key]}</text>'
        )
        a(f'<text x="{x}" y="{lab_y}" font-size="11" fill="{t["muted"]}">{esc(label)}</text>')

    # heatmap
    a(
        f'<text x="{HEAT_X0}" y="{HEAT_Y0 - 10}" font-size="11" fill="{t["muted"]}">'
        f'53 weeks · peak {max(counts) if counts else 0}/day</text>'
    )
    for wi, week in enumerate(m["weeks"]):
        for day in week["contributionDays"]:
            row = day["weekday"]
            cx = HEAT_X0 + wi * PITCH
            cy = HEAT_Y0 + row * PITCH
            color = heat_color(day["contributionCount"], levels, t["heat"])
            a(
                f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{CELL}" height="{CELL}" '
                f'rx="1.6" fill="{color}"><title>{esc(day["date"])}: '
                f'{day["contributionCount"]}</title></rect>'
            )

    heat_bottom = HEAT_Y0 + 7 * PITCH

    # month ticks — key on year-month, otherwise a second December (crossing
    # the year boundary) gets swallowed by the first one
    seen = set()
    for wi, week in enumerate(m["weeks"]):
        for day in week["contributionDays"]:
            ym = day["date"][:7]
            if ym not in seen:
                seen.add(ym)
                tick_x = min(HEAT_X0 + wi * PITCH, RIGHT - 26)
                a(
                    f'<text x="{tick_x:.1f}" y="{heat_bottom + 12}" '
                    f'font-size="9" fill="{t["muted"]}">{int(day["date"][5:7])}月</text>'
                )
                break

    # streak summary
    a(
        f'<text x="{HEAT_X0}" y="{heat_bottom + 34}" font-size="11" fill="{t["muted"]}">'
        f'当前连续 <tspan fill="{t["text"]}" font-weight="700">'
        f'{m["current_streak"]}</tspan> 天 · 最长 <tspan fill="{t["text"]}" '
        f'font-weight="700">{m["best_streak"]}</tspan> 天</text>'
    )

    # language bar
    bar_y = 206
    bar_h = 8
    bar_x = PAD
    bar_w = RIGHT - PAD
    total_lang = sum(m["langs"].values()) or 1

    a(
        f'<text x="{PAD}" y="{bar_y - 8}" font-size="11" fill="{t["muted"]}">'
        f'语言分布 · 按仓库数</text>'
    )
    a(f'<rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="4" fill="{t["track"]}"/>')
    cursor = bar_x
    for name, cnt in m["langs"].most_common():
        w = bar_w * cnt / total_lang
        color = LANG_COLORS.get(name, t["muted"])
        a(
            f'<rect x="{cursor:.1f}" y="{bar_y}" width="{w:.1f}" height="{bar_h}" '
            f'fill="{color}"/>'
        )
        if w > 26:
            a(
                f'<text x="{cursor + w / 2:.1f}" y="{bar_y + bar_h - 1.2}" font-size="6.8" '
                f'text-anchor="middle" fill="{text_on(color)}" '
                f'font-weight="700">{esc(name)}</text>'
            )
        cursor += w

    # legend
    lx = PAD
    ly = 232
    for name, cnt in m["langs"].most_common(5):
        color = LANG_COLORS.get(name, t["muted"])
        a(f'<circle cx="{lx + 4}" cy="{ly - 3.5}" r="4" fill="{color}"/>')
        label = f"{name} {cnt}"
        a(
            f'<text x="{lx + 13}" y="{ly}" font-size="11" fill="{t["muted"]}">{esc(label)}</text>'
        )
        lx += 13 + len(label) * 6.6 + 16

    a("</svg>")
    return "\n".join(out)


def main():
    user = fetch_user()
    m = build_metrics(user)
    os.makedirs(OUT_DIR, exist_ok=True)

    for theme_name in ("dark", "light"):
        path = os.path.join(OUT_DIR, f"panel-{theme_name}.svg")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(build_svg(m, theme_name))
        print(f"wrote {path} ({os.path.getsize(path)} bytes)")

    print(
        f"total={m['total']} commits={m['commits']} repos={m['repos']} "
        f"stars={m['stars']} streak={m['current_streak']}/{m['best_streak']} "
        f"langs={m['langs'].most_common(5)}"
    )


if __name__ == "__main__":
    main()
