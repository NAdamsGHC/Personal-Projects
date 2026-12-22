"""Shared helpers for reading darts results out of Wikipedia wikitext.

Wikipedia's PDC pages all draw their brackets with the same handful of
templates ({{16TeamBracket}}, {{#invoke:bracket|...}} and friends), one
`| RDn-teamNN = ...` parameter per line. That regularity is what makes a
generic parser possible: slots 01/02 are a match, 03/04 the next, and so on.

Nothing here touches the network except `fetch_wikitext`.
"""

import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

API = "https://en.wikipedia.org/w/api.php"
UA = "donkey-gambit/1.0 (personal darts analysis project; GitHub Pages)"


def fetch_wikitext(title, retries=5):
    """Return (resolved_title, wikitext) or (None, None) if the page is missing.

    Polite by default: a pause before every request, and a long back-off on
    HTTP 429. Set DG_CACHE to a folder to keep copies between runs.
    """
    cache = os.environ.get("DG_CACHE")
    cpath = None
    if cache:
        os.makedirs(cache, exist_ok=True)
        cpath = os.path.join(cache, re.sub(r"[^A-Za-z0-9]+", "_", title) + ".json")
        if os.path.exists(cpath):
            d = json.load(open(cpath, encoding="utf-8"))
            return d["title"], d["text"]
    q = urllib.parse.urlencode({
        "action": "parse", "page": title, "prop": "wikitext",
        "format": "json", "formatversion": "2", "redirects": "1",
    })
    for attempt in range(retries):
        time.sleep(1.5)
        try:
            req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.load(r)
            if "error" in d:
                out = (None, None)
            else:
                out = (d["parse"]["title"], d["parse"]["wikitext"])
            if cpath and out[1]:
                json.dump({"title": out[0], "text": out[1]}, open(cpath, "w", encoding="utf-8"))
            return out
        except urllib.error.HTTPError as e:
            if attempt == retries - 1:
                raise
            time.sleep(30 if e.code == 429 else 3 * (attempt + 1))
        except Exception:
            if attempt == retries - 1:
                raise
            time.sleep(3 * (attempt + 1))


# ---------------------------------------------------------------- text cleanup

def strip_markup(s):
    s = re.sub(r"<ref[^>]*/>", "", s)
    s = re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    s = s.replace("'''", "").replace("''", "")
    s = s.replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", s).strip()


# One player, two spellings across Wikipedia pages. Keep index.html's ALIAS in step.
# 22 Dec 2026: the R2 bracket wrote "Robert Owen", the schedule "Rob Owen", so the
# match got no date, and his history was split in two (2024 v 2025).
ALIASES = {"robert owen": "rob owen", "cameron crabtree": "cam crabtree",
           "benjamin drue reus": "benjamin reus", "patrick klingelhoefer": "patrick klingelhofer"}


def norm_name(s):
    """Key used to match the same player across pages."""
    k = _norm_name(s)
    return ALIASES.get(k, k)


def _norm_name(s):
    s = strip_markup(s)
    s = re.sub(r"\s*\(.*?\)\s*", " ", s)  # "Joe Cullen (darts player)"
    s = s.lower()
    s = s.replace("ł", "l").replace("ø", "o").replace("ß", "ss").replace("đ", "d")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z ]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def split_params(inner):
    """Split a template body on top-level pipes."""
    out, depth, cur, i = [], 0, [], 0
    while i < len(inner):
        two = inner[i:i + 2]
        if two in ("{{", "[["):
            depth += 1; cur.append(two); i += 2; continue
        if two in ("}}", "]]"):
            depth -= 1; cur.append(two); i += 2; continue
        if inner[i] == "|" and depth == 0:
            out.append("".join(cur)); cur = []; i += 1; continue
        cur.append(inner[i]); i += 1
    out.append("".join(cur))
    return out


def parse_team(val):
    """Pull (display name, avg, flag) out of a bracket team cell.

    Handles {{PDCFlag|Name|avg=}}, {{PDCFlag|txt=Name|flag=POL|avg=}},
    and older pages' "{{flagicon|ENG}} [[Name]] 98.12".
    """
    val = val.strip()
    bold = "'''" in val
    name = avg = flag = None
    m = re.search(r"\{\{\s*(?:#invoke:\s*DartsRankings\s*\|\s*)?PDCFlag\s*\|(.*?)\}\}", val, flags=re.S | re.I)
    if m:
        parts = split_params(m.group(1))
        pos = [p for p in parts if "=" not in p]
        kv = dict(p.split("=", 1) for p in parts if "=" in p)
        kv = {k.strip(): v.strip() for k, v in kv.items()}
        name = kv.get("txt") or (pos[0].strip() if pos else "")
        flag = kv.get("flag") or None
        if kv.get("avg"):
            try:
                avg = float(re.sub(r"[^0-9.]", "", kv["avg"]))
            except ValueError:
                avg = None
    else:
        fm = re.search(r"\{\{\s*flag(?:icon|athlete|country)?\s*\|\s*([A-Za-z]{2,3})", val)
        if fm:
            flag = fm.group(1).upper()
        txt = re.sub(r"\{\{.*?\}\}", "", val)
        am = re.search(r"(\d{2,3}\.\d{1,2})\s*$", strip_markup(txt))
        if am:
            avg = float(am.group(1))
            txt = strip_markup(txt)[: am.start()]
        name = strip_markup(txt)
    name = strip_markup(name or "")
    name = re.sub(r"\s*\(.*?\)\s*$", "", name).strip()
    return {"name": name or None, "avg": avg, "flag": flag, "bold": bold}


def parse_score(val):
    s = strip_markup(val)
    m = re.match(r"^\s*(\d+)", s)
    return int(m.group(1)) if m else None


FMT_RE = re.compile(r"best of\s*(\d+)\s*(sets|legs)", re.I)


def parse_format(header):
    m = FMT_RE.search(strip_markup(header))
    if not m:
        return None
    return {"bestOf": int(m.group(1)), "unit": m.group(2).lower()}


# ---------------------------------------------------------------- brackets

BRACKET_START = re.compile(r"\{\{\s*(#invoke:\s*bracket\s*\|[^|\n]*|\d+TeamBracket[^|\n]*)", re.I)


def find_templates(text):
    """Yield (start, body) for each bracket template, braces balanced."""
    for m in BRACKET_START.finditer(text):
        i, depth = m.start(), 0
        while i < len(text):
            if text.startswith("{{", i):
                depth += 1; i += 2; continue
            if text.startswith("}}", i):
                depth -= 1; i += 2
                if depth == 0:
                    break
                continue
            i += 1
        yield m.start(), text[m.start():i]


LINE_RE = re.compile(r"^\s*\|\s*RD(\d+)-(seed|team|score)(\d+)(?:-(\d+))?\s*=(.*)$", re.I)
HDR_RE = re.compile(r"^\s*\|\s*RD(\d+)\s*=(.*)$", re.I)


def parse_bracket(body):
    """Return {'rounds': {n: header}, 'matches': [...]} for one template.

    Each match: {rd, slot (1-based match index in round), a, b} where a/b are
    {name, avg, flag, seed, score}. Scores on multi-leg columns (-1, -2) are
    summed, which is how two-legged brackets are written; darts uses one.
    """
    rounds, slots = {}, {}
    # Editors sometimes put two parameters on one line ("...}}| RD1-score07=").
    body = re.sub(r"(?<!\n)\|\s*(RD\d+(?:-(?:seed|team|score)\d+)?\s*=)", r"\n|\1", body)
    for line in body.splitlines():
        h = HDR_RE.match(line)
        if h:
            rounds[int(h.group(1))] = h.group(2).strip()
            continue
        m = LINE_RE.match(line)
        if not m:
            continue
        rd, kind, idx, _, val = int(m.group(1)), m.group(2).lower(), int(m.group(3)), m.group(4), m.group(5)
        s = slots.setdefault((rd, idx), {})
        if kind == "team":
            s.update(parse_team(val))
        elif kind == "seed":
            s["seed"] = strip_markup(val) or None
        else:
            s["score"] = parse_score(val)
    matches = []
    for (rd, idx), a in sorted(slots.items()):
        if idx % 2 == 0:
            continue
        b = slots.get((rd, idx + 1), {})
        matches.append({"rd": rd, "slot": (idx + 1) // 2, "a": a, "b": b})
    return {"rounds": rounds, "matches": matches}
