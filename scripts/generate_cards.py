#!/usr/bin/env python3
"""Generate self-hosted GitHub stat cards (SVG) for the profile README.

Uses only the Python standard library. Reads GITHUB_TOKEN from the environment
(provided automatically inside GitHub Actions). Run with DEMO=1 to render with
fake data and no network access.
"""
import datetime as dt
import html
import json
import os
import textwrap
import urllib.request

USER = os.environ.get("GH_USER", "dkshah25")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
OUT = os.environ.get("OUT_DIR", "assets/generated")
DEMO = os.environ.get("DEMO") == "1"

PINNED = [
    "mcp-sentinel", "research-audit-toolkit", "ScholarMind",
    "MarketMind", "oddrun", "resume_rag",
]

BG, BORDER, TITLE, TEXT, MUTED, ACCENT = "#0B1220", "#1E293B", "#38BDF8", "#E2E8F0", "#94A3B8", "#0EA5E9"
FONT = "'Segoe UI','Helvetica Neue',Arial,sans-serif"
LANG_COLORS = {
    "Python": "#3572A5", "TypeScript": "#3178C6", "JavaScript": "#F1E05A", "HTML": "#E34C26",
    "CSS": "#563D7C", "Java": "#B07219", "Jupyter Notebook": "#DA5B0B", "Processing": "#0096D8",
    "Mermaid": "#FF3670", "C++": "#F34B7D", "C": "#555555", "Shell": "#89E051",
}


# ----------------------------------------------------------------- GitHub I/O
def _request(url, data=None):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "profile-card-generator"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def rest(path):
    return _request("https://api.github.com" + path)


def gql(query, variables):
    body = json.dumps({"query": query, "variables": variables}).encode()
    res = _request("https://api.github.com/graphql", body)
    if "errors" in res:
        raise RuntimeError(res["errors"])
    return res["data"]


CAL_Q = """query($login:String!,$from:DateTime!,$to:DateTime!){user(login:$login){
contributionsCollection(from:$from,to:$to){totalCommitContributions totalPullRequestContributions
totalIssueContributions contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}"""


def collect():
    if DEMO:
        import random
        random.seed(3)
        today = dt.date.today()
        days = [((today - dt.timedelta(days=i)).isoformat(), random.choice([0, 0, 1, 2, 3, 5, 8]))
                for i in range(364, -1, -1)]
        repos = [
            {"name": n, "description": f"Demo description for {n} showing how the pin card wraps text onto two lines.",
             "language": "Python", "stargazers_count": 3, "forks_count": 1, "fork": False}
            for n in PINNED
        ]
        return dict(repos=repos, followers=16, stars=12, commits=840, prs=14, issues=2,
                    langs={"Python": 540000, "TypeScript": 320000, "Jupyter Notebook": 150000,
                           "HTML": 60000, "Java": 25000, "Processing": 8000},
                    days=days, total12=sum(c for _, c in days), public_repos=34)

    user = rest(f"/users/{USER}")
    repos, page = [], 1
    while True:
        chunk = rest(f"/users/{USER}/repos?per_page=100&type=owner&page={page}")
        repos += chunk
        if len(chunk) < 100:
            break
        page += 1

    langs = {}
    for r in repos:
        if r["fork"]:
            continue
        try:
            for k, v in rest(f"/repos/{USER}/{r['name']}/languages").items():
                langs[k] = langs.get(k, 0) + v
        except Exception:
            pass

    now = dt.datetime.now(dt.timezone.utc)
    created = dt.datetime.fromisoformat(user["created_at"].replace("Z", "+00:00"))
    commits = prs = issues = 0
    for year in range(created.year, now.year + 1):
        start = max(created, dt.datetime(year, 1, 1, tzinfo=dt.timezone.utc))
        end = min(now, dt.datetime(year, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc))
        c = gql(CAL_Q, {"login": USER, "from": start.isoformat(), "to": end.isoformat()})
        c = c["user"]["contributionsCollection"]
        commits += c["totalCommitContributions"]
        prs += c["totalPullRequestContributions"]
        issues += c["totalIssueContributions"]

    c = gql(CAL_Q, {"login": USER, "from": (now - dt.timedelta(days=364)).isoformat(), "to": now.isoformat()})
    cal = c["user"]["contributionsCollection"]["contributionCalendar"]
    days = [(d["date"], d["contributionCount"]) for w in cal["weeks"] for d in w["contributionDays"]]
    return dict(repos=repos, followers=user["followers"], stars=sum(r["stargazers_count"] for r in repos if not r["fork"]),
                commits=commits, prs=prs, issues=issues, langs=langs, days=days,
                total12=cal["totalContributions"], public_repos=user["public_repos"])


# ------------------------------------------------------------------- helpers
def esc(s):
    return html.escape(str(s), quote=True)


def card(w, h, title, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{esc(title)}">'
            f'<rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="10" fill="{BG}" stroke="{BORDER}"/>'
            f'<text x="24" y="34" font-family="{FONT}" font-size="17" font-weight="700" fill="{TITLE}">{esc(title)}</text>'
            f'{body}</svg>')


def write(name, svg):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        f.write(svg)


def streaks(days):
    counts = [c for _, c in days]
    longest = run = 0
    for c in counts:
        run = run + 1 if c > 0 else 0
        longest = max(longest, run)
    cur, i = 0, len(counts) - 1
    if i >= 0 and counts[i] == 0:
        i -= 1
    while i >= 0 and counts[i] > 0:
        cur += 1
        i -= 1
    return cur, longest


# --------------------------------------------------------------------- cards
def stats_card(d):
    rows = [("Total Stars", d["stars"]), ("Total Commits", d["commits"]), ("Pull Requests", d["prs"]),
            ("Issues", d["issues"]), ("Public Repositories", d["public_repos"]), ("Followers", d["followers"])]
    body = ""
    for i, (k, v) in enumerate(rows):
        y = 68 + i * 26
        body += (f'<circle cx="30" cy="{y-5}" r="4" fill="{ACCENT}"/>'
                 f'<text x="44" y="{y}" font-family="{FONT}" font-size="14" fill="{MUTED}">{esc(k)}</text>'
                 f'<text x="440" y="{y}" text-anchor="end" font-family="{FONT}" font-size="14" font-weight="700" fill="{TEXT}">{v:,}</text>')
    return card(470, 232, "GitHub Stats", body)


def streak_card(d):
    cur, longest = streaks(d["days"])
    cols = [(d["total12"], "Contributions", "last 12 months"), (cur, "Current Streak", "days"), (longest, "Longest Streak", "days, last 12 months")]
    body = ""
    for i, (v, a, b) in enumerate(cols):
        cx = 100 + i * 150
        body += (f'<text x="{cx}" y="95" text-anchor="middle" font-family="{FONT}" font-size="30" font-weight="800" fill="{TEXT}">{v:,}</text>'
                 f'<text x="{cx}" y="120" text-anchor="middle" font-family="{FONT}" font-size="13" font-weight="600" fill="{TITLE}">{esc(a)}</text>'
                 f'<text x="{cx}" y="138" text-anchor="middle" font-family="{FONT}" font-size="11" fill="{MUTED}">{esc(b)}</text>')
        if i:
            body += f'<line x1="{cx-75}" y1="70" x2="{cx-75}" y2="140" stroke="{BORDER}"/>'
    return card(470, 165, "Contribution Streak", body)


def langs_card(d):
    items = sorted(d["langs"].items(), key=lambda kv: -kv[1])[:8]
    total = sum(v for _, v in items) or 1
    body, x = "", 24.0
    width = 382
    clip = f'<clipPath id="bar"><rect x="24" y="52" width="{width}" height="10" rx="5"/></clipPath>'
    seg = ""
    for k, v in items:
        w = width * v / total
        seg += f'<rect x="{x:.2f}" y="52" width="{w:.2f}" height="10" fill="{LANG_COLORS.get(k, "#64748B")}"/>'
        x += w
    body += clip + f'<g clip-path="url(#bar)">{seg}</g>'
    for i, (k, v) in enumerate(items):
        col, row = i % 2, i // 2
        px, py = 24 + col * 195, 92 + row * 26
        body += (f'<circle cx="{px+5}" cy="{py-5}" r="5" fill="{LANG_COLORS.get(k, "#64748B")}"/>'
                 f'<text x="{px+16}" y="{py}" font-family="{FONT}" font-size="13" fill="{TEXT}">{esc(k)}</text>'
                 f'<text x="{px+175}" y="{py}" text-anchor="end" font-family="{FONT}" font-size="12" fill="{MUTED}">{v*100/total:.1f}%</text>')
    return card(430, 92 + ((len(items) + 1) // 2) * 26 + 6, "Most Used Languages", body)


def activity_card(d):
    days = d["days"]
    W, H, L, R, T, B = 900, 270, 48, 24, 58, 40
    mx = max([c for _, c in days] + [1])
    pw, ph = W - L - R, H - T - B
    pts = [(L + pw * i / max(len(days) - 1, 1), T + ph - ph * c / mx) for i, (_, c) in enumerate(days)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"{L},{T+ph} {line} {L+pw},{T+ph}"
    body = f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{TITLE}" stop-opacity="0.45"/><stop offset="1" stop-color="{TITLE}" stop-opacity="0"/></linearGradient></defs>'
    for i in range(5):
        y = T + ph * i / 4
        body += (f'<line x1="{L}" y1="{y:.1f}" x2="{L+pw}" y2="{y:.1f}" stroke="{BORDER}"/>'
                 f'<text x="{L-8}" y="{y+4:.1f}" text-anchor="end" font-family="{FONT}" font-size="11" fill="{MUTED}">{round(mx*(1-i/4))}</text>')
    seen = set()
    for i, (ds, _) in enumerate(days):
        dd = dt.date.fromisoformat(ds)
        if dd.month not in seen and dd.day <= 7:
            seen.add(dd.month)
            body += f'<text x="{pts[i][0]:.1f}" y="{H-14}" font-family="{FONT}" font-size="11" fill="{MUTED}">{dd.strftime("%b")}</text>'
    body += (f'<polygon points="{area}" fill="url(#g)"/>'
             f'<polyline points="{line}" fill="none" stroke="{TITLE}" stroke-width="2" stroke-linejoin="round"/>')
    return card(W, H, "Contribution Activity (last 12 months)", body)


def pin_card(r):
    name = r["name"]
    desc = (r.get("description") or "No description provided.")
    lines = textwrap.wrap(desc, 52)[:2]
    if len(textwrap.wrap(desc, 52)) > 2:
        lines[-1] = lines[-1].rstrip(".,; ")[:49] + "..."
    body = f'<text x="24" y="34" font-family="{FONT}" font-size="16" font-weight="700" fill="{TITLE}">{esc(name)}</text>'
    for i, ln in enumerate(lines):
        body += f'<text x="24" y="{62+i*18}" font-family="{FONT}" font-size="12" fill="{MUTED}">{esc(ln)}</text>'
    fy = 112
    x = 24
    lang = r.get("language")
    if lang:
        body += (f'<circle cx="{x+5}" cy="{fy-4}" r="5" fill="{LANG_COLORS.get(lang, "#64748B")}"/>'
                 f'<text x="{x+16}" y="{fy}" font-family="{FONT}" font-size="12" fill="{TEXT}">{esc(lang)}</text>')
        x += 24 + 7 * len(lang)
    body += f'<text x="{x}" y="{fy}" font-family="{FONT}" font-size="12" fill="{TEXT}">Stars {r.get("stargazers_count", 0)}</text>'
    body += f'<text x="{x+70}" y="{fy}" font-family="{FONT}" font-size="12" fill="{TEXT}">Forks {r.get("forks_count", 0)}</text>'
    svg = card(400, 130, "", body)
    return svg.replace(f'<text x="24" y="34" font-family="{FONT}" font-size="17" font-weight="700" fill="{TITLE}"></text>', "")


def main():
    d = collect()
    write("stats.svg", stats_card(d))
    write("streak.svg", streak_card(d))
    write("languages.svg", langs_card(d))
    write("activity.svg", activity_card(d))
    by_name = {r["name"]: r for r in d["repos"]}
    for n in PINNED:
        if n in by_name:
            write(f"pin-{n}.svg", pin_card(by_name[n]))
    print("Generated cards in", OUT)


if __name__ == "__main__":
    main()
