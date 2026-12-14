"""Turn picks into killcam replay clips.

For each pick we write a small camera script (``spec``) and hand it, with the
match's demo file, to the three.js renderer:

1. the lead-in, through the eyes of the player who made the play
2. slow motion around the key moment (0.3x)
3. back to full speed for the follow-through
4. the key moment again in third person, circling the player (so a 360 jump
   spin is visible from outside)

Then a synthesized sound track is laid on the same clock and muxed in.
Both methods' picks get exactly the same treatment, so the comparison is fair.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from .select import Pick
from .sound import build_track

RENDERER = Path(__file__).resolve().parents[2] / "renderer"
LEAD_IN_S = 4.0
SLOW_BEFORE, SLOW_AFTER, SLOW_RATE = 0.5, 0.35, 0.3
FOLLOW_S = 0.8
SPIN_SLOW_BEFORE = 1.3
RAMP_S = 0.2        # seconds of match time played at 0.6x on each side of the slow motion
REPLAY_BEFORE, REPLAY_AFTER, REPLAY_RATE = 0.9, 0.5, 0.5

ACCENT = {"ours": "#ffd34d", "simple": "#9aa3b5"}


def mmss(t: float) -> str:
    return f"{int(t // 60)}:{int(t % 60):02d}"


def key_moment(p: Pick):
    """The moment the clip is about: the best-scoring one (picks list it first)."""
    return p.members[0]


def camera_player(m) -> str:
    # a near miss is seen through the eyes of the player who almost died
    return m.detail["target"] if m.kind == "near_miss" else m.player


def alive_since(demo: dict, player: str, t: float) -> float:
    """When the player last (re)spawned before t, so a killcam never opens on a corpse."""
    k = [p["name"] for p in demo["players"]].index(player)
    frames, rate = demo["frames"], demo["tick_rate"]
    i = min(len(frames) - 1, int(t * rate))
    while i > 0 and frames[i - 1]["p"][k][5] == 1:
        i -= 1
    return frames[i]["t"]


def died_after(demo: dict, player: str, t: float) -> float:
    """When the player next dies after t (the match end if they survive)."""
    k = [p["name"] for p in demo["players"]].index(player)
    frames, rate = demo["frames"], demo["tick_rate"]
    i = min(len(frames) - 1, int(t * rate))
    while i < len(frames) - 1 and frames[i + 1]["p"][k][5] == 1:
        i += 1
    return frames[i]["t"]


def clip_spec(p: Pick, method: str, demo: dict, width=1280, height=720, fps=30) -> dict:
    duration = demo["duration"]
    m = key_moment(p)
    key = m.t
    first = m.detail.get("first_t", key)
    who = camera_player(m)
    # the killcam covers the whole window the picker chose (a merged clip shows
    # every kill it was credited for), but never opens before the player spawned
    start = max(0.0, min(first - LEAD_IN_S, p.start), alive_since(demo, who, first) + 0.3)
    # a 360 spin happens up to 1.5 s before the kill: slow down before it starts,
    # or it whips past at 37 degrees per frame and looks like a stutter
    before = SPIN_SLOW_BEFORE if "spin360" in m.tags else SLOW_BEFORE
    s0, s1 = max(start, key - before), min(duration, key + SLOW_AFTER)
    f1 = min(duration, max(s1 + FOLLOW_S, min(p.end, died_after(demo, who, key) + 0.6)))
    r0, r1 = max(0.0, key - REPLAY_BEFORE), min(duration, key + REPLAY_AFTER)
    name = "OUR METHOD" if method == "ours" else "SIMPLE RULE"
    opts = {"caption": f"#{p.rank}  {p.title}", "accent": ACCENT[method],
            "tag": f"{name}  |  {mmss(p.start)}-{mmss(p.end)}  |  score {p.score:g}"}
    segs = []
    pov = {"mode": "pov", "player": who}
    # kills the picker credited to this clip that the killcam can't see (they
    # happen before the killer spawned, or after the killer died) are shown
    # from a third-person camera, so the clip shows everything its score counts
    kills = [x for x in p.members if x.kind != "near_miss" and x is not m]
    before_pov = [x for x in kills if x.t < start - 0.2]
    if before_pov:
        x = before_pov[0]
        segs.append({"t0": max(p.start, x.t - 2.0), "t1": start, "rate": 1,
                     "camera": {"mode": "orbit", "player": x.player, "dist": 5.0, "speed": 0.5,
                                "angle0": 0.8}})
    # ease into and out of slow motion over a few frames instead of switching at once
    ramp_in = min(RAMP_S, s0 - start)
    if s0 - ramp_in > start:
        segs.append({"t0": start, "t1": s0 - ramp_in, "rate": 1, "camera": pov})
    if ramp_in > 0:
        segs.append({"t0": s0 - ramp_in, "t1": s0, "rate": 0.6, "camera": pov})
    segs.append({"t0": s0, "t1": s1, "rate": SLOW_RATE, "camera": pov, "opts": {"slowmo": True}})
    ramp_out = min(RAMP_S, f1 - s1)
    if ramp_out > 0:
        segs.append({"t0": s1, "t1": s1 + ramp_out, "rate": 0.6, "camera": pov})
    if f1 > s1 + ramp_out:
        segs.append({"t0": s1 + ramp_out, "t1": f1, "rate": 1, "camera": pov})
    after_pov = [x for x in kills if x.t > f1 + 0.2]
    if after_pov:
        x = after_pov[-1]
        segs.append({"t0": f1, "t1": min(duration, x.t + 1.0), "rate": 1,
                     "camera": {"mode": "orbit", "player": x.player, "dist": 5.0, "speed": 0.5,
                                "angle0": 0.8}})
    # the key moment once more, from outside, circling the player who made it
    segs.append({"t0": r0, "t1": r1, "rate": REPLAY_RATE,
                 "camera": {"mode": "orbit", "player": m.player, "dist": 3.6, "speed": 1.6,
                            "angle0": 2.4},
                 "opts": {"slowmo": True, "replay": True}})
    return {"width": width, "height": height, "fps": fps, "opts": opts, "segments": segs,
            "pov": who}


def _node_env() -> dict:
    env = dict(os.environ)
    if "NODE_PATH" not in env:
        root = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True).stdout.strip()
        env["NODE_PATH"] = root
    return env


def render_clip(demo_path: Path, demo: dict, events: list[dict], spec: dict, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    spec_path = out.with_suffix(".spec.json")
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    silent = out.with_suffix(".silent.mp4")
    subprocess.run(["node", str(RENDERER / "render.mjs"), str(Path(demo_path).resolve()),
                    str(spec_path.resolve()), str(silent.resolve())],
                   check=True, env=_node_env(), cwd=RENDERER)
    tl = json.loads(Path(str(silent) + ".timeline.json").read_text())
    wav = out.with_suffix(".wav")
    build_track(tl["t"], tl["fps"], demo, events, spec["pov"], wav)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(wav),
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(out)], check=True)
    for f in (silent, wav, Path(str(silent) + ".timeline.json"), spec_path):
        f.unlink(missing_ok=True)
    return out


def cut_clips(demo_path: Path, demo: dict, events: list[dict], picks: list[Pick], method: str,
              out_dir: Path, width=1280, height=720) -> list[Path]:
    if shutil.which("node") is None:
        raise RuntimeError("node is needed to render clips (see README)")
    paths = []
    for p in picks:
        spec = clip_spec(p, method, demo, width, height)
        paths.append(render_clip(demo_path, demo, events, spec, out_dir / f"{method}_{p.rank:02d}.mp4"))
        print(f"  {method} #{p.rank}: {paths[-1]}")
    return paths
