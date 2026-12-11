"""Darts match maths: leg probability -> set -> match, for any PDC format.

Everything is built from one number, p: the chance a player wins a single
leg against this opponent (throw averaged out). The rating gives p; these
functions turn p into the chance of winning *this* match, so a best-of-5-sets
first round gives the donkey a better shot than a best-of-13 final.

The same formulas are mirrored in index.html (function names match).
"""

from math import comb


def race(p, n):
    """Chance of reaching n wins before the opponent does (no win-by-two)."""
    q = 1 - p
    return sum(comb(n - 1 + k, k) * p ** n * q ** k for k in range(n))


def tiebreak_from_level(p, level, cap):
    """From level-level, win by two clear legs; sudden-death leg at cap-cap."""
    q = 1 - p
    # Walk back from the cap: at cap-cap one leg decides it.
    v = p
    for _ in range(cap - level):
        v = p * p + 2 * p * q * v
    return v


def set_win(p, deciding=False, legs_to_win=3):
    """Chance of winning a best-of-5-legs set.

    In the World Championship's deciding set the player must win by two
    legs from 2-2, with a sudden-death leg at 5-5.
    """
    if not deciding:
        return race(p, legs_to_win)
    q = 1 - p
    n = legs_to_win
    lead = sum(comb(n - 1 + k, k) * p ** n * q ** k for k in range(n - 1))   # 3-0, 3-1
    level = comb(2 * (n - 1), n - 1) * p ** (n - 1) * q ** (n - 1)           # 2-2
    return lead + level * tiebreak_from_level(p, n - 1, 5)


def match_win(p, best_of, unit="sets", wc_rules=True):
    """Chance the player with leg probability p wins the match."""
    need = best_of // 2 + 1
    if unit == "legs":
        return race(p, need)
    s = set_win(p)
    if not wc_rules:
        return race(s, need)
    sd = set_win(p, deciding=True)
    t = 1 - s
    # Win in a non-deciding set, or reach need-1 all and win the decider.
    early = sum(comb(need - 1 + k, k) * s ** need * t ** k for k in range(need - 1))
    level = comb(2 * (need - 1), need - 1) * s ** (need - 1) * t ** (need - 1)
    return early + level * sd


def leg_prob(r_a, r_b, scale=400.0):
    return 1.0 / (1.0 + 10 ** (-(r_a - r_b) / scale))


def share_expected(p, best_of, unit):
    """Expected share of the match's scoring units (legs or sets) for A."""
    return p if unit == "legs" else set_win(p)


if __name__ == "__main__":
    # Self-checks: symmetry, p=0.5 -> 0.5, and a brute-force simulation.
    import random
    for bo, u in ((5, "sets"), (7, "sets"), (13, "sets"), (11, "legs"), (19, "legs")):
        assert abs(match_win(0.5, bo, u) - 0.5) < 1e-12, (bo, u)
        for p in (0.3, 0.45, 0.6):
            assert abs(match_win(p, bo, u) + match_win(1 - p, bo, u) - 1) < 1e-12

    def sim(p, best_of, n=400_000, seed=1):
        rnd = random.Random(seed)
        need = best_of // 2 + 1
        wins = 0
        for _ in range(n):
            sa = sb = 0
            while sa < need and sb < need:
                dec = sa == sb == need - 1
                la = lb = 0
                while True:
                    if rnd.random() < p:
                        la += 1
                    else:
                        lb += 1
                    if not dec:
                        if la == 3 or lb == 3:
                            break
                    else:
                        if la == lb == 5:
                            if rnd.random() < p:
                                la += 1
                            else:
                                lb += 1
                            break
                        if (la >= 3 or lb >= 3) and abs(la - lb) >= 2:
                            break
                if la > lb:
                    sa += 1
                else:
                    sb += 1
            wins += sa == need
        return wins / n

    for p, bo in ((0.42, 5), (0.55, 7), (0.47, 13)):
        exact, mc = match_win(p, bo), sim(p, bo)
        print(f"p={p} bo{bo}: exact {exact:.4f}  sim {mc:.4f}")
        assert abs(exact - mc) < 0.003
    print("model self-checks passed")
