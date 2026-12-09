import argparse
from pathlib import Path

from nflmodel.ingest import FIRST_PBP_SEASON

from . import build


def main() -> None:
    ap = argparse.ArgumentParser(prog="statguru")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("build", help="build season/current SQLite files and manifest.json into dist/")
    p.add_argument("--first", type=int, default=FIRST_PBP_SEASON)
    p.add_argument("--last", type=int, default=None)
    p.add_argument("--out", type=Path, default=build.DIST)
    p.add_argument("--no-download", action="store_true", help="use data/raw as is")
    a = ap.parse_args()
    build.build(a.first, a.last, a.out, download=not a.no_download)
