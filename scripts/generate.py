#!/usr/bin/env python3
"""Génère la carte d'embarquement du profil GitHub de saifgsm.

Le code-barres est construit à partir des contributions GitHub des
DAYS derniers jours : une barre par jour, plus épaisse quand il y a eu
plus de contributions ce jour-là.

Sources de données (dans cet ordre) :
  1. API GraphQL GitHub, si GH_PAT ou GITHUB_TOKEN est défini
     (c'est le cas dans la GitHub Action) ;
  2. sinon, le fichier data/contributions.json déjà présent.
"""
import datetime as dt
import html
import json
import os
import urllib.request
from pathlib import Path

USER = "saifgsm"
DAYS = 120
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "contributions.json"
OUT = ROOT / "boarding-pass.svg"

RED = "#ec1839"
INK = "#1b1b20"
MUTED = "#6b6b76"
PAPER = "#ffffff"
STUB = "#f6f6f8"


# ---------------------------------------------------------------- données
def fetch_from_github(token: str) -> dict:
    query = """
    query($login: String!) {
      user(login: $login) {
        repositories(ownerAffiliations: OWNER, privacy: PUBLIC) { totalCount }
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount } }
          }
        }
      }
    }"""
    body = json.dumps({"query": query, "variables": {"login": USER}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
    user = payload["data"]["user"]
    cal = user["contributionsCollection"]["contributionCalendar"]
    days = {d["date"]: d["contributionCount"] for w in cal["weeks"] for d in w["contributionDays"]}
    return {
        "source": "github",
        "repos": user["repositories"]["totalCount"],
        "total_year": cal["totalContributions"],
        "days": days,
    }


def load_data() -> dict:
    token = os.environ.get("GH_PAT") or os.environ.get("GITHUB_TOKEN")
    if token:
        try:
            data = fetch_from_github(token)
            DATA.parent.mkdir(exist_ok=True)
            DATA.write_text(json.dumps(data, indent=1, sort_keys=True))
            return data
        except Exception as exc:  # l'Action ne doit pas casser le billet
            print(f"API GitHub indisponible ({exc}), utilisation du fichier local")
    return json.loads(DATA.read_text())


# ---------------------------------------------------------------- calculs
def window(days: dict, today: dt.date) -> list[tuple[dt.date, int]]:
    start = today - dt.timedelta(days=DAYS - 1)
    return [(start + dt.timedelta(days=i), int(days.get((start + dt.timedelta(days=i)).isoformat(), 0)))
            for i in range(DAYS)]


def streak(days: dict, today: dt.date) -> int:
    """Nombre de jours consécutifs avec au moins une contribution (hier inclus si rien aujourd'hui)."""
    d = today if days.get(today.isoformat(), 0) else today - dt.timedelta(days=1)
    n = 0
    while days.get(d.isoformat(), 0) > 0:
        n += 1
        d -= dt.timedelta(days=1)
    return n


MONTHS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def fr_date(d: dt.date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


# ---------------------------------------------------------------- dessin
def barcode(series, x0, y0, width, height) -> str:
    peak = max([c for _, c in series] + [1])
    widths = [1.2 if c == 0 else 2.2 + 4.3 * (c / peak) ** 0.6 for _, c in series]
    gap = 1.6
    scale = width / (sum(widths) + gap * (len(widths) - 1))
    parts, x = [], x0
    for i, ((day, count), w) in enumerate(zip(series, widths)):
        w *= scale
        h = height if count else height * 0.82
        fill = INK if count else "#c9c9d2"
        delay = 0.004 * i
        parts.append(
            f'<rect class="bar" style="animation-delay:{delay:.3f}s" x="{x:.2f}" y="{y0 + height - h:.2f}" '
            f'width="{w:.2f}" height="{h:.2f}" fill="{fill}"><title>{day.isoformat()} : {count} contribution(s)</title></rect>'
        )
        x += w + gap * scale
    return "\n    ".join(parts)


def text(x, y, s, size=12, weight=400, fill=INK, anchor="start", family="sans", spacing=0, extra=""):
    fam = ("ui-monospace,SFMono-Regular,Menlo,Consolas,monospace" if family == "mono"
           else "'Segoe UI',Helvetica,Arial,sans-serif")
    ls = f' letter-spacing="{spacing}"' if spacing else ""
    return (f'<text x="{x}" y="{y}" font-family="{fam}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}"{ls}{extra}>{html.escape(s)}</text>')


def field(x, y, label, value, size=17):
    return text(x, y, label, 10, 600, MUTED, spacing=1.2) + "\n  " + text(x, y + 21, value, size, 700)


def plane(cx, cy, scale=1.0, fill=RED):
    # avion stylisé vu de dessus, nez vers la droite
    p = ("M-14 -1.6 L-3 -1.6 L-9 -12 L-5.5 -12 L4 -1.6 L11 -1.6 C14 -1.6 15 0 15 0 "
         "C15 0 14 1.6 11 1.6 L4 1.6 L-5.5 12 L-9 12 L-3 1.6 L-14 1.6 L-16 5 L-18.5 5 L-17 0 L-18.5 -5 L-16 -5 Z")
    return f'<path d="{p}" fill="{fill}" transform="translate({cx} {cy}) scale({scale})"/>'


def render(data: dict, today: dt.date) -> str:
    series = window(data["days"], today)
    in_window = sum(c for _, c in series)
    active = sum(1 for _, c in series if c)
    cur = streak(data["days"], today)
    total_year = data.get("total_year") or sum(data["days"].values())
    repos = data.get("repos", "—")

    W, H = 900, 330
    SPLIT = 640  # début du talon détachable
    out = [f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img"
  aria-label="Carte d'embarquement de Sifeddine Gouasmia, développeur web full-stack, vol Alger – Paris, embarquement en alternance en septembre 2027">
<style>
  .bar {{ transform-box: fill-box; transform-origin: bottom; animation: grow .6s ease-out both; }}
  @keyframes grow {{ from {{ transform: scaleY(0); }} to {{ transform: scaleY(1); }} }}
  .fly {{ animation: fly 6s ease-in-out infinite; }}
  @keyframes fly {{ 0% {{ transform: translateX(-34px); opacity: 0; }} 15% {{ opacity: 1; }}
                   85% {{ opacity: 1; }} 100% {{ transform: translateX(34px); opacity: 0; }} }}
  .blink {{ animation: blink 1.6s steps(2, start) infinite; }}
  @keyframes blink {{ to {{ visibility: hidden; }} }}
  @media (prefers-reduced-motion: reduce) {{ .bar, .fly, .blink {{ animation: none; }} }}
</style>
<defs>
  <clipPath id="ticket"><path d="M16 2 H{W-16} a14 14 0 0 1 14 14 V{H-16} a14 14 0 0 1 -14 14 H16 a14 14 0 0 1 -14 -14 V16 a14 14 0 0 1 14 -14 Z"/></clipPath>
  <filter id="shadow" x="-5%" y="-5%" width="110%" height="120%"><feDropShadow dx="0" dy="3" stdDeviation="4" flood-opacity=".18"/></filter>
</defs>
<g filter="url(#shadow)">
<g clip-path="url(#ticket)">
  <rect width="{W}" height="{H}" fill="{PAPER}"/>
  <rect x="{SPLIT}" width="{W-SPLIT}" height="{H}" fill="{STUB}"/>
  <rect width="{W}" height="54" fill="{RED}"/>
</g>
</g>
<!-- encoches + pointillés du talon -->
<line x1="{SPLIT}" y1="62" x2="{SPLIT}" y2="{H-10}" stroke="#c9c9d2" stroke-width="2" stroke-dasharray="6 6"/>
''']
    # bandeau
    out.append(text(28, 35, "FULL-STACK AIRWAYS", 18, 800, "#fff", spacing=2.5))
    out.append(text(SPLIT - 24, 35, "CARTE D’EMBARQUEMENT", 12, 700, "#fff", "end", spacing=2))
    out.append(text(SPLIT + 24, 35, "TALON", 12, 700, "#fff", spacing=2))
    out.append(text(W - 26, 35, "FS2027", 14, 800, "#fff", "end", "mono", 1))

    # passager
    out.append(field(28, 86, "PASSAGER", "GOUASMIA SIFEDDINE", 20))
    out.append(field(372, 86, "CLASSE", "FULL-STACK", 16))
    out.append(field(498, 86, "SIÈGE", "ALTERNANCE", 16))

    # trajet
    out.append(text(28, 162, "ALG", 44, 800, INK, family="sans", spacing=1))
    out.append(text(30, 182, "Alger · USTHB", 11, 500, MUTED))
    out.append(f'<line x1="140" y1="148" x2="290" y2="148" stroke="#d6d6de" stroke-width="2" stroke-dasharray="3 6"/>')
    out.append(f'<g class="fly">{plane(215, 148, 1.05)}</g>')
    out.append(text(304, 162, "CDG", 44, 800, INK, spacing=1))
    out.append(text(306, 182, "Paris · HETIC", 11, 500, MUTED))

    out.append(field(430, 140, "EMBARQUEMENT", "SEPT. 2027", 16))
    out.append(text(430, 196, "STATUT", 10, 600, MUTED, spacing=1.2))
    out.append(f'<circle class="blink" cx="436" cy="211" r="4.5" fill="#1fbf5f"/>')
    out.append(text(447, 216, "À l’écoute", 14, 700))

    # bagages
    out.append(text(28, 222, "BAGAGES", 10, 600, MUTED, spacing=1.2))
    out.append(text(28, 241, "React · TypeScript · Node.js · Express · Django · FastAPI · PostgreSQL · Docker", 12.5, 600))

    # code-barres
    out.append("<g>\n    " + barcode(series, 28, 256, 584, 44) + "\n  </g>")
    out.append(text(28, 318, f"Code-barres : mes contributions GitHub, un trait par jour sur {DAYS} jours", 9.5, 500, MUTED))

    # talon
    sx = SPLIT + 24
    out.append(field(sx, 86, "PASSAGER", "GOUASMIA S.", 15))
    out.append(text(sx, 156, "ALG", 26, 800))
    out.append(plane(sx + 88, 147, 0.7))
    out.append(text(sx + 112, 156, "CDG", 26, 800))
    out.append(text(sx, 196, "CONTRIB. (1 AN)", 9.5, 600, MUTED, spacing=1))
    out.append(text(sx, 216, f"{total_year}", 17, 800, RED))
    out.append(text(sx + 140, 196, "DÉPÔTS", 9.5, 600, MUTED, spacing=1))
    out.append(text(sx + 140, 216, f"{repos}", 17, 800))
    out.append(text(sx, 246, f"JOURS ACTIFS ({DAYS} J)", 9.5, 600, MUTED, spacing=1))
    out.append(text(sx, 266, f"{active}", 17, 800))
    out.append(text(sx + 140, 246, "SÉRIE", 9.5, 600, MUTED, spacing=1))
    out.append(text(sx + 140, 266, f"{cur} j", 17, 800))
    out.append(text(sx, 304, f"Mis à jour le {fr_date(today)}", 9.5, 500, MUTED))
    out.append(text(sx, 318, "github.com/saifgsm", 9.5, 700, INK, family="mono"))

    out.append("</svg>\n")
    return "\n  ".join(x for x in out if x)


def main():
    data = load_data()
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=1))).date()
    OUT.write_text(render(data, today), encoding="utf-8")
    print(f"{OUT.name} généré ({data.get('source')}, {len(data['days'])} jours de données)")


if __name__ == "__main__":
    main()
