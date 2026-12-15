# Find the Moment Worth Replaying

**VGP338-AI final project #28.** A Python program plays a 3D shooter match
between 4 bots, writes down everything that happens, and then picks the 5 best
moments and turns them into replay videos. It is compared with a simple rule
that just takes the 5 highest-scoring kills.

The picker never looks inside the game. It only reads the log files, like a
real highlight tool plugged into a game.

## How it works

1. **The game plays.** A Python program runs a 3-minute match with 4 bots
   (`fps.py`). Each bot has a style: RED shows off with 360 spins, BLUE is a
   sniper, GREEN rushes and flanks, YELLOW holds corners.
2. **It writes two logs.** Every key press and aim, 30 times a second
   (`inputs.jsonl`), and every hit and kill (`events.jsonl`).
3. **The detector scores every kill** (`detect.py`). A kill is 1 point, and
   special moves add more (see the table below).
4. **The picker chooses the top 5** (`select.py`). It boosts kills that change
   the match, merges kills that happen close together into one clip, and never
   picks two clips that show the same seconds.
5. **The simple rule picks its own top 5**: the 5 highest-point kills, nothing
   else. This is what we compare against.
6. **The clips are filmed.** A 3D web page made with three.js re-draws the
   saved match from the killer's eyes, with slow motion and a replay. It runs
   in a hidden (headless) Chrome, so no window is needed.
7. **The videos are finished.** ffmpeg turns the frames into MP4 files and
   Python adds sound made from the events.
8. **A report shows both lists side by side** (`comparison.md`).

## Points

| Move | Points |
| --- | --- |
| Kill | 1 |
| Headshot | +1 |
| 360 spin right before the kill | +4 (a spin kill is 5) |
| Long flick (18 m or more, fast aim snap) | +2 |
| Low-health kill (killer at 25 HP or less) | +2 |
| Mid-air kill | +2 |
| Roll-dodge kill | +2 |
| Kill from behind | +2 |
| Shutdown (the victim had 3+ kills in a row) | +2 |
| Double kill (2 kills in 2 s) | 2 |
| Triple kill (3 kills in 2 s) | 5 |
| Near miss on a hurt player | 1 |

Kill 1, 360 spin kill 5 and triple kill 5 are the professor's example values.

On top of the points, the picker uses context:

* **x1.5** for a kill that takes the lead
* **x1.5** for a moment in the last 30 seconds of a close game
* **Merging:** kills less than 2 seconds apart become one clip. The clip is worth
  its best moment plus half of the next best.
* **No repeats:** a clip that covers the same seconds as a better one is trimmed
  or dropped.
* **x0.8** on a player's third clip, so one bot can't fill the whole reel.

## Results

**Showcase match (seed 29).** The 10 clips are in
[`runs/seed29/clips/`](runs/seed29/clips): `ours_01` to `ours_05` and
`simple_01` to `simple_05`. The side-by-side list is
[`runs/seed29/comparison.md`](runs/seed29/comparison.md).

The simple rule spends 3 of its 5 clips on RED's 360 spins and shows only 2
players. Ours keeps RED's best spin, adds YELLOW's sneaky kill from behind and
GREEN's roll-dodge kill, and shows 3 players.

**200 matches** (`python -m replay_highlights study`, saved in
[`runs/study/ablation.md`](runs/study/ablation.md)). Each row adds one idea to
the row above it:

| Picker | Repeated footage per match | Matches with repeats | Points shown | Players shown |
| --- | --- | --- | --- | --- |
| Simple rule | 3.5 s | 123 of 200 | 57.7 | 2.8 |
| + no repeats | 0 | 0 | 61.6 | 3.1 |
| + merging | 0 | 0 | 73.1 | 2.9 |
| **Our picker** (+ context) | **0** | **0** | **70.9** | **3.1** |

* The simple rule shows the same seconds twice in 6 out of 10 matches. Ours never does.
* Merging shows 23% more action in the same 5 clips.
* Context costs a couple of points but spreads the clips across more players.
  That is a choice, not a free win.

## Write-up

**One exciting moment it captured.** Our #1, at 0:56: RED jumps, spins a full
360 and headshots YELLOW. That ends YELLOW's 3-kill streak and puts RED in the
lead. The picker sees all of it from the logs alone: the aim turning a full
circle (+4), the headshot (+1), the streak ending (+2), and the score changing
hands (x1.5). With RED's other kill in the same clip, it scores 14, the best
of the match.

**One clip it ranked too high.** Our #5, RED's roll kill at 0:21. It got the
"takes the lead" bonus, but the score was only 3 to 2, so that early it means
almost nothing. A fix would be a lead bonus that grows as the match goes on.
We left it as is so the comparison stays honest.

**The simple rule's worst pick.** Its #3 is a 5-second clip at the very start
of the match. There is almost no lead-in, so the spin is half over when the
clip begins. It ranks high only because raw points ignore whether the video can
show the move.

**Blind check with people.** The 10 clips are also shown to friends, shuffled
and with the captions covered, to rate 1 to 5 stars (`runs/ranking/`). Results:
still being collected.

## Training the bots (it didn't help)

We tried to make the bots play more excitingly with an evolution strategy
(`python -m replay_highlights train`, 1,120 matches). On 40 matches it had never
seen, it gained only 1.7%, and the highlights were no better, so the hand-made
bots stayed. What really made the clips better was giving the bots new moves:
corner peek, jump-shot, roll and flank.

## How to run

You need Python 3.10+, Node.js 18+ and `ffmpeg`.

```bash
pip install -e .[dev]
cd renderer && npm install && cd ..                    # three.js
npm install -g playwright && npx playwright install chromium   # the hidden browser

python -m replay_highlights run --seed 29 --no-clips   # game + picks, no video (a few seconds)
python -m replay_highlights run --seed 29              # same, plus the 10 videos (about 15 min)
python -m replay_highlights study --seeds 1-200        # the 200-match comparison (about 4 min)
pytest                                                 # 30 tests
```

Everything is repeatable: the same seed always gives the same match, the same
picks and the same clips. Videos are drawn on the CPU, so no graphics card is
needed.

## What's in the repo

| Path | What it is |
| --- | --- |
| `src/replay_highlights/fps.py` | The game and the bots |
| `src/replay_highlights/detect.py` | The detector (points) |
| `src/replay_highlights/select.py` | The picker and the simple rule |
| `src/replay_highlights/clips.py`, `renderer/`, `sound.py` | Turning picks into videos |
| `runs/seed29/inputs.jsonl`, `events.jsonl` | The event logs of the showcase match |
| `runs/seed29/clips/` | The 10 highlight clips |
| `runs/seed29/comparison.md` | Side-by-side list and why each clip scored what it did |
| `runs/study/` | The 200-match comparison |

## Where the assets come from

All game data is made by this project's own simulation. Nothing is recorded
from a real game.

| Asset | Source | License |
| --- | --- | --- |
| Characters | Quaternius, Universal Base Characters | CC0 |
| Animations | Quaternius, Universal Animation Library | CC0 |
| Blasters | Kenney, Blaster Kit 2.1 | CC0 |
| Level, HUD and sound | made in code by this project | this project |
| 3D engine | three.js (npm) | MIT |

License files sit next to each asset folder in `renderer/assets/`.
