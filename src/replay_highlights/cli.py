"""Command line: ``python -m replay_highlights run --seed 3``."""

from __future__ import annotations

import argparse
from pathlib import Path

from .clips import cut_clips
from .compare import write_report
from .detect import detect
from .game import simulate
from .logs import read_jsonl, write_jsonl
from .render import render_video
from .select import our_method, simple_rule


def cmd_play(seed: int, duration: float, out: Path, video: bool) -> None:
    match = simulate(seed, duration)
    write_jsonl(match.inputs, out / "inputs.jsonl")
    write_jsonl(match.events, out / "events.jsonl")
    print(f"logged {len(match.inputs)} input rows and {len(match.events)} events")
    if video:
        render_video(match.snapshots, out / "match.mp4")
        print(f"wrote {out / 'match.mp4'}")


def cmd_pick(out: Path, n: int, clips: bool, seed: int) -> None:
    inputs = read_jsonl(out / "inputs.jsonl")
    events = read_jsonl(out / "events.jsonl")
    duration = next(e["t"] for e in events if e["type"] == "match_end")
    moments = detect(inputs, events)
    simple = simple_rule(moments, n)
    ours, suppressed = our_method(moments, duration, n)
    report = write_report(simple, ours, suppressed, out, seed)
    print(f"{len(moments)} moments detected; report: {report}")
    if clips:
        video = out / "match.mp4"
        cut_clips(video, simple, "simple", out / "clips")
        cut_clips(video, ours, "ours", out / "clips")
        print(f"wrote {2 * n} clips to {out / 'clips'}")


def cmd_scan(seeds: range, duration: float) -> None:
    """Quick look at which seeds produce the richest matches (no video)."""
    print("seed  kills  spin-kills  no-scopes  triples  near-misses")
    for s in seeds:
        m = simulate(s, duration)
        moments = detect(m.inputs, m.events)
        count = lambda tag: sum(tag in x.tags for x in moments)  # noqa: E731
        print(f"{s:4d}  {count('kill'):5d}  {count('spin360'):10d}  {count('noscope'):9d}"
              f"  {count('triple_kill'):7d}  {count('near_miss'):11d}")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="replay_highlights")
    sub = ap.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="play a match, pick highlights, cut clips")
    play = sub.add_parser("play", help="only play a match and write the logs (and video)")
    pick = sub.add_parser("pick", help="only pick highlights from existing logs")
    scan = sub.add_parser("scan", help="compare seeds without making video")

    for p in (run, play):
        p.add_argument("--seed", type=int, default=3)
        p.add_argument("--duration", type=float, default=180.0)
        p.add_argument("--no-video", action="store_true")
    for p in (run, play, pick):
        p.add_argument("--out", type=Path, default=None)
    for p in (run, pick):
        p.add_argument("--top", type=int, default=5)
    pick.add_argument("--seed", type=int, default=3)
    scan.add_argument("--seeds", default="1-20")
    scan.add_argument("--duration", type=float, default=180.0)

    a = ap.parse_args(argv)
    if a.cmd == "scan":
        lo, hi = (int(x) for x in a.seeds.split("-"))
        cmd_scan(range(lo, hi + 1), a.duration)
        return
    out = a.out or Path("runs") / f"seed{a.seed}"
    if a.cmd in ("run", "play"):
        cmd_play(a.seed, a.duration, out, not a.no_video)
    if a.cmd in ("run", "pick"):
        has_video = (out / "match.mp4").exists()
        cmd_pick(out, a.top, has_video, a.seed)


if __name__ == "__main__":
    main()
