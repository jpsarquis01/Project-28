from replay_highlights.detect import detect, net_turn


def inputs_for(player, yaws, t0=0.0, jump_at=None, roll_at=None):
    rows = []
    for i, a in enumerate(yaws):
        t = round(t0 + i / 30, 4)
        rows.append({"t": t, "player": player, "alive": True, "keys": "", "yaw_deg": a,
                     "pitch_deg": 0.0, "fire": False, "jump": jump_at is not None and
                     abs(t - jump_at) < 1e-3, "roll": roll_at is not None and abs(t - roll_at) < 1e-3})
    return rows


def kill(t, player="red", victim="blue", distance=10.0, streak=0, headshot=False, scores=None,
         behind=False):
    return {"t": t, "type": "kill", "player": player, "victim": victim, "weapon": "blaster",
            "headshot": headshot, "distance": distance, "victim_streak": streak,
            "from_behind": behind,
            "scores": scores or {"red": 1, "blue": 0, "green": 0, "yellow": 0}}


def test_net_turn_counts_wraparound_as_short_turn():
    # 300 -> 30 is +90, not -270
    assert net_turn([212, 300, 30, 120, 215, 270]) == 418


def test_wiggle_cancels_out():
    assert abs(net_turn([0, 40, 0, 40, 0, 40, 0])) < 1e-9


def test_spin_kill_is_caught():
    # 30 ticks (1 s) turning 14 deg per tick = 406 deg one way
    yaws = [(i * 14) % 360 for i in range(31)]
    moments = detect(inputs_for("red", yaws), [kill(1.0)])
    assert "spin360" in moments[0].tags
    assert moments[0].points == 5  # kill 1 + spin 4


def test_wiggle_kill_is_not_a_spin():
    yaws = [(0 if i % 2 else 60) for i in range(31)]
    moments = detect(inputs_for("red", yaws), [kill(1.0)])
    assert "spin360" not in moments[0].tags


def test_slow_spin_over_two_seconds_does_not_count():
    yaws = [(i * 7) % 360 for i in range(61)]  # 420 deg, but over 2 s
    moments = detect(inputs_for("red", yaws), [kill(2.0)])
    assert "spin360" not in moments[0].tags


def test_headshot_adds_a_point():
    m = detect(inputs_for("red", [0] * 31), [kill(1.0, headshot=True)])[0]
    assert "headshot" in m.tags and m.points == 2


def test_long_flick_needs_range_and_a_snap():
    snap = [0] * 25 + [0, 10, 20, 30, 40, 50]          # 50 deg in the last 0.2 s
    far = detect(inputs_for("red", snap), [kill(1.0, distance=25)])
    near = detect(inputs_for("red", snap), [kill(1.0, distance=8)])
    steady = detect(inputs_for("red", [0] * 31), [kill(1.0, distance=25)])
    assert "flick" in far[0].tags
    assert "flick" not in near[0].tags
    assert "flick" not in steady[0].tags


def test_low_health_kill_uses_hit_events():
    events = [{"t": 0.5, "type": "hit", "player": "blue", "target": "red", "headshot": False,
               "hp_left": 25}, kill(1.0)]
    m = [m for m in detect(inputs_for("red", [0] * 31), events) if m.kind == "kill"][0]
    assert "low_hp" in m.tags


def test_respawn_resets_health():
    events = [{"t": 0.2, "type": "hit", "player": "blue", "target": "red", "headshot": False,
               "hp_left": 25},
              {"t": 0.5, "type": "respawn", "player": "red"}, kill(1.0)]
    m = [m for m in detect(inputs_for("red", [0] * 31), events) if m.kind == "kill"][0]
    assert "low_hp" not in m.tags


def test_triple_kill_inside_two_seconds():
    events = [kill(1.0, victim="blue"), kill(1.8, victim="green"), kill(2.9, victim="yellow")]
    moments = detect(inputs_for("red", [0] * 100), events)
    triples = [m for m in moments if m.kind == "triple_kill"]
    assert len(triples) == 1 and triples[0].points == 5
    assert triples[0].start == 0.0 and triples[0].end == 2.9 + 3.0


def test_two_quick_kills_make_a_double():
    moments = detect(inputs_for("red", [0] * 100), [kill(1.0), kill(2.5)])
    assert [m.kind for m in moments if m.kind != "kill"] == ["double_kill"]


def test_three_kills_too_slow_is_not_a_triple():
    events = [kill(1.0), kill(3.5), kill(6.0)]
    moments = detect(inputs_for("red", [0] * 200), events)
    assert not [m for m in moments if m.kind in ("triple_kill", "double_kill")]


def test_shutdown_bonus():
    moments = detect(inputs_for("red", [0] * 31), [kill(1.0, streak=3)])
    assert "shutdown" in moments[0].tags and moments[0].points == 3


def test_mid_air_kill_needs_a_recent_jump():
    air = detect(inputs_for("red", [0] * 31, jump_at=round(20 / 30, 4)), [kill(1.0)])[0]
    old = detect(inputs_for("red", [0] * 31, jump_at=0.0), [kill(1.0)])[0]
    assert "air_shot" in air.tags and air.points == 3
    assert "air_shot" not in old.tags


def test_spin_kill_is_not_also_counted_as_mid_air():
    yaws = [(i * 14) % 360 for i in range(31)]
    m = detect(inputs_for("red", yaws, jump_at=0.9), [kill(1.0)])[0]
    assert "spin360" in m.tags and "air_shot" not in m.tags


def test_roll_dodge_kill():
    m = detect(inputs_for("red", [0] * 61, roll_at=1.0), [kill(2.0)])[0]
    late = detect(inputs_for("red", [0] * 121, roll_at=1.0), [kill(3.5)])[0]
    assert "roll" in m.tags and "roll" not in late.tags


def test_kill_from_behind_comes_from_the_kill_event():
    m = detect(inputs_for("red", [0] * 31), [kill(1.0, behind=True)])[0]
    assert "behind" in m.tags and m.points == 3


def test_near_miss_only_counts_on_a_hurt_target():
    nm = {"t": 1.0, "type": "near_miss", "player": "red", "target": "blue", "miss_m": 0.1}
    healthy = detect(inputs_for("red", [0] * 31), [nm])
    hurt = detect(inputs_for("red", [0] * 31),
                  [{"t": 0.5, "type": "hit", "player": "red", "target": "blue", "headshot": False,
                    "hp_left": 50}, nm])
    assert not healthy
    assert [m.kind for m in hurt] == ["near_miss"]
