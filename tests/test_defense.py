import pandas as pd

from statguru.build import defense_credits


def test_defense_credits():
    p = pd.DataFrame({
        "game_id": ["g", "g", "g"], "play_id": [1.0, 2.0, 3.0], "defteam": ["A", "A", "A"],
        "pass": [1, 0, 0], "rush": [0, 1, 0],
        "half_sack_1_player_id": ["x", None, None], "half_sack_2_player_id": ["y", None, None],
        "solo_tackle_1_player_id": [None, "x", "x"], "assist_tackle_1_player_id": [None, "x", None],
        "fumble_recovery_1_player_id": [None, "y", None], "fumble_recovery_1_team": [None, "B", None],
    })
    d = defense_credits(p).set_index(["play_id", "player_id"])
    assert d.loc[(1, "x"), "sack"] == 0.5 and d.loc[(1, "y"), "sack"] == 0.5
    assert d.loc[(2, "x"), "tkl"] == 1 and d.loc[(2, "x"), "ast"] == 0  # tackle wins over assist
    assert (2, "y") not in d.index  # offense recovered its own fumble
    assert 3 not in d.index.get_level_values(0)  # not a scrimmage play
