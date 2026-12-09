"""Stat Guru metric definitions. Every metric is defined here once; the app only sums and displays them.

See docs/STAT_GURU_PLAN.md §4.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SNAP_TYPES = {"pass", "run", "punt", "field_goal", "extra_point", "kickoff", "qb_kneel", "qb_spike", "no_play"}
CRUSH_TIERS = (0.10, 0.20, 0.35)  # crushing / brutal / dagger
GARBAGE_BAND = 0.05
COMEBACK_TIERS = (0.10, 0.05, 0.01)  # comeback / big / historic

CAUSES = ("turnover", "special_teams", "big_play", "penalty", "sack", "conversion", "other")


def _flag(df: pd.DataFrame, col: str) -> pd.Series:
    if col not in df:
        return pd.Series(False, index=df.index)
    return df[col].fillna(0).astype(float) == 1


def snap_plays(pbp: pd.DataFrame) -> pd.DataFrame:
    """Rows that are real snaps (no end-of-quarter, timeout or two-minute-warning rows)."""
    p = pbp.assign(seq=np.arange(len(pbp)))
    p = p[p["play_type"].isin(SNAP_TYPES) & ~((p["play_type"] == "no_play") & p["posteam"].isna())].copy()
    # nflverse rows are in game order; play_id is not (timeouts get late ids).
    p["seq"] = p.groupby("game_id").cumcount()
    return p.reset_index(drop=True)


def elapsed_seconds(p: pd.DataFrame, season: int) -> pd.Series:
    qtr = p["qtr"].astype(int)
    qsr = p["quarter_seconds_remaining"].fillna(0).astype(float)
    reg = (qtr - 1) * 900 + (900 - qsr)
    ot_len = np.where((season >= 2017) & (p["season_type"] == "REG"), 600, 900)
    ot = 3600 + (qtr - 5) * 900 + (ot_len - qsr)
    return pd.Series(np.where(qtr <= 4, reg, ot), index=p.index).clip(lower=0)


def _home_path(p: pd.DataFrame, pre_col: str, delta_col: str | None, post_col: str | None,
               final_home: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Pre/post home WP per play, with the game's last snap forced to the final result."""
    pre = p[pre_col].astype(float)
    pre = pre.groupby(p["game_id"]).transform(lambda s: s.ffill().bfill()).fillna(0.5)
    if post_col is not None:
        post = p[post_col].astype(float)
    else:
        post = pre + p[delta_col].astype(float).fillna(0.0)
    post = post.fillna(pre).clip(0.0, 1.0)
    last = ~p["game_id"].duplicated(keep="last")
    post = post.where(~last, final_home)
    return pre, post


def add_play_metrics(pbp: pd.DataFrame, season: int, games: pd.DataFrame) -> pd.DataFrame:
    """Per-play columns: WP paths (vegas + plain), crushing flags, cause, credit, garbage, OT."""
    p = snap_plays(pbp)
    g = games.set_index("game_id")
    res = p["game_id"].map(g["result"])  # home - away; NaN for unfinished games
    final_home = pd.Series(np.select([res > 0, res < 0], [1.0, 0.0], 0.5), index=p.index)
    # An unfinished game (in progress at build time) keeps nflverse's own post-play WP.
    unfinished = res.isna()

    # pbp may use today's team codes (LV for 2017 OAK); use the schedule's codes for that game.
    sh, sa = p["game_id"].map(g["home_team"]), p["game_id"].map(g["away_team"])
    for col in ("posteam", "defteam", "td_team"):
        if col in p:
            v = p[col]
            p[col] = v.where(v.isna(), np.where(v == p["home_team"], sh, np.where(v == p["away_team"], sa, v)))
    p["home_team"], p["away_team"] = sh.fillna(p["home_team"]), sa.fillna(p["away_team"])

    p["elapsed"] = elapsed_seconds(p, season)
    p["ot"] = (p["qtr"] >= 5).astype(int)

    for tag, pre_col, delta, post_col in (("v", "vegas_home_wp", "vegas_home_wpa", None),
                                          ("p", "home_wp", None, "home_wp_post")):
        pre, post = _home_path(p, pre_col, delta, post_col, final_home)
        if unfinished.any():
            raw_post = (p[post_col] if post_col else p[pre_col] + p[delta].fillna(0)).astype(float)
            post = post.where(~unfinished, raw_post.fillna(pre).clip(0, 1))
        p[f"hwp_{tag}"] = pre
        p[f"hwpa_{tag}"] = post - pre
        victim, tier = crush(p, p[f"hwpa_{tag}"])
        p[f"crush_victim_{tag}"] = victim
        p[f"crush_tier_{tag}"] = tier

    pre, post = p["hwp_v"], p["hwp_v"] + p["hwpa_v"]
    lo, hi = GARBAGE_BAND, 1 - GARBAGE_BAND
    p["garbage"] = (((pre < lo) & (post < lo)) | ((pre > hi) & (post > hi))).astype(int)
    p["cause"] = cause_class(p)
    p["credit_id"] = credit_player(p, p["crush_victim_v"])
    return p


def crush(p: pd.DataFrame, home_wpa: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Victim team and tier (1..3) for plays that swing a team's WP down by >= 10 points."""
    mag = home_wpa.abs()
    victim = pd.Series(np.where(home_wpa < 0, p["home_team"], p["away_team"]), index=p.index)
    tier = pd.Series(0, index=p.index)
    for i, t in enumerate(CRUSH_TIERS, start=1):
        tier = tier.where(mag < t - 1e-12, i)
    victim = victim.where(tier > 0)
    return victim, tier


def cause_class(p: pd.DataFrame) -> pd.Series:
    """First match wins, in the order of CAUSES."""
    ret_td = _flag(p, "return_touchdown")
    st_play = p["play_type"].isin(["punt", "kickoff", "field_goal", "extra_point"])
    turnover = (_flag(p, "interception") | _flag(p, "fumble_lost") | _flag(p, "fourth_down_failed")
                | _flag(p, "punt_blocked") | (p["field_goal_result"] == "blocked") | _flag(p, "safety"))
    special = ((st_play & ret_td) | p["field_goal_result"].isin(["missed", "blocked"])
               | p["extra_point_result"].isin(["failed", "blocked"])
               | (st_play & _flag(p, "fumble_lost")))
    big = (p["play_type"].isin(["pass", "run"])
           & ((p["yards_gained"].fillna(0) >= 20) | (_flag(p, "touchdown") & (p["td_team"] == p["posteam"]))))
    penalty = (p["play_type"] == "no_play") | (_flag(p, "penalty") & (p["yards_gained"].fillna(0) == 0))
    sack = _flag(p, "sack")
    conv = (_flag(p, "third_down_converted") | _flag(p, "fourth_down_converted")
            | (p["two_point_conv_result"] == "success") | _flag(p, "two_point_attempt"))
    conds = [turnover & ~special, special, big, penalty, sack, conv]
    return pd.Series(np.select(conds, list(CAUSES[:-1]), CAUSES[-1]), index=p.index)


def credit_player(p: pd.DataFrame, victim: pd.Series) -> pd.Series:
    """Player credited for a crushing play: the beneficiary side's main player."""
    def first(*cols: str) -> pd.Series:
        out = pd.Series(np.nan, index=p.index, dtype=object)
        for c in cols:
            if c in p:
                out = out.fillna(p[c])
        return out

    offense = first("receiver_player_id", "rusher_player_id", "passer_player_id",
                    "kickoff_returner_player_id", "punt_returner_player_id", "kicker_player_id")
    defense = first("interception_player_id", "sack_player_id", "half_sack_1_player_id",
                    "fumble_recovery_1_player_id", "kickoff_returner_player_id", "punt_returner_player_id")
    beneficiary_has_ball = victim.notna() & (victim != p["posteam"])
    out = pd.Series(np.where(beneficiary_has_ball, offense, defense), index=p.index)
    return out.where(victim.notna())


def game_summary(p: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    """Per-game WP summary: excitement, min/max home WP, comeback/collapse, crushing counts."""
    post = p["hwp_v"] + p["hwpa_v"]
    q = pd.DataFrame({"game_id": p["game_id"], "pre": p["hwp_v"], "post": post,
                      "abs": p["hwpa_v"].abs(), "crush": (p["crush_tier_v"] > 0).astype(int),
                      "crush_p": (p["crush_tier_p"] > 0).astype(int)})
    agg = q.groupby("game_id").agg(excitement=("abs", "sum"), crush_count=("crush", "sum"),
                                   crush_count_p=("crush_p", "sum"),
                                   min_pre=("pre", "min"), min_post=("post", "min"),
                                   max_pre=("pre", "max"), max_post=("post", "max"))
    agg["home_min_wp"] = agg[["min_pre", "min_post"]].min(axis=1)
    agg["home_max_wp"] = agg[["max_pre", "max_post"]].max(axis=1)
    agg = agg[["excitement", "crush_count", "crush_count_p", "home_min_wp", "home_max_wp"]].reset_index()
    out = games.merge(agg, on="game_id", how="left")

    def tier(wp: float) -> int:
        return sum(wp <= t + 1e-12 for t in COMEBACK_TIERS)

    cb_team, cb_tier, cl_team, cl_tier = [], [], [], []
    for r in out.itertuples():
        if pd.isna(r.result) or pd.isna(r.home_min_wp) or r.result == 0:
            cb_team.append(None); cb_tier.append(0); cl_team.append(None); cl_tier.append(0)
            continue
        home_won = r.result > 0
        winner_min = r.home_min_wp if home_won else 1 - r.home_max_wp
        loser_max = (1 - r.home_min_wp) if home_won else r.home_max_wp
        t = tier(winner_min)
        cb_team.append((r.home_team if home_won else r.away_team) if t else None); cb_tier.append(t)
        t2 = tier(1 - loser_max)
        cl_team.append((r.away_team if home_won else r.home_team) if t2 else None); cl_tier.append(t2)
    out["comeback_team"], out["comeback_tier"] = cb_team, cb_tier
    out["collapse_team"], out["collapse_tier"] = cl_team, cl_tier
    return out


def drives(p: pd.DataFrame) -> pd.DataFrame:
    d = p[p["fixed_drive"].notna() & p["posteam"].notna()]
    return (d.groupby(["game_id", "fixed_drive"])
             .agg(posteam=("posteam", "first"), qtr=("qtr", "first"), start_yl=("yardline_100", "first"),
                  plays=("play_id", "count"), yards=("yards_gained", "sum"),
                  result=("fixed_drive_result", "last"), epa=("epa", "sum"), hwpa_v=("hwpa_v", "sum"))
             .reset_index().rename(columns={"fixed_drive": "drive"}))


# --- leaderboards -----------------------------------------------------------------------------

LEADER_STATS = {
    # key: (label, higher_is_better)
    "qb_epa": ("QB EPA/dropback", True),
    "qb_cpoe": ("CPOE", True),
    "qb_sr": ("QB success rate", True),
    "rush_epa": ("Rush EPA/carry", True),
    "rec_epa": ("Receiving EPA/target", True),
    "team_off_epa": ("Team offense EPA/play", True),
    "team_def_epa": ("Team defense EPA/play allowed", False),
    "team_sr": ("Team success rate", True),
}


def _rank(df: pd.DataFrame, higher: bool) -> pd.DataFrame:
    df = df.sort_values("value", ascending=not higher).reset_index(drop=True)
    df["rank"] = df["value"].rank(ascending=not higher, method="min").astype(int)
    n = len(df)
    df["pct"] = ((n - df["rank"]) / (n - 1)) if n > 1 else 1.0
    return df


def leaders(p: pd.DataFrame) -> pd.DataFrame:
    """Regular-season leaderboards with NFL-style per-team-game qualifiers (verify thresholds)."""
    r = p[(p["season_type"] == "REG") & p["epa"].notna()]
    team_games = r.groupby("posteam")["game_id"].nunique()
    tg = float(team_games.max()) if len(team_games) else 0.0
    out = []

    def add(key: str, grp: pd.DataFrame, min_n: float) -> None:
        grp = grp[grp["n"] >= min_n]
        if grp.empty:
            return
        ranked = _rank(grp, LEADER_STATS[key][1])
        ranked.insert(0, "stat", key)
        out.append(ranked)

    db = r[(r["qb_dropback"] == 1) & r["id"].notna()]
    g = db.groupby("id").agg(n=("qb_epa", "size"), value=("qb_epa", "mean"), team=("posteam", "last")).reset_index()
    add("qb_epa", g.rename(columns={"id": "entity"}), 14 * tg)
    g = db.groupby("id").agg(n=("success", "size"), value=("success", "mean"), team=("posteam", "last")).reset_index()
    add("qb_sr", g.rename(columns={"id": "entity"}), 14 * tg)
    att = r[(r["pass_attempt"] == 1) & r["cpoe"].notna() & r["passer_player_id"].notna()]
    g = att.groupby("passer_player_id").agg(n=("cpoe", "size"), value=("cpoe", "mean"),
                                           team=("posteam", "last")).reset_index()
    add("qb_cpoe", g.rename(columns={"passer_player_id": "entity"}), 14 * tg)
    ru = r[(r["rush"] == 1) & r["rusher_player_id"].notna()]
    g = ru.groupby("rusher_player_id").agg(n=("epa", "size"), value=("epa", "mean"),
                                          team=("posteam", "last")).reset_index()
    add("rush_epa", g.rename(columns={"rusher_player_id": "entity"}), 6.25 * tg)
    tgt = r[(r["pass_attempt"] == 1) & r["receiver_player_id"].notna()]
    g = tgt.groupby("receiver_player_id").agg(n=("epa", "size"), value=("epa", "mean"),
                                              rec=("complete_pass", "sum"), team=("posteam", "last")).reset_index()
    g = g[g["rec"] >= 1.875 * tg].drop(columns="rec")
    add("rec_epa", g.rename(columns={"receiver_player_id": "entity"}), 0)
    pr = r[(r["pass"] == 1) | (r["rush"] == 1)]
    g = pr.groupby("posteam").agg(n=("epa", "size"), value=("epa", "mean")).reset_index()
    g["team"] = g["posteam"]
    add("team_off_epa", g.rename(columns={"posteam": "entity"}), 0)
    g = pr.groupby("defteam").agg(n=("epa", "size"), value=("epa", "mean")).reset_index()
    g["team"] = g["defteam"]
    add("team_def_epa", g.rename(columns={"defteam": "entity"}), 0)
    g = pr.groupby("posteam").agg(n=("success", "size"), value=("success", "mean")).reset_index()
    g["team"] = g["posteam"]
    add("team_sr", g.rename(columns={"posteam": "entity"}), 0)
    if not out:
        return pd.DataFrame(columns=["stat", "entity", "n", "value", "team", "rank", "pct"])
    return pd.concat(out, ignore_index=True)[["stat", "entity", "team", "n", "value", "rank", "pct"]]
