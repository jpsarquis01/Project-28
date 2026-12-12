from replay_highlights.clips import clip_spec
from replay_highlights.detect import Moment
from replay_highlights.select import Pick


def demo(dead=None, rate=30, duration=60.0):
    """Two players, alive the whole match unless (player index, from_t, to_t) says otherwise."""
    frames = []
    for i in range(int(duration * rate) + 1):
        t = i / rate
        row = [[0, 0, 0, 0, 0, 1] for _ in range(2)]
        if dead and dead[1] <= t < dead[2]:
            row[dead[0]][5] = 0
        frames.append({"t": t, "p": row})
    return {"duration": duration, "tick_rate": rate, "frames": frames,
            "players": [{"name": "red"}, {"name": "blue"}]}


def pick(members, start, end):
    return Pick(rank=1, start=start, end=end, score=5, player=members[0].player,
                title="t", reasons=[], members=members)


def test_killcam_covers_the_whole_window():
    key = Moment("kill", 30.0, "red", 1)
    early = Moment("kill", 22.0, "red", 1)
    spec = clip_spec(pick([key, early], 20.0, 33.0), "ours", demo())
    pov = [s for s in spec["segments"] if s["camera"]["mode"] == "pov"]
    assert pov[0]["t0"] <= 20.0 + 1e-6
    assert pov[-1]["t1"] >= 33.0 - 0.1


def test_kills_the_killcam_cannot_see_get_a_third_person_shot():
    key = Moment("kill", 30.0, "red", 1)
    other = Moment("kill", 24.0, "blue", 1)        # before red respawned at 28 s
    spec = clip_spec(pick([key, other], 22.0, 32.0), "ours", demo(dead=(0, 20.0, 28.0)))
    first = spec["segments"][0]
    assert first["camera"] == {**first["camera"], "mode": "orbit", "player": "blue"}
    assert first["t0"] <= 24.0 < first["t1"]
