"""Golden-game and invariant checks for the Stat Guru builder. Needs data/raw (run `nflmodel ingest`)."""
import gzip
import shutil
import sqlite3

import pytest

from nflmodel.ingest import RAW
from statguru import build

pytestmark = pytest.mark.skipif(not (RAW / "games.csv").exists(), reason="no raw data")


@pytest.fixture(scope="module")
def dbs(tmp_path_factory):
    out = {}
    for s in (2016, 2017, 2022):
        d = tmp_path_factory.mktemp(str(s))
        m = build.build(s, s, d, download=False)
        gz = d / next(f["name"] for f in m["files"] if f["kind"] == "season")
        db = d / "s.db"
        with gzip.open(gz) as f, open(db, "wb") as o:
            shutil.copyfileobj(f, o)
        out[s] = sqlite3.connect(db)
    return out


def game(c, gid):
    c.row_factory = sqlite3.Row
    return c.execute("SELECT * FROM games WHERE game_id=?", (gid,)).fetchone()


def top_crush(c, gid):
    return c.execute("SELECT crush_victim_v, crush_tier_v, hwpa_v, cause FROM plays WHERE game_id=? "
                     "AND crush_tier_v>0 ORDER BY abs(hwpa_v) DESC", (gid,)).fetchone()


def test_minneapolis_miracle(dbs):
    victim, tier, wpa, cause = top_crush(dbs[2017], "2017_19_NO_MIN")
    assert (victim, tier, cause) == ("NO", 3, "big_play") and wpa > 0.8


def test_28_3(dbs):
    g = game(dbs[2016], "2016_21_NE_ATL")
    assert (g["comeback_team"], g["comeback_tier"], g["collapse_team"]) == ("NE", 2, "ATL")


def test_33_point_comeback(dbs):
    g = game(dbs[2022], "2022_15_IND_MIN")
    assert (g["comeback_team"], g["comeback_tier"]) == ("MIN", 3)


def test_invariants(dbs):
    for c in dbs.values():
        assert c.execute("PRAGMA user_version").fetchone()[0] == build.SCHEMA_VERSION
        # last snap of every finished game lands on the final result
        bad = c.execute("""SELECT count(*) FROM plays p JOIN games g USING (game_id)
            WHERE p.seq = (SELECT max(seq) FROM plays q WHERE q.game_id = p.game_id) AND g.result IS NOT NULL
            AND abs(p.hwp_v + p.hwpa_v - CASE WHEN g.result>0 THEN 1 WHEN g.result<0 THEN 0 ELSE 0.5 END) > 1e-4""").fetchone()[0]
        assert bad == 0
        assert c.execute("SELECT count(*) FROM plays WHERE crush_tier_v>0 AND crush_victim_v IS NULL").fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM leaders WHERE stat='team_off_epa'").fetchone()[0] == 32


def test_team_codes_match_schedule(dbs):
    for c in dbs.values():
        teams = {r[0] for r in c.execute("SELECT home_team FROM games UNION SELECT away_team FROM games")}
        used = {r[0] for r in c.execute("SELECT crush_victim_v FROM plays WHERE crush_victim_v IS NOT NULL "
                                        "UNION SELECT posteam FROM plays WHERE posteam IS NOT NULL "
                                        "UNION SELECT team FROM leaders WHERE team IS NOT NULL")}
        assert used <= teams, used - teams
