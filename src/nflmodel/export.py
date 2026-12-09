"""Export everything the Android app needs into one JSON file.

The app re-implements the linear model (standardize -> dot coef + intercept), so it can
recompute a game when the user swaps a QB or changes a player's status.
"""

from __future__ import annotations

import datetime as dt
import json
import math

import pandas as pd

from .backtest import make_model, usable, walk_forward
from .features import FEATURES, PLAYER_FEATURES, QB_FEATURES, build_game_frame
from .ingest import DATA
from .players import GROUPS, STATUS_WEIGHT
from . import projections as pj
from .qb import PRIOR_EPA, qb_states

APP_FORMAT = 2
MIN_ROLE = 0.25  # regulars listed for what-ifs; injured players are always listed
QB_LOOKBACK_SEASONS = 2


def _f(x, nd=4):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), nd)


def _feature_group(name: str) -> str:
    if name in QB_FEATURES:
        return "qb"
    if name in PLAYER_FEATURES:
        return "injuries"
    if name in ("home_field", "rest_diff", "div_game"):
        return "situation"
    return "team"


def export(path=None, first_test: int = 2006) -> None:
    df = build_game_frame()
    a = dict(df.attrs)
    df.attrs.clear()  # pandas compares attrs on concat; DataFrame values there break it
    names = (a["players"].dropna(subset=["pfr_id"]).drop_duplicates("pfr_id")
             .set_index("pfr_id")["display_name"])
    qb_names = (a["players"].dropna(subset=["gsis_id"]).drop_duplicates("gsis_id")
                .set_index("gsis_id")["display_name"])

    done = usable(df[df["result"].notna()])
    model = make_model().fit(done[FEATURES], done["result"])
    scaler, ridge = model[0], model[-1]

    # Backtest picks (walk-forward, full feature set).
    bt = walk_forward(df, first_test, 1999)
    bt = bt[bt["spread_line"].notna()].sort_values(["gameday", "game_id"])
    backtest = [
        [r.season, r.week, r.gameday.strftime("%Y-%m-%d"), r.away_team, r.home_team,
         int(r.result), float(r.spread_line), round(float(r.pred), 2)]
        for r in bt.itertuples()
    ]

    # Current QB ratings and recent QBs per team.
    qbg = a["qb_games"]
    latest = qb_states(qbg).sort_values("gameday").groupby("qb_id").tail(1).set_index("qb_id")
    cur_season = int(df.loc[df["result"].notna(), "season"].max())
    recent = qbg.merge(df[["game_id", "season"]], on="game_id")
    recent = recent[recent["season"] > cur_season - QB_LOOKBACK_SEASONS]
    recent["team"] = recent["team"].replace({"STL": "LA", "SD": "LAC", "OAK": "LV"})
    team_qbs = recent.groupby(["team", "qb_id"], as_index=False)["dropbacks"].sum()

    roles = a["roles"]
    status = a["injury_status"].assign(w=lambda d: d["report_status"].map(STATUS_WEIGHT))
    status = status.sort_values("w", na_position="first").groupby(
        ["game_id", "team", "pfr_id"]).tail(1)

    def qb_options(team, starter_id):
        opts = team_qbs[team_qbs["team"] == team].sort_values("dropbacks", ascending=False)
        ids = list(dict.fromkeys(([starter_id] if isinstance(starter_id, str) else [])
                                 + opts["qb_id"].head(4).tolist()))
        out = [{"id": q, "name": qb_names.get(q, q),
                "rating": _f(latest["qb_rating"].get(q, PRIOR_EPA))} for q in ids]
        out.append({"id": "backup", "name": "Unknown backup / rookie", "rating": PRIOR_EPA})
        return out

    def player_list(game_id, team):
        r = roles[(roles["game_id"] == game_id) & (roles["team"] == team)]
        s = status[(status["game_id"] == game_id) & (status["team"] == team)].set_index("pfr_id")
        keep = r[(r["role"] >= MIN_ROLE) | r["pfr_player_id"].isin(s.index)]
        out = []
        for p in keep.sort_values(["grp", "role"], ascending=[True, False]).itertuples():
            st = s["report_status"].get(p.pfr_player_id)
            out.append({"name": names.get(p.pfr_player_id, p.pfr_player_id), "group": p.grp,
                        "role": _f(p.role, 3),
                        "status": st if st in STATUS_WEIGHT else None, "pfr": p.pfr_player_id})
        return out

    # Stat projections: per team volumes, opponent factors and player inputs; QB rates per option.
    ps = pj.States()
    vol = pj.fit_volume(ps.team_rows(ps.tg[ps.tg["pass_att"].notna()]))
    team_dates = {t: sorted(g["gameday"].unique()) for t, g in ps.tg.groupby("team")}
    team_dates = {t: pd.to_datetime(pd.Series(v)).to_numpy() for t, v in team_dates.items()}
    up_rows = ps.team_rows(ps.tg[ps.tg["pass_att"].isna() & ps.tg["spread"].notna()])
    up_rows = {(r.game_id, r.team): r for r in up_rows.itertuples()}
    gsis_pfr = ps.players["pfr_id"]

    def projection(game_id, team, season, plist, qb):
        r = up_rows.get((game_id, team))
        if r is None or pd.isna(r.b_cmp):
            return None
        lg = ps.lg[season]
        t = pj.team_block(ps, r, vol, lg, team_dates[team])
        pfr_index = {p["pfr"]: i for i, p in enumerate(plist)}
        st = status[(status["game_id"] == game_id) & (status["team"] == team)].set_index("pfr_id")
        for p in t["players"]:
            f = gsis_pfr.get(p.pop("id"))
            p["link"] = pfr_index.get(f, -1)
            rs = st["report_status"].get(f) if isinstance(f, str) else None
            p["status"] = rs if rs in STATUS_WEIGHT else None
        for o in qb["options"]:
            q = ps.rookie | {"car": pj.QB_CAR_PRIOR} if o["id"] == "backup" else \
                ps.qb_rates(o["id"], r.gameday, lg)
            o["rates"] = pj.round_qb(q)
        return t

    up = df[df["result"].isna() & df["spread_line"].notna()]
    upcoming = []
    for g in up.itertuples():
        row = df.loc[g.Index]
        sides = {}
        for side in ("home", "away"):
            team = row[f"{side}_team"]
            qb = {"id": row[f"{side}_qb_id"] if isinstance(row[f"{side}_qb_id"], str) else None,
                  "rating": _f(row[f"{side}_qb_rating"]), "base": _f(row[f"{side}_qb_base"]),
                  "options": qb_options(team, row[f"{side}_qb_id"])}
            plist = player_list(g.game_id, team)
            proj = projection(g.game_id, team, int(g.season), plist, qb)
            for p in plist:
                del p["pfr"]
            sides[side] = (qb, plist, proj)
        upcoming.append({
            "id": g.game_id, "season": int(g.season), "week": int(g.week),
            "gameday": g.gameday.strftime("%Y-%m-%d"),
            "away": g.away_team, "home": g.home_team,
            "spread": float(g.spread_line), "total": _f(g.total_line, 1),
            "features": {f: _f(row[f]) for f in FEATURES},
            "complete": bool(row[FEATURES].notna().all()),
            **{f"{side}_qb": sides[side][0] for side in sides},
            **{f"{side}_players": sides[side][1] for side in sides},
            **{f"{side}_proj": sides[side][2] for side in sides},
        })

    pbt = pj.summarize(pj.backtest(ps))

    data = {
        "format": APP_FORMAT,
        "generated": dt.datetime.now().isoformat(timespec="minutes"),
        "season": cur_season,
        "model": {
            "features": FEATURES,
            "groups": {f: _feature_group(f) for f in FEATURES},
            "mean": [round(float(x), 6) for x in scaler.mean_],
            "scale": [round(float(x), 6) for x in scaler.scale_],
            "coef": [round(float(x), 6) for x in ridge.coef_],
            "intercept": round(float(ridge.intercept_), 6),
            "status_weight": STATUS_WEIGHT,
            "position_groups": GROUPS,
            "train_games": len(done),
        },
        "upcoming": upcoming,
        "backtest_columns": ["season", "week", "date", "away", "home", "result", "spread", "pred"],
        "backtest": backtest,
        "projection": {
            "tgt_listed": pj.TGT_LISTED, "car_listed": pj.CAR_LISTED, "qb_att_share": pj.QB_ATT_SHARE,
            "backtest_from": pj.FIRST_TEST, "naive_games": pj.NAIVE_N,
            "backtest": [[r.grp, r.stat, int(r.n), round(r.mae_model, 3), round(r.mae_naive, 3)]
                         for r in pbt.itertuples()],
        },
    }
    path = path or DATA / "out" / "app_data.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":")))
    print(f"Wrote {path} ({path.stat().st_size / 1024:.0f} KB): "
          f"{len(upcoming)} upcoming games, {len(backtest)} backtest picks")
