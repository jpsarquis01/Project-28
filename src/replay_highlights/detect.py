"""Layer 1: move detectors.

They read only the two logs, ``inputs`` and ``events``, the same way an outside
tool plugged into a game would. They never look inside the bots.

Points (the professor's numbers where he gave them):

====================  ======  ==============================================
Move                  Points  How it's detected
====================  ======  ==============================================
kill                  1       a kill event
no-scope kill         +2      sniper kill from 300 px or more while the killer's
                              ``scoped`` input is off (close no-scopes are routine)
360 spin kill         +4      aim turned >= 360 deg one way in the 1 s before the
                              kill (so a spin kill is worth 1 + 4 = 5)
triple kill           5       same player, 3 kills within 2 s
shutdown              +2      the victim had a streak of 3 or more kills
near miss             1       a shot passes within 14 px of a player
====================  ======  ==============================================
"""

from __future__ import annotations

import bisect
from collections import defaultdict
from dataclasses import dataclass, field

SPIN_WINDOW_S = 1.0
SPIN_DEG = 360.0
NOSCOPE_MIN_PX = 300.0
MULTI_WINDOW_S = 2.0

POINTS = {
    "kill": 1.0,
    "noscope": 2.0,
    "spin360": 4.0,
    "triple_kill": 5.0,
    "shutdown": 2.0,
    "near_miss": 1.0,
}

# How much footage each kind of moment needs around it (before, after), seconds.
PAD = {
    "kill": (6.0, 3.0),
    "triple_kill": (4.0, 3.0),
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
            "spin360": "360 spin", "noscope": "no-scope", "shutdown": "shutdown",
            "triple_kill": "triple kill", "near_miss": "near miss", "kill": "kill",
        }
        if self.kind == "kill":
            words = [nice[t] for t in self.tags if t != "kill"]
            core = " ".join(words + ["kill"]) if words else "kill"
            return f"{self.player.upper()} {core} on {self.detail['victim'].upper()}"
        if self.kind == "triple_kill":
            return f"{self.player.upper()} triple kill"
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
    turn = net_turn([r["aim_deg"] for r in rows if r["alive"]])
    return abs(turn) >= SPIN_DEG, turn


def detect(inputs: list[dict], events: list[dict]) -> list[Moment]:
    idx = InputIndex(inputs)
    moments: list[Moment] = []
    kills_by_player: dict[str, list[dict]] = defaultdict(list)

    for e in events:
        if e["type"] == "kill":
            tags, pts = ["kill"], POINTS["kill"]
            detail = {"victim": e["victim"], "distance": e["distance"], "scores": e["scores"]}

            row = idx.at(e["player"], e["t"])
            if (e["weapon"] == "sniper" and row is not None and not row["scoped"]
                    and e["distance"] >= NOSCOPE_MIN_PX):
                tags.append("noscope")
                pts += POINTS["noscope"]

            spun, turn = is_spin(idx, e["player"], e["t"])
            detail["turn_deg"] = round(turn, 1)
            if spun:
                tags.append("spin360")
                pts += POINTS["spin360"]

            if e.get("victim_streak", 0) >= 3:
                tags.append("shutdown")
                pts += POINTS["shutdown"]
                detail["victim_streak"] = e["victim_streak"]

            moments.append(Moment("kill", e["t"], e["player"], pts, tags, detail=detail))
            kills_by_player[e["player"]].append(e)

        elif e["type"] == "near_miss":
            moments.append(Moment("near_miss", e["t"], e["player"], POINTS["near_miss"],
                                  ["near_miss"], detail={"target": e["target"],
                                                         "miss_px": e["miss_px"]}))

    # triple kills: every run of 3 kills by one player inside 2 s (non-overlapping runs)
    for player, ks in kills_by_player.items():
        i = 0
        while i + 2 < len(ks):
            if ks[i + 2]["t"] - ks[i]["t"] <= MULTI_WINDOW_S:
                run = ks[i:i + 3]
                moments.append(Moment(
                    "triple_kill", run[-1]["t"], player, POINTS["triple_kill"], ["triple_kill"],
                    detail={"first_t": run[0]["t"], "victims": [k["victim"] for k in run],
                            "scores": run[-1]["scores"]}))
                i += 3
            else:
                i += 1

    for m in moments:
        before, after = PAD[m.kind]
        first = m.detail.get("first_t", m.t)
        m.start, m.end = max(0.0, first - before), m.t + after

    moments.sort(key=lambda m: m.t)
    return moments
