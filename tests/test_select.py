from replay_highlights.detect import Moment
from replay_highlights.select import our_method, simple_rule


def mk(t, pts, player="red", kind="kill", tags=None, victim="blue", scores=None):
    m = Moment(kind, t, player, pts, tags or ["kill"],
               detail={"victim": victim, "target": victim,
                       "scores": scores or {"red": 0, "blue": 0, "green": 0, "yellow": 0}})
    m.start, m.end = max(0.0, t - 6), t + 3
    return m


def overlaps(picks):
    return any(a.start < b.end and b.start < a.end
               for i, a in enumerate(picks) for b in picks[i + 1:])


def test_simple_rule_takes_raw_top_points_even_if_they_overlap():
    ms = [mk(10, 5), mk(11, 5), mk(12, 5), mk(100, 3)]
    picks = simple_rule(ms, 3)
    assert [p.anchor for p in picks] == [10, 11, 12]
    assert overlaps(picks)


def test_our_method_never_overlaps():
    ms = [mk(10, 5), mk(11, 5), mk(12, 5), mk(100, 3), mk(60, 2)]
    picks, suppressed = our_method(ms, 180, 3)
    assert not overlaps(picks)
    assert len(picks) == 3


def test_scramble_becomes_one_clip_and_frees_slots():
    ms = [mk(10, 5), mk(11, 5), mk(12, 5), mk(100, 3), mk(60, 2)]
    picks, _ = our_method(ms, 180, 3)
    anchors = sorted(round(p.anchor) for p in picks)
    assert anchors == [12, 60, 100]


def test_lead_change_multiplier():
    lead = mk(50, 1, scores={"red": 3, "blue": 2, "green": 0, "yellow": 0})
    tie = mk(120, 1, player="blue", scores={"red": 3, "blue": 3, "green": 0, "yellow": 0})
    picks, _ = our_method([lead, tie], 180, 2)
    top = picks[0]
    assert top.anchor == 50 and top.score == 1.5
    assert any("takes the lead" in r for r in top.reasons)


def test_close_and_late_multiplier():
    late = mk(170, 1, scores={"red": 5, "blue": 5, "green": 1, "yellow": 1})
    picks, _ = our_method([late], 180, 1)
    assert picks[0].score == 1.5
