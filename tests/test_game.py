from replay_highlights.game import simulate


def test_same_seed_same_match():
    a, b = simulate(5, 20), simulate(5, 20)
    assert a.events == b.events
    assert a.inputs[-1] == b.inputs[-1]


def test_logs_have_one_input_row_per_player_per_tick():
    m = simulate(1, 10)
    assert len(m.inputs) == 10 * 30 * 4
    assert m.events[0]["type"] == "match_start" and m.events[-1]["type"] == "match_end"
