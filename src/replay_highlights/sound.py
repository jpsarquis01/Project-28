"""Sound for replay clips, made from the event log, with no audio files.

Every sound is synthesized with numpy (noise bursts, sine chirps), so there are
no third-party audio assets to license. The renderer writes a timeline saying
which match second each video frame shows; each shot, hit and kill is placed
on that clock, so slow motion stretches the sound together with the picture.
"""

from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

SR = 44100


def _env(n: int, attack: float, decay: float) -> np.ndarray:
    t = np.arange(n) / SR
    return np.minimum(1.0, t / max(attack, 1e-4)) * np.exp(-t / decay)


def _lowpass(x: np.ndarray, a: float) -> np.ndarray:
    """One-pole low-pass; a closer to 1 is darker."""
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):
        acc = a * acc + (1 - a) * v
        y[i] = acc
    return y


def _make_bank(seed: int = 1) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    n = int(0.35 * SR)
    t = np.arange(n) / SR
    noise = rng.standard_normal(n)
    crack = noise * _env(n, 0.0005, 0.03)
    thump = np.sin(2 * math.pi * 90 * t * np.exp(-t * 6)) * _env(n, 0.001, 0.06)
    zap = np.sin(2 * math.pi * (1800 * np.exp(-t * 18) + 300) * t) * _env(n, 0.0005, 0.04)
    shot = 0.55 * crack + 0.6 * thump + 0.35 * zap

    m = int(0.12 * SR)
    tt = np.arange(m) / SR
    hit = np.sin(2 * math.pi * 160 * tt) * _env(m, 0.001, 0.025) + 0.3 * rng.standard_normal(m) * _env(m, 0.0005, 0.01)

    k = int(0.5 * SR)
    tk = np.arange(k) / SR
    ding = (np.sin(2 * math.pi * 1568 * tk) + 0.5 * np.sin(2 * math.pi * 2350 * tk)) * _env(k, 0.002, 0.12)
    kill = (np.sin(2 * math.pi * 523 * tk) * (tk < 0.08) + np.sin(2 * math.pi * 784 * tk) * (tk >= 0.08)) \
        * _env(k, 0.003, 0.15)

    w = int(0.25 * SR)
    tw = np.arange(w) / SR
    whiz = rng.standard_normal(w) * np.sin(math.pi * tw / tw[-1]) ** 2
    whiz = np.diff(np.concatenate([[0.0], whiz])) * 0.8  # a thin, airy whoosh

    return {"shot": shot, "hit": hit, "ding": ding, "kill": kill, "whiz": whiz}


def _ambience(n: int, seed: int = 2) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return _lowpass(rng.standard_normal(n) * 0.05, 0.995) * 4


def build_track(timeline: list[float], fps: int, demo: dict, events: list[dict],
                pov: str | None, out: Path) -> None:
    """Write a WAV matching a rendered clip, frame for frame."""
    n_frames = len(timeline)
    total = int(n_frames / fps * SR) + SR // 2
    mix = _ambience(total)
    bank = _make_bank()
    names = [p["name"] for p in demo["players"]]

    def out_time(t_match: float) -> float | None:
        """First output second that shows match time t (None if the clip doesn't)."""
        for i in range(n_frames - 1):
            a, b = timeline[i], timeline[i + 1]
            if a <= t_match < b or (a <= t_match and b < a):
                rate = (b - a) * fps or 1.0
                return (i + (t_match - a) / max(b - a, 1e-6)) / fps if rate else i / fps
        return None

    def slow_at(t_match: float) -> bool:
        for i in range(n_frames - 1):
            if timeline[i] <= t_match < timeline[i + 1]:
                return (timeline[i + 1] - timeline[i]) * fps < 0.7
        return False

    def place(sound: np.ndarray, at: float, gain: float, slow: bool):
        if slow:  # pitch and stretch down in slow motion
            idx = np.arange(0, len(sound) - 1, 0.45)
            sound = np.interp(idx, np.arange(len(sound)), sound)
            sound = _lowpass(sound, 0.6)
        i = int(at * SR)
        j = min(total, i + len(sound))
        if i < total:
            mix[i:j] += gain * sound[: j - i]

    def pov_pos(t):
        f = demo["frames"][min(len(demo["frames"]) - 1, int(t * demo["tick_rate"]))]
        if pov is None:
            return None
        r = f["p"][names.index(pov)]
        return r[0], r[2]

    lo, hi = min(timeline), max(timeline)
    # shots come from the demo frames (every trigger pull), the rest from events
    for i in range(int(lo * demo["tick_rate"]), min(len(demo["frames"]), int(hi * demo["tick_rate"]) + 1)):
        f = demo["frames"][i]
        t = f["t"]
        at = out_time(t)
        if at is None:
            continue
        slow = slow_at(t)
        me = pov_pos(t)
        for s in f["shots"]:
            if s["from"] == pov:
                gain = 0.9
            else:
                r = f["p"][names.index(s["from"])]
                d = math.hypot(r[0] - me[0], r[2] - me[1]) if me else 15.0
                gain = 0.7 / (1 + d / 6)
            place(bank["shot"], at, gain, slow)
            if s["hit"] and s["from"] == pov:
                place(bank["hit"], at + 0.03, 0.6, slow)
                if s["head"]:
                    place(bank["ding"], at + 0.04, 0.35, slow)

    for e in events:
        if not (lo <= e["t"] <= hi):
            continue
        at = out_time(e["t"])
        if at is None:
            continue
        if e["type"] == "kill" and e["player"] == pov:
            place(bank["kill"], at + 0.08, 0.45, slow_at(e["t"]))
        if e["type"] == "near_miss" and e["target"] == pov:
            place(bank["whiz"], at + 0.02, 0.5, slow_at(e["t"]))

    peak = np.max(np.abs(mix)) or 1.0
    mix = np.tanh(mix / peak * 1.6) * 0.85
    data = (mix * 32767).astype("<i2")
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())
