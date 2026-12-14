"""Ablation study: what each layer of our method adds, over many matches.

Four pickers, all fed the same moments from the same matches:

A. simple rule     top 5 raw-point moments, nothing else
B. + suppression   greedy pick, overlapping clips trimmed or dropped
C. + merging       moments under 2 s apart become one clip, scored best + half runner-up
D. full method     + context multipliers and the repeat-player penalty

Measures, averaged per match:

* repeated footage: seconds of video shown more than once across the 5 clips
* overlapping pairs: pairs of clips that share footage
* unique points shown: raw points of the distinct moments a viewer actually sees
  (a moment shown twice counts once), the "how much good stuff" number
* players featured, kinds of moves shown, and the most clips any one player gets
"""

from __future__ import annotations

import json
import statistics as st
from pathlib import Path

from .compare import stats
from .detect import detect
from .fps import simulate
from .select import _visible, our_method, simple_rule

VARIANTS = {
    "A simple rule": lambda mo, d: simple_rule(mo, 5),
    "B + suppression": lambda mo, d: our_method(mo, d, 5, context=False, merging=False,
                                               repeat_penalty=False)[0],
    "C + merging": lambda mo, d: our_method(mo, d, 5, context=False, repeat_penalty=False)[0],
    "D full method": lambda mo, d: our_method(mo, d, 5)[0],
}


def measure(picks, moments) -> dict:
    s = stats(picks)
    shown = {id(m) for m in moments for p in picks if _visible(m, p.start, p.end)}
    shown_m = [m for m in moments if id(m) in shown]
    by_player = {}
    for p in picks:
        by_player[p.player] = by_player.get(p.player, 0) + 1
    return {
        "repeated_s": s["repeated_s"],
        "overlapping_pairs": s["overlapping_pairs"],
        "unique_points": sum(m.points for m in shown_m),
        "players": len(by_player),
        "moves": len({t for m in shown_m for t in m.tags}),
        "max_clips_one_player": max(by_player.values()) if by_player else 0,
    }


def run(seeds: range, out: Path, duration: float = 180.0, log=print) -> Path:
    rows = {name: [] for name in VARIANTS}
    for i, seed in enumerate(seeds):
        m = simulate(seed, duration)
        moments = detect(m.inputs, m.events)
        for name, pick in VARIANTS.items():
            rows[name].append(measure(pick(moments, duration), moments))
        if (i + 1) % 50 == 0:
            log(f"{i + 1} matches")
    keys = ["repeated_s", "overlapping_pairs", "unique_points", "players", "moves",
            "max_clips_one_player"]
    summary = {name: {k: round(st.mean(r[k] for r in rs), 2) for k in keys} |
               {"matches_with_repeats": sum(r["repeated_s"] > 0 for r in rs)}
               for name, rs in rows.items()}
    out.mkdir(parents=True, exist_ok=True)
    (out / "ablation.json").write_text(json.dumps({"seeds": [seeds.start, seeds.stop - 1],
                                                   "summary": summary}, indent=2),
                                       encoding="utf-8")
    n = len(seeds)
    lines = [f"# Ablation over {n} matches (seeds {seeds.start} to {seeds.stop - 1})", "",
             "| Picker | Repeated footage, s | Overlapping pairs | Matches with repeats | "
             "Unique points shown | Players featured | Kinds of moves | Most clips, one player |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, s in summary.items():
        lines.append(f"| {name} | {s['repeated_s']} | {s['overlapping_pairs']} | "
                     f"{s['matches_with_repeats']} of {n} | {s['unique_points']} | {s['players']} | "
                     f"{s['moves']} | {s['max_clips_one_player']} |")
    (out / "ablation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out / "ablation.md"
