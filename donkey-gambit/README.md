# Donkey Gambit Analysis

Back the underdog (the donkey) in every match of the PDC World Darts Championship 2026/27, and stake harder when the donkey's price is better than fair (a golden donkey).

Live at `https://nadamsghc.github.io/Personal-Projects/donkey-gambit/`

## What the page does

- **Today**: each session's matches. For every player it shows the model's win chance, the fair price, and **"value at X or bigger"**: the price at which that player clears your edge bar. Type the price you see into the box (`5/2`, `3.5`, `evs` and `+250` all work).
  - Donkey's price at or above the line → **golden donkey**, with the Kelly stake from your bankroll.
  - Both prices typed in → the **spread**: each side's implied chance, the overround and margin, the bookmaker's fair price with the margin taken out, and how far our view is from theirs.
  - Once both prices are in, the donkey is the market's underdog. If the market and the model disagree about who the underdog is, the page says so.
- **Bracket**: all 8 sections plus the finals, winners filled in as results land.
- **Prediction**: every player's chance of reaching each round and winning, with a fair outright price. Worked out exactly over every path through the draw (not simulated), at each round's sets length, with results already in locked. Slots still to be decided in the Bracket show the most likely player and their chance.
- **Matches**: today's matches at a glance, the whole previous day's results, and the donkey tracker (donkey wins, win %, what the model expected, biggest upset).
- **Donkey Elo rankings**: our rating for all 128, moving after each match, with recent average, form and how far each player got.
- Tap a player for their last 12 results, their Elo trend and how often they've won as the donkey.

Bankroll, Kelly fraction, edge bar and typed prices live in your browser's local storage. Nothing personal goes into the repo.

## Data

| File | What | Made by |
|---|---|---|
| `data/wc-2027.json` | Draw, seeds, schedule, set scores | `scripts/fetch_draw.py` (GitHub Action, every 2 min in sessions) |
| `data/history.json` | PDC knockout results 2023–26 | `scripts/build_history.py` (run by hand) |
| `data/ratings.json` | Donkey Elo going into the Worlds, form, back-test | `scripts/elo.py` |

Everything is read from Wikipedia's bracket templates through the MediaWiki API. Free, no key. If Wikipedia's markup changes and the fetch breaks, `wc-2027.json` can be edited by hand.

To rebuild the ratings (e.g. after topping up history):

```
set DG_CACHE=%TEMP%\dg-wiki      (optional: keeps page copies, Wikipedia rate-limits)
python scripts/build_history.py
python scripts/elo.py --tune
```

## The model

1. **Donkey Elo** is a leg-level rating. Two ratings give `p`, the chance of winning a single leg.
2. After every match the rating moves by how far the share of legs (or sets) won beat what `p` predicted, times √(legs or sets played). A 10-2 thrashing moves it more than a 6-5 squeak. New players move faster for their first 10 matches, and ratings drift back toward the mean when a player hasn't played for a while.
3. `p` becomes a **match** probability for this exact format (`scripts/model.py`, mirrored in the page): sets are best of 5 legs; the deciding set needs two clear legs from 2-2, with sudden death at 5-5. A donkey has a better chance over best of 5 sets than over best of 13. The maths is checked against a 400,000-match simulation (`python scripts/model.py`).
4. Players with no history start at a fixed baseline, lower for international qualifiers.

Value maths, with `prob` from the model and `d` the decimal price:

- fair price = 1 / prob
- edge = prob × d − 1
- value line = (1 + edge bar) / prob
- Kelly fraction of bank = (prob × d − 1) / (d − 1); stake = bank × your Kelly share × that

## Back-test

Parameters are tuned on every match from June 2024 to November 2025 (predicting each before learning from it), with a sets-format calibration fitted on earlier sets matches, then scored untouched on the 2026 Worlds. Results are in `ratings.json` → `backtest` and quoted in the page footer. See below for the latest run.

### Latest run (11 December 2026)

History: 5,207 PDC knockout matches from 101 events, 2023–26 (majors, Premier League nights, European Tour). Players Championship floor events aren't on Wikipedia as brackets, so lower-ranked players are thin in the data.

| | Log-loss | Brier | Winner picked |
|---|---|---|---|
| **2026 Worlds (held-out test)**, Donkey Elo | 0.619 | 0.215 | 67% |
| 2026 Worlds, "more experienced player wins 65%" | 0.620 | 0.214 | – |
| 2025 Worlds (validation), Donkey Elo | 0.648 | 0.231 | 59% |
| 2025 Worlds, experience rule | 0.664 | 0.236 | – |
| Coin flip | 0.693 | 0.250 | 50% |

**Plainly:** the model is better than a coin flip and about level with a crude experience rule on the 2026 Worlds, a little better on 2025. It is a reasonable view of who's stronger. It is not sharper than a bookmaker, so a golden donkey is "the model disagrees with the price", not a sure thing.

Tried and dropped: a running three-dart-average term. It helped on legs-format matches but made both Worlds worse (2026: 0.619 → 0.654). A separate lower starting rating for international qualifiers was also dropped, because debutants at the 2024–25 Worlds won more often than that implied.

Sense-check against the DartsRec power rankings (top 40): rank correlation 0.85. Our top 10 is nearly the same group of players. The big gaps are players with few matches in our data (Joe Hunt, Alexander Merkx, Tom Bissell).
