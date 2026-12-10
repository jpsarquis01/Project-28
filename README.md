# Find the Moment Worth Replaying

VGP338-AI final project #28. A simulated 3D first-person shooter records every
player input and every game event. A selector turns those timestamps into replay
clips (killcam, slow motion, orbit replay), ranks them, removes duplicates, and
the result is compared with a simple rule that always takes the highest-scoring
events.

The picker never looks inside the bots. It reads only the two logs the game
writes, the same way a tool plugged into a real game (Steam Timeline, Overwolf,
Medal) would.

## How to run

Needs Python 3.10+, Node.js 18+, and `ffmpeg` on the PATH.

```bash
pip install -e .[dev]                 # numpy (+ pytest)
cd renderer && npm install            # three.js
npm install playwright && npx playwright install chromium   # skip if Playwright is installed globally
cd ..

python -m replay_highlights run --seed 6              # play, log, pick, render 10 clips (~12 min)
python -m replay_highlights run --seed 6 --no-clips   # same, without video (a few seconds)
python -m replay_highlights pick --seed 6             # re-pick and re-render from existing logs
python -m replay_highlights scan --seeds 1-20         # compare seeds, no video
pytest                                                # 21 tests
```

Clips are rendered on the CPU (headless Chromium with SwiftShader WebGL, about
3 to 4 frames per second at 1280x720), so it works on any machine without a GPU,
just slowly. Everything is deterministic: the same seed gives the same match, the
same picks and the same clips.

Output goes to `runs/seed6/`:

| File | What it is |
| --- | --- |
| `inputs.jsonl` | One row per player per tick (30 ticks/s): alive, keys held (WASD), yaw, pitch, fire, jump |
| `events.jsonl` | One row per event: hits (with headshot and HP left), kills, near misses, respawns, match start and end |
| `demo.json` | Positions, poses and shots for every tick, like a game's demo file. Only the renderer reads it, never the picker |
| `clips/ours_01.mp4` ... | Our top 5 replay clips, each with a caption saying why it was picked |
| `clips/simple_01.mp4` ... | The simple rule's top 5 clips |
| `comparison.md` / `.json` | Side-by-side list, overlap stats, reasons, what got suppressed |

## How it works

```
fps.py (4 bots, 3 min)  ->  inputs.jsonl + events.jsonl (+ demo.json)
   -> layer 1: move detectors            detect.py   (logs only)
   -> layer 2: context multipliers       select.py
   -> layer 3: merge + no overlaps       select.py
   -> clips: three.js killcam + sound    clips.py, renderer/, sound.py
   -> side-by-side report                compare.py
```

**The game** (`fps.py`): a 48 x 32 m container yard with crates, pillars and low
walls. Four bots, free-for-all, 3 minutes, blasters (10-shot magazine, reload,
body hit 25 damage, headshot 100), fixed random seed. Each bot has a personality:
RED is a show-off who sometimes jumps and spins 360 before a headshot, BLUE a
marksman, GREEN a rusher, YELLOW an anchor who holds angles.

**Layer 1, move detectors** (`detect.py`), from the two logs only:

| Move | Points | Detected from |
| --- | --- | --- |
| Kill | 1 | kill event |
| Headshot | +1 | the kill's last hit was to the head |
| 360 spin kill | +4 (so 5 total) | the killer's yaw turned 360 degrees or more in one direction in the 1 s before the kill; turns the other way cancel, so wiggling never counts |
| Long flick | +2 | kill from 18 m or more, after the aim snapped 40 degrees or more in the last 0.3 s |
| Low-health kill | +2 | the killer had 25 HP or less (tracked from hit and respawn events) |
| Shutdown | +2 | the victim had a streak of 3 or more |
| Double kill | 2 | same player, 2 kills within 2 s |
| Triple kill | 5 | same player, 3 kills within 2 s |
| Near miss | 1 | a shot passed within 45 cm of a head |

Kill = 1, 360 spin kill = 5 and triple kill = 5 are the professor's example values.

**Layer 2, context** (`select.py`): the same move matters more when it changes the
match. A kill that takes the lead is worth x1.5. A kill in the last 30 s while the
top two are within 1 point is worth x1.5.

**Layer 3, merge and suppress** (`select.py`): moments less than 2 s apart become
one clip (at most 14 s). A clip scores its best fully visible moment plus half of
the runner-up, so a busy fight beats a lone kill but can't win on volume alone.
Clips are then taken best first; a clip that overlaps one already taken is
trimmed if it can keep 2.5 s of lead-in and 1.5 s after its moment, and dropped
otherwise. Ties go to a player not featured yet.

**The simple rule** uses exactly the same points and the same moments, and takes
the top 5 raw events. No context, no merging, no suppression.

**The clips** (`clips.py`, `renderer/`): each clip is re-rendered from the match
recording, like a game's killcam: the killer's view (lead-in, then slow motion at
0.3x around the shot), then a third-person orbit replay of the key moment at
0.5x. HUD: scores, clock, kill feed, crosshair, hit marker, HP, killcam banner and
a caption bar with the reason it was picked. Sound is synthesized with numpy
(`sound.py`) from the events: shots, hits, headshot ding, kill, near-miss whiz.

## Results (seed 6)

See `runs/seed6/comparison.md`.

| Measure | Simple rule | Our method |
| --- | --- | --- |
| Footage shown twice or more | 15.9 s | 0 s |
| Pairs of clips that overlap | 5 | 0 |
| Kinds of moves shown | 7 | 9 |

The simple rule spends 3 of its 5 slots on the same 10 seconds (RED's spin kills
around 2:43 to 2:52). Our method shows that fight once, as one clip, and uses the
other 4 slots on different parts of the match.

## Where the data and assets come from

All game data is generated by this project's simulation; nothing is downloaded
or recorded from a real game.

| Asset | Source | License |
| --- | --- | --- |
| Characters (`renderer/assets/characters/`) | Quaternius, Universal Base Characters (Standard) | CC0 |
| Animations (`renderer/assets/UAL1_Standard.glb`) | Quaternius, Universal Animation Library (Standard) | CC0 |
| Blasters (`renderer/assets/blasters/`) | Kenney, Blaster Kit 2.1 | CC0 |
| Level, textures, HUD | drawn in code (`renderer/scene.js`) | this project |
| Sound | synthesized in code (`sound.py`) | this project |
| 3D engine | three.js 0.181 (npm) | MIT |

License files are next to each asset folder.
