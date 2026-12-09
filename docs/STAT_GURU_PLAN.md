# Stat Guru: plan

Status: written 2026-12-08. MVP built the same day: data builder, GitHub Action and release, Android app (emulator-tested). See README Progress and the app's NOTES.md for what is unverified.
SQLDelight is approved; the other non-standard dependencies in §9 still need approval.

Facts in this plan were checked on 2026-12-08 against the nflverse GitHub releases API, the nflreadr docs, the
NFL.com terms, and the local data in `data/raw/`. Anything not checked is marked **(verify)**.

## 0. Decisions already made by the owner

| Question | Answer |
|---|---|
| Where does data get built? | **GitHub Action as the main path, with a direct-fetch fallback.** A scheduled GitHub Action builds compact files. If a build is stale, the phone fetches the small nflverse files (schedules, injuries) itself. |
| Seasons on the phone | **All seasons, 1999 to now.** |
| App | **A new, separate app.** NFL-Model stays the model/picks viewer. |
| Desktop app | **Likely, later.** Build the Android app so a Compose Multiplatform desktop app can reuse it (§3.6). |
| Data repo | **Push `nfl-model` to GitHub as a public repo**; the builder and releases live there. |
| Default WP model | **`vegas_wp`**; plain `wp` stored and available as a toggle. |
| Crushing tiers | **10 / 20 / 35 pts: crushing / brutal / dagger. OT counts by default**, tagged, with an "Exclude OT" toggle. |
| NGS data | **NGS weekly aggregates, fetched on the device. Per-play pressure/coverage only for 2023+ (FTN).** No pre-2023 participation. |
| Play descriptions | **All seasons**, 1999 on. |
| App name / ID | **Stat Guru, `io.github.xxnonanonxx.statguru`.** |
| Auto-update default | **Daily, Wi-Fi only.** "Update now" works on any network. |
| Database layer | **SQLDelight** (approved), shared by Android now and desktop later. |
| Publishing `nfl-model` | **Public, including backtests and model code.** Claude creates the GitHub repo and pushes; `data/` is never committed. |

## 1. Goals and non-goals

### Goals
1. Data updates itself: games, scores, play-by-play, injuries and lines arrive with no manual export or copy.
2. Full play-by-play for every game since 1999, each play with EPA, WP and WPA, plus a win-probability chart for each game.
3. Advanced stats: the owner's **crushing plays** first, then clutch, leverage, drive EPA, situational success,
   CPOE, comebacks and collapses, and NGS-style aggregates where data exists.
4. PNG export of any chart or stat view, ready to share, in light or dark.
5. A stats-nerd workbench: search, compare players and teams, filter by situation (down, distance, quarter,
   score, field position, time), and see league rank and percentile.

### Non-goals
- **Live in-game updates.** nflverse play-by-play is rebuilt nightly, not live. Schedules and scores refresh about every 5 minutes, but plays don't.
- Betting picks and the spread model. These stay in NFL-Model, and Stat Guru doesn't duplicate them.
- Accounts, sync, ads, analytics or tracking (house rules).
- **Google Play release.** The app is a personal sideload. Play would make it commercial, which conflicts with NGS-derived data (§2.3).
- **Scraping nfl.com, nextgenstats.nfl.com, ESPN or PFR.** Their terms forbid it (§2.3), so only nflverse files are used.
- **Tablet and foldable layouts** beyond what Compose gives for free. The target is the S26 Ultra's phone screen.
- **Our own EPA or WP models.** We use nflverse's `epa`, `wp` and `vegas_wp` as published.

### MVP: about one week of work
1. Python builder plus GitHub Action. Every night it publishes per-season SQLite files and a manifest.
2. Android app: first-run download of all seasons, daily background updates, and fallback to nflverse schedules
   and injuries when the build is stale.
3. **Games:** season/week browser, scores and lines, and the injury list for upcoming games.
4. **Game detail:**
   - WP chart with crushing plays marked
   - play list with EPA, WP before and after, and WPA
   - drive summary
   - the game's crushing plays, comeback or collapse tag, and excitement index
5. **Crushing plays leaderboard:** by team, by player and by season.
6. **Basic leaderboards** (QB EPA/play, CPOE, success rate, rushing and receiving EPA), with league rank and
   percentile, for a chosen season.
7. **PNG export** with a share sheet, for the WP chart and any leaderboard.

### Stretch, after the MVP (in rough order)
1. Player and team pages: career, season splits, game logs, and charts of a metric over time.
2. Situation filter builder: down, distance, quarter, score, field position, time and garbage-time toggle, with ranks.
3. Compare: two to four players or teams side by side, on a radar chart or bars.
4. Clutch rating, leverage-weighted value, comeback and collapse explorer, and drive EPA charts.
5. FTN charting views: play action, RPO, screens, blitz, drops, interception-worthy throws, catchable balls (2022 onward).
6. NGS weekly aggregates: time to throw, separation, cushion, RYOE, xYAC.
7. Pressure and coverage from participation data, for past seasons only (§2.2).
8. Saved views (favorite filters), a home-screen widget, and more export sizes.

## 2. Data sources

### 2.1 Feeds

Sizes and update times come from the GitHub releases API on 2026-12-08. The `nflverse-data` repo's license is
**CC-BY-4.0**.

| Feed (nflverse release tag) | Seasons | Freshness (observed or documented) | Size | License / owner | Powers |
|---|---|---|---|---|---|
| `pbp` (`play_by_play_YYYY`, 372 columns) | 1999+ | Nightly in season. Last build 2026-12-08 05:31 UTC; `timestamp.json` gives the time. All past seasons were rebuilt 2026-11-28. | Full season: 22 MB parquet or 19.6 MB csv.gz. 2026 to date: 15.4 MB. Trimmed: 2.6 MB parquet, 13.4 MB SQLite. | CC-BY-4.0 (nflverse; nflfastR models) | Play-by-play, EPA, WP, WPA, vegas WP, CPOE, xpass, xYAC, drives, crushing plays, every pbp metric |
| `schedules` (`games.csv.gz`) | 1999+ | About every 5 minutes in season (last 08:45 UTC) | 0.5 MB | CC-BY-4.0 | Schedule, scores, spread/total/moneyline, QB starters, stadium, weather |
| `injuries` (`injuries_YYYY`) | 2009+ | Daily, 07:00 UTC. Reports are posted Wednesday to Friday. | 0.1 MB | CC-BY-4.0 | Injury list on game and team pages |
| `stats_player` / `stats_team` | 1999+ | Nightly | Weekly table about 0.9 MB per season | CC-BY-4.0 | Box-score totals, cross-check of our aggregates |
| `snap_counts` | 2012+ | Daily (last 2026-12-07) | 0.2 MB per season | CC-BY-4.0 (from PFR) | Snap share on player pages |
| `ftn_charting` | 2022+ | Every 6 hours, about 48 hours after each game (2026 has weeks 1–13) | 0.6 MB per season | **CC-BY-SA-4.0**, attribute "FTN Data via nflverse" | Play action, RPO, screen, blitzers, pass rushers, out of pocket, drops, catchable, contested, interception-worthy, throwaway |
| `pbp_participation` | 2016–2025 | **Published only after the season** (2025 file posted 2026-02-10). Not updated in season. | 3–4.7 MB per season | Before 2023: from NFL NGS (NFL-owned). 2023+: FTN (CC-BY-SA-4.0) | Per-play `was_pressure`, `time_to_throw` (about 43% filled), coverage type, man/zone, personnel, formation, box count, routes |
| `nextgen_stats` (`ngs_passing`, `ngs_receiving`, `ngs_rushing`) | 2016+ | Nightly, 3–5 am ET (2026 has weeks 1–13) | 0.3–1.2 MB each (all seasons in one file) | **NFL-owned** (NFL Next Gen Stats via nflverse) | **Weekly player aggregates only:** time to throw, aggressiveness, air-yard stats, NGS CPOE, separation, cushion, xYAC, RYOE, 8+ in box |
| `players` / rosters | all | Daily | about 3.6 MB | CC-BY-4.0 | Search, names, positions, headshot URLs (not used, so no network for images) |

### 2.2 What's impossible without tracking data

Player-tracking data at 10 Hz is NFL-owned and not public. The NFL Big Data Bowl releases a few weeks of it
under competition terms, which is not usable here. Without it:

- **Per-play separation, cushion, receiver openness, route depth, player speed.** Only the NGS weekly
  per-player *averages* exist, so these can't be filtered by situation.
- **Per-play pressure, time to throw and coverage for the current season.** Participation data arrives only
  after the Super Bowl. In season, FTN gives blitzers and pass rushers but **no pressure flag**.
- **Pressure credited to individual pass rushers,** and pass-block or run-block win rates (ESPN's are proprietary).
- **RYOE and expected completion per play from player locations.** NGS publishes only weekly aggregates.
  nflverse's per-play `cpoe` and `xyac` come from non-tracking models, which are a different thing and are labeled as such.
- **Tackle probability, pursuit, defender distance at catch.**

### 2.3 Legal use

- **nflverse pbp, schedules, stats and injuries (CC-BY-4.0).** Fine to use and redistribute with attribution.
  The app's About screen and every exported PNG carry "Data: nflverse".
- **FTN charting, and participation 2023+ (CC-BY-SA-4.0).** Share-alike: our published files that contain
  FTN-derived columns must also be CC-BY-SA-4.0, with "FTN Data via nflverse" attribution. The public release
  states this. **(verify)** the exact attribution string; nflreadr docs and nflverse release text word the FTN
  domain differently.
- **NFL Next Gen Stats.** NFL.com terms (updated 2024-05-16) allow personal, non-commercial use only, forbid
  "systematic retrieval of data" without consent, and claim ownership of displayed "data, analytics,
  algorithms". No public NGS API or developer license was found. So:
  - The app never contacts nfl.com or nextgenstats.nfl.com.
  - NGS-origin tables (`ngs_*`, and participation before 2023) are **not republished** in our GitHub release.
    The phone fetches the small `ngs_*.csv.gz` files from nflverse itself (the stretch milestone), for personal use only.
  - Pre-2023 participation is parquet only (about 3 MB per season). It stays out of scope unless the owner
    approves a parquet reader or a separate private path. Owner decided: not included (§0).
  - The app never uses "Next Gen Stats", NFL shields or team logos in its name, icon or exports. It uses team
    abbreviations and a neutral color per team.
- If the app ever went to Play, NGS-derived features would have to be removed first.

## 3. Architecture

### 3.1 Options compared

| | A. Phone fetches nflverse files | **B. Scheduled job builds compact files (recommended, as GitHub Action + fallback)** | C. All computation on phone | D. Job on the Umbrel home server |
|---|---|---|---|---|
| What happens | App downloads full pbp parquet/csv.gz and computes metrics in Kotlin | Python on a GitHub runner downloads nflverse, computes all metrics, publishes per-season SQLite + manifest; app downloads changed files | Like A, plus the app derives everything (no precomputed aggregates at all) | Like B, but on the Umbrel at home |
| First sync, all seasons | about 550 MB | **about 120 MB** (gzipped SQLite, about 4.2 MB per season) | about 550 MB | about 120 MB |
| Weekly update in season | about 22 MB (whole current season again, every refresh) | **about 3–5 MB** (current season + current-week file) | about 22 MB | about 3–5 MB |
| Freshness | Same as nflverse | nflverse + under 3 h (job runs after the 05:30 UTC pbp build) | Same as nflverse | nflverse + under 3 h, **only on home Wi-Fi** unless a VPN is set up |
| Battery and CPU on phone | High: parsing 372-column files, recomputing aggregates over 1.4 M plays | **Low:** unzip and copy SQLite | Highest | Low |
| Extra dependency | Parquet reader (heavy, non-AndroidX), or a slow CSV path | **None.** Android reads SQLite natively. | Parquet reader | None |
| Metric definitions | Rewritten in Kotlin; two copies drift | **Once, in Python** | Rewritten in Kotlin | Once, in Python |
| Upstream breakage | Breaks on the phone | Caught by the builder's checks; phone keeps last good data | Breaks on the phone | Caught on the server |
| Cost | Free | Free (public repo Actions minutes) | Free | Free, but uses the home server |
| Privacy | Phone talks to GitHub only | Phone talks to GitHub only (same) | Same as A | Phone talks to LAN only |
| Maintenance | Low on the server side, high in Kotlin | One workflow file; a public repo goes idle after 60 days of no activity (§9) | Highest | The home server becomes a dependency |

**Rejected:**
- **A.** Five times the first download, a full re-download on every refresh, a non-AndroidX parquet library,
  and every metric written twice.
- **C.** Everything wrong with A, plus heavier on-phone CPU, and no shared validation with Python.
- **D.** Updates only at home, and it adds load and uptime duties to the Umbrel. It stays a fallback host if
  GitHub ever becomes unsuitable: the same builder code runs there unchanged.

**Recommended: B on GitHub Actions, plus a narrow direct fetch (the owner's choice).** The direct fetch covers
only the small, time-sensitive nflverse files (schedules about 0.5 MB, injuries about 0.1 MB) when our build is
stale. Play-by-play metrics stay at the last good build and are marked stale.

### 3.2 Diagram

```
                nflverse-data GitHub releases (CC-BY-4.0 / FTN CC-BY-SA)
   pbp (nightly ~05:30 UTC) · schedules (5 min) · injuries (07:00) · ftn (6 h) · stats · snaps
        │                                                     │
        │ download if timestamp.json changed                  │ fallback only: games.csv.gz,
        ▼                                                     │ injuries_YYYY.csv.gz
┌──────────────────────── GitHub Action (daily 08:17 UTC in season, weekly off-season) ─┐
│ uv run statguru build                                                                 │
│  1. nflmodel ingest (reuse; raw cache restored from actions/cache)                    │
│  2. statguru.metrics  → per-play flags (crushing, leverage, garbage, drive ids…)       │
│  3. statguru.aggregates → player/team season + game tables, ranks for default views   │
│  4. statguru.export   → season_YYYY.db.gz, league.db.gz, current.db.gz                │
│  5. checks (schema, row counts, Σwpa per game, golden games)  ── fail → no publish    │
│  6. gh release upload (content-hashed names), then manifest.json LAST                 │
│  7. commit data-status.json (keeps repo "active", records build)                      │
└──────────────────────────────────────────────┬────────────────────────────────────────┘
                                               │ HTTPS GET (release download URLs, no API, no token)
                                               ▼
┌──────────────────────────────── Stat Guru (Android) ──────────────────────────────────┐
│ WorkManager daily (unmetered by default) + "Update now"                               │
│  manifest.json → diff sha256 vs local → download changed files to cache               │
│  → verify sha256 + schema_version → import into stats.db in one transaction           │
│  → if manifest stale (>36 h in season) → direct fetch schedules + injuries            │
│ stats.db (framework SQLite, read-mostly) ── queries ── Compose screens ── PNG export  │
└───────────────────────────────────────────────────────────────────────────────────────┘
```

### 3.3 Published files (schema v1)
- `manifest.json` has these fields:
  - `format`, `schema_version` and `built_at`
  - the nflverse timestamps used
  - per file: `name`, `season`, `sha256`, `bytes`, `rows` and `license`
- `season_YYYY.db.gz`, one per season, with tables:
  - `plays`: about 45 trimmed columns, the computed flags, and `desc`
  - `drives`
  - `games`: per-game WP summary, excitement, comeback/collapse
  - `player_games` and `team_games`
  - `crushing_plays` (a view or table)
  - `ftn` for 2022+, joined by `nflverse_game_id` and `play_id`
- `league.db.gz`: players, teams, season-level player and team aggregates, and default-view ranks and percentiles.
- `current.db.gz`: this season's schedule, lines, injuries and snap counts. Small, and changes daily.
- Filenames carry the content hash (`season_2026.3f9a….db.gz`). The manifest is uploaded last, so a phone
  never sees a half-published set. The job keeps the last two sets and deletes older assets.

### 3.4 Network rule
The app needs `INTERNET` for this feature, which is a deliberate break of the no-network default.
- **Hosts contacted:** only `github.com`, `objects.githubusercontent.com` (release asset redirects) and
  `raw.githubusercontent.com` if used. Nothing is ever uploaded.
- **No tracking:** no identifiers, no cookies, no third-party SDKs. The HTTP client is `HttpURLConnection`.
- **Settings:**
  - "Auto-update: daily on Wi-Fi (default) / any network / off". Off means fully offline.
  - "Update now".
  - Last update time and source.
- Privacy note: GitHub sees the phone's IP address when it downloads. No privacy policy is needed for a
  personal sideload, but the About screen states this.

### 3.5 Extend or replace, and Python reuse
- **New app**, as the owner decided: `~/Projects/Android/Stat-Guru/`, app ID `io.github.xxnonanonxx.statguru`
  (permanent once installed; confirmed by the owner, §0).
  - Same stack as NFL-Model: Kotlin, Compose, Material 3, Temurin 21 via mise.
  - minSdk 29. Saving to Pictures through MediaStore needs no permission from API 29 up. The owner's phone is far above this.
- NFL-Model is untouched. Later, NFL-Model could read Stat Guru's update files to drop its manual import, but that's out of scope.
- **Python is the single source of truth for metrics.** New package `src/statguru/` in this repo, next to `nflmodel`:
  - `ingest`: reuses `nflmodel.ingest` downloads and the raw cache, and adds ftn, stats_player and players.
  - `metrics.py`: every per-play definition (crushing, leverage, garbage time, success, attribution).
  - `aggregates.py`: player/team/game tables, qualifiers, ranks.
  - `export.py`: SQLite writers, manifest, checks.
  - `golden.py`: expected values for tests on both sides.
- **Kotlin computes nothing that defines a metric.** It runs SQL `SUM/COUNT/AVG` over precomputed per-play
  columns for situational filters, and ranks results in Kotlin (no reliance on SQLite window functions, whose
  availability varies by Android version **(verify)**).
  - Situational CPOE, for example, is `AVG(cpoe)` over the filtered plays.
  - Leverage-weighted values use the stored per-play `leverage`.
- **Module layout (for the later desktop app):**
  - `:core`: pure Kotlin, no Android APIs. Updater logic, manifest parsing, the database interface and queries,
    the metric registry and ranks. The HTTP client and file paths sit behind small interfaces.
  - `:app`: Android only. Compose screens, WorkManager, FileProvider, MediaStore.
  - The Compose screens and Canvas charts use only common Compose APIs where possible, so they can move into a
    shared UI module when desktop starts.
- **Parity tests:** Python writes `golden.json` (query → expected value) next to a small fixture DB. Kotlin unit
  tests run the same queries and must match within 1e-6. This is the pattern NFL-Model already uses (5 Kotlin-vs-Python tests).

### 3.6 Desktop app (later)
- **Approach: Compose Multiplatform for desktop (JVM).** JetBrains `compose-multiplatform` v1.13.0
  (2026-12-01, Apache-2.0). It reuses `:core`, the screens and the charts. It reads the same published files and
  `manifest.json`, so the Action and Python builder don't change.
- **Rejected for desktop:**
  - A Python web app with DuckDB: it reuses the Python, but the UI would be a second, separate app.
  - A native Qt/C++ app: it fits the Omarchy desktop, but everything above the data files is rewritten.
- **Database layer:** Android's framework SQLite doesn't exist on desktop. Owner chose SQLDelight:
  - **SQLDelight** 2.4.1 (2026-10-06, Apache-2.0): typed SQL with Android and JVM drivers. It replaces framework SQLite in the MVP.
  - A small `StatsDb` interface in `:core`: framework SQLite on Android, and the `sqlite-jdbc` driver on desktop later.
- **Desktop differences:**
  - The updater runs on app start and on a timer, with no WorkManager.
  - Export saves a PNG file or copies to the clipboard, with no share sheet.
  - Storage and network are not tight on a desktop, so the screens can use wider layouts and multi-season queries.
- **Packaging:** Compose Desktop's native packaging for Linux (deb/rpm; AppImage) on Omarchy **(verify)**: what
  `jpackage` supports there, and whether an Arch package is better.

## 4. Metric catalog

Conventions:
- WP is from the perspective of a named team. `Δ_T` is the change in team T's win probability on one play.
- nflverse gives `wpa` and `vegas_wpa` (posteam view) and `vegas_home_wpa`. Home view: `home_wp_post − home_wp`.
  For 2025, `|wpa|` matches `|home_wp_post − home_wp|` to within 9e-5 on average.
- **Default WP model: `vegas_wp`** (spread-informed, better calibrated early in games). `wp` is stored too, and
  the app has a toggle (owner decision, §0).
- "Qualified" uses the NFL's per-team-game thresholds (passers 14 attempts, rushers 6.25 carries, receivers
  1.875 receptions per team game) **(verify)**.

### 4.1 Crushing plays (owner's definition)

- **Inputs:** `game_id`, `play_id`, `home_team`, `posteam`, `vegas_home_wp`, `vegas_home_wpa` (or `home_wp`,
  `home_wp_post`), `qtr`, `game_seconds_remaining`, `play_type`, `interception`, `fumble_lost`, `fourth_down_failed`,
  `safety`, `touchdown`, `td_team`, `return_touchdown`, `field_goal_result`, `extra_point_result`,
  `two_point_conv_result`, `penalty`, `penalty_team`, `yards_gained`, `sack`, `desc`, final score.
- **Formula:**
  - Δ_home = `vegas_home_wpa`. Δ_T = Δ_home if T is home, else −Δ_home.
  - The play is **crushing against T** (beneficiary: the opponent) when Δ_T ≤ −0.10.
  - Stored unrounded; exactly 0.100 counts.
- **Tiers** (names are the owner's call): ≥ 10 pts *crushing*, ≥ 20 *brutal*, ≥ 35 *dagger*.
- **Expected volume:** 2025 had 1,026 plays at |vegas_wpa| ≥ 0.10, about 3.6 per game, and 1,451 with plain
  `wpa` (about 5.1 per game).
- **Edge cases:**
  - **Game-ending plays.** nflverse's post-play WP doesn't snap to 0 or 1. The Minneapolis Miracle
    (2017_19_NO_MIN, Diggs 61-yard TD as time expired) has `home_wp_post` 0.953, not 1.0.
    - Rule: on the last scrimmage play of a game, set post WP to 1, 0 or 0.5 from the final result. Store
      `wpa_adj`, and use `wpa_adj` everywhere.
    - Diggs' play becomes +0.747 (wp) or +0.88 (vegas).
  - **Overtime.** In 2025, 67 of 340 OT plays (20%) crossed 10 pts, versus about 3% overall. Sudden-death states
    swing hard by design.
    - Counted, but tagged `ot = 1`.
    - Leaderboards default to **including** OT, with a toggle "Exclude OT" and an OT column, so OT-inflated
      totals are visible.
    - Optional stricter OT threshold (15 pts) as a setting, not the default.
  - **Garbage time.**
    - WP swings are small when a game is decided, so crushing plays largely limit themselves.
    - Still flag `garbage = 1` when T's pre-play WP is < 0.05 or > 0.95 and both pre and post stay on the same
      side of that band.
    - Those plays are excluded by default. A 0.97 → 0.86 drop crosses back into the band and still counts.
  - **Cause class**, so turnovers and big gains can be separated. First match wins:
    1. `turnover`: interception, fumble lost, turnover on downs, blocked punt/FG, safety.
    2. `special_teams`: return TD, missed/blocked FG or XP, muffed punt, onside recovery.
    3. `big_play`: offensive gain ≥ 20 yards or offensive TD.
    4. `penalty`: a flag decides the play's WPA (e.g. DPI); includes no-play rows.
    5. `sack`.
    6. `conversion`: a converted 3rd/4th down or 2-pt try. SB LI's biggest swing was NE's tying 2-pt pass, −0.245 vegas WP for ATL.
    7. `other`: e.g. clock run-off on a kneel.
  - **Blame and credit.** Victim unit: offense if the victim had the ball (turnover, sack, failed 4th), else
    defense or special teams. Player credit goes to the beneficiary's involved IDs (passer/receiver/rusher, or
    interception/fumble-recovery/sack player columns).
  - **Rows without a snap** (`play_type` NA, end of quarter, timeouts, two-minute warning) are excluded.
    - nflverse gives these rows WPA of about 0, apart from clock effects.
    - **Halftime:** the end-of-Q2 row is excluded, so the second-half kickoff swing isn't counted as a play.
  - **Scoring play + PAT + kickoff.** Each is its own play. A TD that, with its PAT, swings 12 pts may show as
    9 + 3. Handled by the *Drive swing* metric (4.4), not by merging plays.
- **Validation:**
  1. Recompute Δ from `home_wp`/`home_wp_post` and compare with nflverse `wpa` (2025 mean absolute difference 9e-5).
  2. Every game: Σ `wpa_adj` over plays = final WP − opening WP, within 1e-3.
  3. Golden games, re-run each build:

     | Game | Expected (checked 2026-12-08) |
     |---|---|
     | 2017_19_NO_MIN | 7 crushing plays; top = Diggs TD, vegas +0.88 |
     | 2016_21_NE_ATL (SB LI) | ATL max WP 0.994 → collapse; 6 crushing plays; top = NE 2-pt, vegas −0.245 for ATL |
     | 2022_15_IND_MIN (33-0) | MIN min WP 0.001 → comeback; 12 crushing plays on vegas WP, 7 on wp; top = OT completion +0.265 |

  4. Compare one season's counts per team against an independent recount in DuckDB SQL written separately from `metrics.py`.

### 4.2 Win-probability chart (per game)
- **Inputs:** `game_seconds_remaining`, `qtr`, `vegas_home_wp` / `home_wp`, `wpa_adj`, crushing flags, scores.
- **x-axis** = elapsed seconds (3600 − remaining; OT adds 600, or 900 in older seasons, by `qtr`).
- **y-axis** = home WP from 0 to 1, with a 50% line.
- Home team in its color above 50%, away below. Crushing plays are dots with tier size; tap one for the play.
- **Validation:** visual comparison against nflverse/rbsdm game charts for the three golden games. Point counts
  equal snap plays per game.

### 4.3 Comeback and collapse detection
- **Inputs:** per-game min/max WP per team (`wpa_adj` path), the result, the max point deficit.
- **Formula:**
  - Comeback for T if T won and min WP_T ≤ 0.10.
  - Tiers: ≤ 0.05 *big*, ≤ 0.01 *historic*.
  - Collapse is the mirror: lost with max WP ≥ 0.90. Same tiers.
  - Also store the largest point deficit overcome. Ties count as half.
- **Validation:** SB LI (NE min WP 0.006), 2022_15_IND_MIN (MIN 0.001), the Minneapolis Miracle (NO max).
  Cross-check the top-20 deficit comebacks with Wikipedia's list of largest NFL comebacks, checked by hand, not scraped.

### 4.4 Drive EPA and drive swing
- **Inputs:** `fixed_drive`, `fixed_drive_result`, `epa`, `wpa_adj`, `drive_play_count`, `drive_time_of_possession`, start yard line.
- **Formula:**
  - Drive EPA = Σ epa over the drive's plays.
  - Drive swing = Σ wpa_adj, including the PAT and the following kickoff.
  - Drive success = points scored or Drive EPA > 0.
  - "Crushing drive" = drive swing ≥ 20 pts against the team.
- **Validation:** drive results equal nflverse `fixed_drive_result`. The sum of drive EPA per team-game equals
  the existing `team_games` EPA × plays.

### 4.5 Success rate by situation
- **Inputs:** `success` (EPA > 0), `down`, `ydstogo`, `qtr`, `game_seconds_remaining`, `score_differential`,
  `yardline_100`, `goal_to_go`, `pass`, `rush`, `garbage`.
- **Buckets:**
  - Distance: 1–2, 3–6, 7–10, 11+.
  - Field position: own 1–20, own 21–50, opp 49–21, red zone 20–1, goal-to-go.
  - Score: down 9+, down 1–8, tied, up 1–8, up 9+.
  - Time: two-minute drill, last 5 minutes of Q4 within one score.
- **Formula:** mean(success) over filtered plays, with n shown. Ranks only among teams/players meeting a
  per-filter minimum: 50 plays for teams, scaled for players.
- **Validation:** season team EPA/play and success rate within 0.001 of an independent DuckDB query, and close
  to rbsdm.com values (spot check, not scraped).

### 4.6 CPOE
- **Inputs:** `cpoe` (nflverse model, available where air yards exist, roughly 2006+ **(verify)** first season
  with non-null), `passer_player_id`, filters.
- **Formula:** mean(cpoe) over attempts with non-null cpoe; shown with n.
- NGS's `completion_percentage_above_expectation` is a different (tracking-based) model, shown separately as
  "NGS CPOE (weekly)" in the stretch.
- **Validation:** season QB CPOE against the nflverse `stats_player` passing CPOE column if present **(verify
  column)**, and against rbsdm.com for a few QBs.

### 4.7 Leverage index and leverage-weighted player value
- **Inputs:** game state (`qtr`, `game_seconds_remaining` binned to 2-minute steps, `score_differential` capped
  ±21, `down`, `ydstogo` bucket, `yardline_100` bucket), `wpa_adj`, `epa`.
- **Formula:**
  - LI(state) = mean |wpa_adj| for that state ÷ league mean |wpa_adj|, over 2006–last completed season.
  - Shrunk toward neighbor bins for sparse states (states with < 50 plays borrow from the coarser bin).
  - Stored per play as `leverage`.
- **LWV (leverage-weighted value)** = Σ (epa × leverage) / Σ leverage × plays, i.e. EPA weighted by how much the
  moment mattered. Shown alongside raw EPA and WPA.
  - Attribution: passer gets `qb_epa` on dropbacks; rusher on rushes; targeted receiver on targets.
  - Defense: team level only. Individual defenders only for sacks, interceptions and forced fumbles.
- **Validation:** LI averages 1.0 league-wide by construction (test). LI is highest for late, close,
  4th-quarter states (sanity test on a hand-picked set of states). Year-to-year stability is reported, not tuned.

### 4.8 Clutch rating
- **Inputs:** `leverage`, `epa`, attribution as in 4.7.
- **Formula:**
  - Clutch = EPA/play on high-leverage plays (LI ≥ 1.5) − EPA/play on all other plays.
  - Shrunk toward 0 with k = 100 phantom high-leverage plays.
  - Also **Clutch WPA** = Σ wpa_adj on LI ≥ 1.5 plays.
  - The app labels it "mostly noise year to year" with the measured year-to-year correlation.
- **Validation:** shrinkage test (players with few high-leverage plays sit near 0). Report the year-to-year r
  on 2010–2025. Spot-check a few well-known late-game QBs for sign, not exact values.

### 4.9 Excitement index and game control
- **Excitement** = Σ |wpa_adj| over a game. Game control for T = mean WP_T over plays (time-weighted).
- **Validation:** golden games rank in the season's top 5% for excitement.

### 4.10 Pass rate over expected (PROE)
- **Inputs:** `pass`, `xpass` (nflverse model), excluding garbage time and 2-minute drills.
- **Formula:** PROE = mean(pass − xpass). Ranks by team and situation.
- **Validation:** team-season values close to rbsdm.com.

### 4.11 YAC over expected (per play, non-tracking)
- **Inputs:** `yards_after_catch`, `xyac_mean_yardage`, `xyac_epa`.
- **Formula:** YACOE = mean(yac − xyac_mean_yardage) over completions with non-null xyac.
- Labeled as the nflverse model, distinct from NGS xYAC.

### 4.12 FTN charting rates (2022+, stretch)
- **Inputs:** ftn columns joined on `nflverse_game_id` and `nflverse_play_id`.
- **Rates** of `is_play_action`, `is_rpo`, `is_screen_pass`, blitz (`n_blitzers ≥ 1`), `n_pass_rushers ≥ 5`,
  `is_qb_out_of_pocket`, drop rate (`is_drop` / targets), catchable-ball rate, interception-worthy rate.
  EPA/play split by each flag.
- **Validation:** join rate ≥ 99% of pbp pass and rush plays per season (test), and rates in plausible ranges.

### 4.13 Pressure and coverage (participation, past seasons only, stretch)
- **Inputs:** `was_pressure`, `time_to_throw`, `defense_coverage_type`, `defense_man_zone_type`.
- Pressure rate allowed and generated, EPA under pressure, man vs zone splits.
- 2023–2025 only (FTN origin, CC-BY-SA). Pre-2023 is excluded (owner decision, §0).
- Shown with "not available for the current season until after the Super Bowl".

### 4.14 NGS weekly aggregates (stretch)
- Time to throw, aggressiveness, separation, cushion, RYOE/att, 8+ in box %, NGS xYAC.
- Weekly or season views only; **no situational filtering possible** (§2.2).
- Fetched by the phone directly from nflverse (`ngs_*.csv.gz`, under 2 MB total), not republished.

### 4.15 League ranks and percentiles (all views)
- Computed for qualified players/teams in the current filter.
- Rank 1 = best, with the metric's direction stored in a metric registry (`higher_is_better`).
- Ties share a rank. Percentile = (N − rank) / (N − 1).
- Default-view ranks are precomputed in `league.db`; filtered views rank on the phone.

## 5. Screens and navigation

Bottom navigation with four tabs: **Games, Leaders, Explore, More**. There is a search icon in every top app bar.
Phone portrait first; landscape allowed for charts.

| Screen | What it shows |
|---|---|
| Games | Season and week pickers. Game cards show score or kickoff, spread/total, comeback/collapse badge and excitement. Upcoming games show injury counts. |
| Game detail | Header (score, line, result vs spread). **WP chart** with crushing dots. Tabs: Plays, Drives, Crushing, Box, Injuries. Export button. |
| Plays (in game) | Each play: clock, down & distance, description, EPA, WP before → after, WPA bar. Crushing rows tinted. Filter chips (scoring, turnovers, crushing, team). |
| Play sheet | Bottom sheet for one play: full description, EPA, WPA, leverage, cause class, FTN tags if any, and its point on the WP chart. |
| Leaders | Metric picker (EPA/play, success, CPOE, crushing plays for/against, clutch, LWV, PROE…), season, position. Rank, value, percentile bar, n. Export. |
| Crushing plays | League list and per team/player, with tier, cause class, OT and garbage toggles. Season trend chart. |
| Search | Players (all eras), teams, games ("KC 2023 week 5"). Recent searches stored locally. |
| Player page | Bio line, season table, career chart of any metric, game log, splits, crushing plays involved, ranks. |
| Team page | Season record, offense/defense metrics with ranks, WP comebacks/collapses, crushing for/against, schedule. |
| Explore (situation builder) | Chips for down, distance, quarter, score, field position, time, home/away, garbage toggle, seasons range. Pick players/teams or "league". Result table with ranks and a chart. Save view. |
| Compare | Two to four players or teams; metric list with bars, a radar of percentiles, same filters as Explore. |
| More | Data status (last build, nflverse timestamps, source used, storage used), Update now, auto-update setting, theme, WP model toggle, About and attributions, licenses. |

### Chart export (PNG)
- **Rendering:**
  - Each exportable view has an "export frame" composable: title, subtitle (season/filters), the chart or table,
    legend, and a footer ("Stat Guru · Data: nflverse" + "FTN Data via nflverse" when FTN columns are used).
  - It is captured with Compose's `rememberGraphicsLayer()` + `toImageBitmap()` (Compose 1.7+, part of the
    Compose BOM already used), then `Bitmap.compress(PNG)`.
  - The capture is drawn off-screen at a fixed size, not the visible screen, so output doesn't depend on the
    device's font size or scroll position.
- **Export sheet options:**
  - Size: 1080×1350 (4:5, default), 1080×1080, 1920×1080, rendered at density 2.625 for crisp text.
  - Theme: Light / Dark / Match app.
  - Include filters line: on/off.
- **Share:**
  - The PNG is written to `cacheDir/exports/`, shared via `FileProvider` (androidx.core) and `ACTION_SEND`
    with `ClipData` and read permission.
  - "Save to Pictures" goes through MediaStore (no permission on API 29+).
  - Old exports in the cache are deleted after 24 h.
- Animations are finished before capture: the export frame is static, with no animation.
- Large-font check: the export frame uses fixed sp-to-px scaling inside the image, and the sheet itself honors system font scale.

## 6. Storage on the device

Measured on the 2025 season: 48,771 plays.

| Item | Per season | All 28 seasons (1999–2026) |
|---|---|---|
| Trimmed plays, with description, as SQLite with 4 indexes (as measured, unoptimized) | 13.4 MB | about 375 MB |
| Same, after planned slimming: integer codes for teams and play types, EPA/WP stored as scaled integers, description in a separate table | target about 8 MB **(to measure in M1)** | about 225 MB |
| Without play descriptions | about 8.8 MB unoptimized | about 250 MB |
| Download (gzip), first sync | about 4.2 MB | about 120 MB |
| `league.db` (players, aggregates, ranks) | | about 15–25 MB (estimate) |
| Current-week file, weekly update | | about 1–3 MB, plus about 4 MB current season |

- **Target:** under 300 MB on the device for everything, and under 150 MB downloaded on first run.
- Old seasons never change unless nflverse rebuilds them. That happened 2026-11-28, when all seasons were re-released.
- Only files whose hash changed are downloaded. A full nflverse rebuild costs one full re-download (about 120 MB), on Wi-Fi only.
- First run: Wi-Fi recommended, with a progress screen. The current season downloads first so the app is usable within seconds; history follows in the background.
- More → Data status shows storage used, and a "Remove play text before 2010" option if space matters.

## 7. Testing

### Metrics (Python, pytest)
- **Pass-through checks:** `epa`, `wp` and `vegas_wp` in our files equal nflverse values exactly, for a sample
  of plays from every season.
- **Invariants:**
  - Σ wpa_adj per game equals final minus opening WP.
  - LI mean is 1.0.
  - Crushing flags are symmetric (a play crushing T is a gain for the opponent).
  - No crushing flags on non-snap rows.
- **Golden games** (§4.1 table) asserted on every build.
- **Independent recount:** crushing counts per team for one season, recomputed in a separate SQL file.
- **Comparison with public values (manual, documented in the test notes):** a few team and QB EPA/play, success
  and CPOE values against rbsdm.com.

### Parity (Kotlin unit tests)
- A fixture DB (one week of one season, built by Python) plus `golden.json` live in `app/src/test/resources`.
- Kotlin queries for leaderboards, filters and ranks must match within 1e-6.

### Auto-update, offline
- The JVM unit tests drive the updater against a local HTTP server: the JDK's built-in
  `com.sun.net.httpserver`, so no new dependency. The server serves fixture manifests and files.
- Cases:
  - fresh install
  - nothing changed (no downloads)
  - one season changed
  - checksum mismatch
  - truncated file
  - server 404/500
  - schema version newer than the app (keep old data, show "update app" banner)
  - stale manifest → fallback to schedules/injuries fixtures
  - interrupted import (the DB stays at the previous version)
- **Emulator:** a debug-only setting points the base URL at `adb reverse tcp:8000` to
  `python -m http.server` serving `dist/` from a local `statguru build`. Then:
  - airplane mode (no crash; stale banner)
  - metered network (WorkManager defers)
  - app killed mid-download (resumes or restarts cleanly)
- **Upgrade:** install the previous app version with data, install the new one, and confirm data and settings are kept (house rule).

### Action
- `workflow_dispatch` dry run with publish disabled. The same `uv run statguru build` runs locally first.
- The build fails, and publishes nothing, if checks fail.

### UI
- Compose UI tests for navigation and export (the bitmap is not empty, has the expected size, and the share
  intent is built).
- Manual checks on the emulator: light, dark, font scale 2.0, release (R8) build.

## 8. Milestones

Every milestone is done only when:
- build, unit tests and lint pass (`mise x -- ./gradlew assembleDebug testDebugUnitTest lintDebug assembleRelease`;
  `uv run pytest` for Python)
- it has been tried on emulator-5580, **including the release build**
- UI is checked in light, dark and 2.0 font scale
- `NOTES.md` (app) and this repo's README progress are updated, including what's unverified (e.g. not yet on the S26 Ultra)

| # | Milestone | Done when |
|---|---|---|
| M0 | Approvals and setup (owner) | Answers to §11. Dependencies in §9 approved or declined. GitHub repo chosen and created by the owner. App ID fixed. |
| M1 | Python builder (about 1.5 days) | `uv run statguru build` writes schema v1 files for 1999–2026 to `dist/`, with crushing, WP, comeback/collapse, drives, leverage, default aggregates and manifest. pytest invariants and golden games pass. Sizes measured and recorded in the README. |
| M2 | GitHub Action (about 0.5 day) | Scheduled and manual workflow publishes a release with hashed files and the manifest last. One real scheduled run verified. Failure path tested (forced check failure publishes nothing). `data-status.json` committed. |
| M3 | App skeleton + updater (about 1.5 days) | New project builds. First-run download with progress. Daily WorkManager job. Hash diffing, atomic import, fallback fetch of schedules and injuries. All offline updater tests pass. Data status screen. |
| M4 | Games + game detail + export (about 1.5 days), **MVP complete** | Games list, game detail with WP chart, plays, drives, crushing tab and play sheet. Crushing leaderboard. Basic leaders with ranks. PNG export (3 sizes, light/dark) through the share sheet. Golden games look right on the emulator. |
| M5 | Search, player and team pages | Search across eras. Player/team pages with career charts and game logs. Parity tests for page aggregates. |
| M6 | Explore + Compare | Situation builder with ranks, saved views, compare with radar/bars. Every filtered query under 1 s on the emulator for a single season; all seasons measured and reported. |
| M7 | Advanced metrics | Clutch, LWV, PROE, YACOE, drive swing views. FTN charting views (2022+). |
| M8 | NGS and participation (if approved) | NGS weekly via direct fetch; participation pressure/coverage for allowed seasons; attributions updated. |
| M9 | On the phone | Sideloaded on the Galaxy S26 Ultra; first sync on Wi-Fi timed; storage measured; export shared to a real app. Notes updated. |
| M10 | Desktop app (later) | Compose Multiplatform desktop target reusing `:core` and the shared UI. Same data files. Parity tests run on the JVM target. Packaged and run on the Omarchy desktop, light and dark. |

## 9. Dependencies (each needs the owner's approval)

Android: the aim is no non-standard libraries in the MVP.

| Dependency | Kind | Why | Alternative if declined |
|---|---|---|---|
| `androidx.work:work-runtime-ktx` | AndroidX (standard) | Daily background update with network/battery constraints | Update only on app open |
| `androidx.navigation:navigation-compose` | AndroidX (standard) | Screen navigation | Hand-rolled state navigation like NFL-Model |
| `androidx.core` `FileProvider` | AndroidX (already used) | Share PNG | none needed |
| Framework SQLite (`android.database.sqlite`) | Platform | **Superseded by SQLDelight (§0).** Was: read the imported DBs. No Room: the data is bulk-imported and read-only, and Room needs the KSP plugin, which is not AndroidX. | Room + KSP (needs approval) |
| `org.json` | Platform | Parse `manifest.json` | kotlinx.serialization (Kotlin library + plugin) |
| SQLDelight 2.4.1 (Gradle plugin + Android/JVM drivers, Apache-2.0) | **Approved by owner 2026-12-08** | One typed database layer for Android now and desktop later (§3.6) | `StatsDb` interface: framework SQLite now, `sqlite-jdbc` on desktop later |
| Compose Multiplatform 1.13.0 (JetBrains plugin, Apache-2.0) | **Non-standard: approval needed, only at M10** | Desktop app | Not needed for the phone MVP |
| **Charts option 1 (recommended for MVP): hand-drawn Compose `Canvas`** | none | WP line chart, bars, percentile bars, simple scatter. NFL-Model already draws its backtest chart this way. | — |
| **Charts option 2: Vico** `com.patrykandpatrick.vico:compose-m3` 3.4.0 (released 2026-11-28, Apache-2.0) | **Non-standard: approval needed** | Axes, markers, zoom/scroll, scatter, multi-series for Explore/Compare in M6 | Keep Canvas and accept less interaction |
| MPAndroidChart | Non-standard (View-based) | — | **Rejected:** not Compose, and no longer actively maintained **(verify)** |
| Parquet reader on device (parquet-java or similar) | Non-standard, heavy | Only needed for pre-2023 participation via direct fetch | **Not proposed.** Leave those seasons out, or build them into our files if the owner accepts the licensing risk |

Python (this repo):

| Dependency | Why | Note |
|---|---|---|
| `pytest` (dev only) | Builder tests | Not present today |
| Existing `duckdb`, `pandas`, `pyarrow`, stdlib `sqlite3`/`gzip`/`hashlib` | Builder | No new runtime dependency |

GitHub Actions:

| Dependency | Why | Note |
|---|---|---|
| `actions/checkout`, `actions/cache` (GitHub-owned) | Repo checkout, raw nflverse cache (about 550 MB) | Pin by commit SHA |
| `astral-sh/setup-uv` (third party) | Install uv | Or `pip install uv`, which avoids the third-party action |
| `gh` CLI (preinstalled on runners) | Upload release assets | Avoids third-party release actions |

## 10. Risks and unknowns

| Risk / unknown | How to resolve |
|---|---|
| **Scheduled workflows in a public repo stop after 60 days with no repository activity** (GitHub docs) | The job commits `data-status.json` on every run **(verify that bot commits count as activity)**. The app shows "data N days old" and uses the direct fallback. Off-season runs weekly to keep activity. |
| nflverse renames or drops a column, or skips a nightly build | Builder checks the column list and row counts and fails before publishing. The phone keeps the last good data. Fallback covers schedules and injuries. Builder reads `timestamp.json` to skip unchanged inputs. |
| nflverse re-releases every season (it did on 2026-11-28) → about 120 MB re-download | Hash per season: only changed files download, Wi-Fi only. Show the size before a large update when auto-update is set to "any network". |
| FTN CC-BY-SA share-alike on our published files | Mark the release and manifest entries CC-BY-SA-4.0 for files with FTN columns. Keep FTN in its own table. **Verify** the exact attribution string with nflverse docs. |
| NGS data is NFL-owned; personal non-commercial use only | Never republish NGS tables; fetch on the phone from nflverse; keep the app off Play; no NFL marks. Pre-2023 participation excluded (§0). |
| Unauthenticated GitHub API limit (60 requests/h) | Use release *download* URLs (`/releases/download/<tag>/manifest.json`), not the REST API. **Verify** redirects and caching behavior on the phone. |
| Phone downloads while a release is being updated | Hashed filenames, manifest uploaded last, previous set kept for one cycle. |
| WP model choice changes results (wp: 5.1 crushing plays/game vs vegas: 3.6 in 2025) | Store both; default vegas_wp (§0); toggle in settings; the label states which model. |
| OT inflates crushing counts (20% of OT plays vs about 3% overall) | OT tag and toggle; optional stricter OT threshold. |
| Game-ending plays don't reach WP 0 or 1 | `wpa_adj` override (§4.1), tested on the Minneapolis Miracle. |
| Query speed over about 1.4 M plays on the phone | Indexes on player IDs and (season, posteam). Precomputed default aggregates. Multi-season filtered queries measured in M6 on the emulator and in M9 on the S26 Ultra. |
| Storage estimate is unoptimized (13.4 MB/season measured) | Slim the schema in M1, measure, and record the real size. Option to drop old play text. |
| Android SQLite version differences (window functions, FTS5) | Don't depend on them. Rank in Kotlin. Use FTS4 or `LIKE` for search. **Verify** on API 29 and 36. |
| Clutch is mostly noise | Show year-to-year r in the app. Shrinkage. No tuning to match reputations. |
| Participation data never arrives in season | UI says so; in-season views use FTN only. |
| Emulator ≠ phone | M9 is on the S26 Ultra itself before calling the project done. |

## 11. Open questions for the owner

None. All answers are in §0. New questions get added here as they come up.

## Sources checked
- nflverse releases, via the GitHub API: `api.github.com/repos/nflverse/nflverse-data/releases/tags/{pbp,schedules,injuries,nextgen_stats,pbp_participation,ftn_charting,stats_player,snap_counts}`. Repo license: CC-BY-4.0.
- [nflreadr data schedule](https://nflreadr.nflverse.com/articles/nflverse_data_schedule.html): update cadence; participation provenance and timing.
- [nflreadr FTN charting docs](https://search.r-project.org/CRAN/refmans/nflreadr/html/load_ftn_charting.html): CC-BY-SA-4.0, FTN attribution.
- [NFL.com Terms of Service](https://www.nfl.com/legal/terms/): personal non-commercial use; no systematic retrieval.
- [GitHub docs: disabling and enabling workflows](https://docs.github.com/en/enterprise-server@3.20/actions/using-workflows/disabling-and-enabling-a-workflow): 60-day inactivity rule.
- Vico, via the GitHub API: v3.4.0, Apache-2.0.
- Compose `rememberGraphicsLayer` / `toImageBitmap` (Compose 1.7+): [ProAndroidDev](https://proandroiddev.com/elevating-your-jetpack-compose-ui-with-graphicslayer-2565bb90fef8), Kotlin Slack threads.
- Local measurements: `data/raw/pbp/*.parquet` (2025 season; 2016, 2017 and 2022 golden games).
