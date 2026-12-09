"""Point-in-time team ratings: each game only sees results from earlier games."""

from __future__ import annotations

import pandas as pd

from .ingest import FIRST_SNAP_SEASON, connect
from .players import GROUPS, missing_by_group
from .qb import add_qb_features

METRICS = [
    "off_epa", "off_sr", "off_pass_epa", "off_rush_epa",
    "def_epa", "def_sr", "def_pass_epa", "def_rush_epa",
]
RELOCATED = {"STL": "LA", "SD": "LAC", "OAK": "LV"}
HALFLIFE_GAMES = 10  # EWMA half-life in games; carries over seasons.


def team_states(tg: pd.DataFrame, halflife: float = HALFLIFE_GAMES) -> pd.DataFrame:
    """Rating of each team *after* each of its games."""
    tg = tg.sort_values(["team", "gameday", "game_id"]).copy()
    g = tg.groupby("team", sort=False)
    out = tg[["team", "gameday"]].copy()
    for m in METRICS:
        out[m] = g[m].transform(lambda s: s.ewm(halflife=halflife, ignore_na=True).mean())
    out["n_games"] = g.cumcount() + 1
    return out


def build_game_frame(halflife: float = HALFLIFE_GAMES) -> pd.DataFrame:
    con = connect()
    games = con.execute("""
        SELECT game_id, season, game_type, week, CAST(gameday AS DATE) AS gameday,
               home_team, away_team, home_score, away_score, result, total,
               spread_line, total_line, home_rest, away_rest, div_game, location,
               home_qb_id, away_qb_id
        FROM games
    """).df()
    qb_games = con.execute("""
        SELECT q.*, CAST(g.gameday AS DATE) AS gameday
        FROM qb_games q JOIN games g USING (game_id)
    """).df()
    snaps = con.execute("SELECT * FROM snaps").df()
    injuries = con.execute("SELECT * FROM injuries").df()
    players = con.execute("SELECT * FROM players").df()
    tg = con.execute("""
        SELECT t.*, CAST(g.gameday AS DATE) AS gameday
        FROM team_games t JOIN games g USING (game_id)
    """).df()
    con.close()

    # Schedules use era-specific codes; pbp uses current franchise codes.
    for col in ("home_team", "away_team"):
        games[col] = games[col].replace(RELOCATED)
    tg["team"] = tg["team"].replace(RELOCATED)
    for df in (snaps, injuries):
        df["team"] = df["team"].replace(RELOCATED)
    qb_games["gameday"] = pd.to_datetime(qb_games["gameday"])
    games["gameday"] = pd.to_datetime(games["gameday"])
    tg["gameday"] = pd.to_datetime(tg["gameday"])
    states = team_states(tg, halflife).sort_values("gameday")
    games = games.sort_values("gameday")

    for side in ("home", "away"):
        s = states.rename(columns={c: f"{side}_{c}" for c in [*METRICS, "n_games"]})
        s = s.rename(columns={"team": f"{side}_team"})
        # Latest state strictly before kickoff date -> no leakage from the game itself.
        games = pd.merge_asof(
            games, s, on="gameday", by=f"{side}_team",
            allow_exact_matches=False, direction="backward",
        )

    games["home_field"] = (games["location"] == "Home").astype(int)
    games["rest_diff"] = games["home_rest"] - games["away_rest"]
    for m in METRICS:
        games[f"diff_{m}"] = games[f"home_{m}"] - games[f"away_{m}"]

    games = add_qb_features(games, qb_games)

    # Roster availability (snap counts exist from 2012; earlier games get 0 = no info).
    long = pd.concat([
        games[["game_id", "gameday", "season", "week", f"{s}_team"]]
        .rename(columns={f"{s}_team": "team"}) for s in ("home", "away")
    ])
    long = long[long["season"] >= FIRST_SNAP_SEASON]
    miss, role_detail, status_detail = missing_by_group(
        long, snaps, injuries, players, return_detail=True)
    for side in ("home", "away"):
        mm = miss.rename(columns={"team": f"{side}_team",
                                  **{f"miss_{g}": f"{side}_miss_{g}" for g in GROUPS}})
        games = games.merge(mm, on=["game_id", f"{side}_team"], how="left")
    for g in GROUPS:
        games[f"diff_miss_{g}"] = (games[f"home_miss_{g}"].fillna(0)
                                   - games[f"away_miss_{g}"].fillna(0))
    games = games.sort_values(["gameday", "game_id"]).reset_index(drop=True)
    # Extra tables for the app export (attrs don't survive merges, so set last).
    games.attrs.update(roles=role_detail, injury_status=status_detail,
                       qb_games=qb_games, players=players)
    return games


BASE_FEATURES = [*(f"diff_{m}" for m in METRICS), "home_field", "rest_diff", "div_game"]
QB_FEATURES = ["diff_qb_rating", "diff_qb_change"]
PLAYER_FEATURES = [f"diff_miss_{g}" for g in GROUPS]
FEATURES = BASE_FEATURES + QB_FEATURES + PLAYER_FEATURES
FEATURE_SETS = {
    "base": BASE_FEATURES,
    "base+qb": BASE_FEATURES + QB_FEATURES,
    "base+qb+players": FEATURES,
}
