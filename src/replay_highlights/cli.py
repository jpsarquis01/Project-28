"""Command line: ``python -m replay_highlights run --seed 3``."""

from __future__ import annotations

import argparse
from pathlib import Path

import json

from .clips import cut_clips
from .compare import write_report
from .detect import detect
from .fps import simulate
from .logs import read_jsonl, write_jsonl
from .select import our_method, simple_rule
from . import train as training
from . import study


def bots(which: str):
    """The bot settings to play with: the trained ones if they exist, else the hand-made ones."""
    return training.load_trained() if which == "trained" else None


def cmd_play(seed: int, duration: float, out: Path, which: str = "trained") -> None:
    match = simulate(seed, duration, bots(which))
    write_jsonl(match.inputs, out / "inputs.jsonl")
    write_jsonl(match.events, out / "events.jsonl")
    (out / "demo.json").write_text(json.dumps(match.demo(), separators=(",", ":")), encoding="utf-8")
    print(f"logged {len(match.inputs)} input rows and {len(match.events)} events; demo: {out / 'demo.json'}")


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
        demo_path = out / "demo.json"
        demo = json.loads(demo_path.read_text(encoding="utf-8"))
        cut_clips(demo_path, demo, events, ours, "ours", out / "clips")
        cut_clips(demo_path, demo, events, simple, "simple", out / "clips")
        print(f"wrote {2 * n} clips to {out / 'clips'}")


def cmd_scan(seeds: range, duration: float, which: str = "trained") -> None:
    """Quick look at which seeds produce the richest matches (no video)."""
    tags = ["kill", "headshot", "spin360", "flick", "low_hp", "shutdown", "double_kill",
            "triple_kill", "near_miss", "air_shot", "roll", "behind"]
    print("seed  " + "  ".join(tags))
    for s in seeds:
        m = simulate(s, duration, bots(which))
        moments = detect(m.inputs, m.events)
        print(f"{s:4d}  " + "  ".join(f"{sum(t in x.tags for x in moments):{len(t)}d}" for t in tags))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="replay_highlights")
    sub = ap.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="play a match, pick highlights, cut clips")
    play = sub.add_parser("play", help="only play a match and write the logs (and video)")
    pick = sub.add_parser("pick", help="only pick highlights from existing logs")
    scan = sub.add_parser("scan", help="compare seeds without making video")
    stu = sub.add_parser("study", help="ablation: what each layer adds, over many matches")
    stu.add_argument("--seeds", default="1-200")
    stu.add_argument("--out", type=Path, default=Path("runs") / "study")
    tr = sub.add_parser("train", help="evolve the bots toward more exciting matches")
    tr.add_argument("--generations", type=int, default=20)
    tr.add_argument("--seeds-per-eval", type=int, default=8)
    tr.add_argument("--children", type=int, default=6)
    tr.add_argument("--test-seeds", default="1-40")
    tr.add_argument("--out", type=Path, default=Path("runs") / "training")
    for p in (run, play, scan):
        p.add_argument("--bots", choices=["trained", "original"], default="trained",
                       help="trained = settings from `train` (if present), original = hand-made")

    for p in (run, play):
        p.add_argument("--seed", type=int, default=29)
        p.add_argument("--duration", type=float, default=180.0)
    for p in (run, pick):
        p.add_argument("--no-clips", action="store_true", help="skip the (slow) 3D clip rendering")
    for p in (run, play, pick):
        p.add_argument("--out", type=Path, default=None)
    for p in (run, pick):
        p.add_argument("--top", type=int, default=5)
    pick.add_argument("--seed", type=int, default=29)
    scan.add_argument("--seeds", default="1-20")
    scan.add_argument("--duration", type=float, default=180.0)

    a = ap.parse_args(argv)
    if a.cmd == "study":
        lo, hi = (int(x) for x in a.seeds.split("-"))
        print(f"report: {study.run(range(lo, hi + 1), a.out)}")
        return
    if a.cmd == "train":
        lo, hi = (int(x) for x in a.test_seeds.split("-"))
        path = training.run(a.out, a.generations, a.children, range(lo, hi + 1),
                             a.seeds_per_eval)
        kept = json.loads(path.read_text(encoding="utf-8"))["kept"]
        print(f"report: {path}; " + (f"new settings saved to {training.TRAINED_FILE}" if kept
              else "trained bots did not beat the originals on unseen matches, kept originals"))
        return
    if a.cmd == "scan":
        lo, hi = (int(x) for x in a.seeds.split("-"))
        cmd_scan(range(lo, hi + 1), a.duration, a.bots)
        return
    out = a.out or Path("runs") / f"seed{a.seed}"
    if a.cmd in ("run", "play"):
        cmd_play(a.seed, a.duration, out, a.bots)
    if a.cmd in ("run", "pick"):
        cmd_pick(out, a.top, not a.no_clips, a.seed)


if __name__ == "__main__":
    main()
