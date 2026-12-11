#!/usr/bin/env python3
"""Build data/history.json: PDC knockout results 2023-2026 from Wikipedia.

Every TV major, the Players Championship Finals, the UK Open and each
European Tour event, read from the bracket templates on their Wikipedia
pages. Group stages (Grand Slam, Premier League) are tables rather than
brackets and are left out.

Run once, then again whenever you want to top the history up. Set DG_CACHE
to a folder to keep page copies between runs (Wikipedia rate-limits).
"""

import json
import os
import re
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from wiki import fetch_wikitext, find_templates, parse_bracket, parse_format, strip_markup  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "data", "history.json")

YEARS = (2023, 2024, 2025, 2026)
MAJORS = [
    "{y} PDC World Darts Championship", "{y} Masters (darts)", "{y} UK Open",
    "{y} World Matchplay", "{y} World Grand Prix (darts)", "{y} Grand Slam of Darts",
    "{y} European Championship (darts)", "{y} Players Championship Finals",
    "{y} World Series of Darts Finals", "{y} World Masters (darts)",
    "{y} Premier League Darts",
]
EURO_TOUR = ("{y} PDC European Tour", "{y} PDC Pro Tour")
# The World Championship we are predicting is never part of the history.
EXCLUDE = {"2027 PDC World Darts Championship"}

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}


def event_date(text, title):
    """Start date from the infobox 'dates' line, else 1 Jan of the title year."""
    year = int(re.match(r"(\d{4})", title).group(1))
    m = re.search(r"^\s*\|\s*(?:dates?|date)\s*=(.*)$", text, flags=re.M | re.I)
    line = strip_markup(m.group(1)) if m else ""
    # "11 December 2025 – 3 January 2026", "15–24 November 2024", "June 1-3, 2024"
    d = re.search(r"(\d{1,2})\s*(?:[–\-]\s*\d{1,2}\s*)?([A-Za-z]+)\s*(\d{4})?", line)
    if d and d.group(2).lower() in MONTHS:
        y = int(d.group(3)) if d.group(3) else year
        return date(y, MONTHS[d.group(2).lower()], int(d.group(1)))
    d = re.search(r"([A-Za-z]+)\s+(\d{1,2})", line)
    if d and d.group(1).lower() in MONTHS:
        return date(year, MONTHS[d.group(1).lower()], int(d.group(2)))
    # World Championship titled by the January it ends in.
    if "World Darts Championship" in title:
        return date(year - 1, 12, 15)
    return date(year, 6, 1)


def euro_tour_events(y):
    text = ""
    for t in EURO_TOUR:
        _, tx = fetch_wikitext(t.format(y=y))
        text += tx or ""
    if not text:
        return []
    links = re.findall(r"\[\[(%d [^\]|#]+?)(?:\|[^\]]*)?\]\]" % y, text)
    seen, out = set(), []
    for t in links:
        t = t.strip()
        low = t.lower()
        if t in seen or "european tour" in low or "order of merit" in low or "wdf" in low or "bdo" in low or "women" in low or "youth" in low:
            continue
        if any(w in low for w in ("players championship finals", "world championship", "uk open",
                                  "premier league", "world matchplay", "grand slam", "world cup")):
            continue
        if any(w in low for w in ("darts", "trophy", "open", "grand prix", "masters", "championship", "classic", "festival")):
            seen.add(t)
            out.append(t)
    return out


def round_order(header, rd):
    """Ordinal for a round, so a separate finals bracket (whose rounds are
    numbered 1-3 again) sorts after the last section round, not among R1."""
    h = strip_markup(header).lower()
    if "quarter" in h:
        return 90
    if "semi" in h:
        return 91
    if re.search(r"\bfinal\b", h):
        return 92
    return rd


def results_from_page(title, text):
    start = event_date(text, title)
    out, seen = [], set()
    for _, body in find_templates(text):
        b = parse_bracket(body)
        fmts = {rd: parse_format(h) for rd, h in b["rounds"].items()}
        if not any(fmts.values()):
            continue
        max_rd = max(b["rounds"]) if b["rounds"] else 1
        for m in b["matches"]:
            a, c = m["a"], m["b"]
            if not (a.get("name") and c.get("name")):
                continue
            sa, sb = a.get("score"), c.get("score")
            if sa is None or sb is None or sa == sb:
                continue
            f = fmts.get(m["rd"])
            if not f:
                continue
            need = f["bestOf"] // 2 + 1
            # Retirements and walkovers ("w/o") show up as short scores; skip.
            if max(sa, sb) < need and f["unit"] == "sets":
                continue
            key = (frozenset((a["name"], c["name"])), frozenset(((a["name"], sa), (c["name"], sb))))
            if key in seen:  # finals bracket repeating a section's last round
                continue
            seen.add(key)
            out.append({
                "ev": title, "date": start.isoformat(), "rd": round_order(b["rounds"].get(m["rd"], ""), m["rd"]), "rdOf": max_rd,
                "a": a["name"], "b": c["name"], "s": [sa, sb],
                "bo": f["bestOf"], "u": f["unit"],
                **({"avg": [a.get("avg"), c.get("avg")]} if a.get("avg") or c.get("avg") else {}),
            })
    return out


def main():
    titles = []
    for y in YEARS:
        titles += [t.format(y=y) for t in MAJORS]
        titles += euro_tour_events(y)
    seen, rows, log = set(), [], []
    for t in titles:
        if t in EXCLUDE:
            continue
        rt, text = fetch_wikitext(t)
        if not text or rt in seen or rt in EXCLUDE:
            log.append(f"  -- {t}")
            continue
        seen.add(rt)
        r = results_from_page(rt, text)
        log.append(f"{len(r):4d} {rt}")
        rows += r
        print(log[-1], flush=True)
    rows.sort(key=lambda r: (r["date"], r["ev"], r["rd"]))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({"source": "Wikipedia event pages (bracket templates)", "events": len(seen),
               "matches": rows}, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print(f"{len(rows)} matches from {len(seen)} events -> {OUT}")


if __name__ == "__main__":
    main()
