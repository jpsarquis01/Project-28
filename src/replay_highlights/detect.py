"""Layer 1: move detectors.

They read only the two logs, ``inputs`` and ``events``, the same way an outside
tool plugged into a game would. They never look inside the bots.

Points (the professor's numbers where he gave them):

====================  ======  ==============================================
Move                  Points  How it's detected
====================  ======  ==============================================
kill                  1       a kill event
headshot              +1      the kill event says the last hit was to the head
360 spin kill         +4      yaw turned >= 360 deg one way in the 1.5 s before the
                              kill (so a spin kill is worth 1 + 4 = 5)
long flick            +2      kill from 18 m or more, after the aim snapped 40 deg
                              or more in the 0.5 s before it
low-health kill       +2      the killer had 25 HP or less (tracked from hit events)
shutdown              +2      the victim had a streak of 3 or more kills
air shot              +2      the killer pressed jump in the 0.6 s before the kill (not
                              counted again on a 360 spin, which already jumps)
roll + kill           +2      the killer pressed roll (dodge) in the 2 s before the kill
from behind           +2      the kill event says the victim was facing away
double kill           2       same player, 2 kills within 2 s
triple kill           5       same player, 3 kills within 2 s
near miss             1       a shot passes within 45 cm of the head of a player
                              who has 50 HP or less (a close call, not chatter)
====================  ======  ==============================================
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from dataclasses import dataclass, field

SPIN_WINDOW_S = 1.5
SPIN_DEG = 360.0
FLICK_MIN_M, FLICK_DEG, FLICK_WINDOW_S = 18.0, 40.0, 0.5
LOW_HP = 25
NEAR_MISS_HP = 50    # near misses only count when the target was already hurt
AIR_WINDOW_S = 0.6
ROLL_WINDOW_S = 2.0
MULTI_WINDOW_S = 2.0

POINTS = {
    "kill": 1.0,
    "headshot": 1.0,
    "flick": 2.0,
    "low_hp": 2.0,
    "double_kill": 2.0,
    "spin360": 4.0,
    "triple_kill": 5.0,
    "shutdown": 2.0,
    "near_miss": 1.0,
    "air_shot": 2.0,
    "roll": 2.0,
    "behind": 2.0,
}

# How much footage each kind of moment needs around it (before, after), seconds.
PAD = {
    "kill": (6.0, 3.0),
    "triple_kill": (4.0, 3.0),
    "double_kill": (4.0, 3.0),
    "near_miss": (4.0, 2.0),
}


@dataclass
class Moment:
    kind: str                 # kill | triple_kill | near_miss
    t: float                  # the anchor second (the kill, the third kill...)
    player: str
    points: float             # raw points from layer 1
    tags: list[str] = field(default_factory=list)
    start: float = 0.0
    end: float = 0.0
    detail: dict = field(default_factory=dict)

    def label(self) -> str:
        nice = {
            "spin360": "360 spin", "headshot": "headshot", "flick": "long flick",
            "low_hp": "low-health", "shutdown": "shutdown", "double_kill": "double kill",
            "triple_kill": "triple kill", "near_miss": "near miss", "kill": "kill",
            "air_shot": "mid-air", "roll": "roll-dodge", "behind": "from-behind",
        }
        if self.kind == "kill":
            words = [nice[t] for t in self.tags if t != "kill"]
            core = " ".join(words + ["kill"]) if words else "kill"
            return f"{self.player.upper()} {core} on {self.detail['victim'].upper()}"
        if self.kind in ("triple_kill", "double_kill"):
            return f"{self.player.upper()} {nice[self.kind]}"
        return f"{self.detail['target'].upper()} survives a near miss from {self.player.upper()}"


class InputIndex:
    """Fast lookups into the per-player input stream."""

    def __init__(self, inputs: list[dict]):
        self.rows: dict[str, list[dict]] = defaultdict(list)
        for r in inputs:
            self.rows[r["player"]].append(r)
        self.times = {p: [r["t"] for r in rows] for p, rows in self.rows.items()}

    def window(self, player: str, t0: float, t1: float) -> list[dict]:
        ts = self.times[player]
        i, j = bisect.bisect_left(ts, t0 - 1e-9), bisect.bisect_right(ts, t1 + 1e-9)
        return self.rows[player][i:j]

    def at(self, player: str, t: float) -> dict | None:
        rows = self.window(player, t, t)
        return rows[-1] if rows else None


def net_turn(aims: list[float]) -> float:
    """Signed total rotation in degrees. Wiggles left and right cancel out."""
    total = 0.0
    for a, b in zip(aims, aims[1:]):
        total += (b - a + 180.0) % 360.0 - 180.0
    return total


def is_spin(idx: InputIndex, player: str, t: float) -> tuple[bool, float]:
    rows = idx.window(player, t - SPIN_WINDOW_S, t)
    turn = net_turn([r["yaw_deg"] for r in rows if r["alive"]])
    return abs(turn) >= SPIN_DEG, turn


def flick_deg(idx: InputIndex, player: str, t: float) -> float:
    rows = idx.window(player, t - FLICK_WINDOW_S, t)
    return abs(net_turn([r["yaw_deg"] for r in rows if r["alive"]]))


def detect(inputs: list[dict], events: list[dict]) -> list[Moment]:
    idx = InputIndex(inputs)
    moments: list[Moment] = []
    kills_by_player: dict[str, list[dict]] = defaultdict(list)
    hp: dict[str, int] = defaultdict(lambda: 100)
    last_scores: dict | None = None

    for e in events:
        if e["type"] == "respawn":
            hp[e["player"]] = 100
        elif e["type"] == "hit":
            hp[e["target"]] = e["hp_left"]
        if e["type"] == "kill":
            tags, pts = ["kill"], POINTS["kill"]
            detail = {"victim": e["victim"], "distance": e["distance"], "scores": e["scores"],
                      "killer_hp": hp[e["player"]]}
            if e.get("headshot"):
                tags.append("headshot")
                pts += POINTS["headshot"]

            spun, turn = is_spin(idx, e["player"], e["t"])
            detail["turn_deg"] = round(turn, 1)
            if spun:
                tags.append("spin360")
                pts += POINTS["spin360"]
            elif e["distance"] >= FLICK_MIN_M and flick_deg(idx, e["player"], e["t"]) >= FLICK_DEG:
                tags.append("flick")
                pts += POINTS["flick"]

            recent = idx.window(e["player"], e["t"] - ROLL_WINDOW_S, e["t"])
            if not spun and any(r["jump"] for r in recent if r["t"] >= e["t"] - AIR_WINDOW_S):
                tags.append("air_shot")
                pts += POINTS["air_shot"]
            if any(r.get("roll") for r in recent):
                tags.append("roll")
                pts += POINTS["roll"]
            if e.get("from_behind"):
                tags.append("behind")
                pts += POINTS["behind"]

            if hp[e["player"]] <= LOW_HP:
                tags.append("low_hp")
                pts += POINTS["low_hp"]

            if e.get("victim_streak", 0) >= 3:
                tags.append("shutdown")
                pts += POINTS["shutdown"]
                detail["victim_streak"] = e["victim_streak"]

            moments.append(Moment("kill", e["t"], e["player"], pts, tags, detail=detail))
            last_scores = e["scores"]
            kills_by_player[e["player"]].append(e)

        elif e["type"] == "near_miss" and hp[e["target"]] <= NEAR_MISS_HP:
            # only a close call matters: a shot that just missed the head of a hurt player
            moments.append(Moment("near_miss", e["t"], e["player"], POINTS["near_miss"],
                                  ["near_miss"], detail={"target": e["target"],
                                                         "miss_m": e.get("miss_m"),
                                                         "scores": last_scores}))

    # multi-kills: a triple if 3 kills fit in 2 s, else a double if 2 do
    for player, ks in kills_by_player.items():
        i = 0
        while i + 1 < len(ks):
            if i + 2 < len(ks) and ks[i + 2]["t"] - ks[i]["t"] <= MULTI_WINDOW_S:
                run, kind = ks[i:i + 3], "triple_kill"
            elif ks[i + 1]["t"] - ks[i]["t"] <= MULTI_WINDOW_S:
                run, kind = ks[i:i + 2], "double_kill"
            else:
                i += 1
                continue
            moments.append(Moment(
                kind, run[-1]["t"], player, POINTS[kind], [kind],
                detail={"first_t": run[0]["t"], "victims": [k["victim"] for k in run],
                        "scores": run[-1]["scores"]}))
            i += len(run)

    for m in moments:
        before, after = PAD[m.kind]
        first = m.detail.get("first_t", m.t)
        m.start, m.end = max(0.0, first - before), m.t + after

    moments.sort(key=lambda m: m.t)
    return moments
