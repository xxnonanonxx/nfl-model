You are planning, not building. Produce a written plan for "Stat Guru": the ultimate NFL stats app. Write no app code, scaffold no project and change no existing files. The only file you create is the plan.

## What the owner wants
1. **Stats that update themselves.** New games, play-by-play, injuries and lines arrive without a manual export and copy step.
2. **Play-by-play for past games.** Every play with EPA and win probability, and a win-probability chart for each game.
3. **Advanced stats in the spirit of Next Gen Stats**, including the owner's own definitions:
   - **"Crushing" plays:** plays that swing the in-game win probability by 10 percentage points or more toward the other team. Treat this as a starting definition, and propose how to handle edge cases: garbage time, overtime, and turnovers versus big gains.
   - Propose more of the same kind, for example clutch rating, drive EPA, success rate by situation, CPOE, pressure and separation (where data exists), leverage-weighted player value, and comeback and collapse detection.
4. **Chart export to PNG** for any stat view, ready to share.
5. **The best tool there is for a stats nerd:** search, compare players and teams, filter by situation (down, distance, quarter, score, field position) and see league ranks.

## What already exists (read it first)
- `~/Projects/nfl-model/`: Python (uv), DuckDB of nflverse play-by-play 1999 to now, ingest, EWMA team/QB/player features, a ridge spread model, and per-player stat projections. Start with `README.md`.
- `~/Projects/Android/NFL-Model/`: a Kotlin/Compose sideload app that reads a bundled JSON export. It covers game picks, QB and injury what-ifs, projections and a backtest view. Read `NOTES.md`.
- `~/Projects/Android/CLAUDE.md` holds the house rules for Android apps. In particular:
  - No accounts, ads, analytics or tracking.
  - No network access unless a feature needs it.
  - Ask before adding any dependency that isn't a standard AndroidX or Kotlin library. Charting and PNG export will probably need one, so lay out the options.
- The owner's phone is a Galaxy S26 Ultra.

## Questions the plan must answer
- **Data sources:** which feeds supply each feature, and how fresh, complete and licensed each one is. Check online what nflverse publishes today (pbp columns such as epa, wp, wpa and cpoe; NGS weekly tables; participation; FTN charting) and what official NFL Next Gen Stats can and cannot legally be used for in a personal app. Don't rely on memory. Name which stats are impossible without tracking data.
- **Architecture for auto-update:**
  - Compare at least three options:
    - the phone fetches the public nflverse release files directly;
    - a small scheduled job (for example on the owner's home server or a GitHub Action) builds compact files that the app downloads;
    - all computation on the phone.
  - Weigh freshness, data size on the phone, battery, cost, privacy and the no-network rule, which this feature justifies breaking.
  - Recommend one.
- **Extend or replace:** whether to grow the existing NFL-Model app or start a new one, and how the Python code is reused (for example, metrics defined once in Python and exported, rather than reimplemented in Kotlin).
- **Metric specs:** a short spec for each proposed stat, giving its inputs, formula, thresholds, and how to check it against a public source.
- **Screens and navigation:** for phone-sized screens, plus how chart export works (rendering, share sheet, image size, light and dark).
- **Storage on the device:** how much data to keep on the phone (seasons, pbp size), with estimates.
- **Testing:** how metrics are validated (for example, compare EPA and WP with nflverse, and spot-check famous comeback games) and how auto-update is tested offline.
- **Risks and unknowns,** each with how to resolve it.

## Deliverable
Write `~/Projects/nfl-model/docs/STAT_GURU_PLAN.md`, containing:
- **Goals and non-goals**, plus an MVP that is useful in about one week of work, with stretch features after it.
- **Data sources:** a table showing feed, freshness, license and the features it powers.
- **Architecture:** a diagram in text, the recommended option, and the alternatives you rejected with your reasons.
- **Metric catalog:** specs for each stat, with "crushing" plays first.
- **Screens:** a list of screens, with a short note on what each one shows.
- **Milestones:** each with a definition of done in the house style (build, tests and lint pass; tried on the emulator including the release build; checked in light, dark and large font; notes updated).
- **Dependencies:** each one proposed, each needing the owner's approval.
- **Open questions:** decisions only the owner can make, kept short.

Before you write the plan, ask the owner only the questions that would change the architecture, for example whether a home server or GitHub Action may run a scheduled job, and how many seasons should live on the phone. Then write the plan. Stop after the plan; don't start building.
