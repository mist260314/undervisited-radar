#!/usr/bin/env python3
"""Undervisited Radar: rank the next Roblox breakout.

Reads one snapshot JSON ({"snapshot_date": ..., "games": [...]}) from
/input/<id>.in (or a path given on the command line) and writes
{"ranked": [up to 10 game ids]} to /output/<id>.out.

Approach (tuned on the 12 public practice snapshots):
  * Eligible games are those with total visits < 25,000.
  * For each eligible game, look only at the days since its release
    (leading zeros are pre-release days and carry no signal).
  * The key signal is steady, compounding growth: a breakout's daily
    visits rise smoothly, close to an exponential curve. We fit a
    straight line to log(daily + 1) over time and take its slope
    (the daily growth rate) and R^2 (how smooth the rise is).
    A one-day spike that fades has a low R^2 and is penalised.
  * Score = R^2 * sqrt(R^2_log) * max(slope_log, 0) * log1p(last3)
    * (0.5 + quality), where slope_log is the daily growth rate of
    log(daily + 1) (the exponential growth rate), R^2_log is how
    smoothly the rise follows an exponential, R^2 is how smoothly
    it rises in absolute terms, last3 is the mean daily visits of
    the last 3 days and quality blends the favourites share and the
    average session length (both mark games players stick with).
  * Games with fewer than 3 days of history have no usable trend;
    they are scored on quality x level alone, so a strong new
    launch can still be picked.
  * No-breakout weeks: when very few games show a strong smooth
    rise (n_strong <= 7) and the eligible field's median growth
    rate is clearly negative, the week is called as a no-breakout
    week and an empty list is returned (an empty list scores 1.0
    on a no-breakout week and any pick scores 0).
  * Otherwise the top 10 games by score are returned (listing 10
    beats shorter lists on the practice weeks: the extra picks
    catch more breakouts than the denominator dilution costs).

Standard library only. Deterministic: no randomness anywhere.
"""

import json
import math
import os
import sys

INPUT_DIR = "/input"
OUTPUT_DIR = "/output"
ELIGIBLE_VISITS = 25000
MAX_PICKS = 10

# No-breakout week thresholds (calibrated on the 12 practice weeks:
# no-breakout weeks have n_strong 4-7 and median slope_log -0.015..-0.017;
# breakout weeks have n_strong >= 8 and median slope_log >= -0.008).
NO_BREAKOUT_MAX_STRONG = 7
NO_BREAKOUT_MED_SLOPE_LOG = -0.010


def median(xs):
    s = sorted(xs)
    m = len(s)
    if m == 0:
        return 0.0
    if m % 2 == 1:
        return s[m // 2]
    return (s[m // 2 - 1] + s[m // 2]) / 2.0


def linfit(xs, ys):
    """Least-squares line; returns (slope, r2)."""
    n = len(xs)
    if n < 2:
        return 0.0, 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return 0.0, 0.0
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = num / den
    ss_tot = sum((y - my) ** 2 for y in ys)
    if ss_tot <= 0:
        return slope, 0.0
    ss_res = sum((y - (my + slope * (x - mx))) ** 2 for x, y in zip(xs, ys))
    r2 = 1.0 - ss_res / ss_tot
    if r2 < 0.0:
        r2 = 0.0
    elif r2 > 1.0:
        r2 = 1.0
    return slope, r2


def features(game):
    """Feature dict for one game, using only its post-release days."""
    dv = game["daily_visits"]
    visits = game["visits"]
    fav = game["favorites"]
    days = game["days_since_release"]
    n = len(dv)
    if days < n:
        real = dv[n - days:] if days > 0 else dv
    else:
        real = dv
    if not real:
        real = dv
    m = len(real)
    last3 = sum(real[-3:]) / float(min(3, m))
    mean_all = sum(real) / float(m)
    xs = list(range(m))
    # Linear trend (absolute slope and R^2).
    slope, r2 = linfit(xs, real)
    # Log-linear trend (exponential growth rate and smoothness).
    ys_log = [math.log(y + 1.0) for y in real]
    slope_log, r2_log = linfit(xs, ys_log)
    # Quality: favourites share and session length.
    fav_ratio = (fav / visits) if visits else 0.0
    session = game["avg_session_min"]
    qual = (min(fav_ratio, 0.15) / 0.15 + min(session, 30.0) / 30.0) / 2.0
    return {
        "last3": last3,
        "mean_all": mean_all,
        "r2": r2,
        "slope": slope,
        "slope_log": slope_log,
        "r2_log": r2_log,
        "qual": qual,
        "days": days,
        "visits": visits,
        "n_days": m,
    }


def score_game(f):
    """Breakout score. Higher = more likely to pass 100k in 30 days.

    Steady, compounding growth is the signal: R^2 of the linear fit
    (smoothness of the rise) times the square root of R^2 of the
    log-linear fit (smoothness of the exponential rise) times the
    daily log-growth rate, scaled by the current level and by a
    quality factor (favourites share and session length)."""
    if f["n_days"] < 3:
        # No usable trend: rank on quality x level only, at a modest
        # scale so strong new launches can appear without dominating.
        return f["qual"] * math.log1p(f["last3"]) * 0.08
    return (f["r2"] * math.sqrt(max(f["r2_log"], 0.0))
            * max(f["slope_log"], 0.0)
            * math.log1p(f["last3"]) * (0.5 + f["qual"]))


def rank_snapshot(snapshot):
    games = snapshot["games"]
    elig = [g for g in games if g["visits"] < ELIGIBLE_VISITS]
    feats = {g["id"]: features(g) for g in elig}

    # --- No-breakout week detection -------------------------------------
    # A "strong" game: smooth linear rise, positive compounding growth,
    # and a meaningful current daily level.
    n_strong = 0
    slope_logs = []
    for g in elig:
        f = feats[g["id"]]
        slope_logs.append(f["slope_log"])
        if f["r2"] > 0.7 and f["slope_log"] > 0.05 and f["last3"] > 200:
            n_strong += 1
    med_slope_log = median(slope_logs)
    if n_strong <= NO_BREAKOUT_MAX_STRONG and med_slope_log < NO_BREAKOUT_MED_SLOPE_LOG:
        return []

    # --- Rank and take the top 10 ---------------------------------------
    scored = sorted(elig, key=lambda g: (-score_game(feats[g["id"]]), g["id"]))
    return [g["id"] for g in scored[:MAX_PICKS]]


def process(in_path, out_path):
    with open(in_path, "r", encoding="utf-8") as f:
        snapshot = json.load(f)
    ranked = rank_snapshot(snapshot)
    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"ranked": ranked}, separators=(",", ":")) + "\n")


def main(argv):
    if len(argv) >= 3:
        # main.py <input> <output>
        process(argv[1], argv[2])
        return 0
    if len(argv) == 2:
        # main.py <input>  ->  /output/<id>.out
        in_path = argv[1]
        base = os.path.splitext(os.path.basename(in_path))[0]
        process(in_path, os.path.join(OUTPUT_DIR, base + ".out"))
        return 0
    # No arguments: process every .in file in /input/ (the harness
    # runs one case per sandbox, so this is normally a single file).
    in_files = sorted(
        fn for fn in os.listdir(INPUT_DIR) if fn.endswith(".in")
    )
    if not in_files:
        sys.stderr.write("no .in files in %s\n" % INPUT_DIR)
        return 1
    for fn in in_files:
        base = os.path.splitext(fn)[0]
        process(
            os.path.join(INPUT_DIR, fn),
            os.path.join(OUTPUT_DIR, base + ".out"),
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
