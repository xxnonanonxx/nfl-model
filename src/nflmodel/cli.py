import argparse

from pathlib import Path

from . import backtest, export, ingest


def main() -> None:
    ap = argparse.ArgumentParser(prog="nflmodel")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("ingest", help="download nflverse data into DuckDB")
    p.add_argument("--start", type=int, default=ingest.FIRST_PBP_SEASON)
    p.add_argument("--end", type=int, default=None)

    p = sub.add_parser("backtest", help="walk-forward backtest vs closing spreads")
    p.add_argument("--first-test", type=int, default=2006)
    p.add_argument("--train-from", type=int, default=1999)

    p = sub.add_parser("compare", help="backtest each feature set on the same games")
    p.add_argument("--first-test", type=int, default=2013)

    p = sub.add_parser("export", help="write app_data.json for the Android app")
    p.add_argument("--out", type=Path, default=None)

    sub.add_parser("predict", help="predict the next week's games")

    a = ap.parse_args()
    if a.cmd == "ingest":
        ingest.ingest(a.start, a.end)
    elif a.cmd == "backtest":
        backtest.run_backtest(a.first_test, a.train_from)
    elif a.cmd == "compare":
        backtest.compare(a.first_test)
    elif a.cmd == "export":
        export.export(a.out)
    else:
        backtest.predict_upcoming()
