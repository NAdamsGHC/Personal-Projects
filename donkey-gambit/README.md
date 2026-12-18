# Donkey Gambit Analysis

Back the underdog (the donkey) in every match of the PDC World Darts Championship 2026/27, and stake harder when the donkey's price is better than fair (a golden donkey).

Live at `https://nadamsghc.github.io/Personal-Projects/donkey-gambit/`

## What the page does

- **Today**: each session's matches. For every player it shows the model's win chance, the fair price, and **"value at X or bigger"**: the price at which that player clears your edge bar. Type the price you see into the box (`5/2`, `3.5`, `evs` and `+250` all work).
  - Donkey's price at or above the line → **golden donkey**, with the Kelly stake from your bankroll.
  - Favourite's price at or above its line → **back the goat**, same stake maths. The goat only shows when the favourite is value.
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
| `data/wc-2027.json` | Draw, seeds, schedule, set scores | `scripts/fetch_draw.py` (GitHub Action snapshot) |

Live scores don't wait for the Action: GitHub's scheduler is best-effort and can run hours late or not at all. The page reads the Wikipedia schedule itself (every minute in session hours, every 30 seconds while a match is on) and lays the scores over the snapshot, filling later rounds from the winners. Scores on that page are written `{{dart score|3|1}}`; both parsers read that form.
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
2. After every match the rating moves by how far the share of legs (or sets) won beat what `p` predicted, times √(legs or sets played). A 10-2 thrashing moves it more than a 6-5 squeak. New players move faster for their first 10 matches. Ratings don't drift while a player is idle: the tuning was allowed to let idle ratings drift down to the start value but never up, and chose no drift.
3. `p` becomes a **match** probability for this exact format (`scripts/model.py`, mirrored in the page): sets are best of 5 legs; the deciding set needs two clear legs from 2-2, with sudden death at 5-5. A donkey has a better chance over best of 5 sets than over best of 13. The maths is checked against a 400,000-match simulation (`python scripts/model.py`).
4. Players with no history start at 1250. A World Championship debutant starts at 1200: fitted on the 2024–25 Worlds only, because at 1250 they came out level with the median tour pro.

Value maths, with `prob` from the model and `d` the decimal price:

- fair price = 1 / prob
- edge = prob × d − 1
- value line = (1 + edge bar) / prob
- Kelly fraction of bank = (prob × d − 1) / (d − 1); stake = bank × your Kelly share × that

## Back-test

Parameters are tuned on every match from June 2024 to November 2025 (predicting each before learning from it), with a sets-format calibration fitted on earlier sets matches, then scored on the 2026 Worlds. Two decisions did look at the 2026 result (dropping the averages term, and the idle-drift rule below), so the 2026 figure is a fair guide, not a perfectly blind test. The 2025 Worlds sits inside the tuning window, so its figure is in-sample. Results are in `ratings.json` → `backtest` and quoted in the page footer. See below for the latest run.

### Latest run (11 December 2026, after Dilly's check)

History: 5,207 PDC knockout matches from 101 events, 2023–26 (majors, Premier League nights, European Tour). Players Championship floor events aren't on Wikipedia as brackets, so lower-ranked players are thin in the data.

| | Log-loss | Brier | Winner picked |
|---|---|---|---|
| **2026 Worlds (test)**, Donkey Elo | 0.565 | 0.197 | 69% |
| 2026 Worlds, "more experienced player wins 65%" | 0.622 | 0.215 | – |
| 2025 Worlds (in-sample), Donkey Elo | 0.641 | – | – |
| 2025 Worlds, experience rule | 0.664 | 0.236 | – |
| Coin flip | 0.693 | 0.250 | 50% |

**Plainly:** better than a coin flip and better than a crude experience rule on both Worlds, clearly so on 2026. That's evidence the ratings know who's stronger. It is not evidence of beating a bookmaker, so a golden donkey means "the model disagrees with this price", not a sure thing.

What changed after Dilly's check:
- Idle ratings used to drift toward 1500 when the pool average is about 1370, so long-absent qualifiers *gained* points for not playing (Mal Cuming +101) and two first-round matches flipped. Now idle ratings can only drift down to the start value, and the tuning chose no drift.
- A separate finals bracket (quarter-finals on) was sorted among the first-round matches; rounds now sort in order.
- World Championship debutants start at 1200 (see step 4).

Change on 13 December 2026 (the women were over-rated):
- Against men at the 2023–26 Worlds, the women in our data are 0 from 12; the model expected about 4 wins. A start bug made it worse: only this year's debutants got the qualifier start, so anyone who first came through an earlier Worlds (most of the women) started level with a tour pro. Fixed, and Women's Series qualifiers now get their own start of 1100.
- With the women split out, the other qualifiers fit best at the general start (1250, not 1200), on 2024–25 and on the 2026 test. 2026 test log-loss is now 0.549 (was 0.570); the experience rule scores 0.622.
- The 2027 women are set by hand (Nathaniel's call): Greaves, Sherrock, Hayter and Ashton take their DartsRec Elo converted to our scale (`ours = 797.1 + 0.278 × DartsRec`, matching the two scales over the 64 players with 30+ matches in both). Pruim isn't on DartsRec, so she's level with the bottom of the field. See `MANUAL` in `scripts/elo.py`; player cards say when a rating was set by hand.

Change on 13 December 2026 (evening): the winner never loses points. Ratings move on set or leg share, so a favourite who only just won (Nijman 3–2 v van den Herik) used to drop while the loser rose. A narrow win now means no change. 2026 test log-loss 0.547 (was 0.549).

Change on 14 December 2026: thin ratings lean toward a cautious prior. With qualifiers starting at 1250, a qualifier with no data (Arihara) or a couple of wins (Muramatsu, Drayton) came out favourite over established pros. The rating used to predict is now `1200 + (r − 1200) × n / (n + 4)`, so it takes a run of matches to earn a high rating; results still move the stored rating in full. Fitted on the 2024–25 Worlds (log-loss 0.644 → 0.625). It costs a little on the 2026 test (0.547 → 0.565, still well ahead of the experience rule's 0.622). The hand-set women are exempt.

Changes on 18 December 2026:

- **Softer predictions.** The sets calibration grid only ever tried 1.0 and up, so it could make the model bolder but never softer. Re-checked from 0.5: 0.8 fits best on the 2024–26 Worlds pooled (log-loss 0.601 → 0.599) and on this year's first 52 matches (0.600 → 0.588). Favourites in the 50–70% band had been winning less often than predicted.
- **Value blends in the bookie.** Edge and Kelly now use `(1 − w) × our chance + w × the bookie's chance`. The bookie's chance is both prices with the margin stripped out; with one price typed, it's that price less an assumed 5% margin. `w` is "Trust the bookie" (Off, ½, ⅔; default ⅔ since later on 18 Dec, when the first copy of real prices still gave 10 golden donkeys from 34 matches at ½). This stops +50–80% "edges" on players the model barely knows.
- **Results feed.** Wikipedia now writes schedule players as `{{PDCFlag|Name|avg=…}}`, which both parsers were throwing away, so no match got a date. An edit also pasted draw sections 2–8 in twice; `fetch_draw.py` now keeps one copy of each (the one with more scores).
- **Little-data players start from DartsOrakel FDI.** Our history is TV knockout events only, so Pro Tour and Challenge Tour regulars we'd barely seen started at 1200 and sat near the bottom. Archie Self was our #119 and FDI's #18. Ranked against FDI, the 2027 field agreed well overall (rank correlation 0.76, same top three); nearly all the big gaps were these players. The 38 players with under 10 matches now start from their FDI (read 18 Dec), put on our scale with `ours = 473.2 + 0.4574 × FDI`, and our own results take over through the usual shrink. On this year's first 52 matches log-loss went 0.588 → 0.553 (FDI already included those results, which flatters it). It isn't used in the back-test. We also rate some fading veterans (Rock, Chisnall, Wright) higher than FDI does, because our tuning chose no time decay. That needs its own back-test.
- **Prices on file.** `data/odds.json` holds the best bookmaker price per player, copied by hand from DartsOrakel's Beat the Odds and committed (first copy 18 Dec, 19:30). The page fills the price boxes from it unless you've typed your own. Where a day has matches still to play with no price on file, the page shows a "Site owner: refresh the odds" warning. To refresh, open the page, copy the Match Odds pairs (the last column is the bookmaker's best price) into `odds.json`, and push. We don't fetch it automatically: DartsOrakel sits behind Cloudflare and doesn't allow other sites to read it.
- **Unlisted little-data players start at FDI's floor.** FDI's list stops at its top 1000 (lowest 1506). A little-data player who isn't on it now starts at 1506 on our scale (1162), not 1200. Lihao Wen had come out a +70% golden donkey at 8/1.
- **Three detail levels** at the top: Bareback (every match, who's the donkey), Half-donkey (just the donkeys, value line, price box and stake) and Stonks donkey (the full app).

Tried and dropped: a running three-dart-average term. It helped on legs-format matches but made both Worlds worse.

Sense-check against the DartsRec power rankings (top 40): rank correlation 0.83. The big gaps are players with few matches in our data (Joe Hunt, Alexander Merkx, Tom Bissell).
