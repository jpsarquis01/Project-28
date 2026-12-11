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

python -m replay_highlights run --seed 29              # play, log, pick, render 10 clips (~12 min)
python -m replay_highlights run --seed 29 --no-clips   # same, without video (a few seconds)
python -m replay_highlights pick --seed 29             # re-pick and re-render from existing logs
python -m replay_highlights scan --seeds 1-20         # compare seeds, no video
pytest                                                # 25 tests
python -m replay_highlights train                      # optional: evolve the bot settings (see below)
```

Clips are rendered on the CPU (headless Chromium with SwiftShader WebGL, about
3 to 4 frames per second at 1280x720), so it works on any machine without a GPU,
just slowly. Everything is deterministic: the same seed gives the same match, the
same picks and the same clips.

Output goes to `runs/seed29/`:

| File | What it is |
| --- | --- |
| `inputs.jsonl` | One row per player per tick (30 ticks/s): alive, keys held (WASD), yaw, pitch, fire, jump, roll |
| `events.jsonl` | One row per event: hits (with headshot and HP left), kills (with headshot, distance, from behind), near misses, respawns, match start and end |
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

The bots also have tactical moves, each with a per-personality chance:

* **Corner peek**: when reloading or hurt, duck behind the nearest tall cover the
  enemy can't see, keep the crosshair on the corner, then step out with a much
  faster reaction time (BLUE and YELLOW do this most).
* **Jump-shot**: jump first and shoot near the top of the jump (RED, GREEN).
* **Combat roll**: after dropping to 50 HP or less, roll sideways out of the line
  of fire; the body is half as tall while rolling, so shots can fly over it.
* **Flank**: when the target is busy fighting someone else, circle round behind
  it instead of charging straight in (GREEN).

Aiming is smoothed like a hand on a mouse: the turn speed eases in and out
(capped at the bot's turn rate) and the aim error drifts slowly instead of
jumping every tick. An earlier version re-rolled the aim error every tick, and
the first-person replays visibly shook.

**Layer 1, move detectors** (`detect.py`), from the two logs only:

| Move | Points | Detected from |
| --- | --- | --- |
| Kill | 1 | kill event |
| Headshot | +1 | the kill's last hit was to the head |
| 360 spin kill | +4 (so 5 total) | the killer's yaw turned 360 degrees or more in one direction in the 1.5 s before the kill; turns the other way cancel, so wiggling never counts |
| Long flick | +2 | kill from 18 m or more, after the aim snapped 40 degrees or more in the last 0.5 s |
| Low-health kill | +2 | the killer had 25 HP or less (tracked from hit and respawn events) |
| Mid-air kill | +2 | the killer pressed jump in the 0.6 s before the kill (not on a 360 spin, which already jumps) |
| Roll-dodge kill | +2 | the killer pressed roll in the 2 s before the kill |
| From-behind kill | +2 | the kill event says the victim was facing more than 110 degrees away |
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
0.5x. Shots are drawn as team-colored laser bolts with impact sparks (red for a
headshot) and muzzle flashes. HUD: scores, clock, kill feed, crosshair, hit marker, HP, killcam banner and
a caption bar with the reason it was picked. Sound is synthesized with numpy
(`sound.py`) from the events: shots, hits, headshot ding, kill, near-miss whiz.

## Results

**Showcase match, seed 29** (`runs/seed29/comparison.md`): RED makes three
360 spin kills. The simple rule spends 3 of its 5 slots on RED's spins (one of
them only 5 s long, at the very start of the match). Our method keeps the best
spin, adds YELLOW's from-behind shutdown kill, GREEN's roll-dodge kill and
RED's roll-dodge kill, and features 3 different players instead of 2. (Seed 29
was chosen as the richest of seeds 1 to 120 by the same score the trainer uses.)

**200 matches, seeds 1 to 200** (`runs/training/study_200_matches.py`, about 4
minutes, no video):

| Measure, average per match | Simple rule | Our method |
| --- | --- | --- |
| Footage shown twice or more | 3.5 s | 0 s |
| Pairs of clips that overlap | 0.9 | 0 |
| Matches with repeated footage | 123 of 200 | 0 of 200 |

## Training the bots (a negative result we kept)

`python -m replay_highlights train` runs an evolution strategy (no neural
network): each generation it makes 6 mutated copies of the bot settings (speed,
turn rate, preferred distance, headshot chance, aim error, spin chance, each
within +-40% of the hand-made value), plays each on 8 fresh seeds, scores the
match by the quality of our top-5 highlights (+ player variety + lead changes -
blowouts), and keeps the best. 20 generations = 1,120 matches, about 13 minutes.

On 40 matches it had never seen, the trained bots scored 45.5 against 48.4 for
the hand-made ones, so they were not kept (`runs/training/training.json`, from
before the tactical moves were added). The match-to-match luck was bigger than
anything these numbers could change; the trainer mostly kept settings that got
lucky. Clips got better when the bots got new moves (peek, jump-shot, roll,
flank) instead: per match, 3.2 mid-air kills, 3.3 roll-dodge kills and 5.7
from-behind kills that did not exist before.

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
