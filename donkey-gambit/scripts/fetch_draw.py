#!/usr/bin/env python3
"""Snapshot the 2027 PDC World Championship draw, schedule and results.

Source is the Wikipedia article, read through the MediaWiki API. The page
draws the 128-player draw as eight 16-player section brackets plus an
8-player finals bracket, and lists every session (date, start time, match
order, set scores) in the Schedule tables. We join the two on the pair of
player names.

Output: donkey-gambit/data/wc-2027.json. Keyed on names, scores and status
only (no fetch timestamp inside the matches), so the workflow commits only
when something real changes.

If Wikipedia's markup shifts and this breaks, the JSON can be edited by hand;
the page doesn't care where it came from.
"""

import json
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from wiki import (fetch_wikitext, find_templates, norm_name, parse_bracket,  # noqa: E402
                  parse_format, strip_markup)

TITLE = "2027 PDC World Darts Championship"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "data", "wc-2027.json")

ROUNDS = [
    {"n": 1, "key": "R1", "name": "First round", "bestOf": 5},
    {"n": 2, "key": "R2", "name": "Second round", "bestOf": 5},
    {"n": 3, "key": "R3", "name": "Third round", "bestOf": 7},
    {"n": 4, "key": "R4", "name": "Fourth round", "bestOf": 7},
    {"n": 5, "key": "QF", "name": "Quarter-finals", "bestOf": 9},
    {"n": 6, "key": "SF", "name": "Semi-finals", "bestOf": 11},
    {"n": 7, "key": "F", "name": "Final", "bestOf": 13},
]
PER_ROUND = {1: 64, 2: 32, 3: 16, 4: 8, 5: 4, 6: 2, 7: 1}
ROUND_TOKENS = {"1": 1, "2": 2, "3": 3, "4": 4, "qf": 5, "sf": 6, "f": 7}


# Show one spelling for a player Wikipedia names two ways (see wiki.ALIASES).
DISPLAY = {"Robert Owen": "Rob Owen"}


def player(slot):
    if not slot or not slot.get("name"):
        return None
    p = {"name": DISPLAY.get(slot["name"], slot["name"])}
    seed = (slot.get("seed") or "").strip()
    if seed and seed not in ("&nbsp;",):
        p["seed"] = seed
    if slot.get("flag"):
        p["flag"] = slot["flag"]
    return p


def parse_draw(text):
    """Return {(round, global_slot): match} from the section + finals brackets."""
    sections, finals = [], None
    for start, body in find_templates(text):
        b = parse_bracket(body)
        if not b["matches"]:
            continue
        rd_names = " ".join(b["rounds"].values()).lower()
        if "quarter" in rd_names and "final" in rd_names and "first round" not in rd_names:
            finals = b
        elif "first round" in rd_names:
            sections.append(b)
    # 18 Dec 2026: an edit pasted sections 2-8 in twice. Group copies by their
    # first-round pairings and keep the copy with the most scores filled in.
    def r1key(b):
        return tuple(sorted(f'{(x.get("a") or {}).get("name")}|{(x.get("b") or {}).get("name")}'
                            for x in b["matches"] if x["rd"] == 1))

    def filled(b):
        return sum((x.get(s) or {}).get("score") is not None for x in b["matches"] for s in ("a", "b"))
    best, order = {}, []
    for b in sections:
        k = r1key(b)
        if k not in best:
            order.append(k); best[k] = b
        elif filled(b) > filled(best[k]):
            best[k] = b
    sections = [best[k] for k in order]
    if len(sections) != 8:
        raise SystemExit(f"expected 8 section brackets, found {len(sections)}")

    out = {}

    def put(rnd, gslot, m):
        a, b = m["a"], m["b"]
        out[(rnd, gslot)] = {
            "round": rnd, "slot": gslot,
            "a": player(a), "b": player(b),
            "score": [a.get("score"), b.get("score")]
            if a.get("score") is not None or b.get("score") is not None else None,
            "avg": [a.get("avg"), b.get("avg")]
            if a.get("avg") or b.get("avg") else None,
        }

    for si, sec in enumerate(sections):
        per = {1: 8, 2: 4, 3: 2, 4: 1}
        for m in sec["matches"]:
            if m["rd"] in per:
                put(m["rd"], si * per[m["rd"]] + m["slot"], m)
    if finals:
        for m in finals["matches"]:
            if 1 <= m["rd"] <= 3:
                put(m["rd"] + 4, m["slot"], m)
    return out


def winner(m):
    if not m or not m.get("score") or None in m["score"]:
        return None
    need = (next(r["bestOf"] for r in ROUNDS if r["n"] == m["round"]) + 1) // 2
    a, b = m["score"]
    if a >= need:
        return m["a"]
    if b >= need:
        return m["b"]
    return None


def fill_forward(draw):
    """Fill empty later-round slots from feeder winners, and every gap with a stub."""
    for rnd in range(1, 8):
        for k in range(1, PER_ROUND[rnd] + 1):
            m = draw.setdefault((rnd, k), {"round": rnd, "slot": k, "a": None, "b": None,
                                           "score": None, "avg": None})
            if rnd > 1:
                fa, fb = draw.get((rnd - 1, 2 * k - 1)), draw.get((rnd - 1, 2 * k))
                if not m["a"]:
                    w = winner(fa)
                    m["a"] = dict(w) if w else None
                if not m["b"]:
                    w = winner(fb)
                    m["b"] = dict(w) if w else None
    return draw


DAY_RE = re.compile(r"\{\{hidden begin\|[^}]*?title=\s*([A-Za-z]+,\s*\d{1,2}\s+[A-Za-z]+\s+\d{4})")
SESSION_RE = re.compile(r"(Afternoon|Evening|Morning)\s+session\s*\((\d{1,2}:\d{2})")


def split_cells(line):
    """Split a row on '||', but not inside {{...}}: editors slip, e.g.
    {{PDCFlag|Kim Huybrechts||avg=86.93}} (18 Dec 2026)."""
    out, depth, cur, i = [], 0, "", 0
    while i < len(line):
        two = line[i:i + 2]
        if two == "{{":
            depth += 1; cur += two; i += 2; continue
        if two == "}}":
            depth = max(0, depth - 1); cur += two; i += 2; continue
        if two == "||" and not depth:
            out.append(cur); cur = ""; i += 2; continue
        cur += line[i]; i += 1
    out.append(cur)
    return out


def parse_schedule(text):
    s = text.find("==Schedule==")
    e = text.find("==Draw==")
    if s < 0 or e < 0:
        return []
    body = text[s:e]
    rows, day, sess, tm, rnd = [], None, None, None, None
    for line in body.splitlines():
        dm = DAY_RE.search(line)
        if dm:
            day = datetime.strptime(re.sub(r"^[A-Za-z]+,\s*", "", dm.group(1)), "%d %B %Y").date().isoformat()
            continue
        sm = SESSION_RE.search(line)
        if sm:
            sess, tm = sm.group(1), sm.group(2)
            continue
        if not line.startswith("|") or "||" not in line:
            continue
        cells = [c.strip() for c in split_cells(line[1:])]
        no = strip_markup(cells[0])
        if not re.fullmatch(r"\d{1,3}", no):
            continue
        rest = cells[1:]
        if rest:
            first = rest[0]
            tok = strip_markup(first.split("|")[-1]).lower() if ("rowspan" in first or "|" in first) \
                else strip_markup(first).lower()
            if tok in ROUND_TOKENS:
                rnd = ROUND_TOKENS[tok]
                rest = rest[1:]
        if len(rest) < 3:
            continue
        p1, sc, p2 = rest[0], _cell(rest[1]), rest[2]
        sets = [_set(c) for c in rest[3:]]
        # Scores are written {{dart score|3|1}}; older edits use "3–1".
        sm2 = re.search(r"dart score\s*\|\s*(\d+)\s*\|\s*(\d+)", sc, flags=re.I) \
            or re.search(r"(\d+)\s*[–\-−]\s*(\d+)", strip_markup(sc))
        rows.append({
            "date": day, "session": sess, "time": tm, "no": int(no), "round": rnd,
            "a": _name(p1), "b": _name(p2),
            "score": [int(sm2.group(1)), int(sm2.group(2))] if sm2 else None,
            "sets": [x for x in sets if x],
        })
    return rows


ATTR_RE = re.compile(r'^\s*(?:[a-z-]+\s*=\s*"[^"]*"\s*)+\|(?!\|)')


def _cell(c):
    """Drop a leading 'style="..." |' cell attribute."""
    return ATTR_RE.sub("", c)


def _set(cell):
    """'{{dart score|3|2}}' -> '3-2'; '{{n/a}}' or blank -> ''."""
    c = _cell(cell)
    m = re.search(r"\{\{\s*dart score\s*\|\s*(\d+)\s*\|\s*(\d+)", c, flags=re.I)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    t = strip_markup(re.sub(r"\{\{.*?\}\}", "", c))
    return t if re.fullmatch(r"\d+\s*[–\-]\s*\d+", t) else ""


FLAG_NAME_RE = re.compile(r"\{\{\s*[A-Za-z ]*flag[A-Za-z ]*\|\s*([^|}=]+?)\s*[|}]", re.I)


def _name(cell):
    cell = _cell(cell)
    t = strip_markup(re.sub(r"\{\{.*?\}\}", "", cell))
    t = re.sub(r"\s*\d{2,3}\.\d{1,2}\s*$", "", t)  # trailing average
    if not re.search(r"[^\W\d_]", t):  # no letters left, e.g. a stray ' before the template (22 Dec 2026)
        # Since 15 Dec 2026 the schedule writes players as
        # {{PDCFlag|Joe Cullen|avg=96.96|b=1}}: the name is the template's first value.
        m = FLAG_NAME_RE.search(cell)
        t = strip_markup(m.group(1)) if m else ""
    return t.strip() or None


def main():
    title, text = fetch_wikitext(TITLE)
    if not text:
        raise SystemExit("page not found")
    draw = fill_forward(parse_draw(text))
    sched = parse_schedule(text)

    by_pair = {}
    for m in draw.values():
        if m["a"] and m["b"]:
            by_pair[(m["round"], frozenset((norm_name(m["a"]["name"]), norm_name(m["b"]["name"]))))] = m

    for r in sched:
        if not (r["a"] and r["b"]):
            continue
        key = (r["round"], frozenset((norm_name(r["a"]), norm_name(r["b"]))))
        m = by_pair.get(key)
        if not m:
            continue
        m["date"], m["time"], m["session"], m["no"] = r["date"], r["time"], r["session"], r["no"]
        flip = norm_name(r["a"]) != norm_name(m["a"]["name"])
        if r["score"] and not m["score"]:
            m["score"] = r["score"][::-1] if flip else r["score"]
        if r["sets"]:
            # Same way round as the bracket (22 Dec 2026: score was flipped, sets weren't).
            m["sets"] = ["-".join(re.split(r"\s*[–\-]\s*", x)[::-1]) for x in r["sets"]] if flip else r["sets"]

    # Sessions with players still TBD: keep the slot so the Today view can
    # show "Winner of ..." against the right session.
    slots = []
    for r in sched:
        if r["a"] and r["b"]:
            continue
        slots.append({k: r[k] for k in ("date", "time", "session", "no", "round")})

    matches = []
    for (rnd, k), m in sorted(draw.items()):
        need = (ROUNDS[rnd - 1]["bestOf"] + 1) // 2
        st = "upcoming"
        if m.get("score") and None not in m["score"]:
            st = "done" if max(m["score"]) >= need else "live"
        m["status"] = st
        m["id"] = f"{ROUNDS[rnd - 1]['key']}-{k}"
        matches.append({k2: v for k2, v in m.items() if v is not None})

    data = {
        "tournament": "PDC World Darts Championship 2026/27",
        "source": f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}",
        "rounds": ROUNDS,
        "matches": matches,
        "tbdSessions": slots,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    new = json.dumps(data, ensure_ascii=False, indent=1)
    old = open(OUT, encoding="utf-8").read() if os.path.exists(OUT) else ""
    if new != old:
        open(OUT, "w", encoding="utf-8").write(new)
    r1 = [m for m in matches if m["round"] == 1]
    names = {norm_name(p["name"]) for m in r1 for p in (m.get("a"), m.get("b")) if p}
    sched_n = sum(1 for m in matches if m.get("date"))
    print(f"R1 matches {len(r1)}, players {len(names)}, scheduled {sched_n}, "
          f"done {sum(m['status'] == 'done' for m in matches)}, "
          f"live {sum(m['status'] == 'live' for m in matches)}, tbd sessions {len(slots)}")


if __name__ == "__main__":
    main()
