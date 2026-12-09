"""Walk-forward backtest against nflverse closing spreads, plus upcoming-game predictions.

Conventions (nflverse): result = home_score - away_score; spread_line = market's
expected home margin (positive = home favored). Home covers when result > spread_line.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .features import FEATURE_SETS, FEATURES, build_game_frame
from .ingest import DATA

MIN_PRIOR_GAMES = 4
WIN_PAYOUT = 100 / 110  # standard -110 juice
EDGES = (0, 1, 2, 3, 4)


def make_model():
    return make_pipeline(StandardScaler(), Ridge(alpha=10.0))


def usable(df: pd.DataFrame, feats=FEATURES) -> pd.DataFrame:
    ok = (
        df[feats].notna().all(axis=1)
        & (df["home_n_games"] >= MIN_PRIOR_GAMES)
        & (df["away_n_games"] >= MIN_PRIOR_GAMES)
    )
    return df[ok]


def walk_forward(df: pd.DataFrame, first_test: int, train_from: int,
                 feats=FEATURES) -> pd.DataFrame:
    done = usable(df[df["result"].notna()], feats)
    preds = []
    for season in sorted(s for s in done["season"].unique() if s >= first_test):
        train = done[(done["season"] < season) & (done["season"] >= train_from)]
        test = done[done["season"] == season].copy()
        model = make_model().fit(train[feats], train["result"])
        test["pred"] = model.predict(test[feats])
        preds.append(test)
    return pd.concat(preds, ignore_index=True)


def ats_table(p: pd.DataFrame) -> pd.DataFrame:
    p = p[p["spread_line"].notna()]
    rows = []
    for e in EDGES:
        edge = p["pred"] - p["spread_line"]
        bets = p[edge.abs() > e]
        cover = np.sign(bets["result"] - bets["spread_line"])
        pick = np.sign((bets["pred"] - bets["spread_line"]))
        outcome = cover * pick  # +1 win, -1 loss, 0 push
        w, l = int((outcome > 0).sum()), int((outcome < 0).sum())
        units = w * WIN_PAYOUT - l
        rows.append({
            "edge_gt": e, "bets": w + l, "win_pct": w / max(w + l, 1),
            "units": units, "roi": units / max(w + l, 1),
        })
    return pd.DataFrame(rows)


def season_table(p: pd.DataFrame) -> pd.DataFrame:
    p = p[p["spread_line"].notna()]
    def agg(g):
        edge = g["pred"] - g["spread_line"]
        cover = np.sign(g["result"] - g["spread_line"]) * np.sign(edge)
        w, l = (cover > 0).sum(), (cover < 0).sum()
        return pd.Series({
            "games": len(g),
            "model_mae": (g["pred"] - g["result"]).abs().mean(),
            "market_mae": (g["spread_line"] - g["result"]).abs().mean(),
            "ats_win_pct": w / max(w + l, 1),
        })
    return p.groupby("season").apply(agg, include_groups=False)


def run_backtest(first_test: int = 2006, train_from: int = 1999) -> None:
    df = build_game_frame()
    p = walk_forward(df, first_test, train_from)
    out = DATA / "out"
    out.mkdir(parents=True, exist_ok=True)
    cols = ["game_id", "season", "week", "gameday", "away_team", "home_team",
            "result", "spread_line", "pred"]
    p[cols].to_csv(out / "backtest_predictions.csv", index=False)

    pd.set_option("display.width", 120)
    print(season_table(p).round(3).to_string())
    with_line = p[p["spread_line"].notna()]
    print(f"\nOverall ({len(with_line)} games): model MAE "
          f"{(with_line.pred - with_line.result).abs().mean():.2f} vs market MAE "
          f"{(with_line.spread_line - with_line.result).abs().mean():.2f}")
    print("\nAgainst the spread at -110 (break-even 52.4%):")
    print(ats_table(p).round(3).to_string(index=False))
    print(f"\nPredictions saved to {out / 'backtest_predictions.csv'}")


def predict_upcoming(train_from: int = 1999) -> None:
    df = build_game_frame()
    done = usable(df[df["result"].notna() & (df["season"] >= train_from)])
    model = make_model().fit(done[FEATURES], done["result"])
    up = usable(df[df["result"].isna()]).copy()
    if up.empty:
        print("No upcoming games with enough history.")
        return
    first = up.iloc[up["gameday"].argmin()]
    nxt = up[(up["season"] == first["season"]) & (up["week"] == first["week"])].copy()
    nxt["pred"] = model.predict(nxt[FEATURES])
    nxt["edge"] = nxt["pred"] - nxt["spread_line"]
    cols = ["gameday", "away_team", "home_team", "spread_line", "pred", "edge"]
    nxt["gameday"] = nxt["gameday"].dt.date
    nxt[["pred", "edge"]] = nxt[["pred", "edge"]].round(1)
    print(f"Season {first['season']} week {first['week']}. "
          "Predicted home margin vs market (positive edge = model likes home):")
    print(nxt[cols].to_string(index=False))


def compare(first_test: int = 2013, train_from: int = 1999) -> None:
    """Same walk-forward on each feature set, scored on identical games."""
    df = build_game_frame()
    runs = {name: walk_forward(df, first_test, train_from, f) for name, f in FEATURE_SETS.items()}
    common = set.intersection(*(set(p["game_id"]) for p in runs.values()))
    rows = []
    for name, p in runs.items():
        p = p[p["game_id"].isin(common) & p["spread_line"].notna()]
        ats = ats_table(p).set_index("edge_gt")
        rows.append({
            "features": name, "games": len(p),
            "model_mae": (p["pred"] - p["result"]).abs().mean(),
            "market_mae": (p["spread_line"] - p["result"]).abs().mean(),
            "ats_all": ats.loc[0, "win_pct"], "roi_all": ats.loc[0, "roi"],
            "ats_edge3": ats.loc[3, "win_pct"], "bets_edge3": ats.loc[3, "bets"],
            "roi_edge3": ats.loc[3, "roi"],
        })
    print(f"Walk-forward, test seasons {first_test}+ (break-even ATS 52.4%):")
    print(pd.DataFrame(rows).round(3).to_string(index=False))
    full = runs["base+qb+players"]
    model = make_model().fit(usable(df[df["result"].notna()])[FEATURES],
                             usable(df[df["result"].notna()])["result"])
    coefs = pd.Series(model[-1].coef_, index=FEATURES).round(2)
    print("\nStandardized coefficients (points per 1 SD), full model:")
    print(coefs.sort_values(key=abs, ascending=False).to_string())
