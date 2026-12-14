from replay_highlights.fps import TICK_RATE, simulate


def test_same_seed_same_match():
    a, b = simulate(5, 20), simulate(5, 20)
    assert a.events == b.events
    assert a.inputs[-1] == b.inputs[-1]


def test_logs_have_one_input_row_per_player_per_tick():
    m = simulate(1, 10)
    assert len(m.inputs) == 10 * TICK_RATE * 4
    assert m.events[0]["type"] == "match_start" and m.events[-1]["type"] == "match_end"


def test_demo_has_a_frame_per_tick_and_lists_kills():
    m = simulate(6, 30)
    d = m.demo()
    assert len(d["frames"]) == 30 * TICK_RATE
    kills = [e for e in m.events if e["type"] == "kill"]
    assert len(d["kills"]) == len(kills)
