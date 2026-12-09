"""Turn recorded snapshots into a video, and make caption bars for clips.

Frames are drawn with Pillow and piped straight into ffmpeg, so nothing needs
a screen or a GPU. The only font used is Pillow's built-in default font.
"""

from __future__ import annotations

import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .game import ARENA_H, ARENA_W, COLORS, OBSTACLES, RADIUS, TICK_RATE

BG = (22, 24, 30)
GRID = (32, 35, 43)
WALL = (78, 84, 98)
TEXT = (230, 232, 238)
QUIET = (150, 155, 168)


def _font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def _base() -> Image.Image:
    img = Image.new("RGB", (ARENA_W, ARENA_H), BG)
    d = ImageDraw.Draw(img)
    for x in range(0, ARENA_W, 40):
        d.line([(x, 0), (x, ARENA_H)], fill=GRID)
    for y in range(0, ARENA_H, 40):
        d.line([(0, y), (ARENA_W, y)], fill=GRID)
    for x, y, w, h in OBSTACLES:
        d.rectangle([x, y, x + w, y + h], fill=WALL)
    return img


def draw_frame(snap: dict, base: Image.Image, fonts: dict) -> Image.Image:
    img = base.copy()
    d = ImageDraw.Draw(img)

    for tr in snap["tracers"]:
        d.line([(tr["x1"], tr["y1"]), (tr["x2"], tr["y2"])], fill=COLORS[tr["player"]], width=2)

    for p in snap["players"]:
        if not p["alive"]:
            continue
        c = COLORS[p["name"]]
        rad = math.radians(p["aim"])
        length = 70 if p["scoped"] else 24
        d.line([(p["x"], p["y"]),
                (p["x"] + math.cos(rad) * length, p["y"] + math.sin(rad) * length)],
               fill=c if not p["scoped"] else (255, 255, 255), width=1 if p["scoped"] else 3)
        d.ellipse([p["x"] - RADIUS, p["y"] - RADIUS, p["x"] + RADIUS, p["y"] + RADIUS], fill=c)
        d.text((p["x"], p["y"] - RADIUS - 12), p["name"].upper(), fill=c,
               font=fonts["small"], anchor="mm")

    # scoreboard
    x = 12
    for name, score in sorted(snap["scores"].items(), key=lambda kv: -kv[1]):
        label = f"{name.upper()} {score}"
        d.text((x, 10), label, fill=COLORS[name], font=fonts["hud"])
        x += d.textlength(label, font=fonts["hud"]) + 18

    # clock
    t = snap["t"]
    d.text((ARENA_W / 2, 18), f"{int(t // 60)}:{int(t % 60):02d}", fill=TEXT,
           font=fonts["hud"], anchor="mm")

    # kill feed
    y = 10
    for f in snap["feed"]:
        label = f"{f['killer'].upper()}  >  {f['victim'].upper()}"
        d.text((ARENA_W - 12, y), label, fill=COLORS[f["killer"]], font=fonts["small"], anchor="ra")
        y += 18
    return img


def render_video(snapshots: list[dict], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fonts = {"hud": _font(18), "small": _font(13)}
    base = _base()
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{ARENA_W}x{ARENA_H}",
        "-r", str(TICK_RATE), "-i", "-",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
        str(out_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for snap in snapshots:
        proc.stdin.write(draw_frame(snap, base, fonts).tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed while writing the match video")


def caption_bar(lines: list[str], out_path: Path, accent=(240, 200, 80)) -> None:
    """A semi-transparent bar placed over the bottom of a clip."""
    h = 26 + 22 * len(lines)
    img = Image.new("RGBA", (ARENA_W, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, ARENA_W, h], fill=(10, 10, 14, 200))
    d.rectangle([0, 0, 6, h], fill=accent + (255,))
    f1, f2 = _font(18), _font(14)
    d.text((20, 10), lines[0], fill=TEXT, font=f1)
    for i, line in enumerate(lines[1:]):
        d.text((20, 36 + 22 * i), line, fill=QUIET, font=f2)
    img.save(out_path)
