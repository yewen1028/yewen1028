"""Draws the profile's stats, streak and languages cards as SVG files.

Runs inside GitHub Actions with the built-in GITHUB_TOKEN, so the README never
depends on a public stats service being up. Standard library only.

    python cards.py <login> <out_dir>          # live data from the GitHub API
    python cards.py <login> <out_dir> --sample # made-up data, for previewing
"""
import colorsys
import datetime as dt
import json
import math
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
      repositoryContributions(first: 100) { nodes { occurredAt } }
      issueContributions(first: 100) { nodes { occurredAt } }
      pullRequestContributions(first: 100) { nodes { occurredAt } }
      pullRequestReviewContributions(first: 100) { nodes { occurredAt } }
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
    # The per-repository commit list leaves out private repos, but the calendar counts them.
    # So start from the calendar and take off the public contributions that aren't commits.
    commit_days = dict(days)
    for kind in ("repositoryContributions", "issueContributions", "pullRequestContributions", "pullRequestReviewContributions"):
        for n in cc[kind]["nodes"]:
            day = n["occurredAt"][:10]
            commit_days[day] = max(0, commit_days.get(day, 0) - 1)
    return dict(commit_days=commit_days,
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
    commit_days = {k: max(0, v - random.randint(0, 3)) for k, v in days.items()}
    return dict(commit_days=commit_days, year_total=612, commits=487, prs=23, issues=9, stars=14, repos=12, days=days, today=today,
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
    return frame(400, 184, "GitHub stats", body)


def streak_card(s):
    cur, longest, total, since = streaks(s["days"], s["today"])
    since = dt.date.fromisoformat(since).strftime("%b %Y")
    # the ring fills to how close the current streak is to the longest one, drawing itself in
    r, cx, cy = 30, 200, 96
    circ = 2 * math.pi * r
    frac = 0 if cur == 0 else max(cur / max(longest, 1), .04)
    ring = (f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{TILE}" stroke-width="5"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{SAGE}" stroke-width="5" stroke-linecap="round" '
            f'transform="rotate(-90 {cx} {cy})" style="stroke-dasharray:{circ:.1f};stroke-dashoffset:{circ:.1f};'
            f'animation:draw 1.4s cubic-bezier(.2,.8,.2,1) .25s forwards"/>'
            f'<path class="flame" d="M200 56c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-5 3-7 1 2 1 3 3 4 0-3 0-6 0-8z" fill="{SAGE}"/>'
            f'<style>@keyframes draw{{to{{stroke-dashoffset:{circ * (1 - frac):.1f}}}}} '
            f'.flame{{transform-origin:200px 70px;animation:flick 1.6s ease-in-out infinite}} @keyframes flick{{50%{{transform:scale(1.15)}}}} '
            f'@media (prefers-reduced-motion: reduce){{circle{{animation:none!important;stroke-dashoffset:{circ * (1 - frac):.1f}!important}}.flame{{animation:none}}}}</style>')
    cols = [(67, f"{total:,}", "Total contributions", f"since {since}"),
            (200, str(cur), "Current streak", "days in a row"),
            (333, str(longest), "Longest streak", "days")]
    body = f'<line x1="133" y1="64" x2="133" y2="164" stroke="{LINE}"/><line x1="267" y1="64" x2="267" y2="164" stroke="{LINE}"/>' + ring
    for i, (x, big, label, sub) in enumerate(cols):
        size = ' style="font-size:24px"' if i == 1 else ""
        body += (f'<g class="in" style="animation-delay:{150 + i * 100}ms" text-anchor="middle">'
                 f'<text class="big" x="{x}" y="105"{size}>{big}</text>'
                 f'<text class="v" x="{x}" y="148" style="font-size:13px">{label}</text>'
                 f'<text class="s" x="{x}" y="166">{sub}</text></g>')
    return frame(400, 184, "Streak", body)


def mix(hexcol, k):
    """hexcol darkened toward the card background: k=1 keeps it, k=0 is the background."""
    a = [int(hexcol[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(BG[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x * k + y * (1 - k)):02X}" for x, y in zip(a, b))


# one hue per month (Jan..Dec), going round the colour wheel so neighbouring months differ
MONTH_HUES = [(200 + 30 * i) % 360 for i in range(12)]


def month_shade(month, lv):
    """Colour for a day: the month picks the hue, more contributions make it darker and richer."""
    light = {1: .80, 2: .66, 3: .52, 4: .40}[lv]
    sat = {1: .42, 2: .50, 3: .56, 4: .62}[lv]
    r, g, b = colorsys.hls_to_rgb(MONTH_HUES[month - 1] / 360, light, sat)
    return "#" + "".join(f"{round(x * 255):02X}" for x in (r, g, b))


def city_card(s, weeks=53):
    """The last year of contributions as a block of towers, one per day, rising week by week."""
    today = s["today"]
    start = today - dt.timedelta(days=today.weekday() + 1 + (weeks - 1) * 7)   # a Sunday, like GitHub's grid
    cells = []
    for w in range(weeks):
        for d in range(7):
            day = start + dt.timedelta(days=w * 7 + d)
            if day > today:
                continue
            cells.append((w, d, s["days"].get(day.isoformat(), 0), day.month))
    counts = sorted(t[2] for t in cells if t[2] > 0)
    def level(c):
        if c == 0 or not counts:
            return 0
        q = [counts[int(len(counts) * f)] for f in (.25, .5, .75)]
        return 1 + sum(c > x for x in q)
    shades = ["#24282A", "#33453A", "#4E7058", "#78A383", "#A3C9A8"]
    W, H = 804, 300
    ux, uy, vx, vy, g = 13.0, 1.1, -7.4, 6.4, .84            # week step, day step, block size within a cell
    ox, oy = 86, 176
    body = ""
    for d in range(7):
        for w, dd, c, mo in [t for t in cells if t[1] == d]:
            lv = level(c)
            h = 3 + lv * 15
            x0, y0 = ox + w * ux + d * vx, oy + w * uy + d * vy
            U = (ux * g, uy * g); V = (vx * g, vy * g)
            def P(a, b, up):
                return f"{x0 + a * U[0] + b * V[0]:.1f},{y0 + a * U[1] + b * V[1] - up:.1f}"
            top = " ".join(P(a, b, h) for a, b in ((0, 0), (1, 0), (1, 1), (0, 1)))
            front = " ".join((P(0, 1, h), P(1, 1, h), P(1, 1, 0), P(0, 1, 0)))
            side = " ".join((P(1, 0, h), P(1, 1, h), P(1, 1, 0), P(1, 0, 0)))
            col = month_shade(mo, lv) if lv else shades[0]
            body += (f'<g class="tw" style="animation-delay:{.2 + w * .025:.3f}s;transform-origin:{x0:.1f}px {y0 + V[1]:.1f}px">'
                     f'<polygon points="{front}" fill="{mix(col, .78)}"/><polygon points="{side}" fill="{mix(col, .6)}"/>'
                     f'<polygon points="{top}" fill="{col}"/></g>')
    legend = "".join(f'<rect x="{680 + i * 16}" y="27" width="11" height="11" rx="2" fill="{month_shade(today.month, i) if i else shades[0]}"/>' for i in range(5))
    # month names under the first week of each month, in that month's colour
    labels, seen = "", set()
    for w, d, c, mo in cells:
        if d == 6 and mo not in seen and w < weeks - 1:
            seen.add(mo)
            lx, ly = ox + w * ux + 7 * vx + 4, oy + w * uy + 7 * vy + 14
            labels += (f'<text class="s" x="{lx:.1f}" y="{ly:.1f}" style="font-size:11px;fill:{month_shade(mo, 2)}">'
                       f'{dt.date(2000, mo, 1):%b}</text>')
    year_total = sum(t[2] for t in cells)
    style = ('<style>.tw{transform:scaleY(0);animation:rise .9s cubic-bezier(.2,.8,.2,1) forwards} '
             '@keyframes rise{to{transform:scaleY(1)}} '
             '@media (prefers-reduced-motion: reduce){.tw{animation:none;transform:none}}</style>')
    body = (style + f'<text class="s" x="24" y="58">each tower is one day, coloured by month; taller and darker means more contributions</text>'
            f'<g>{body}</g>{labels}'
            f'<text class="s" x="676" y="36" text-anchor="end">less</text>{legend}<text class="s" x="{684 + 5 * 16}" y="36">more</text>')
    return frame(W, H, f"{year_total:,} contributions in the last year", body)


def commits_card(s, n=30):
    """Commits on each of the last n days as bars that grow in, left to right."""
    today = s["today"]
    days = [today - dt.timedelta(days=n - 1 - i) for i in range(n)]
    vals = [s["commit_days"].get(d.isoformat(), 0) for d in days]
    top = max(vals) or 1
    step = 4 if top <= 12 else 5 if top <= 25 else 10
    ymax = -(-top // step) * step
    W, H, x0, x1, base, ch = 804, 258, 52, 780, 210, 136
    slot = (x1 - x0) / n
    bw = slot * .68
    body = (f'<style>.b{{transform-box:fill-box;transform-origin:bottom;transform:scaleY(0);animation:up .7s cubic-bezier(.2,.8,.2,1) forwards}} '
            f'@keyframes up{{to{{transform:scaleY(1)}}}} '
            f'@media (prefers-reduced-motion: reduce){{.b{{animation:none;transform:none}}}}</style>'
            f'<text class="s" x="{x1}" y="36" text-anchor="end">{sum(vals):,} commits in the last {n} days</text>')
    for v in range(0, ymax + 1, step):          # gridlines with their values
        y = base - v / ymax * ch
        body += (f'<line x1="{x0}" x2="{x1}" y1="{y:.1f}" y2="{y:.1f}" stroke="{LINE}" stroke-dasharray="{"" if v == 0 else "2 4"}"/>'
                 f'<text class="s" x="{x0 - 10}" y="{y + 4:.1f}" text-anchor="end">{v}</text>')
    peak = vals.index(top) if max(vals) else -1
    for i, (d, v) in enumerate(zip(days, vals)):
        x = x0 + i * slot + (slot - bw) / 2
        delay = .15 + i * .035
        tip = f'<title>{d:%a %d %b}: {v} commit{"" if v == 1 else "s"}</title>'
        if v:
            h = max(v / ymax * ch, 3)
            col = mix(SAGE, .45 + .55 * v / top)
            body += (f'<rect class="b" x="{x:.1f}" y="{base - h:.1f}" width="{bw:.1f}" height="{h:.1f}" rx="3" fill="{col}" '
                     f'style="animation-delay:{delay:.2f}s">{tip}</rect>')
        else:
            body += f'<rect x="{x:.1f}" y="{base - 2}" width="{bw:.1f}" height="2" rx="1" fill="{TILE}">{tip}</rect>'
        if i == peak:
            body += (f'<text class="in v" x="{x + bw / 2:.1f}" y="{base - v / ymax * ch - 8:.1f}" text-anchor="middle" '
                     f'style="font-size:12px;fill:{SAGE};animation-delay:{delay + .6:.2f}s">{v}</text>')
        if i % 5 == (n - 1) % 5:                 # a date under every 5th bar, ending on today
            label = "Today" if d == today else f"{d:%d %b}".lstrip("0")
            body += f'<text class="s" x="{x + bw / 2:.1f}" y="{base + 22}" text-anchor="middle">{label}</text>'
    return frame(W, H, "Commits per day", body)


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


PINS = ["nova-ai", "Portfolio"]
# private repos can't be read by the workflow, so their cards are written out here
STATIC = {"Portfolio": dict(name="Portfolio", lang="TypeScript", site="portfolio-psi-gold-21.vercel.app",
                            desc="My personal site, built with Next.js and TypeScript, showing my projects, certificates and resume.")}
# used only while a repo has no description set on GitHub
FALLBACK = {"nova-ai": "AI chatbot interface, with a live demo you can try in the browser.",
            "What2Eat": "Web app that helps you decide what to eat, built with React and TypeScript.",
            "ParkVault": "Parking fee system in 32-bit x86 assembly, with billing, input checks and file reports."}


def rest(path):
    req = urllib.request.Request(f"https://api.github.com/{path}", headers={
        "Authorization": f"bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def fetch_pins(login):
    out = []
    for name in PINS:
        if name in STATIC:
            out.append(STATIC[name])
            continue
        r = rest(f"repos/{login}/{name}")
        langs = rest(f"repos/{login}/{name}/languages")
        out.append(dict(name=r["name"], desc=r["description"] or FALLBACK.get(name, ""), lang=next(iter(langs), ""),
                        stars=r["stargazers_count"], forks=r["forks_count"]))
    return out


def sample_pins():
    return [dict(name="nova-ai", desc=FALLBACK["nova-ai"], lang="JavaScript", stars=0, forks=0), STATIC["Portfolio"]]


LANG_COLORS = {"Assembly": "#6E4C13", "TypeScript": "#3178c6", "JavaScript": "#f1e05a", "Python": "#3572A5", "Java": "#b07219",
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
    if r.get("site"):  # a live website instead of a star count
        meta += (f'<circle cx="{x + 6}" cy="131" r="5.5" fill="none" stroke="{MUTED}" stroke-width="1.1"/>'
                 f'<path d="M{x + .5} 131h11M{x + 6} 125.5c-2.5 3-2.5 8 0 11M{x + 6} 125.5c2.5 3 2.5 8 0 11" fill="none" stroke="{MUTED}" stroke-width="1"/>'
                 f'<text class="s" x="{x + 17}" y="136">{escape(r["site"])}</text>')
    else:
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
    cards = [("stats", stats_card(s)), ("streak", streak_card(s)), ("languages", langs_card(s)), ("contributions-3d", city_card(s)), ("commits", commits_card(s))]
    cards += [(f"repo-{r['name'].lower()}", repo_card(r)) for r in pins]
    for name, svg in cards:
        with open(os.path.join(out, f"{name}.svg"), "w", encoding="utf-8") as f:
            f.write(svg)
    print("cards written to", out)


if __name__ == "__main__":
    main()
