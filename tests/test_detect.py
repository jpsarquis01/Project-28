from replay_highlights.detect import detect, net_turn


def inputs_for(player, aims, t0=0.0, scoped=False):
    return [{"t": round(t0 + i / 30, 4), "player": player, "alive": True, "keys": "",
             "aim_deg": a, "scoped": scoped, "fire": False} for i, a in enumerate(aims)]


def kill(t, player="red", victim="blue", distance=100.0, streak=0, scores=None):
    return {"t": t, "type": "kill", "player": player, "victim": victim, "weapon": "sniper",
            "distance": distance, "victim_streak": streak,
            "scores": scores or {"red": 1, "blue": 0, "green": 0, "yellow": 0}}


def test_net_turn_counts_wraparound_as_short_turn():
    # 300 -> 30 is +90, not -270
    assert net_turn([212, 300, 30, 120, 215, 270]) == 418


def test_wiggle_cancels_out():
    assert abs(net_turn([0, 40, 0, 40, 0, 40, 0])) < 1e-9


def test_spin_kill_is_caught():
    # 30 ticks (1 s) turning 14 deg per tick = 406 deg one way
    aims = [(i * 14) % 360 for i in range(31)]
    moments = detect(inputs_for("red", aims), [kill(1.0)])
    assert "spin360" in moments[0].tags
    assert moments[0].points == 5  # kill 1 + spin 4


def test_wiggle_kill_is_not_a_spin():
    aims = [(0 if i % 2 else 60) for i in range(31)]
    moments = detect(inputs_for("red", aims), [kill(1.0)])
    assert "spin360" not in moments[0].tags


def test_slow_spin_over_two_seconds_does_not_count():
    aims = [(i * 7) % 360 for i in range(61)]  # 420 deg, but over 2 s
    moments = detect(inputs_for("red", aims), [kill(2.0)])
    assert "spin360" not in moments[0].tags


def test_noscope_needs_scope_off_and_range():
    far = detect(inputs_for("red", [0] * 31), [kill(1.0, distance=350)])
    near = detect(inputs_for("red", [0] * 31), [kill(1.0, distance=120)])
    scoped = detect(inputs_for("red", [0] * 31, scoped=True), [kill(1.0, distance=350)])
    assert "noscope" in far[0].tags
    assert "noscope" not in near[0].tags
    assert "noscope" not in scoped[0].tags


def test_triple_kill_inside_two_seconds():
    events = [kill(1.0, victim="blue"), kill(1.8, victim="green"), kill(2.9, victim="yellow")]
    moments = detect(inputs_for("red", [0] * 100), events)
    triples = [m for m in moments if m.kind == "triple_kill"]
    assert len(triples) == 1 and triples[0].points == 5
    assert triples[0].start == 0.0 and triples[0].end == 2.9 + 3.0


def test_three_kills_too_slow_is_not_a_triple():
    events = [kill(1.0), kill(2.0), kill(3.5)]
    moments = detect(inputs_for("red", [0] * 120), events)
    assert not [m for m in moments if m.kind == "triple_kill"]


def test_shutdown_bonus():
    moments = detect(inputs_for("red", [0] * 31), [kill(1.0, streak=3)])
    assert "shutdown" in moments[0].tags and moments[0].points == 3
