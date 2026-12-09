"""Download nflverse schedules + play-by-play and load them into DuckDB."""

from __future__ import annotations

import datetime as dt
import urllib.request
from pathlib import Path

import duckdb

BASE = "https://github.com/nflverse/nflverse-data/releases/download"
ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
RAW = DATA / "raw"
DB_PATH = DATA / "nfl.duckdb"
FIRST_PBP_SEASON = 1999
FIRST_INJURY_SEASON = 2009
FIRST_SNAP_SEASON = 2012


def current_season(today: dt.date | None = None) -> int:
    today = today or dt.date.today()
    # NFL season N runs Sep N - Feb N+1.
    return today.year if today.month >= 9 else today.year - 1


def _download(url: str, dest: Path, force: bool) -> None:
    if dest.exists() and not force:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    print(f"  downloading {url}")
    urllib.request.urlretrieve(url, tmp)
    tmp.replace(dest)


def ingest(start: int = FIRST_PBP_SEASON, end: int | None = None) -> None:
    end = end or current_season()
    cur = current_season()

    games_csv = RAW / "games.csv"
    _download(f"{BASE}/schedules/games.csv", games_csv, force=True)

    for season in range(start, end + 1):
        dest = RAW / "pbp" / f"play_by_play_{season}.parquet"
        # Completed seasons are cached; the in-progress season is always refreshed.
        _download(f"{BASE}/pbp/play_by_play_{season}.parquet", dest, force=season >= cur)

    for season in range(max(start, FIRST_INJURY_SEASON), end + 1):
        _download(f"{BASE}/injuries/injuries_{season}.parquet",
                  RAW / "injuries" / f"injuries_{season}.parquet", force=season >= cur)
    for season in range(max(start, FIRST_SNAP_SEASON), end + 1):
        _download(f"{BASE}/snap_counts/snap_counts_{season}.parquet",
                  RAW / "snaps" / f"snap_counts_{season}.parquet", force=season >= cur)
    _download(f"{BASE}/players/players.parquet", RAW / "players.parquet", force=True)

    con = duckdb.connect(str(DB_PATH))
    con.execute(
        "CREATE OR REPLACE TABLE games AS "
        "SELECT * FROM read_csv(?, header=true, auto_detect=true, sample_size=-1)",
        [str(games_csv)],
    )
    pbp_glob = str(RAW / "pbp" / "play_by_play_*.parquet")
    # One row per (game, team): offensive and defensive efficiency on pass/rush plays.
    con.execute(f"""
        CREATE OR REPLACE TABLE team_games AS
        WITH plays AS (
            SELECT game_id, posteam, defteam, epa, success, pass, rush
            FROM read_parquet('{pbp_glob}', union_by_name=true)
            WHERE epa IS NOT NULL AND posteam IS NOT NULL AND defteam IS NOT NULL
              AND (pass = 1 OR rush = 1)
        ),
        off AS (
            SELECT game_id, posteam AS team,
                   count(*)                          AS off_plays,
                   avg(epa)                          AS off_epa,
                   avg(success)                      AS off_sr,
                   avg(epa) FILTER (WHERE pass = 1)  AS off_pass_epa,
                   avg(epa) FILTER (WHERE rush = 1)  AS off_rush_epa
            FROM plays GROUP BY ALL
        ),
        def AS (
            SELECT game_id, defteam AS team,
                   avg(epa)                          AS def_epa,
                   avg(success)                      AS def_sr,
                   avg(epa) FILTER (WHERE pass = 1)  AS def_pass_epa,
                   avg(epa) FILTER (WHERE rush = 1)  AS def_rush_epa
            FROM plays GROUP BY ALL
        )
        SELECT off.*, def.def_epa, def.def_sr, def.def_pass_epa, def.def_rush_epa
        FROM off JOIN def USING (game_id, team)
    """)
    # Per QB per game: dropbacks (passes, sacks, scrambles) and EPA credited to the QB.
    con.execute(f"""
        CREATE OR REPLACE TABLE qb_games AS
        SELECT game_id, posteam AS team,
               coalesce(passer_player_id, rusher_player_id) AS qb_id,
               count(*) AS dropbacks, sum(qb_epa) AS epa_sum
        FROM read_parquet('{pbp_glob}', union_by_name=true)
        WHERE qb_dropback = 1 AND qb_epa IS NOT NULL AND posteam IS NOT NULL
          AND coalesce(passer_player_id, rusher_player_id) IS NOT NULL
        GROUP BY ALL
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE injuries AS
        SELECT season, game_type, week, team, gsis_id, position, report_status
        FROM read_parquet('{RAW / "injuries" / "*.parquet"}', union_by_name=true)
        WHERE report_status IS NOT NULL AND gsis_id IS NOT NULL
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE snaps AS
        SELECT game_id, season, week, pfr_player_id, position, team,
               offense_pct, defense_pct
        FROM read_parquet('{RAW / "snaps" / "*.parquet"}', union_by_name=true)
        WHERE pfr_player_id IS NOT NULL
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE players AS
        SELECT gsis_id, pfr_id, display_name, position
        FROM read_parquet('{RAW / "players.parquet"}')
    """)
    n_games = con.execute("SELECT count(*) FROM games").fetchone()[0]
    n_tg = con.execute("SELECT count(*) FROM team_games").fetchone()[0]
    con.close()
    print(f"Loaded {n_games} games and {n_tg} team-game rows into {DB_PATH}")


def connect(read_only: bool = True) -> duckdb.DuckDBPyConnection:
    if not DB_PATH.exists():
        raise SystemExit("No database yet: run `uv run nflmodel ingest` first.")
    return duckdb.connect(str(DB_PATH), read_only=read_only)
