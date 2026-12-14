"""Side-by-side comparison of the simple rule and our method."""

from __future__ import annotations

import json
from pathlib import Path

from .clips import mmss
from .select import Pick


def _seconds(picks: list[Pick]) -> tuple[float, float]:
    """Total footage, and footage that is shown more than once."""
    total = sum(p.end - p.start for p in picks)
    edges = sorted([(p.start, 1) for p in picks] + [(p.end, -1) for p in picks])
    union, depth, last = 0.0, 0, None
    for t, d in edges:
        if depth > 0 and last is not None:
            union += t - last
        depth += d
        last = t
    return total, total - union


def _overlapping_pairs(picks: list[Pick]) -> int:
    n = 0
    for i, a in enumerate(picks):
        for b in picks[i + 1:]:
            if a.start < b.end and b.start < a.end:
                n += 1
    return n


def stats(picks: list[Pick]) -> dict:
    total, dup = _seconds(picks)
    return {
        "clips": len(picks),
        "footage_s": round(total, 1),
        "repeated_s": round(dup, 1),
        "overlapping_pairs": _overlapping_pairs(picks),
        "players_featured": sorted({p.player for p in picks}),
        "moves": sorted({tag for p in picks for m in p.members for tag in m.tags}),
    }


def write_report(simple: list[Pick], ours: list[Pick], suppressed: list[dict],
                 out_dir: Path, seed: int) -> Path:
    s_stats, o_stats = stats(simple), stats(ours)
    lines = [
        f"# Highlight comparison, seed {seed}",
        "",
        "| Rank | Simple rule (top raw points) | Our method (context + merge + no overlaps) |",
        "| --- | --- | --- |",
    ]
    for i in range(max(len(simple), len(ours))):
        def cell(ps, i=i):
            if i >= len(ps):
                return ""
            p = ps[i]
            return f"{mmss(p.start)}-{mmss(p.end)} {p.title}, {p.score:g}"
        lines.append(f"| {i + 1} | {cell(simple)} | {cell(ours)} |")

    lines += [
        "",
        "| Measure | Simple rule | Our method |",
        "| --- | --- | --- |",
        f"| Footage, s | {s_stats['footage_s']} | {o_stats['footage_s']} |",
        f"| Footage shown twice or more, s | {s_stats['repeated_s']} | {o_stats['repeated_s']} |",
        f"| Pairs of clips that overlap | {s_stats['overlapping_pairs']} | {o_stats['overlapping_pairs']} |",
        f"| Players featured | {', '.join(s_stats['players_featured'])} | {', '.join(o_stats['players_featured'])} |",
        f"| Moves shown | {', '.join(s_stats['moves'])} | {', '.join(o_stats['moves'])} |",
        "",
        "## Why each of our picks scored what it did",
        "",
    ]
    for p in ours:
        lines.append(f"- **#{p.rank} {p.title}** ({mmss(p.start)}-{mmss(p.end)}, {p.score:g}): "
                     + "; ".join(p.reasons))
    lines += ["", "## Suppressed because they overlapped a better pick", ""]
    if suppressed:
        for s in sorted(suppressed, key=lambda s: -s["score"])[:15]:
            lines.append(f"- {mmss(s['t'])} {s['title']} ({s['score']:g}): {s['reason']}")
    else:
        lines.append("- none")

    out_dir.mkdir(parents=True, exist_ok=True)
    md = out_dir / "comparison.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def dump(ps):
        return [{"rank": p.rank, "start": p.start, "end": p.end, "score": p.score,
                 "player": p.player, "title": p.title, "reasons": p.reasons} for p in ps]

    (out_dir / "comparison.json").write_text(json.dumps({
        "seed": seed, "simple": dump(simple), "ours": dump(ours),
        "stats": {"simple": s_stats, "ours": o_stats}, "suppressed": suppressed,
    }, indent=2), encoding="utf-8")
    return md
