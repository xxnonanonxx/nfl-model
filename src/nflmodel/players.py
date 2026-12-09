"""Roster availability: snap share of established players listed on the injury report.

For each team-game: role = player's average snap share over his active games among the
team's previous 8 games. Missing = sum(role x status weight) for players on that week's
final injury report, grouped by position. Same inputs in backtest and live use.
"""

from __future__ import annotations

import pandas as pd

ROLE_WINDOW = 8
STATUS_WEIGHT = {"Out": 1.0, "Doubtful": 0.8, "Questionable": 0.2}
POS_GROUP = {
    **dict.fromkeys(["T", "G", "C", "OT", "OG", "OL"], "OL"),
    "WR": "WR", "TE": "TE",
    **dict.fromkeys(["RB", "FB", "HB"], "RB"),
    **dict.fromkeys(["DE", "DT", "NT", "DL"], "DL"),
    **dict.fromkeys(["LB", "ILB", "OLB", "MLB"], "LB"),
    **dict.fromkeys(["CB", "S", "FS", "SS", "DB", "SAF"], "DB"),
}
GROUPS = ["OL", "WR", "TE", "RB", "DL", "LB", "DB"]
OFFENSE = {"OL", "WR", "TE", "RB"}


def roles(snaps: pd.DataFrame, team_games: pd.DataFrame) -> pd.DataFrame:
    """Pre-game role (expected snap share) for each player, for every team-game incl. upcoming."""
    snaps = snaps.copy()
    snaps["grp"] = snaps["position"].map(POS_GROUP)
    snaps = snaps[snaps["grp"].notna()]
    snaps["share"] = snaps["offense_pct"].where(snaps["grp"].isin(OFFENSE), snaps["defense_pct"])
    out = []
    for team, tgames in team_games.groupby("team"):
        order = tgames.sort_values("gameday")["game_id"]
        piv = (snaps[snaps["team"] == team]
               .pivot_table(index="game_id", columns="pfr_player_id", values="share", aggfunc="max")
               .reindex(order))
        role = piv.rolling(ROLE_WINDOW, min_periods=1).mean().shift(1)
        long = role.stack().rename("role").reset_index()
        long["team"] = team
        out.append(long[long["role"] > 0])
    r = pd.concat(out, ignore_index=True)
    grp = snaps.sort_values("season").groupby("pfr_player_id")["grp"].last()
    r["grp"] = r["pfr_player_id"].map(grp)
    return r


def missing_by_group(team_games, snaps, injuries, players, return_detail=False):
    """game_id, team, miss_<GROUP> for each team-game (+ roles and injury rows if asked)."""
    r = roles(snaps, team_games)
    inj = injuries.assign(w=injuries["report_status"].map(STATUS_WEIGHT)).dropna(subset=["w"])
    inj = inj.merge(players[["gsis_id", "pfr_id"]].dropna(), on="gsis_id")
    inj = inj.merge(team_games[["game_id", "team", "season", "week"]],
                    on=["season", "week", "team"])
    inj = inj.groupby(["game_id", "team", "pfr_id"], as_index=False)["w"].max()
    m = inj.merge(r, left_on=["game_id", "team", "pfr_id"],
                  right_on=["game_id", "team", "pfr_player_id"])
    m["miss"] = m["role"] * m["w"]
    wide = m.pivot_table(index=["game_id", "team"], columns="grp", values="miss",
                         aggfunc="sum", fill_value=0.0)
    wide = wide.reindex(columns=GROUPS, fill_value=0.0).add_prefix("miss_").reset_index()
    if return_detail:
        status = injuries.merge(players[["gsis_id", "pfr_id"]].dropna(), on="gsis_id")
        status = status.merge(team_games[["game_id", "team", "season", "week"]],
                              on=["season", "week", "team"])
        return wide, r, status[["game_id", "team", "pfr_id", "report_status"]]
    return wide
