"""Cut replay clips out of the match video, one per pick, with a caption bar."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from .render import caption_bar
from .select import Pick

ACCENT = {"ours": (240, 200, 80), "simple": (150, 155, 168)}


def mmss(t: float) -> str:
    return f"{int(t // 60)}:{int(t % 60):02d}"


def cut_clips(video: Path, picks: list[Pick], method: str, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    with tempfile.TemporaryDirectory() as tmp:
        for p in picks:
            bar = Path(tmp) / f"{method}_{p.rank}.png"
            name = "our method" if method == "ours" else "simple rule"
            caption_bar(
                [f"#{p.rank}  {p.title}",
                 f"{name}  |  {mmss(p.start)} to {mmss(p.end)}  |  score {p.score:g}",
                 "; ".join(p.reasons)[:130]],
                bar, ACCENT[method])
            out = out_dir / f"{method}_{p.rank:02d}.mp4"
            cmd = [
                "ffmpeg", "-y", "-loglevel", "error",
                "-ss", f"{p.start:.3f}", "-t", f"{p.end - p.start:.3f}", "-i", str(video),
                "-i", str(bar),
                "-filter_complex", "[0:v][1:v]overlay=0:H-h",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                str(out),
            ]
            subprocess.run(cmd, check=True)
            paths.append(out)
    return paths
