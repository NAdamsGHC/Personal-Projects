#!/usr/bin/env python3
"""Donkey Elo: a leg-level rating built from data/history.json.

Each rating converts to p, the chance of winning one leg against a given
opponent (model.leg_prob). After every match the rating moves by how far the
share of legs (or sets) won beat what p predicted, scaled by the square root
of the number of legs/sets played, so a 10-2 thrashing moves it more than a
6-5 squeak and a long match counts more than a short one.

  python elo.py            -> data/ratings.json (ratings going into the Worlds)
  python elo.py --tune     -> grid search predicting every match Jun 2024 -
                              Nov 2025 online, sets calibration on earlier
                              sets matches, then a score on the 2026 Worlds

The live update the page applies during the tournament uses the same rule
and PARAMS (see `update` in index.html).
"""

import json
import math
import os
import sys
from collections import defaultdict
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from model import leg_prob, match_win, share_expected  # noqa: E402
from wiki import norm_name  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), "data")

PARAMS = {
    # Defaults only; --tune picks the values and ratings.json carries them.
    "scale": 400.0,     # rating points per factor-of-10 in leg odds
    "k": 4.0,           # step size
    "newBoost": 2.5,    # extra step for a player's first 10 matches
    "base": 1300.0,     # starting rating for a player we've never seen
    "baseQ": 1250.0,    # ... for a World Championship debutant (any WC player with no
                        # history). Fitted on the 2024-25 Worlds only: at the general
                        # start they came out level with the median tour pro.
    "baseW": 1100.0,    # ... for a Women's Series qualifier. Their record against men at
                        # the 2023-26 Worlds is 0 from 12 (model expected ~4 at baseQ).
                        # Log-loss keeps improving down to ~1050, so 0-from-12 can't
                        # pin it; 1100 is where the model expects ~0.8 wins from those
                        # 12, i.e. take the record seriously without over-reading it.
    "mean": 1300.0,     # idle ratings drift toward this (tuned; was wrongly 1500,
                        # which handed points to players who hadn't played)
    "decay": 0.85,      # share of distance from the mean kept per idle year
    "n0": 4.0,          # shrink: rating used = prior + (r - prior) * n / (n + n0)
    "prior": 1200.0,    # ... toward this. Fitted on the 2024-25 Worlds (14 Dec 2026):
                        # stops a qualifier with two lucky wins being a favourite
                        # over an established pro. Hand-set ratings are exempt.
    "cal": 0.8,         # sets-format calibration: rating gap multiplier when predicting.
                        # 0.8 since 18 Dec 2026: the model was over-confident at the Worlds
                        # (2024-26 pooled log-loss 0.601 at 1.0, 0.599 at 0.8; this year's
                        # first 52 matches 0.600 -> 0.588). The old grid never tried below 1.
    "gamma": 0.0,       # rating points per point of three-dart average gap (off)
    "alpha": 0.2,       # weight of the newest match in the running average
    "avgPrior": 88.0,   # running average for a player we've never seen
}


# Women's Series qualifiers, by the year of the World Championship.
# (Greaves came through the Pro Tour for 2027, so her start is the general one;
# with 19 tour matches her rating is driven by results either way.)
WOMENS_SERIES = {
    2023: ["Lisa Ashton", "Beau Greaves", "Fallon Sherrock"],
    2024: ["Fallon Sherrock", "Mikuru Suzuki"],
    2025: ["Fallon Sherrock", "Noa-Lynn van Leuven"],
    2026: ["Lisa Ashton", "Fallon Sherrock", "Noa-Lynn van Leuven", "Gemma Hayter", "Beau Greaves"],
    2027: ["Lisa Ashton", "Fallon Sherrock", "Gemma Hayter", "Vicky Pruim"],
}
WS_KEYS = {y: {norm_name(n) for n in v} for y, v in WOMENS_SERIES.items()}


# Hand-set ratings for the 2027 women (Nathaniel's call, 13 Dec 2026). Our data
# barely has them: Women's Series events aren't in it, so their ratings rest on
# a handful of Worlds losses. Instead, take DartsRec's Elo (dartsrec.com/power-
# rankings, read 13 Dec 2026) and convert it to our scale by matching the two
# scales' mean and spread over the 64 players with 30+ matches in both:
#   ours = 797.1 + 0.2780 x DartsRec
# Anyone DartsRec doesn't list goes level with the bottom of the field.
DARTSREC_SCALE = (797.1, 0.2780)

# Starting point for players with under 10 matches in our history (Nathaniel's
# call, 18 Dec 2026). Our history is TV knockout events only, so a Pro Tour or
# Challenge Tour regular we've barely seen started at a cautious 1200 and came
# out near the bottom: Archie Self was our #119 and DartsOrakel's #18. Their
# prior is now their DartsOrakel FDI (read 18 Dec 2026), converted to our scale
# by matching mean and spread over the 122 2027 players in both lists:
#   ours = 473.2 + 0.4574 x FDI
# The usual shrink still applies, so our own results take over as they come in:
#   rating used = prior + (r - prior) * n / (n + 4).
# On this year's first 52 matches: log-loss 0.588 -> 0.553. FDI that day already
# included those results, so that flatters it; the pattern held either way.
# Only used in build(), never in back-tests (it would leak).
FDI_SCALE = (473.2, 0.4574)
FDI_SEED_MAX_N = 10
# FDI's published list stops at its top 1000 (lowest 1506 on 18 Dec 2026). A
# little-data player who isn't on it is below that, so they start no higher
# than 1506 on our scale (1162), not the general 1200. Otherwise Lihao Wen
# came out a +70% golden donkey at 8/1 against O'Connor.
FDI_FLOOR = 1506
FDI_SEED = {
    "Anton Ostlund": 1643, "Lok Yin Lee": 1578, "Rudie van Staden": 1550, "Christian Perez": 1630,
    "Daniel Larsson": 1682, "Andras Borbely": 1557, "Brody Klinge": 1724, "Rusty-Jake Rodriguez": 1526,
    "Stef Kosters": 1622, "Joe Hunt": 1704, "Jamai van den Herik": 1652, "Jesus Salate": 1581,
    "Alexander Merkx": 1656, "Raymond Smith": 1739, "Man Lok Leung": 1631, "Motomu Sakai": 1640,
    "Ryuta Arihara": 1615, "Ben Robb": 1607, "Greg Ritchie": 1588, "Jurjen van der Velde": 1610,
    "David Fidler": 1560, "Derek Coulson": 1708, "Jimmy van Schie": 1663, "Leon Weber": 1519,
    "Kam Weng Cheng": 1536, "Carl Wilson": 1638, "Mal Cuming": 1686, "Fred Krueger": 1616,
    "Nitin Kumar": 1552, "Adam Sevada": 1677, "Gary Mawson": 1519, "Haruki Muramatsu": 1619,
    "Paul Krohne": 1705, "Archie Self": 1782, "Paolo Nebrida": 1666, "Kaya Baysal": 1617,
    "Jack Drayton": 1646, "Henry Coates": 1679,
}
MANUAL = {
    "Beau Greaves": 1759,
    "Fallon Sherrock": 1503,
    "Gemma Hayter": 1495,
    "Lisa Ashton": 1427,
    "Vicky Pruim": None,   # not on DartsRec: bottom of the field (season average ~74)
}


def start_for(P, k, year):
    """Starting rating for a player first seen at the `year` Worlds."""
    return P.get("baseW", P["baseQ"]) if k in WS_KEYS.get(year, ()) else P["baseQ"]


def dkey(s):
    return date.fromisoformat(s)


class Ratings:
    def __init__(self, P):
        self.P = P
        self.r = {}
        self.n = defaultdict(int)
        self.last = {}
        self.name = {}
        self.av = {}
        self.prior_k = {}   # per-player prior (FDI seed); build() only

    def avg(self, k):
        return self.av.get(k, self.P.get("avgPrior", 88.0))

    def get(self, k, when=None, qualifier=False, shrink=True):
        P = self.P
        if k not in self.r:
            return P["baseQ"] if qualifier else P["base"]
        r = self.r[k]
        n0 = P.get("n0", 0)
        if n0 and shrink:
            # Thin evidence: until a player has a run of matches, pull the
            # rating used to predict toward a cautious prior (below the start),
            # so two lucky wins don't make a qualifier a favourite over an
            # established pro. Results still move the stored rating in full.
            b0 = self.prior_k.get(k, P.get("prior", P["base"]))
            r = b0 + (r - b0) * self.n[k] / (self.n[k] + n0)
        if when and k in self.last:
            yrs = max(0.0, (when - self.last[k]).days / 365.25)
            r = P["mean"] + (r - P["mean"]) * P["decay"] ** yrs
        return r

    def note_avg(self, k, x):
        if x:
            al = self.P.get("alpha", 0.2)
            self.av[k] = x if k not in self.av else (1 - al) * self.av[k] + al * x

    def see(self, a, b, ev, when):
        """A player first seen at a World Championship came in through a
        qualifier (international, women's, development or Challenge Tour), so
        starts at baseQ, not the tour-pro start. Applies to every past Worlds,
        not just this one: before 13 Dec 2026 only the back-test did this,
        and the live build started earlier qualifiers (most of the women) at
        the general start."""
        if ev and "World Darts Championship" in ev:
            year = int(ev[:4])
            for k in (a, b):
                if k not in self.r:
                    self.r[k] = start_for(self.P, k, year)
                    self.last[k] = when

    def update(self, a, b, sa, sb, bo, unit, when, names=None, avgs=None, ev=None):
        P = self.P
        self.see(a, b, ev, when)
        ra, rb = self.get(a, when), self.get(b, when)
        p = leg_prob(ra, rb, P["scale"])
        ra, rb = self.get(a, when, shrink=False), self.get(b, when, shrink=False)
        n = sa + sb
        exp = share_expected(p, bo, unit)
        obs = sa / n
        step = P["k"] * math.sqrt(n) * (obs - exp)
        # The winner never loses points (13 Dec 2026). Scored on set/leg share
        # alone, a favourite who only just wins (Nijman 3-2) dropped while the
        # loser rose, which reads as back to front. A narrow win now counts as
        # no change; a heavy loss for a winner can't happen.
        if (sa > sb and step < 0) or (sb > sa and step > 0):
            step = 0.0
        boost = lambda k: 1 + P["newBoost"] * max(0, 10 - self.n[k]) / 10  # noqa: E731
        self.r[a] = ra + step * boost(a)
        self.r[b] = rb - step * boost(b)
        for k in (a, b):
            self.n[k] += 1
            self.last[k] = when
        if names:
            self.name[a], self.name[b] = names
        if avgs:
            self.note_avg(a, avgs[0]); self.note_avg(b, avgs[1])
        return p


def predict(R, a, b, bo, unit, when, qa=False, qb=False):
    c = R.P.get("cal", 1.0) if unit == "sets" else 1.0
    gap = c * (R.get(a, when, qa) - R.get(b, when, qb)) + R.P.get("gamma", 0) * (R.avg(a) - R.avg(b))
    p = leg_prob(gap, 0.0, R.P["scale"])
    return match_win(p, bo, unit)


def load_history():
    h = json.load(open(os.path.join(DATA, "history.json"), encoding="utf-8"))
    return h["matches"]


def run(P, rows, stop_before=None):
    R = Ratings(P)
    for m in rows:
        if stop_before and m["ev"] == stop_before:
            continue
        R.update(norm_name(m["a"]), norm_name(m["b"]), m["s"][0], m["s"][1],
                 m["bo"], m["u"], dkey(m["date"]), (m["a"], m["b"]), avgs=m.get("avg"), ev=m["ev"])
    return R


def score_event(P, rows, event):
    """Train on everything dated before `event`, then predict it match by
    match (updating as it goes, as the page will). Returns metrics."""
    ev_rows = [m for m in rows if m["ev"] == event]
    if not ev_rows:
        return None
    start = ev_rows[0]["date"]
    R = Ratings(P)
    for m in rows:
        if m["date"] >= start:
            break
        R.update(norm_name(m["a"]), norm_name(m["b"]), *m["s"], m["bo"], m["u"], dkey(m["date"]), avgs=m.get("avg"), ev=m["ev"])
    ll = br = 0.0
    hits = base_ll = 0.0
    wc = "World Darts Championship" in event
    for m in sorted(ev_rows, key=lambda x: x["rd"]):
        a, b = norm_name(m["a"]), norm_name(m["b"])
        R.see(a, b, m["ev"], dkey(m["date"]))  # debutants start at baseQ, as the live page does
        pa = predict(R, a, b, m["bo"], m["u"], dkey(m["date"]))
        pa = min(max(pa, 1e-4), 1 - 1e-4)
        won = m["s"][0] > m["s"][1]
        ll += -math.log(pa if won else 1 - pa)
        br += (pa - won) ** 2
        hits += (pa > .5) == won
        base_ll += math.log(2)
        R.update(a, b, *m["s"], m["bo"], m["u"], dkey(m["date"]), ev=m["ev"])
    n = len(ev_rows)
    return {"event": event, "n": n, "logloss": ll / n, "brier": br / n,
            "hit": hits / n, "coinflip_logloss": base_ll / n}


def seed_baseline(rows, event):
    """'Seeded player wins 70%' baseline isn't possible from history.json (no
    seeds stored), so use 'more experienced player wins': whoever has played
    more matches in the history gets 65%. A crude but honest yardstick."""
    ev_rows = [m for m in rows if m["ev"] == event]
    start = ev_rows[0]["date"]
    cnt = defaultdict(int)
    for m in rows:
        if m["date"] >= start:
            break
        cnt[norm_name(m["a"])] += 1
        cnt[norm_name(m["b"])] += 1
    ll = br = 0.0
    for m in ev_rows:
        a, b = norm_name(m["a"]), norm_name(m["b"])
        pa = .5 if cnt[a] == cnt[b] else (.65 if cnt[a] > cnt[b] else .35)
        won = m["s"][0] > m["s"][1]
        ll += -math.log(pa if won else 1 - pa)
        br += (pa - won) ** 2
        cnt[a] += 1; cnt[b] += 1
    return {"logloss": ll / len(ev_rows), "brier": br / len(ev_rows)}


def score_window(P, rows, start, end, skip_ev=None):
    """Predict every match dated in [start, end) before updating on it."""
    R = Ratings(P)
    ll = n = 0
    for m in rows:
        if skip_ev and m["ev"] == skip_ev:
            continue
        a, b = norm_name(m["a"]), norm_name(m["b"])
        when = dkey(m["date"])
        R.see(a, b, m["ev"], when)
        if start <= m["date"] < end:
            pa = min(max(predict(R, a, b, m["bo"], m["u"], when), 1e-4), 1 - 1e-4)
            ll += -math.log(pa if m["s"][0] > m["s"][1] else 1 - pa)
            n += 1
        R.update(a, b, *m["s"], m["bo"], m["u"], when, avgs=m.get("avg"), ev=m["ev"])
    return ll / max(n, 1), n


def tune(rows):
    """Tune on every match of 2025 (online), test on the held-out 2026 Worlds."""
    val, test = "2025 PDC World Darts Championship", "2026 PDC World Darts Championship"
    best = None
    for k in (2, 3, 4, 6):
        for base in (1250, 1300, 1400):
            # Rule, not a tuned choice: an idle rating may drift down to where a
            # newcomer starts, never up past it. Drifting up (e.g. to 1500)
            # scored well in-window but handed long-absent qualifiers made-up
            # points (Dilly, 11 Dec 2026). So the drift target is the start rating.
            for decay, meanoff in ((1.0, 0), (0.92, 0), (0.85, 0), (0.7, 0), (0.5, 0)):
                for nb in (1.0, 2.5, 4.0):
                    for n0 in (0,):
                        # meanoff: drift target relative to base (0 = drift to the
                        # start rating, 70 ~ the pool average, 200 = the old 1500).
                        P = dict(PARAMS, k=k, base=base, baseQ=PARAMS["baseQ"], decay=decay, mean=base + meanoff,
                                 newBoost=nb, n0=n0, cal=1.0)
                        ll, n = score_window(P, rows, "2024-06-01", "2025-12-01")
                        if best is None or ll < best[0]:
                            best = (ll, P, n)
    ll, P, n = best
    print(f"stage 1: tuned on {n} matches Jun 2024-Nov 2025, online log-loss {ll:.4f}")
    best_av = (ll, 0.0, P.get("alpha", 0.2))
    for gamma in (2, 4, 6, 8, 11, 15):
        for alpha in (0.1, 0.2, 0.35):
            Pg = dict(P, gamma=gamma, alpha=alpha)
            l2, _ = score_window(Pg, rows, "2024-06-01", "2025-12-01")
            if l2 < best_av[0]:
                best_av = (l2, gamma, alpha)
    # Reported but NOT applied: on 11 Dec 2026 the averages term improved the
    # legs-format window (0.6426 -> 0.6344) but worsened both held-out Worlds
    # (2026: 0.619 -> 0.654), so the model stays results-only (gamma 0).
    print(f"stage 1b (not applied): averages gamma {best_av[1]} alpha {best_av[2]}, online log-loss {best_av[0]:.4f}")
    P = dict(P, gamma=0.0)
    # Stage 2: one calibration factor for sets play, fitted on every sets-format
    # match before the test event (older Worlds, Grand Prix), never the test.
    sets_rows = [m for m in rows if m["u"] == "sets" and m["date"] < "2025-12-01"]
    bestc = None
    for c in (0.6, 0.7, 0.8, 0.9, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0):
        Pc = dict(P, cal=c)
        R = Ratings(Pc); ll = cnt = 0
        for m in rows:
            if m["date"] >= "2025-12-01":
                break
            a, b = norm_name(m["a"]), norm_name(m["b"])
            when = dkey(m["date"])
            R.see(a, b, m["ev"], when)
            if m["u"] == "sets" and m["date"] >= "2023-06-01":
                pa = min(max(predict(R, a, b, m["bo"], m["u"], when), 1e-4), 1 - 1e-4)
                ll += -math.log(pa if m["s"][0] > m["s"][1] else 1 - pa); cnt += 1
            R.update(a, b, *m["s"], m["bo"], m["u"], when, avgs=m.get("avg"), ev=m["ev"])
        if bestc is None or ll / cnt < bestc[0]:
            bestc = (ll / cnt, c, cnt)
    P = dict(P, cal=bestc[1])
    print(f"stage 2: sets calibration {bestc[1]} on {bestc[2]} sets matches, log-loss {bestc[0]:.4f} ({len(sets_rows)} available)")
    s_val = score_event(P, rows, val)
    s_test = score_event(P, rows, test)
    return P, s_val, s_test, seed_baseline(rows, val), seed_baseline(rows, test)


def tune_old(rows):
    val, test = "2025 PDC World Darts Championship", "2026 PDC World Darts Championship"
    best = None
    grid = [(k, base, decay, nb)
            for k in (6, 9, 12, 16, 22)
            for base in (1400, 1450, 1500)
            for decay in (0.7, 0.85, 1.0)
            for nb in (0.0, 1.5, 3.0)]
    for k, base, decay, nb in grid:
        P = dict(PARAMS, k=k, base=base, baseQ=base - 50, decay=decay, newBoost=nb)
        s = score_event(P, rows, val)
        if s and (best is None or s["logloss"] < best[0]["logloss"]):
            best = (s, P)
    s_val, P = best
    s_test = score_event(P, rows, test)
    return P, s_val, s_test, seed_baseline(rows, val), seed_baseline(rows, test)


def build(P, rows, wc_path, backtest=None):
    wc = json.load(open(wc_path, encoding="utf-8"))
    R = run(P, rows)
    # Rank everyone with enough matches; WC players flagged.
    wc_players = {}
    for m in wc["matches"]:
        if m["round"] != 1:
            continue
        for side in ("a", "b"):
            p = m.get(side)
            if p:
                wc_players[norm_name(p["name"])] = p
    today = max(dkey(m["date"]) for m in rows)
    fa, fb = FDI_SCALE
    fdi = {}
    for nm, f in FDI_SEED.items():
        k = norm_name(nm)
        if k in wc_players and R.n.get(k, 0) < FDI_SEED_MAX_N:
            R.prior_k[k] = round(fa + fb * f, 1); fdi[k] = f
    manual = {norm_name(n) for n in MANUAL}
    for k in wc_players:
        if k not in R.prior_k and k not in manual and R.n.get(k, 0) < FDI_SEED_MAX_N:
            R.prior_k[k] = round(fa + fb * FDI_FLOOR, 1); fdi[k] = f"under {FDI_FLOOR}"

    form = defaultdict(list)
    trend = defaultdict(list)
    R2 = Ratings(P)
    for m in rows:
        a, b = norm_name(m["a"]), norm_name(m["b"])
        when = dkey(m["date"])
        R2.see(a, b, m["ev"], when)
        p_a = predict(R2, a, b, m["bo"], m["u"], when)
        R2.update(a, b, *m["s"], m["bo"], m["u"], when, avgs=m.get("avg"), ev=m["ev"])
        avg = m.get("avg") or [None, None]
        for k, opp, s, av, oav, pw in ((a, m["b"], m["s"], avg[0], avg[1], p_a),
                                       (b, m["a"], m["s"][::-1], avg[1], avg[0], 1 - p_a)):
            form[k].append({"d": m["date"], "ev": m["ev"], "rd": m["rd"], "rdOf": m["rdOf"],
                            "opp": opp, "s": s, "u": m["u"], "bo": m["bo"],
                            "avg": av, "oavg": oav, "p": round(pw, 3)})
            tr = trend[k]
            if tr and tr[-1][0] == m["ev"]:
                tr[-1] = (m["ev"], round(R2.r[k]))
            else:
                tr.append((m["ev"], round(R2.r[k])))

    players = {}
    for k in set(R.r) | set(wc_players):
        q = k in wc_players   # only matters for a player with no history
        if q and k not in R.r:   # debutant: start by route of entry
            R.r[k] = start_for(P, k, 2027); R.last[k] = today
        r = R.get(k, today, q)
        avgs = [f["avg"] for f in form[k][-15:] if f.get("avg")]
        players[k] = {
            "name": (wc_players.get(k) or {}).get("name") or R.name.get(k) or k,
            "r": round(r, 1), "raw": round(R.get(k, today, q, shrink=False), 1), "n": R.n.get(k, 0),
            "inWC": k in wc_players,
            "form": form[k][-12:][::-1],
            "trend": [t[1] for t in trend[k][-16:]],
            "avg": round(sum(avgs) / len(avgs), 2) if avgs else None,
            "avgEw": round(R.av[k], 2) if k in R.av else None,
        }
        if k in R.prior_k:
            # Fold the history into the start: the page carries on from r, shrinking
            # toward r, so a win can only push them up (a stored rating below the
            # FDI prior would otherwise drag a winner down as our weight grows).
            players[k].update(raw=round(r, 1), prior=round(r, 1), fdi=fdi[k])
    a0, b0 = DARTSREC_SCALE
    for nm, dr in MANUAL.items():
        k = norm_name(nm)
        if k in players and dr:
            v = round(a0 + b0 * dr, 1)
            players[k].update(r=v, raw=v, manual=f"DartsRec {dr}, converted to our scale")
    unset = {norm_name(nm) for nm, dr in MANUAL.items() if not dr}
    floor = min(p["r"] for k, p in players.items() if p["inWC"] and k not in unset)
    for nm, dr in MANUAL.items():
        k = norm_name(nm)
        if k in players and not dr:
            players[k].update(r=floor, raw=floor, manual="Not on DartsRec: set level with the bottom of the field")
    ranked = sorted(players, key=lambda k: -players[k]["r"])
    for i, k in enumerate(ranked, 1):
        players[k]["rank"] = i
    wc_ranked = [k for k in ranked if players[k]["inWC"]]
    for i, k in enumerate(wc_ranked, 1):
        players[k]["wcRank"] = i
    out = {"params": P, "asOf": today.isoformat(), "historyMatches": len(rows),
           "backtest": backtest, "players": players}
    json.dump(out, open(os.path.join(DATA, "ratings.json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    unseen = [players[k]["name"] for k in wc_players if players[k]["n"] == 0]
    thin = [players[k]["name"] for k in wc_players if 0 < players[k]["n"] < 5]
    print(f"rated {len(players)} players; WC players with no history {len(unseen)}, "
          f"under 5 matches {len(thin)}")
    print("top 10:", ", ".join(f"{players[k]['name']} {players[k]['r']:.0f}" for k in wc_ranked[:10]))


def main():
    rows = load_history()
    if "--tune" in sys.argv:
        P, sv, st, bv, bt = tune(rows)
        print("chosen params:", {k: P[k] for k in ("k", "base", "baseQ", "mean", "decay", "newBoost", "n0", "cal", "gamma", "alpha")})
        print("validation (2025 Worlds):", sv, "baseline", bv)
        print("test (2026 Worlds):      ", st, "baseline", bt)
        backtest = {"validation": dict(sv, baseline=bv), "test": dict(st, baseline=bt)}
        build(P, rows, os.path.join(DATA, "wc-2027.json"), backtest)
    else:
        prev = os.path.join(DATA, "ratings.json")
        P, bt = PARAMS, None
        if os.path.exists(prev):
            old = json.load(open(prev, encoding="utf-8"))
            P, bt = old.get("params", PARAMS), old.get("backtest")
        build(P, rows, os.path.join(DATA, "wc-2027.json"), bt)


if __name__ == "__main__":
    main()
