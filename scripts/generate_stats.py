#!/usr/bin/env python3
"""Genera las tarjetas SVG de estadísticas del perfil (solo librería estándar).

Uso: GITHUB_TOKEN=... python3 scripts/generate_stats.py <usuario> <carpeta_salida>

Si la API falla, el script termina con error y no se publica nada, así que el
perfil conserva las últimas tarjetas correctas.
"""
import datetime as dt
import json
import os
import sys
import urllib.request
from html import escape
from pathlib import Path

BG, BORDER, TRACK = "#0D1117", "#30363D", "#21262D"
TITLE, TEXT, MUTED = "#58A6FF", "#E6EDF3", "#8B949E"
FONT = "'Segoe UI', Ubuntu, 'Noto Sans', Helvetica, Arial, sans-serif"
MESES = ["ene", "feb", "mar", "abr", "may", "jun",
         "jul", "ago", "sep", "oct", "nov", "dic"]
MAX_LANGS = 8

PROFILE_QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection { contributionYears }
    repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false) {
      totalCount
      nodes {
        languages(first: 20, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}"""

YEAR_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar { weeks { contributionDays { date contributionCount } } }
    }
  }
}"""


def graphql(query, **variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={
            "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
            "Content-Type": "application/json",
            "User-Agent": "profile-stats",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    if payload.get("errors"):
        raise RuntimeError(payload["errors"])
    return payload["data"]["user"]


def fetch(login):
    """Devuelve (días {fecha: contribuciones}, lenguajes por repo, nº de repos)."""
    user = graphql(PROFILE_QUERY, login=login)
    days = {}
    for year in user["contributionsCollection"]["contributionYears"]:
        data = graphql(YEAR_QUERY, login=login,
                       **{"from": f"{year}-01-01T00:00:00Z", "to": f"{year}-12-31T23:59:59Z"})
        for week in data["contributionsCollection"]["contributionCalendar"]["weeks"]:
            for day in week["contributionDays"]:
                days[dt.date.fromisoformat(day["date"])] = day["contributionCount"]
    repos = [
        [(e["node"]["name"], e["node"]["color"], e["size"]) for e in repo["languages"]["edges"]]
        for repo in user["repositories"]["nodes"]
    ]
    return days, repos, user["repositories"]["totalCount"]


def longest_streak(days):
    best = run = 0
    previous = None
    for day in sorted(d for d, count in days.items() if count):
        run = run + 1 if previous and (day - previous).days == 1 else 1
        best, previous = max(best, run), day
    return best


def language_share(repos):
    """Promedio por repo: un repo con mucho código generado no tapa al resto."""
    share, colors = {}, {}
    used = [repo for repo in repos if repo]
    for repo in used:
        total = sum(size for _, _, size in repo)
        for name, color, size in repo:
            share[name] = share.get(name, 0) + 100 * size / total / len(used)
            colors[name] = color or MUTED
    ranked = sorted(share.items(), key=lambda item: -item[1])
    top = [(name, pct, colors[name]) for name, pct in ranked[:MAX_LANGS]]
    rest = sum(pct for _, pct in ranked[MAX_LANGS:])
    if rest >= 0.1:
        top[-1:] = [("Otros", rest + top[-1][1], MUTED)]
    return top


def plural(n, one, many):
    return f"{n} {one if n == 1 else many}"


def card(width, height, title, body):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}" font-family="{FONT}">
<title>{escape(title)}</title>
<rect x=".5" y=".5" width="{width - 1}" height="{height - 1}" rx="8" fill="{BG}" stroke="{BORDER}"/>
<text x="24" y="36" fill="{TITLE}" font-size="17" font-weight="600">{escape(title)}</text>
{body}
</svg>
"""


def stats_card(days, repo_count, today):
    year_ago = today - dt.timedelta(days=365)
    rows = [
        ("Contribuciones totales", sum(days.values())),
        ("En el último año", sum(c for d, c in days.items() if year_ago < d <= today)),
        ("Días activos", sum(1 for c in days.values() if c)),
        ("Racha más larga", plural(longest_streak(days), "día", "días")),
        ("Repositorios públicos", repo_count),
    ]
    body = []
    for i, (label, value) in enumerate(rows):
        y = 70 + i * 28
        body.append(f'<text x="24" y="{y}" fill="{MUTED}" font-size="14">{label}</text>'
                    f'<text x="336" y="{y}" fill="{TEXT}" font-size="15" font-weight="700" text-anchor="end">{value}</text>')
    return card(360, 206, "Actividad en GitHub", "\n".join(body))


def langs_card(langs):
    width, inner = 420, 372
    x, bar = 24.0, []
    total = sum(pct for _, pct, _ in langs) or 1
    for _, pct, color in langs:
        w = inner * pct / total
        bar.append(f'<rect x="{x:.2f}" y="54" width="{w:.2f}" height="10" fill="{color}"/>')
        x += w
    legend = []
    for i, (name, pct, color) in enumerate(langs):
        lx, ly = 24 + (i % 2) * 196, 92 + (i // 2) * 25
        legend.append(f'<circle cx="{lx + 5}" cy="{ly - 4}" r="5" fill="{color}"/>'
                      f'<text x="{lx + 18}" y="{ly}" fill="{TEXT}" font-size="13">{escape(name)}'
                      f'<tspan fill="{MUTED}" dx="6">{pct:.1f}%</tspan></text>')
    body = (f'<clipPath id="bar"><rect x="24" y="54" width="{inner}" height="10" rx="5"/></clipPath>\n'
            f'<g clip-path="url(#bar)">{"".join(bar)}</g>\n' + "\n".join(legend))
    return card(width, 195, "Lenguajes (promedio por repositorio)", body)


def activity_card(days, today):
    # 53 semanas, de domingo a sábado, terminando en la semana actual.
    last_sunday = today - dt.timedelta(days=(today.weekday() + 1) % 7)
    weeks = [last_sunday - dt.timedelta(weeks=n) for n in range(52, -1, -1)]
    totals = [sum(days.get(w + dt.timedelta(days=i), 0) for i in range(7)) for w in weeks]
    peak = max(totals) or 1
    left, base, height, step = 24, 188, 116, 852 / 53
    body = [f'<text x="876" y="36" fill="{MUTED}" font-size="13" text-anchor="end">'
            f'Mejor semana: {plural(max(totals), "contribución", "contribuciones")}</text>']
    month, last_label = weeks[0].month, -99.0
    for i, (week, total) in enumerate(zip(weeks, totals)):
        x = left + i * step
        h = max(height * total / peak, 6) if total else 3
        body.append(f'<rect x="{x:.1f}" y="{base - h:.1f}" width="{step - 4:.1f}" height="{h:.1f}" rx="2" '
                    f'fill="{TITLE if total else TRACK}"/>')
        if week.month != month:
            month = week.month
            if x - last_label > 30:
                body.append(f'<text x="{x:.1f}" y="210" fill="{MUTED}" font-size="12">{MESES[month - 1]}</text>')
                last_label = x
    return card(900, 226, "Contribuciones por semana (último año)", "\n".join(body))


def main():
    login, out = sys.argv[1], Path(sys.argv[2])
    today = dt.datetime.now(dt.timezone.utc).date()
    days, repos, repo_count = fetch(login)
    cards = {
        "stats.svg": stats_card(days, repo_count, today),
        "langs.svg": langs_card(language_share(repos)),
        "activity.svg": activity_card(days, today),
    }
    out.mkdir(parents=True, exist_ok=True)
    for name, svg in cards.items():
        (out / name).write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    main()
