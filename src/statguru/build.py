"""Build Stat Guru data files: per-season SQLite (gzipped), current.db and manifest.json.

Schema v1 (additive: `defense` table added 2026-12-08; old apps ignore it). The SQL here is mirrored by the app's SQLDelight .sq files; change both together and bump
SCHEMA_VERSION.
"""

from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import sqlite3
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from nflmodel.ingest import BASE, FIRST_INJURY_SEASON, FIRST_PBP_SEASON, RAW, ROOT, _download, current_season

from . import metrics

SCHEMA_VERSION = 1
FORMAT = 1
DIST = ROOT / "dist"
LICENSE = "CC-BY-4.0 (Data: nflverse)"

SEASON_DDL = """
CREATE TABLE games (
  game_id TEXT NOT NULL PRIMARY KEY, season INTEGER NOT NULL, week INTEGER NOT NULL, game_type TEXT NOT NULL,
  gameday TEXT, gametime TEXT, home_team TEXT NOT NULL, away_team TEXT NOT NULL,
  home_score INTEGER, away_score INTEGER, result INTEGER, overtime INTEGER,
  spread_line REAL, total_line REAL, home_moneyline INTEGER, away_moneyline INTEGER,
  home_qb TEXT, away_qb TEXT, stadium TEXT, roof TEXT,
  excitement REAL, crush_count INTEGER, crush_count_p INTEGER, home_min_wp REAL, home_max_wp REAL,
  comeback_team TEXT, comeback_tier INTEGER NOT NULL DEFAULT 0, collapse_team TEXT,
  collapse_tier INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE plays (
  game_id TEXT NOT NULL, play_id INTEGER NOT NULL, seq INTEGER NOT NULL, qtr INTEGER NOT NULL, elapsed INTEGER NOT NULL,
  clock INTEGER, down INTEGER, ydstogo INTEGER, yardline_100 INTEGER, posteam TEXT, defteam TEXT,
  play_type TEXT NOT NULL, yards_gained INTEGER, epa REAL, success INTEGER, pass INTEGER, rush INTEGER,
  touchdown INTEGER, ot INTEGER NOT NULL, garbage INTEGER NOT NULL,
  hwp_v REAL NOT NULL, hwpa_v REAL NOT NULL, hwp_p REAL NOT NULL, hwpa_p REAL NOT NULL,
  crush_victim_v TEXT, crush_tier_v INTEGER NOT NULL, crush_victim_p TEXT, crush_tier_p INTEGER NOT NULL,
  cause TEXT NOT NULL, credit_id TEXT, passer_id TEXT, rusher_id TEXT, receiver_id TEXT, cpoe REAL,
  home_score INTEGER, away_score INTEGER, drive INTEGER, description TEXT,
  PRIMARY KEY (game_id, play_id)
);
CREATE INDEX plays_crush_v ON plays(crush_tier_v);
CREATE INDEX plays_crush_p ON plays(crush_tier_p);
CREATE TABLE drives (
  game_id TEXT NOT NULL, drive INTEGER NOT NULL, posteam TEXT NOT NULL, qtr INTEGER, start_yl INTEGER,
  plays INTEGER NOT NULL, yards INTEGER, result TEXT, epa REAL, hwpa_v REAL,
  PRIMARY KEY (game_id, drive)
);
CREATE TABLE players (
  player_id TEXT NOT NULL PRIMARY KEY, name TEXT NOT NULL, position TEXT, team TEXT
);
CREATE TABLE leaders (
  stat TEXT NOT NULL, entity TEXT NOT NULL, team TEXT, n INTEGER NOT NULL, value REAL NOT NULL,
  rank_no INTEGER NOT NULL, pct REAL NOT NULL
);
CREATE INDEX leaders_stat ON leaders(stat, rank_no);
CREATE TABLE defense (
  game_id TEXT NOT NULL, play_id INTEGER NOT NULL, player_id TEXT NOT NULL, team TEXT NOT NULL,
  tkl INTEGER NOT NULL, ast INTEGER NOT NULL, tfl INTEGER NOT NULL, sack REAL NOT NULL, qbhit INTEGER NOT NULL,
  pd INTEGER NOT NULL, int INTEGER NOT NULL, ff INTEGER NOT NULL, fr INTEGER NOT NULL,
  PRIMARY KEY (game_id, play_id, player_id)
);
CREATE INDEX defense_player ON defense(player_id);
"""

CURRENT_DDL = """
CREATE TABLE schedule (
  game_id TEXT NOT NULL PRIMARY KEY, season INTEGER NOT NULL, week INTEGER NOT NULL, game_type TEXT NOT NULL,
  gameday TEXT, gametime TEXT, home_team TEXT NOT NULL, away_team TEXT NOT NULL,
  home_score INTEGER, away_score INTEGER, result INTEGER, overtime INTEGER,
  spread_line REAL, total_line REAL, home_moneyline INTEGER, away_moneyline INTEGER,
  home_qb TEXT, away_qb TEXT, stadium TEXT, roof TEXT
);
CREATE TABLE injuries (
  season INTEGER NOT NULL, week INTEGER NOT NULL, team TEXT NOT NULL, player_id TEXT, full_name TEXT NOT NULL,
  position TEXT, report_status TEXT, injury TEXT, practice_status TEXT
);
CREATE INDEX injuries_team ON injuries(season, week, team);
CREATE TABLE meta (key TEXT NOT NULL PRIMARY KEY, value TEXT NOT NULL);
"""

SCHEDULE_COLS = ["game_id", "season", "week", "game_type", "gameday", "gametime", "home_team", "away_team",
                 "home_score", "away_score", "result", "overtime", "spread_line", "total_line",
                 "home_moneyline", "away_moneyline", "home_qb", "away_qb", "stadium", "roof"]


def _ints(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    for c in cols:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce").round().astype("Int64")
    return df


def _write(path: Path, ddl: str, tables: dict[str, pd.DataFrame]) -> dict[str, int]:
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    con.executescript(ddl)
    rows = {}
    for name, df in tables.items():
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({name})")]
        df = df[cols].astype(object).where(df[cols].notna(), None)
        q = f"INSERT INTO {name} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})"
        con.executemany(q, df.itertuples(index=False, name=None))
        rows[name] = len(df)
    con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    con.commit()
    con.execute("VACUUM")
    con.close()
    return rows


def _gzip(src: Path) -> Path:
    gz = src.with_suffix(src.suffix + ".gz")
    with open(src, "rb") as f, open(gz, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0,
                                                                      compresslevel=9, filename="") as out:
        out.write(f.read())
    return gz


def _schedule(games: pd.DataFrame) -> pd.DataFrame:
    g = games.rename(columns={"home_qb_name": "home_qb", "away_qb_name": "away_qb"}).copy()
    return _ints(g, ["season", "week", "home_score", "away_score", "result", "overtime",
                     "home_moneyline", "away_moneyline"])


DEF_CREDITS = {  # column -> (stat, weight)
    "solo_tackle_1_player_id": ("tkl", 1), "solo_tackle_2_player_id": ("tkl", 1),
    "tackle_with_assist_1_player_id": ("tkl", 1), "tackle_with_assist_2_player_id": ("tkl", 1),
    "assist_tackle_1_player_id": ("ast", 1), "assist_tackle_2_player_id": ("ast", 1),
    "assist_tackle_3_player_id": ("ast", 1), "assist_tackle_4_player_id": ("ast", 1),
    "tackle_for_loss_1_player_id": ("tfl", 1), "tackle_for_loss_2_player_id": ("tfl", 1),
    "sack_player_id": ("sack", 1.0), "half_sack_1_player_id": ("sack", 0.5), "half_sack_2_player_id": ("sack", 0.5),
    "qb_hit_1_player_id": ("qbhit", 1), "qb_hit_2_player_id": ("qbhit", 1),
    "pass_defense_1_player_id": ("pd", 1), "pass_defense_2_player_id": ("pd", 1),
    "interception_player_id": ("int", 1),
    "forced_fumble_player_1_player_id": ("ff", 1), "forced_fumble_player_2_player_id": ("ff", 1),
    "fumble_recovery_1_player_id": ("fr", 1), "fumble_recovery_2_player_id": ("fr", 1),
}
DEF_STATS = ["tkl", "ast", "tfl", "sack", "qbhit", "pd", "int", "ff", "fr"]


def defense_credits(p: pd.DataFrame) -> pd.DataFrame:
    """One row per (scrimmage play, defender) with that defender's credits on the play.

    Only plays where the offense snapped the ball (pass or rush), so special-teams tackles are left out.
    Fumble recoveries count only when the defense recovered.
    """
    scr = p[(p["pass"].fillna(0) == 1) | (p["rush"].fillna(0) == 1)]
    parts = []
    for col, (stat, w) in DEF_CREDITS.items():
        if col not in scr:
            continue
        d = scr[["game_id", "play_id", "defteam", col]].dropna(subset=[col, "defteam"])
        if col.startswith("fumble_recovery"):
            tcol = col.replace("_player_id", "_team")
            if tcol in scr:
                d = d[scr.loc[d.index, tcol] == d["defteam"]]
        parts.append(pd.DataFrame({"game_id": d["game_id"], "play_id": d["play_id"], "player_id": d[col],
                                   "team": d["defteam"], "stat": stat, "w": w}))
    if not parts:
        return pd.DataFrame(columns=["game_id", "play_id", "player_id", "team", *DEF_STATS])
    long = pd.concat(parts)
    wide = (long.pivot_table(index=["game_id", "play_id", "player_id", "team"], columns="stat", values="w",
                             aggfunc="sum", fill_value=0)
                .reindex(columns=DEF_STATS, fill_value=0).reset_index())
    wide.columns.name = None
    for c in DEF_STATS:
        wide[c] = wide[c].astype(float) if c == "sack" else wide[c].round().astype(int)
    wide["play_id"] = wide["play_id"].round().astype(int)
    # A tackle and an assist on the same play by the same man is one tackle.
    wide.loc[wide["tkl"] > 0, "ast"] = 0
    wide["tkl"] = wide["tkl"].clip(upper=1)
    return wide


def build_season(season: int, games_all: pd.DataFrame, people: pd.DataFrame, tmp: Path) -> tuple[Path, dict]:
    pbp = pd.read_parquet(RAW / "pbp" / f"play_by_play_{season}.parquet")
    games = _schedule(games_all[games_all["season"] == season])
    p = metrics.add_play_metrics(pbp, season, games)

    ren = {"quarter_seconds_remaining": "clock", "passer_player_id": "passer_id",
           "rusher_player_id": "rusher_id", "receiver_player_id": "receiver_id",
           "total_home_score": "home_score", "total_away_score": "away_score", "fixed_drive": "drive",
           "desc": "description"}
    plays = p.drop(columns=list(ren.values()), errors="ignore").rename(columns=ren)
    plays = _ints(plays, ["play_id", "seq", "qtr", "elapsed", "clock", "down", "ydstogo", "yardline_100",
                          "yards_gained", "success", "pass", "rush", "touchdown", "home_score", "away_score",
                          "drive"])
    for c in ("hwp_v", "hwpa_v", "hwp_p", "hwpa_p", "epa", "cpoe"):
        plays[c] = plays[c].astype(float).round(5)
    summary = metrics.game_summary(p, games)
    summary["excitement"] = summary["excitement"].round(5)
    summary = _ints(summary, ["crush_count", "crush_count_p"])
    drv = _ints(metrics.drives(p), ["drive", "qtr", "start_yl", "plays", "yards"])
    lead = metrics.leaders(p)

    dfn = defense_credits(p)
    ids = pd.concat([plays[c] for c in ("passer_id", "rusher_id", "receiver_id", "credit_id")] + [dfn["player_id"]]
                    + [lead.loc[~lead["stat"].str.startswith("team"), "entity"]]).dropna().unique()
    pl = pd.DataFrame({"player_id": ids})
    pl = pl.merge(people, on="player_id", how="left")
    short = pd.concat([
        pbp[["passer_player_id", "passer_player_name"]].set_axis(["player_id", "short"], axis=1),
        pbp[["rusher_player_id", "rusher_player_name"]].set_axis(["player_id", "short"], axis=1),
        pbp[["receiver_player_id", "receiver_player_name"]].set_axis(["player_id", "short"], axis=1),
        *[pbp[[c, c.replace("_player_id", "_player_name")]].set_axis(["player_id", "short"], axis=1)
          for c in DEF_CREDITS if c in pbp and c.replace("_player_id", "_player_name") in pbp],
    ]).dropna().drop_duplicates("player_id")
    pl = pl.merge(short, on="player_id", how="left")
    pl["name"] = pl["name"].fillna(pl["short"]).fillna(pl["player_id"])
    team = pd.concat([plays[["passer_id", "posteam"]].set_axis(["player_id", "team"], axis=1),
                      plays[["rusher_id", "posteam"]].set_axis(["player_id", "team"], axis=1),
                      plays[["receiver_id", "posteam"]].set_axis(["player_id", "team"], axis=1),
                      dfn[["player_id", "team"]]]).dropna()
    team = team.groupby("player_id")["team"].agg(lambda s: s.mode().iat[0]).reset_index()
    pl = pl.merge(team, on="player_id", how="left")

    lead = _ints(lead.rename(columns={"rank": "rank_no"}), ["n", "rank_no"])
    lead["value"] = lead["value"].astype(float).round(6)
    lead["pct"] = lead["pct"].astype(float).round(4)

    db = tmp / f"season_{season}.db"
    rows = _write(db, SEASON_DDL, {"games": summary, "plays": plays, "drives": drv, "players": pl,
                                   "leaders": lead, "defense": dfn})
    return db, rows


def build_current(season: int, games_all: pd.DataFrame, tmp: Path, upstream: dict) -> tuple[Path, dict]:
    sched = _schedule(games_all[games_all["season"] == season])
    inj_path = RAW / "injuries" / f"injuries_{season}.parquet"
    if inj_path.exists():
        inj = pd.read_parquet(inj_path).rename(columns={"gsis_id": "player_id",
                                                        "report_primary_injury": "injury"})
        inj = _ints(inj, ["season", "week"])
    else:
        inj = pd.DataFrame(columns=["season", "week", "team", "player_id", "full_name", "position",
                                    "report_status", "injury", "practice_status"])
    meta = pd.DataFrame({"key": ["season", "source", "built_at"],
                         "value": [str(season), "build", upstream.get("built_at", "")]})
    db = tmp / "current.db"
    rows = _write(db, CURRENT_DDL, {"schedule": sched, "injuries": inj, "meta": meta})
    return db, rows


def upstream_timestamps() -> dict:
    out = {}
    for tag in ("pbp", "schedules", "injuries"):
        try:
            with urllib.request.urlopen(f"{BASE}/{tag}/timestamp.json", timeout=30) as r:
                out[tag] = json.load(r).get("last_updated")
        except Exception as e:  # noqa: BLE001 - record and continue; the build itself doesn't need it
            out[tag] = f"unavailable: {e.__class__.__name__}"
    return out


def refresh_raw(first: int, last: int) -> None:
    cur = current_season()
    _download(f"{BASE}/schedules/games.csv", RAW / "games.csv", force=True)
    _download(f"{BASE}/players/players.parquet", RAW / "players.parquet", force=True)
    for s in range(first, last + 1):
        _download(f"{BASE}/pbp/play_by_play_{s}.parquet", RAW / "pbp" / f"play_by_play_{s}.parquet",
                  force=s >= cur)
    for s in range(max(first, FIRST_INJURY_SEASON), last + 1):
        _download(f"{BASE}/injuries/injuries_{s}.parquet", RAW / "injuries" / f"injuries_{s}.parquet",
                  force=s >= cur)


def build(first: int = FIRST_PBP_SEASON, last: int | None = None, out: Path = DIST,
          download: bool = True) -> dict:
    last = last or current_season()
    if download:
        refresh_raw(first, last)
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "tmp"
    tmp.mkdir(exist_ok=True)
    for old in out.glob("*.db.gz"):
        old.unlink()

    games_all = pd.read_csv(RAW / "games.csv", low_memory=False)
    people = (pd.read_parquet(RAW / "players.parquet", columns=["gsis_id", "display_name", "position"])
                .rename(columns={"gsis_id": "player_id", "display_name": "name"})
                .dropna(subset=["player_id"]).drop_duplicates("player_id"))
    upstream = upstream_timestamps()
    built_at = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    upstream["built_at"] = built_at

    files = []

    def publish(db: Path, kind: str, season: int, rows: dict) -> None:
        gz = _gzip(db)
        data = gz.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        name = f"{db.stem}.{sha[:12]}.db.gz"
        (out / name).write_bytes(data)
        gz.unlink()
        db.unlink()
        files.append({"name": name, "kind": kind, "season": season, "sha256": sha, "bytes": len(data),
                      "rows": rows, "license": LICENSE})
        print(f"  {name}  {len(data) / 1e6:.1f} MB  {rows}")

    for s in range(first, last + 1):
        db, rows = build_season(s, games_all, people, tmp)
        check_season(db, s)
        publish(db, "season", s, rows)
    db, rows = build_current(last, games_all, tmp, upstream)
    publish(db, "current", last, rows)
    tmp.rmdir()

    manifest = {"format": FORMAT, "schema_version": SCHEMA_VERSION, "built_at": built_at,
                "current_season": last, "upstream": {k: v for k, v in upstream.items() if k != "built_at"},
                "attribution": "Data: nflverse (CC-BY-4.0)", "files": files}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(f"wrote {len(files)} files, {sum(f['bytes'] for f in files) / 1e6:.0f} MB, to {out}")
    return manifest


def check_season(db: Path, season: int) -> None:
    """Fail the build before publishing if a season's file looks wrong."""
    con = sqlite3.connect(db)
    try:
        n_games = con.execute("SELECT count(*) FROM games").fetchone()[0]
        n_plays = con.execute("SELECT count(*) FROM plays").fetchone()[0]
        assert n_games > 0, f"{season}: no games"
        played = con.execute("SELECT count(*) FROM games WHERE result IS NOT NULL").fetchone()[0]
        if season < current_season():
            assert n_plays > 35_000, f"{season}: only {n_plays} plays"
            assert played >= 248, f"{season}: only {played} finished games"
        bad = con.execute("SELECT count(*) FROM plays WHERE hwp_v < 0 OR hwp_v > 1 OR hwp_v + hwpa_v < -1e-9 "
                          "OR hwp_v + hwpa_v > 1 + 1e-9").fetchone()[0]
        assert bad == 0, f"{season}: {bad} plays with WP outside 0..1"
    finally:
        con.close()
