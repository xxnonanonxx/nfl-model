"""Starting-QB ratings: shrunk, time-decayed EPA per dropback, as of kickoff."""

from __future__ import annotations

import numpy as np
import pandas as pd

PRIOR_EPA = -0.10     # unknown/rookie QB starts below league average
PRIOR_DROPBACKS = 250  # shrinkage strength toward the prior
QB_HALFLIFE = 20       # in the QB's own games
TEAM_QB_HALFLIFE = 4   # team's recent-starter baseline, in team games


def qb_states(qb_games: pd.DataFrame) -> pd.DataFrame:
    """Rating of each QB *after* each of his games."""
    df = qb_games.groupby(["qb_id", "game_id", "gameday"], as_index=False)[
        ["dropbacks", "epa_sum"]].sum()
    df = df.sort_values(["qb_id", "gameday"]).reset_index(drop=True)
    decay = 0.5 ** (1 / QB_HALFLIFE)
    ratings = np.empty(len(df))
    s_e = s_d = 0.0
    prev = None
    for i, (qb, e, d) in enumerate(zip(df["qb_id"], df["epa_sum"], df["dropbacks"])):
        if qb != prev:
            s_e = s_d = 0.0
            prev = qb
        s_e = s_e * decay + e
        s_d = s_d * decay + d
        ratings[i] = (s_e + PRIOR_EPA * PRIOR_DROPBACKS) / (s_d + PRIOR_DROPBACKS)
    df["qb_rating"] = ratings
    return df[["qb_id", "gameday", "qb_rating"]]


def add_qb_features(games: pd.DataFrame, qb_games: pd.DataFrame) -> pd.DataFrame:
    states = qb_states(qb_games).sort_values("gameday")
    games = games.sort_values("gameday")
    for side in ("home", "away"):
        s = states.rename(columns={"qb_id": f"{side}_qb_id", "qb_rating": f"{side}_qb_rating"})
        games = pd.merge_asof(games, s, on="gameday", by=f"{side}_qb_id",
                              allow_exact_matches=False, direction="backward")
        known = games[f"{side}_qb_id"].notna()
        games.loc[known, f"{side}_qb_rating"] = games.loc[known, f"{side}_qb_rating"].fillna(PRIOR_EPA)

    # Team baseline = recent starters' ratings; "change" flags a backup or new starter.
    long = pd.concat([
        games[["game_id", "gameday", f"{s}_team", f"{s}_qb_rating"]]
        .set_axis(["game_id", "gameday", "team", "rating"], axis=1)
        for s in ("home", "away")
    ]).sort_values(["team", "gameday"])
    long["base"] = long.groupby("team")["rating"].transform(
        lambda r: r.shift(1).ewm(halflife=TEAM_QB_HALFLIFE, ignore_na=True).mean())
    for side in ("home", "away"):
        b = long.rename(columns={"team": f"{side}_team", "base": f"{side}_qb_base"})
        games = games.merge(b[["game_id", f"{side}_team", f"{side}_qb_base"]],
                            on=["game_id", f"{side}_team"], how="left")
        # Unknown starter (far-future games): assume the usual starter.
        games[f"{side}_qb_rating"] = games[f"{side}_qb_rating"].fillna(games[f"{side}_qb_base"])
        games[f"{side}_qb_change"] = (games[f"{side}_qb_rating"] - games[f"{side}_qb_base"]).fillna(0)

    games["diff_qb_rating"] = games["home_qb_rating"] - games["away_qb_rating"]
    games["diff_qb_change"] = games["home_qb_change"] - games["away_qb_change"]
    return games
