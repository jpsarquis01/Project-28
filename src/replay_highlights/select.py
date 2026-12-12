"""Layers 2 and 3: context, merging and overlap suppression, plus the simple rule.

Both methods get the same moments from ``detect`` and must return the same
number of clips, so the only differences are the parts being graded.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .detect import Moment

LEAD_CHANGE_X = 1.5
CLOSE_LATE_X = 1.5
LATE_S = 30.0
MERGE_GAP_S = 2.0
MAX_CLIP_S = 14.0
MIN_LEAD_S = 2.5     # a trimmed clip still needs this much lead-in before its moment
MIN_TAIL_S = 1.5
REPEAT_X = 0.8       # a player's 3rd (and later) clip scores x0.8, so one bot can't own the reel


@dataclass
class Pick:
    rank: int
    start: float
    end: float
    score: float
    player: str
    title: str
    reasons: list[str]
    members: list[Moment] = field(default_factory=list)

    @property
    def anchor(self) -> float:
        return max(m.t for m in self.members)


# --------------------------------------------------------------------------- simple rule

def simple_rule(moments: list[Moment], n: int = 5) -> list[Pick]:
    """Always take the highest raw-point events. No context, no merging, no suppression."""
    ranked = sorted(moments, key=lambda m: (-m.points, m.t))[:n]
    return [
        Pick(i + 1, m.start, m.end, m.points, m.player, m.label(),
             [f"raw points {m.points:g}"], [m])
        for i, m in enumerate(ranked)
    ]


# --------------------------------------------------------------------------- our method

def _leader(scores: dict) -> str | None:
    best = max(scores.values())
    top = [p for p, s in scores.items() if s == best]
    return top[0] if len(top) == 1 else None


def context_score(m: Moment, duration: float) -> tuple[float, list[str]]:
    score, why = m.points, [f"base {m.points:g} ({', '.join(m.tags)})"]
    scores = m.detail.get("scores")
    if not scores:
        return score, why
    n_kills = {"kill": 1, "double_kill": 2, "triple_kill": 3}.get(m.kind, 0)
    if n_kills:
        before = dict(scores)
        before[m.player] -= n_kills
        if _leader(scores) == m.player and _leader(before) != m.player:
            score *= LEAD_CHANGE_X
            why.append(f"takes the lead x{LEAD_CHANGE_X:g}")
    if True:  # close and late applies to every kind of moment, near misses too
        top2 = sorted(scores.values(), reverse=True)[:2]
        if m.t >= duration - LATE_S and top2[0] - top2[1] <= 1:
            score *= CLOSE_LATE_X
            why.append(f"close race, last {LATE_S:g}s x{CLOSE_LATE_X:g}")
    return score, why


@dataclass
class Cluster:
    members: list[tuple[Moment, float, list[str]]]

    @property
    def start(self):
        return min(m.start for m, _, _ in self.members)

    @property
    def end(self):
        return max(m.end for m, _, _ in self.members)

    @property
    def best(self):
        return max(self.members, key=lambda x: x[1])

    @property
    def score(self) -> float:
        # The best moment, plus half of the second best. Only the runner-up counts,
        # so a long messy brawl can't outscore one clean trick shot by sheer size.
        scores = sorted((s for _, s, _ in self.members), reverse=True)
        return scores[0] + (0.5 * scores[1] if len(scores) > 1 else 0.0)


def merge(scored: list[tuple[Moment, float, list[str]]]) -> list[Cluster]:
    """Moments under 2 s apart become one clip (a shot, a save, a rebound...)."""
    clusters: list[Cluster] = []
    for item in sorted(scored, key=lambda x: x[0].t):
        m = item[0]
        if clusters:
            c = clusters[-1]
            last_t = max(x[0].t for x in c.members)
            if m.t - last_t < MERGE_GAP_S and max(c.end, m.end) - min(c.start, m.start) <= MAX_CLIP_S:
                c.members.append(item)
                continue
        clusters.append(Cluster([item]))
    return clusters


def _visible(m: Moment, start: float, end: float) -> bool:
    """True if a viewer of the clip [start, end] sees the whole moment happen."""
    return m.detail.get("first_t", m.t) >= start and m.t <= end


def our_method(moments: list[Moment], duration: float, n: int = 5, *, context: bool = True,
               merging: bool = True, repeat_penalty: bool = True):
    """Score each candidate clip by what a viewer would actually see in it.

    1. Context: each moment gets lead-change and close-and-late multipliers.
    2. Merge: moments under 2 s apart form one candidate clip.
    3. A clip's score is its best fully visible moment plus half of the
       runner-up, so a clip that happens to contain a triple kill gets credit
       for it even if the triple kill started a different cluster.
    4. Greedy pick with overlap suppression: take the best clip; any other
       candidate that overlaps it is trimmed if its moment still has 2.5 s of
       lead-in without the overlap, otherwise dropped. Repeat.
    5. A player's third and later clips score x0.8.

    The keyword switches turn layers off one at a time for the ablation study
    (suppression always stays on: without it this is the simple rule).
    """
    if context:
        scored = [(m, *context_score(m, duration)) for m in moments]
    else:
        scored = [(m, m.points, [f"base {m.points:g} ({', '.join(m.tags)})"]) for m in moments]
    clusters = merge(scored) if merging else [Cluster([x]) for x in scored]

    def contents(start: float, end: float):
        if not merging:   # without merging a clip is credited only for its own moment
            inside = [x for x in scored if x[0].start == start and x[0].end == end]
        else:
            inside = [x for x in scored if _visible(x[0], start, end)]
        return sorted(inside, key=lambda x: -x[1])

    def clip_score(inside) -> float:
        if not inside:
            return 0.0
        return inside[0][1] + (0.5 * inside[1][1] if len(inside) > 1 else 0.0)

    pool = []
    for c in clusters:
        inside = contents(c.start, c.end)
        if inside:
            pool.append({"start": c.start, "end": c.end, "inside": inside, "score": clip_score(inside)})
    picks: list[Pick] = []
    suppressed: list[dict] = []

    while pool and len(picks) < n:
        players_so_far = [p.player for p in picks]

        def effective(x):
            who = x["inside"][0][0].player
            return x["score"] * (REPEAT_X if repeat_penalty and players_so_far.count(who) >= 2 else 1)

        # ties: prefer a player not featured yet, then the earlier clip
        pool.sort(key=lambda x: (-effective(x), x["inside"][0][0].player in players_so_far,
                                 x["start"]))
        c = pool.pop(0)
        inside, score = c["inside"], effective(c)
        best_m, _, best_why = inside[0]
        reasons = list(best_why)
        if score < c["score"]:
            reasons.append(f"{best_m.player.upper()} already has 2 clips x{REPEAT_X:g}")
        if c.get("trimmed"):
            reasons.append("trimmed to avoid repeating footage")
        if len(inside) > 1:
            runner = inside[1]
            reasons.append(f"also shows {runner[0].label()} (+half of {runner[1]:g})")
        title = best_m.label()
        extra = sum(1 for x in inside[1:] if x[0].kind != "near_miss")
        if extra:
            title += f" (+{extra} more kill{'s' if extra > 1 else ''})"
        pick = Pick(len(picks) + 1, c["start"], c["end"], round(score, 2), best_m.player, title,
                    reasons, [x[0] for x in inside])
        picks.append(pick)

        keep = []
        for o in pool:
            if not (o["start"] < pick.end and o["end"] > pick.start):
                keep.append(o)
                continue
            top = o["inside"][0][0]
            if any(_visible(top, p.start, p.end) for p in picks):
                continue  # already on screen in a pick
            # Overlap is only a little? Trim instead of dropping, if the key
            # moment still gets enough lead-in (or follow-through) on its own.
            first = top.detail.get("first_t", top.t)
            trimmed = None
            if first - pick.end >= MIN_LEAD_S:
                trimmed = (pick.end, o["end"])
            elif pick.start - top.t >= MIN_TAIL_S:
                trimmed = (o["start"], pick.start)
            if trimmed:
                ins = contents(*trimmed)
                if ins and ins[0][0] is top:
                    keep.append({"start": trimmed[0], "end": trimmed[1], "inside": ins,
                                 "score": clip_score(ins), "trimmed": True})
                    continue
            if all(s["t"] != top.t or s["title"] != top.label() for s in suppressed):
                suppressed.append({
                    "t": top.t, "title": top.label(), "score": round(o["score"], 2),
                    "reason": f"overlaps pick #{pick.rank} ({pick.title})",
                })
        pool = keep

    return picks, suppressed
