# Undervisited Radar — Rank the Next Roblox Breakout

A program for the make.fun competition
**"Undervisited Radar: Rank the Next Roblox Breakout"**
(slug `u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4`).

It reads one Roblox game snapshot and returns the up-to-10 eligible
games (total visits < 25,000) most likely to pass 100,000 visits within
the 30 days after the snapshot, likeliest first — or an empty list when
the week looks like a no-breakout week.

## Run

```
python3 main.py            # processes every .in file in /input/,
                           # writes /output/<id>.out for each
python3 main.py <in> <out> # explicit paths (handy for local testing)
```

Python 3.13, standard library only. Deterministic (no randomness).
About 0.05 s per snapshot, far inside the 2 s cap.

## Approach

Tuned on the 12 public practice snapshots (3 quiet, 3 normal, 3 viral,
3 no-breakout weeks).

### Features (per game, post-release days only)

A game released fewer than 14 days before the snapshot has zeros for
the days before its release; those carry no signal, so only the days
since release are used.

- **last3** — mean daily visits over the last 3 days (current level).
- **slope_log** — slope of a least-squares line fitted to
  `log(daily + 1)` over time: the daily exponential growth rate.
- **r2_log** — R² of that log-linear fit: how smoothly the rise
  follows an exponential curve.
- **r2** — R² of a least-squares line fitted to the raw daily visits:
  how smoothly the rise is in absolute terms.
- **quality** — blends the favourites share (`favorites / visits`,
  capped at 0.15) and the average session length (capped at 30 min);
  both mark games players stick with.

### Score

```
score = r2 * sqrt(r2_log) * max(slope_log, 0)
        * log1p(last3) * (0.5 + quality)
```

The key discriminator is **steady, compounding growth**. A breakout's
daily visits rise smoothly, close to an exponential curve (R² 0.74–0.92
in the practice data). The traps are a flat baseline plus one huge day
that then decays (R² 0.19–0.37) — a single spike, or a launch that is
already fading, looks hot on "last 3 days" alone but scores low here,
because its rise is not smooth. Raw growth rates and the last-3-days
level alone were tested and fail badly (they rank the spike games
first).

Games with fewer than 3 days of history have no usable trend; they are
scored on `quality * log1p(last3) * 0.08`, so a strong new launch can
still be picked without dominating the list.

### No-breakout weeks

An empty list scores 1.0 on a week where nothing broke out, and any
pick scores 0 — so the empty call matters as much as the ranking. A
week is called no-breakout when **both** hold:

- very few games show a strong smooth rise
  (`r2 > 0.7`, `slope_log > 0.05`, `last3 > 200`): at most 7 such games;
- the eligible field's median `slope_log` is clearly negative
  (below −0.010).

On the practice weeks this separates perfectly: no-breakout weeks have
4–7 strong games and median `slope_log` −0.015…−0.017, while breakout
weeks have ≥ 8 strong games and median `slope_log` ≥ −0.008.

### List length

Always 10 picks when the week is not called no-breakout. Shorter lists
were tested (3/5/7) and score worse: the extra picks catch more
breakouts than the denominator dilution costs.

## Results on the 12 practice snapshots

Scored with make.fun's own checker
(`examples/reference/checker/pack/main.ts`), bar 0.4:

| week | kind | breakouts | score | |
|------|------|-----------|-------|---|
| p01 | quiet | 2 | 0.064 | fail |
| p02 | quiet | 2 | 0.330 | fail |
| p03 | quiet | 3 | 0.359 | fail |
| p04 | normal | 5 | 0.318 | fail |
| p05 | normal | 4 | 0.359 | fail |
| p06 | normal | 7 | 0.328 | fail |
| p07 | viral | 15 | 0.660 | **pass** |
| p08 | viral | 14 | 0.867 | **pass** |
| p09 | viral | 16 | 0.643 | **pass** |
| p10 | none | 0 | 1.000 | **pass** (empty list) |
| p11 | none | 0 | 1.000 | **pass** (empty list) |
| p12 | none | 0 | 1.000 | **pass** (empty list) |

Total DCG 6.93 / 12; 6 of 12 pass the 0.4 bar. The tiny example ex1
scores 1.0000. Quiet weeks stay the hard case: with only 2–5 breakouts
among ~200 eligible games, and a few breakouts that are flat at the
snapshot and only start rising afterwards (nothing in the snapshot
shows that), they are the least predictable kind.

## Files

- `main.py` — the program.
- `README.md` — this file.
- `LICENSE` — MIT.
- `.makefun/owner.json` — make.fun wallet ownership record.
