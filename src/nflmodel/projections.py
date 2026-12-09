"""Player stat projections: team volume x player share x efficiency x opponent factor.

Everything is point-in-time (only games before kickoff). `project_team` is the exact formula
the Android app runs, so QB swaps and injury toggles there match what is backtested here.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .ingest import RAW, connect
from .players import STATUS_WEIGHT

FIRST_SEASON = 2012          # history used for states
FIRST_TEST = 2019            # backtest seasons
RELOCATED = {"STL": "LA", "SD": "LAC", "OAK": "LV"}

TEAM_HL, DEF_HL, QB_HL, SHARE_HL, EFF_HL, NAIVE_N = 8, 10, 16, 5, 12, 8
MIN_SHARE = 0.03             # listed if recent target or carry share is at least this
RECENT_TEAM_GAMES = 4        # ...and played for the team in its last N games
SKILL = {"RB", "FB", "WR", "TE"}

# Shrinkage strength (pseudo-attempts) toward league or position averages.
K_DEF = {"cmp": 150, "ypa": 150, "ptd": 400, "int": 400, "ypc": 120, "rtd": 300}
K_QB = {"cmp": 100, "ypa": 150, "ptd": 300, "int": 300, "ypc": 40, "rtd": 60}
K_PLAYER = {"catch": 40, "ypt": 40, "tdpt": 80, "ypc": 60, "rtd": 100}
# Share of team pass attempts targeted at listed players, and of non-QB carries they take
# (2015-2018 average). Listed shares are normalized to these totals.
TGT_LISTED, CAR_LISTED = 0.93, 0.95
QB_ATT_SHARE = 0.96          # starter's share of team pass attempts (backups, trick plays)
QB_CAR_PRIOR, QB_CAR_K = 2.5, 4.0  # carries per game, pseudo-games

# rate name -> (numerator stat, denominator stat)
PASS_RATES = {"cmp": ("pass_cmp", "pass_att"), "ypa": ("pass_yds", "pass_att"),
              "ptd": ("pass_td", "pass_att"), "int": ("pass_int", "pass_att")}
RUSH_RATES = {"ypc": ("rush_yds", "rush_att"), "rtd": ("rush_td", "rush_att")}
REC_RATES = {"catch": ("rec", "targets"), "ypt": ("rec_yds", "targets"), "tdpt": ("rec_td", "targets")}
STATS = ["pass_att", "pass_cmp", "pass_yds", "pass_td", "pass_int",
         "rush_att", "rush_yds", "rush_td", "targets", "rec", "rec_yds", "rec_td"]


# ---------------------------------------------------------------- the shared formula

def availability(status):
    return 1.0 - STATUS_WEIGHT.get(status, 0.0) if status else 1.0


def pos_bucket(pos):
    return "RB" if pos in ("RB", "FB") else pos


def project_team(t: dict, qb: dict, statuses: list) -> dict:
    """Projected box score for one team. `t` is the export's per-team block, `qb` a QB option
    with rates, `statuses` parallel to t["players"]. Returns {"qb": {...}, "players": [...]}."""
    A, C, o, base = t["pass_att"], t["rush_att"], t["opp"], t["base"]
    adj = {k: qb[k] / base[k] if base[k] else 1.0 for k in ("cmp", "ypa", "ptd")}
    ps = t["players"]
    av = [availability(s) for s in statuses]

    def scaled(key):
        # A missing player's share goes to available players at the same position
        # (RB and FB together); if none are left there, to everyone available.
        bucket = [pos_bucket(p["pos"]) for p in ps]
        out = [p[key] * a for p, a in zip(ps, av)]
        spill = 0.0
        for b in set(bucket):
            idx = [i for i, x in enumerate(bucket) if x == b]
            full = sum(ps[i][key] for i in idx)
            kept = sum(out[i] for i in idx)
            if kept > 0:
                for i in idx:
                    out[i] *= full / kept
            else:
                spill += full
        kept = sum(out)
        return [x * (1 + spill / kept) if kept > 0 else 0.0 for x in out]

    ts, cs = scaled("tshare"), scaled("cshare")
    qcar = qb["car"]
    qa = A * QB_ATT_SHARE
    out_qb = {
        "pass_att": qa, "pass_cmp": qa * qb["cmp"] * o["cmp"], "pass_yds": qa * qb["ypa"] * o["ypa"],
        "pass_td": qa * qb["ptd"] * o["ptd"], "pass_int": qa * qb["int"] * o["int"],
        "rush_att": qcar, "rush_yds": qcar * qb["ypc"] * o["ypc"], "rush_td": qcar * qb["rtd"] * o["rtd"],
    }
    players = []
    for p, tsh, csh in zip(ps, ts, cs):
        tg, car = A * tsh, max(C - qcar, 0.0) * csh
        players.append({
            "targets": tg, "rec": tg * p["catch"] * adj["cmp"] * o["cmp"],
            "rec_yds": tg * p["ypt"] * adj["ypa"] * o["ypa"],
            "rec_td": tg * p["tdpt"] * adj["ptd"] * o["ptd"],
            "rush_att": car, "rush_yds": car * p["ypc"] * o["ypc"], "rush_td": car * p["rtd"] * o["rtd"],
        })
    return {"qb": out_qb, "players": players}


# ---------------------------------------------------------------- data

def _box(con) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per player-team-game box stats and per team-game totals (offense and allowed)."""
    pbp = str(RAW / "pbp" / "play_by_play_*.parquet")
    plays = f"""SELECT * FROM read_parquet('{pbp}', union_by_name=true)
                WHERE season >= {FIRST_SEASON} AND posteam IS NOT NULL
                  AND coalesce(two_point_attempt, 0) = 0"""
    box = con.execute(f"""
        WITH p AS ({plays}),
        pass AS (SELECT game_id, posteam team, passer_player_id pid, count(*) pass_att,
                        sum(complete_pass) pass_cmp, sum(coalesce(passing_yards, 0)) pass_yds,
                        sum(pass_touchdown) pass_td, sum(interception) pass_int
                 FROM p WHERE passer_player_id IS NOT NULL AND pass_attempt = 1 AND sack = 0
                 GROUP BY ALL),
        rush AS (SELECT game_id, posteam team, rusher_player_id pid, count(*) rush_att,
                        sum(coalesce(rushing_yards, 0)) rush_yds, sum(rush_touchdown) rush_td
                 FROM p WHERE rusher_player_id IS NOT NULL GROUP BY ALL),
        rec AS (SELECT game_id, posteam team, receiver_player_id pid, count(*) targets,
                       sum(complete_pass) rec, sum(coalesce(receiving_yards, 0)) rec_yds,
                       sum(pass_touchdown) rec_td
                FROM p WHERE receiver_player_id IS NOT NULL AND sack = 0 GROUP BY ALL)
        SELECT * FROM pass FULL JOIN rush USING (game_id, team, pid)
                           FULL JOIN rec USING (game_id, team, pid)
    """).df().fillna(0)
    meta = con.execute("""SELECT game_id, season, CAST(gameday AS DATE) gameday, home_team, away_team,
                                 spread_line, total_line, result FROM games""").df()
    con.close()
    for c in ("home_team", "away_team"):
        meta[c] = meta[c].replace(RELOCATED)
    meta["gameday"] = pd.to_datetime(meta["gameday"])
    box["team"] = box["team"].replace(RELOCATED)
    box = box.merge(meta[["game_id", "season", "gameday"]], on="game_id")

    tot = box.groupby(["game_id", "team"], as_index=False)[STATS].sum()
    long = pd.concat([
        meta.assign(team=meta.home_team, opp=meta.away_team, spread=meta.spread_line, home=1),
        meta.assign(team=meta.away_team, opp=meta.home_team, spread=-meta.spread_line, home=0),
    ])[["game_id", "season", "gameday", "team", "opp", "spread", "total_line", "home", "result"]]
    tg = long.merge(tot, on=["game_id", "team"], how="left")
    allowed = tot.rename(columns={"team": "opp", **{s: f"a_{s}" for s in STATS}})
    tg = tg.merge(allowed, on=["game_id", "opp"], how="left")
    tg = tg[tg["season"] >= FIRST_SEASON]
    return box, tg


def _ewm(df, key, cols, hl, how="sum"):
    g = df.groupby(key, sort=False)
    return pd.DataFrame({c: g[c].transform(lambda s: getattr(s.ewm(halflife=hl), how)())
                         for c in cols}, index=df.index)


def _asof(left, right, by_left, by_right):
    """Latest `right` state strictly before each left row's gameday."""
    left = left.sort_values("gameday")
    right = right.sort_values("gameday").rename(columns={by_right: by_left})
    return pd.merge_asof(left, right, on="gameday", by=by_left,
                         allow_exact_matches=False, direction="backward")


def _league(tg) -> dict:
    """League rates by season, taken from the previous season (no look-ahead)."""
    done = tg[tg["pass_att"].notna()]
    s = done.groupby("season")[STATS].sum()
    rates = pd.DataFrame({k: s[n] / s[d] for k, (n, d) in {**PASS_RATES, **RUSH_RATES}.items()})
    rates.index = rates.index + 1
    return rates.to_dict("index")


# ---------------------------------------------------------------- pre-game states

class States:
    def __init__(self):
        box, tg = _box(connect())
        self.box, self.tg, self.lg = box, tg, _league(tg)
        con = connect()
        self.players = (con.execute("SELECT gsis_id, pfr_id, display_name, position FROM players").df()
                        .dropna(subset=["gsis_id"]).drop_duplicates("gsis_id").set_index("gsis_id"))
        con.close()
        done = tg[tg["pass_att"].notna()].sort_values(["gameday", "game_id"]).copy()

        # Team volume and passing baseline (offense), and what each defense allows.
        off = done[["team", "gameday", "pass_att", "rush_att"]].copy()
        off[["v_pass", "v_rush"]] = _ewm(done, "team", ["pass_att", "rush_att"], TEAM_HL, "mean").values
        base_cols = ["pass_cmp", "pass_yds", "pass_td", "pass_att"]
        bs = _ewm(done, "team", base_cols, TEAM_HL)
        off["b_cmp"] = bs["pass_cmp"] / bs["pass_att"]
        off["b_ypa"] = bs["pass_yds"] / bs["pass_att"]
        off["b_ptd"] = bs["pass_td"] / bs["pass_att"]
        self.off = off.drop(columns=["pass_att", "rush_att"])

        acols = [f"a_{s}" for s in STATS]
        dfn = done[["opp", "gameday", "season"]].copy()
        ds = _ewm(done, "opp", acols, DEF_HL)
        dfn["d_pass_vol"] = _ewm(done, "opp", ["a_pass_att", "a_rush_att"], DEF_HL, "mean")["a_pass_att"]
        dfn["d_rush_vol"] = _ewm(done, "opp", ["a_pass_att", "a_rush_att"], DEF_HL, "mean")["a_rush_att"]
        for k, (n, d) in {**PASS_RATES, **RUSH_RATES}.items():
            dfn[f"dn_{k}"], dfn[f"dd_{k}"] = ds[f"a_{n}"].values, ds[f"a_{d}"].values
        self.dfn = dfn.drop(columns=["season"])

        # QB rates (own games only), shrunk to the league average.
        qb = box[box["pass_att"] >= 5].sort_values(["gameday", "game_id"]).copy()
        qs = _ewm(qb, "pid", ["pass_cmp", "pass_yds", "pass_td", "pass_int", "pass_att",
                              "rush_att", "rush_yds", "rush_td"], QB_HL)
        qs["n"] = qb.groupby("pid").cumcount().add(1).values  # games (approx. weight)
        qs["w"] = _ewm(qb.assign(one=1.0), "pid", ["one"], QB_HL)["one"]
        self.qb = pd.concat([qb[["pid", "gameday"]], qs], axis=1)
        # Backup / rookie prior: how QBs did with < 150 career attempts before the game.
        car_att = qb.groupby("pid")["pass_att"].cumsum() - qb["pass_att"]
        rook = qb[car_att < 150][STATS].sum()
        self.rookie = {k: rook[n] / rook[d] for k, (n, d) in {**PASS_RATES, **RUSH_RATES}.items()}

        # Player shares (of team totals) and efficiency, over the player's own games.
        pb = box.merge(tg[["game_id", "team", "pass_att", "rush_att"]].rename(
            columns={"pass_att": "t_att", "rush_att": "t_car"}), on=["game_id", "team"])
        pb = pb[(pb["targets"] > 0) | (pb["rush_att"] > 0)].sort_values(["gameday", "game_id"]).copy()
        pb["tshare"] = pb["targets"] / pb["t_att"].clip(lower=1)
        pb["cshare"] = pb["rush_att"] / pb["t_car"].clip(lower=1)
        sh = _ewm(pb, "pid", ["tshare", "cshare"], SHARE_HL, "mean")
        ef = _ewm(pb, "pid", ["rec", "targets", "rec_yds", "rec_td", "rush_att", "rush_yds", "rush_td"], EFF_HL)
        self.pstate = pd.concat([pb[["pid", "team", "gameday"]], sh.add_prefix("s_"), ef.add_prefix("e_")], axis=1)
        pos = self.players["position"]
        pb["pos"] = pb["pid"].map(pos)
        agg = pb[pb["pos"].isin(SKILL)].groupby("pos")[STATS].sum()
        self.pos_prior = {p: {"catch": r.rec / r.targets, "ypt": r.rec_yds / r.targets,
                              "tdpt": r.rec_td / r.targets,
                              "ypc": r.rush_yds / max(r.rush_att, 1), "rtd": r.rush_td / max(r.rush_att, 1)}
                          for p, r in agg.iterrows()}
        self.pbox = pb  # actuals for the backtest

    # --- per team-game blocks (the export format)

    def team_rows(self, rows: pd.DataFrame) -> pd.DataFrame:
        """Attach pre-game team, defense states to team-game rows."""
        r = _asof(rows, self.off, "team", "team")
        r = _asof(r, self.dfn, "opp", "opp")
        return r.sort_values(["gameday", "game_id", "team"]).reset_index(drop=True)

    def opp_factors(self, r, lg) -> dict:
        f = {}
        for k in (*PASS_RATES, *RUSH_RATES):
            num, den = getattr(r, f"dn_{k}"), getattr(r, f"dd_{k}")
            num, den = (0.0, 0.0) if pd.isna(num) else (num, den)
            f[k] = ((num + K_DEF[k] * lg[k]) / (den + K_DEF[k])) / lg[k]
        return f

    def qb_rates(self, pid, gameday, lg) -> dict:
        s = self.qb[(self.qb["pid"] == pid) & (self.qb["gameday"] < gameday)].tail(1)
        prior = self.rookie
        if s.empty:
            return {**prior, "car": QB_CAR_PRIOR}
        s = s.iloc[0]
        out = {}
        for k, (n, d) in {**PASS_RATES, **RUSH_RATES}.items():
            out[k] = (s[n] + K_QB[k] * prior[k]) / (s[d] + K_QB[k])
        out["car"] = (s["rush_att"] + QB_CAR_PRIOR * QB_CAR_K) / (s["w"] + QB_CAR_K)
        return out

    def listed(self, team, gameday, team_dates) -> pd.DataFrame:
        """Skill players expected to play a role for `team` in a game on `gameday`."""
        prior_dates = team_dates[team_dates < gameday]
        if len(prior_dates) == 0:
            return self.pstate.iloc[0:0]
        cutoff = prior_dates[-min(RECENT_TEAM_GAMES, len(prior_dates))]
        ps = self.pstate
        before = ps[ps["gameday"] < gameday]
        cand = before[(before["team"] == team) & (before["gameday"] >= cutoff)]
        if cand.empty:
            return cand
        latest = before[before["pid"].isin(cand["pid"])].groupby("pid").tail(1)
        latest = latest[latest["team"] == team]
        latest = latest[latest["pid"].map(self.players["position"]).isin(SKILL)]
        return latest[(latest["s_tshare"] >= MIN_SHARE) | (latest["s_cshare"] >= MIN_SHARE)]

    def player_block(self, row) -> dict:
        pos = self.players["position"].get(row.pid, "WR")
        pr = self.pos_prior.get(pos, self.pos_prior["WR"])
        e = lambda c: getattr(row, f"e_{c}")
        rate = lambda n, d, k: (e(n) + K_PLAYER[k] * pr[k]) / (e(d) + K_PLAYER[k])
        return {"id": row.pid, "name": self.players["display_name"].get(row.pid, row.pid), "pos": pos,
                "tshare": round(float(row.s_tshare), 4), "cshare": round(float(row.s_cshare), 4),
                "catch": round(rate("rec", "targets", "catch"), 4),
                "ypt": round(rate("rec_yds", "targets", "ypt"), 3),
                "tdpt": round(rate("rec_td", "targets", "tdpt"), 4),
                "ypc": round(rate("rush_yds", "rush_att", "ypc"), 3),
                "rtd": round(rate("rush_td", "rush_att", "rtd"), 4)}


def fit_volume(r: pd.DataFrame):
    """OLS for team pass attempts and carries from recent volume, opponent, and the line."""
    X = lambda d, v, dv: np.column_stack([np.ones(len(d)), d[v], d[dv], d["spread"], d["total_line"]])
    ok = r.dropna(subset=["v_pass", "d_pass_vol", "spread", "total_line", "pass_att"])
    coef = {}
    for out, v, dv in (("pass_att", "v_pass", "d_pass_vol"), ("rush_att", "v_rush", "d_rush_vol")):
        coef[out] = np.linalg.lstsq(X(ok, v, dv), ok[out].to_numpy(float), rcond=None)[0]

    def predict(d):
        return {o: float((X(d, v, dv) @ coef[o])[0]) for o, v, dv in
                (("pass_att", "v_pass", "d_pass_vol"), ("rush_att", "v_rush", "d_rush_vol"))}
    return predict


def team_block(st: States, row, predict, lg, team_dates) -> dict:
    d = pd.DataFrame([row._asdict()]) if hasattr(row, "_asdict") else pd.DataFrame([row])
    vol = predict(d.fillna({"d_pass_vol": d["v_pass"], "d_rush_vol": d["v_rush"]}))
    base = {"cmp": row.b_cmp, "ypa": row.b_ypa, "ptd": row.b_ptd}
    lst = st.listed(row.team, row.gameday, team_dates)
    return {"pass_att": round(vol["pass_att"], 2), "rush_att": round(vol["rush_att"], 2),
            "opp": {k: round(v, 4) for k, v in st.opp_factors(row, lg).items()},
            "base": {k: round(float(v), 4) for k, v in base.items()},
            "players": _normalize([st.player_block(p) for p in lst.itertuples()])}


def _normalize(ps):
    for key, total in (("tshare", TGT_LISTED), ("cshare", CAR_LISTED)):
        s = sum(p[key] for p in ps)
        for p in ps:
            p[key] = round(p[key] * total / s, 4) if s > 0 else 0.0
    return ps


def round_qb(q):
    return {k: round(float(v), 4) for k, v in q.items()}


# ---------------------------------------------------------------- backtest

def backtest(st: States | None = None, first_test: int = FIRST_TEST) -> pd.DataFrame:
    """Walk-forward: projections for players who played, vs a last-8-games average."""
    st = st or States()
    rows = st.team_rows(st.tg[st.tg["pass_att"].notna() & st.tg["spread"].notna()])
    dates = {t: np.sort(g["gameday"].unique()) for t, g in st.tg.groupby("team")}
    pb = st.pbox.set_index(["game_id", "team", "pid"])
    con = connect()
    snaps = set(map(tuple, con.execute(
        "SELECT game_id, pfr_player_id FROM snaps WHERE offense_pct > 0").fetchall()))
    con.close()
    pfr = st.players["pfr_id"]
    zero = pd.Series(0.0, index=STATS)
    qbox = st.box[st.box["pass_att"] >= 1].set_index(["game_id", "team"])
    pbox_all = st.box.sort_values("gameday")
    out = []
    for season in sorted(rows["season"].unique()):
        if season < first_test:
            continue
        predict = fit_volume(rows[rows["season"] < season])
        lg = st.lg[season]
        for r in rows[rows["season"] == season].itertuples():
            if pd.isna(r.b_cmp):
                continue
            t = team_block(st, r, predict, lg, dates[r.team])
            # Starter = most pass attempts; projected as if known before kickoff.
            try:
                qg = qbox.loc[(r.game_id, r.team)]
            except KeyError:
                continue
            qg = qg if isinstance(qg, pd.DataFrame) else qg.to_frame().T
            starter = qg.sort_values("pass_att").iloc[-1]
            qb = st.qb_rates(starter["pid"], r.gameday, lg)
            def did_play(pid):
                f = pfr.get(pid)
                if isinstance(f, str):
                    return (r.game_id, f) in snaps
                return (r.game_id, r.team, pid) in pb.index
            played = [did_play(p["id"]) for p in t["players"]]
            proj = project_team(t, qb, [None if pl else "Out" for pl in played])
            hist = pbox_all[pbox_all["gameday"] < r.gameday]
            def naive(pid):
                h = hist[hist["pid"] == pid].tail(NAIVE_N)
                return h[STATS].mean() if len(h) else None
            nq = naive(starter["pid"])
            for k, v in proj["qb"].items():
                out.append((season, "QB", k, v, nq[k] if nq is not None else np.nan, starter[k]))
            for p, pl, pp in zip(t["players"], played, proj["players"]):
                if not pl:
                    continue
                key = (r.game_id, r.team, p["id"])
                act = pb.loc[key] if key in pb.index else zero
                npp = naive(p["id"])
                for k, v in pp.items():
                    out.append((season, p["pos"], k, v, npp[k] if npp is not None else np.nan, act[k]))
    return pd.DataFrame(out, columns=["season", "pos", "stat", "proj", "naive", "actual"])


def summarize(bt: pd.DataFrame) -> pd.DataFrame:
    bt = bt.dropna(subset=["naive"])
    bt = bt.assign(grp=np.where(bt["pos"] == "QB", "QB", "Skill"))
    g = bt.groupby(["grp", "stat"])
    return pd.DataFrame({
        "n": g.size(),
        "mae_model": g.apply(lambda d: (d.proj - d.actual).abs().mean()),
        "mae_naive": g.apply(lambda d: (d.naive - d.actual).abs().mean()),
        "bias": g.apply(lambda d: (d.proj - d.actual).mean()),
    }).reset_index()
