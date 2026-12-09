"""Draws the profile's stats, streak and languages cards as SVG files.

Runs inside GitHub Actions with the built-in GITHUB_TOKEN, so the README never
depends on a public stats service being up. Standard library only.

    python cards.py <login> <out_dir>          # live data from the GitHub API
    python cards.py <login> <out_dir> --sample # made-up data, for previewing
"""
import datetime as dt
import json
import os
import sys
import urllib.request
from html import escape

BG, LINE, INK, MUTED, SAGE, TILE = "#17181A", "#2D2F33", "#EDEBE6", "#9C9A94", "#A3C9A8", "#232A25"
SANS = "'Segoe UI', -apple-system, BlinkMacSystemFont, 'Helvetica Neue', Arial, sans-serif"

QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    createdAt
    pullRequests { totalCount }
    issues { totalCount }
    repositories(ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, first: 100) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      restrictedContributionsCount
      contributionCalendar { totalContributions weeks { contributionDays { date contributionCount } } }
    }
  }
}"""


def gql(variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {os.environ['GITHUB_TOKEN']}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.load(r)
    if body.get("errors"):
        raise SystemExit(f"GitHub API error: {body['errors']}")
    return body["data"]["user"]


def fetch(login):
    now = dt.datetime.now(dt.timezone.utc)
    first = gql({"login": login, "from": (now - dt.timedelta(days=365)).isoformat(), "to": now.isoformat()})
    days = {}
    year_start = dt.datetime(dt.datetime.fromisoformat(first["createdAt"].replace("Z", "+00:00")).year, 1, 1, tzinfo=dt.timezone.utc)
    # the calendar only spans a year per request, so walk forward one year at a time
    while year_start < now:
        end = min(year_start.replace(year=year_start.year + 1) - dt.timedelta(seconds=1), now)
        user = gql({"login": login, "from": year_start.isoformat(), "to": end.isoformat()})
        for w in user["contributionsCollection"]["contributionCalendar"]["weeks"]:
            for d in w["contributionDays"]:
                days[d["date"]] = d["contributionCount"]
        year_start = year_start.replace(year=year_start.year + 1)

    langs = {}
    for repo in first["repositories"]["nodes"]:
        for e in repo["languages"]["edges"]:
            n = e["node"]
            langs.setdefault(n["name"], [0, n["color"] or MUTED])[0] += e["size"]

    cc = first["contributionsCollection"]
    return dict(
        year_total=cc["contributionCalendar"]["totalContributions"],
        commits=cc["totalCommitContributions"] + cc["restrictedContributionsCount"],
        prs=first["pullRequests"]["totalCount"],
        issues=first["issues"]["totalCount"],
        stars=sum(r["stargazerCount"] for r in first["repositories"]["nodes"]),
        repos=first["repositories"]["totalCount"],
        days=days,
        langs=langs,
        today=now.date(),
    )


def sample():
    import random
    random.seed(4)
    today = dt.date(2026, 12, 10)
    days = {}
    for i in range(700):
        d = today - dt.timedelta(days=i)
        days[d.isoformat()] = 0 if (random.random() < .35 and i > 9) else random.randint(1, 9)
    return dict(year_total=612, commits=487, prs=23, issues=9, stars=14, repos=12, days=days, today=today,
                langs={"TypeScript": [52000, "#3178c6"], "Java": [41000, "#b07219"], "Python": [23000, "#3572A5"],
                       "C++": [15000, "#f34b7d"], "HTML": [9000, "#e34c26"], "CSS": [6000, "#663399"], "PHP": [2000, "#4F5D95"]})


def streaks(days, today):
    active = sorted(d for d, c in days.items() if c > 0)
    longest = run = 0
    prev = None
    for s in active:
        d = dt.date.fromisoformat(s)
        run = run + 1 if prev and (d - prev).days == 1 else 1
        longest = max(longest, run)
        prev = d
    # today still counts as "in progress", so the streak starts from yesterday if today is empty
    cur, d = 0, today if days.get(today.isoformat(), 0) else today - dt.timedelta(days=1)
    while days.get(d.isoformat(), 0) > 0:
        cur += 1
        d -= dt.timedelta(days=1)
    return cur, longest, sum(days.values()), (active[0] if active else today.isoformat())


def frame(w, h, title, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{escape(title)}">'
            f'<style>text{{font-family:{SANS}}} .t{{font-size:15px;font-weight:600;fill:{INK}}} '
            f'.k{{font-size:13px;fill:{MUTED}}} .v{{font-size:14px;font-weight:600;fill:{INK}}} '
            f'.big{{font-size:30px;font-weight:700;fill:{INK}}} .s{{font-size:12px;fill:{MUTED}}} '
            f'.in{{opacity:0;animation:in .5s ease-out forwards}} @keyframes in{{from{{opacity:0;transform:translateY(4px)}}to{{opacity:1;transform:none}}}} '
            f'@media (prefers-reduced-motion: reduce){{.in{{animation:none;opacity:1}}}}</style>'
            f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="14" fill="{BG}" stroke="{LINE}"/>'
            f'<text class="t" x="24" y="36">{escape(title)}</text>{body}</svg>')


def stats_card(s):
    rows = [("Contributions this year", s["year_total"]), ("Commits this year", s["commits"]),
            ("Pull requests", s["prs"]), ("Issues", s["issues"]), ("Stars earned", s["stars"])]
    body = ""
    for i, (k, v) in enumerate(rows):
        y = 70 + i * 22
        body += (f'<g class="in" style="animation-delay:{i * 80}ms"><text class="k" x="24" y="{y}">{k}</text>'
                 f'<text class="v" x="376" y="{y}" text-anchor="end">{v:,}</text></g>')
    return frame(400, 180, "GitHub stats", body)


def streak_card(s):
    cur, longest, total, since = streaks(s["days"], s["today"])
    since = dt.date.fromisoformat(since).strftime("%b %Y")
    cols = [(67, f"{total:,}", "Total contributions", f"since {since}"),
            (200, str(cur), "Current streak", "days in a row"),
            (333, str(longest), "Longest streak", "days")]
    body = f'<line x1="133" y1="64" x2="133" y2="152" stroke="{LINE}"/><line x1="267" y1="64" x2="267" y2="152" stroke="{LINE}"/>'
    for i, (x, big, label, sub) in enumerate(cols):
        fill = f' style="fill:{SAGE}"' if i == 1 else ""
        body += (f'<g class="in" style="animation-delay:{i * 100}ms" text-anchor="middle">'
                 f'<text class="big" x="{x}" y="108"{fill}>{big}</text>'
                 f'<text class="v" x="{x}" y="132" style="font-size:13px">{label}</text>'
                 f'<text class="s" x="{x}" y="150">{sub}</text></g>')
    return frame(400, 180, "Streak", body)


def langs_card(s, top=6):
    items = sorted(s["langs"].items(), key=lambda kv: -kv[1][0])
    total = sum(v[0] for _, v in items) or 1
    shown = items[:top]
    rest = sum(v[0] for _, v in items[top:])
    if rest:
        shown.append(("Other", [rest, "#5B5E63"]))
    W, x0, bw = 804, 24, 756
    bar, x = "", x0
    for i, (name, (size, color)) in enumerate(shown):
        w = size / total * bw
        bar += (f'<rect x="{x:.1f}" y="56" width="{max(w - 2, 1):.1f}" height="10" rx="2" fill="{color}" '
                f'style="transform-origin:{x0}px 61px;transform:scaleX(0);animation:grow .9s cubic-bezier(.2,.7,.2,1) {i * 60}ms forwards"/>')
        x += w
    legend = ""
    per = 4
    for i, (name, (size, color)) in enumerate(shown):
        cx = x0 + (i % per) * 190
        cy = 98 + (i // per) * 24
        legend += (f'<g class="in" style="animation-delay:{300 + i * 60}ms"><circle cx="{cx + 5}" cy="{cy - 4}" r="5" fill="{color}"/>'
                   f'<text class="v" x="{cx + 18}" y="{cy}" style="font-weight:500">{escape(name)}'
                   f'<tspan class="s" dx="8" style="font-weight:400">{size / total * 100:.1f}%</tspan></text></g>')
    h = 98 + ((len(shown) - 1) // per) * 24 + 26
    body = (f'<style>@keyframes grow{{to{{transform:scaleX(1)}}}} @media (prefers-reduced-motion: reduce){{rect{{animation:none!important;transform:none!important}}}}</style>'
            f'<rect x="{x0}" y="56" width="{bw}" height="10" rx="2" fill="{TILE}"/>{bar}{legend}')
    return frame(W, h, "Most used languages", body)


PINS = ["nova-ai", "What2Eat"]
# used only while a repo has no description set on GitHub
FALLBACK = {"nova-ai": "AI chatbot interface, with a live demo you can try in the browser.",
            "What2Eat": "Web app that helps you decide what to eat, built with React and TypeScript."}


def rest(path):
    req = urllib.request.Request(f"https://api.github.com/{path}", headers={
        "Authorization": f"bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def fetch_pins(login):
    out = []
    for name in PINS:
        r = rest(f"repos/{login}/{name}")
        langs = rest(f"repos/{login}/{name}/languages")
        out.append(dict(name=r["name"], desc=r["description"] or FALLBACK.get(name, ""), lang=next(iter(langs), ""),
                        stars=r["stargazers_count"], forks=r["forks_count"]))
    return out


def sample_pins():
    return [dict(name=n, desc=FALLBACK[n], lang=l, stars=0, forks=0) for n, l in (("nova-ai", "JavaScript"), ("What2Eat", "TypeScript"))]


LANG_COLORS = {"TypeScript": "#3178c6", "JavaScript": "#f1e05a", "Python": "#3572A5", "Java": "#b07219",
               "C++": "#f34b7d", "HTML": "#e34c26", "CSS": "#663399", "PHP": "#4F5D95", "C#": "#178600"}


def wrap(text, width=52, lines=2):
    words, rows, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width:
            rows.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    rows.append(cur)
    if len(rows) > lines:
        rows = rows[:lines]
        rows[-1] = rows[-1][: width - 3].rstrip() + "..."
    return rows


def repo_card(r):
    desc = "".join(f'<text class="k" x="24" y="{64 + i * 19}">{escape(t)}</text>' for i, t in enumerate(wrap(r["desc"])))
    meta, x = "", 24
    if r["lang"]:
        meta += (f'<circle cx="{x + 5}" cy="132" r="5" fill="{LANG_COLORS.get(r["lang"], MUTED)}"/>'
                 f'<text class="s" x="{x + 16}" y="136">{escape(r["lang"])}</text>')
        x += 16 + len(r["lang"]) * 7 + 22
    star = "M6 .8l1.6 3.3 3.6.5-2.6 2.5.6 3.6L6 9l-3.2 1.7.6-3.6L.8 4.6l3.6-.5z"
    meta += (f'<path d="{star}" transform="translate({x},126)" fill="none" stroke="{MUTED}" stroke-width="1.1" stroke-linejoin="round"/>'
             f'<text class="s" x="{x + 17}" y="136">{r["stars"]}</text>')
    body = (f'{desc}{meta}'
            f'<text x="376" y="36" text-anchor="end" style="font-size:15px;fill:{SAGE}">\u2197</text>')
    return frame(400, 160, r["name"], body)


def main():
    login, out = sys.argv[1], sys.argv[2]
    s = sample() if "--sample" in sys.argv else fetch(login)
    os.makedirs(out, exist_ok=True)
    pins = sample_pins() if "--sample" in sys.argv else fetch_pins(login)
    cards = [("stats", stats_card(s)), ("streak", streak_card(s)), ("languages", langs_card(s))]
    cards += [(f"repo-{r['name'].lower()}", repo_card(r)) for r in pins]
    for name, svg in cards:
        with open(os.path.join(out, f"{name}.svg"), "w", encoding="utf-8") as f:
            f.write(svg)
    print("cards written to", out)


if __name__ == "__main__":
    main()
