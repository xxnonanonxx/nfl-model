# nfl-model

NFL point-spread model built on free [nflverse](https://github.com/nflverse/nflverse-data) data,
backtested walk-forward against closing lines. Step 1 of a multi-sport modeling app.

## Usage

```bash
uv run nflmodel ingest      # download schedules + pbp 1999-now into data/nfl.duckdb (~530 MB)
uv run nflmodel backtest    # train on seasons < S, test on S, for S = 2006..now
uv run nflmodel compare     # base vs +QB vs +players on identical games (2013+)
uv run nflmodel predict     # model margin vs market for the next week's games
uv run nflmodel export      # data/out/app_data.json for the Android app (~/Projects/Android/NFL-Model)
```

Re-run `ingest` weekly: completed seasons are cached, the current season and schedules are re-downloaded.

## How it works

- `ingest.py`: `games` table (schedules, scores, closing lines) and `team_games` (per team-game
  offensive/defensive EPA per play and success rate, pass/rush split, from play-by-play).
- `features.py`: per-team EWMA ratings (half-life 10 games, spanning seasons), joined to each game
  using only games *before* kickoff (`merge_asof`, no leakage). Features = home-minus-away
  differences + home field, rest difference, division game.
- `qb.py`: starting-QB rating = time-decayed QB EPA per dropback (half-life 20 QB games), shrunk
  toward -0.10 with 250 phantom dropbacks (so rookies/backups start below average). Features: rating
  difference and "QB change" (starter vs team's recent starters; catches injuries/benchings).
  Starter IDs come from schedules (`home_qb_id`), filled about a week ahead.
- `players.py`: all non-QB players. Role = snap share over the player's active games in the team's last
  8 games (snap counts, 2012+). Missing = role x status weight (Out 1, Doubtful 0.8, Questionable 0.2)
  from that week's injury report, summed by position group (OL/WR/TE/RB/DL/LB/DB). Games before 2012 = 0.
- `backtest.py`: standardized ridge regression on home margin; ATS results at -110.
- `projections.py`: per-player stat projections = team volume x player share x efficiency x opponent factor.
  Volume: OLS of team pass/rush attempts on recent volume, opponent-allowed volume, spread and total.
  Shares (targets, non-QB carries) are EWMA over recent games, normalized so listed players get 93% of
  targets / 95% of carries; efficiency is shrunk to last season's league rates; QB rates use a rookie/backup
  prior. `project_team` is the shared formula; the app has a Kotlin port (`Projection.kt`) so QB swaps and
  injury toggles move volume to teammates in the same position bucket (RB+FB together).

Conventions: `result` = home − away score; `spread_line` = market's expected home margin.

## Progress

**2026-12-07: baseline working (verified by running it).**
- Ingested 1999–2026 (7,548 games, 14,930 team-games).
- Fixed: schedules use era team codes (STL/SD/OAK), pbp uses current (LA/LAC/LV); mapped in `features.RELOCATED`.
- Backtest 2006–2026 (5,623 games): model MAE 10.54 vs market 10.20. ATS 50.8% overall,
  52.1% at edge > 3. **Does not beat the closing line** (expected for a baseline).

**2026-12-07: QB + all-player availability added (verified by running `compare`).**

| features (2013–2026, 3,754 games) | model MAE | market MAE | ATS all | ATS edge>3 |
|---|---|---|---|---|
| base | 10.28 | 9.89 | 50.2% | 52.1% |
| + QB | 10.15 | 9.89 | 50.0% | 51.1% |
| + QB + players | 10.14 | 9.89 | 51.5% | 51.6% |

QB features close about a third of the gap to the market; player availability adds little on top (signs
are sensible: missing WR/LB/DB/RB cost points). Still not beating the close.

Known limitations:
- Backtest uses the actual starter from schedules; live, a late QB scratch would be missed (slight optimism).
- `predict` early in the week has no injury report yet (nflverse posts reports Wed–Fri); re-run `ingest` before games.
- Player value is snap share only (a starting LT and a starting slot WR weigh the same within a group).

**2026-12-07: stat projections (verified by running `export`, which runs the backtest).**
Walk-forward 2019–2026, mean absolute error per player-game vs a naive "mean of last 8 games":

| stat | model | naive |
|---|---|---|
| QB pass att / yds | 6.50 / 58.9 | 7.82 / 65.8 |
| QB pass TD / INT | 0.90 / 0.72 | 0.93 / 0.73 |
| RB/WR/TE receptions / rec yds | 1.40 / 18.1 | 1.41 / 18.3 |
| RB/WR/TE carries / rush yds | 1.14 / 6.67 | 1.17 / 6.80 |
| RB/WR/TE targets / rush TD | 1.85 / 0.108 | 1.84 / 0.106 |

Clear gains for QBs (volume uses the spread and total); for skill players the gain is small. Players who did not
play (by snap counts) count as zero, so injuries the model knows about drive part of the error.
`app_data.json` is now format 2 (adds `projection`, `home_proj`/`away_proj`, QB `rates`).

**2026-12-08: Stat Guru MVP (verified by running it).**
- `src/statguru` builds per-season SQLite files 1999–2026 plus `current.db` (injuries); the GitHub Action
  publishes them to the `statguru-data` release (hashed files, `manifest.json` last). Manual run succeeded.
- Android app in `~/Projects/Android/Stat-Guru` downloads that release; tested on the emulator (see its NOTES.md).
- Not done yet: NGS on-device fetch, the app's direct-nflverse fallback, a scheduled (not manual) Action run.

## Next steps

1. Player quality, not just usage: weight missing players by their own EPA/grades
   (e.g. receiving EPA from pbp, PFF if paid), and backup-quality for the replacement.
2. Regress ratings toward the mean between seasons; tune half-life by walk-forward.
3. Within-season retraining (weekly walk-forward) instead of per-season.
4. Compare to opening lines (need another odds source), since beating the close is the hard bar.
5. Totals model (`total_line`) with the same structure.
6. Projections: game-script share shifts (trailing teams pass more), red-zone shares for TDs, snap-based
   rather than box-score shares for new starters.
7. ~~App layer~~ done 2026-12-07: Android app in `~/Projects/Android/NFL-Model` (reads `export` output; see its NOTES.md).

## License

- **Code:** MIT, see [LICENSE](LICENSE).
- **Data is not covered by the MIT license.** Nothing in `data/` is committed. The data comes from
  [nflverse](https://github.com/nflverse/nflverse-data), and anything built from it keeps nflverse's terms:
  - Play-by-play, schedules, stats, injuries and rosters: **CC-BY-4.0**. Credit "Data: nflverse".
  - FTN charting, and participation data from 2023 on: **CC-BY-SA-4.0**. Credit "FTN Data via nflverse".
    Files built from these must also be released under CC-BY-SA-4.0.
  - NFL Next Gen Stats (`ngs_*`, and participation data before 2023): owned by the NFL. Personal,
    non-commercial use only. This repo never republishes it.
- Release files published by the Stat Guru data build list each file's license in `manifest.json`.
