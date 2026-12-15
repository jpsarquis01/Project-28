# Find the Moment Worth Replaying

**VGP338-AI final project #28.** A simulated 3D first-person shooter records every
player input and every game event. A selector turns those timestamps into replay
clips (killcam, slow motion, orbit replay), ranks them, removes duplicates, and
the result is compared with a simple rule that always takes the highest-scoring
events.

![Our #1 pick: RED's 360 spin headshot on YELLOW, in slow motion](docs/hero.jpg)

The picker never looks inside the bots. It reads only the two logs the game
writes, the same way a tool plugged into a real game (Steam Timeline, Overwolf,
Medal) would.

## At a glance

| Part | Detail |
| --- | --- |
| **Game** | Deterministic Python FPS sim, 4 rule-based bots, 30 ticks/s, 3 min, seeded |
| **Logs** | `inputs.jsonl` (21,600 rows per match) + `events.jsonl` (hits, kills, near misses) |
| **Ranking** | 12 move detectors, context multipliers, clip merging, greedy overlap suppression, repeat penalty |
| **Clips** | three.js killcams rendered in headless Chromium, ffmpeg, numpy-synthesized sound |
| **Baseline** | Simple rule: top 5 events by raw points, same detectors |
| **Result** | Simple rule repeats footage in 123 of 200 matches, ours in 0; +23% unique points shown |
| **Tests** | 30 (pytest) |

**Contents:** [How it works](#how-it-works) · [Results](#results) ·
[Write-up](#write-up) · [Training the bots](#training-the-bots-a-negative-result-we-kept) ·
[How to run](#how-to-run) · [Output files](#output-files) ·
[Assets](#where-the-data-and-assets-come-from)

## How it works

```mermaid
flowchart LR
    A["fps.py<br/>4 bots, 3 min"] --> B["inputs.jsonl<br/>events.jsonl"]
    A -. demo.json .-> R
    B --> C["Layer 1<br/>move detectors<br/>detect.py"]
    C --> D["Layer 2<br/>context multipliers<br/>select.py"]
    D --> E["Layer 3<br/>merge + no overlaps<br/>select.py"]
    E --> R["three.js killcam<br/>headless Chromium"]
    R --> F["MP4 clips + sound<br/>clips.py, sound.py"]
    E --> G["comparison.md<br/>compare.py"]
    B --> S["simple rule<br/>top 5 raw points"] --> G
```

The picker only ever reads the two logs (solid arrows from `inputs.jsonl` and
`events.jsonl`); the demo file goes to the renderer alone (dotted arrow).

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
| Near miss | 1 | a shot passed within 45 cm of the head of a player at 50 HP or less (a near miss on a healthy player changes nothing, so it is not a moment) |

Kill = 1, 360 spin kill = 5 and triple kill = 5 are the professor's example values.

**Layer 2, context** (`select.py`): the same move matters more when it changes the
match. A kill (or double or triple kill) that takes the lead is worth x1.5. Any
moment in the last 30 s while the top two are within 1 point is worth x1.5.
A player's third clip and beyond are worth x0.8, so one hot player can't fill
the whole reel.

**Layer 3, merge and suppress** (`select.py`): moments less than 2 s apart become
one clip (at most 14 s). A clip scores its best fully visible moment plus half of
the runner-up, so a busy fight beats a lone kill but can't win on volume alone.
Clips are then taken best first; a clip that overlaps one already taken is
trimmed if it can keep 2.5 s of lead-in and 1.5 s after its moment, and dropped
otherwise. Ties go to a player not featured yet.

**The simple rule** uses exactly the same points and the same moments, and takes
the top 5 raw events. No context, no merging, no suppression.

**The clips** (`clips.py`, `renderer/`): each clip is re-rendered from the match
recording, like a game's killcam: the killer's view over the whole window the
picker chose (slow motion at 0.3x around the key shot), then a third-person
orbit replay of the key moment at 0.5x. When a merged clip was credited for a
kill the killer could not see (it happened before they spawned or after they
died), that part is shown from a third-person camera on the player who made
it, so every clip shows everything its score counts. Shots are drawn as team-colored laser bolts with impact sparks (red for a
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

**Ablation over 200 matches, seeds 1 to 200** (`python -m replay_highlights
study`, output in `runs/study/ablation.md`, about 4 minutes, no video). Each
picker adds one idea to the one above it, so each idea's effect can be read off
the table. Averages per match:

| Picker | Repeated footage | Matches with repeats | Unique points shown | Players featured | Kinds of moves | Most clips, one player |
| --- | --- | --- | --- | --- | --- | --- |
| A. Simple rule (top 5 raw points) | 3.46 s | 123 of 200 | 57.7 | 2.81 | 9.2 | 2.77 |
| B. + no overlaps | 0 s | 0 of 200 | 61.6 | 3.07 | 9.3 | 2.63 |
| C. + merging | 0 s | 0 of 200 | 73.1 | 2.94 | 9.7 | 2.67 |
| D. + context and repeat penalty (our method) | 0 s | 0 of 200 | 70.9 | 3.10 | 9.6 | 2.34 |

"Unique points shown" adds up the raw points of every different moment a viewer
actually sees across the 5 clips, so footage shown twice only counts once.

* Suppression is what removes repeats: the simple rule shows the same seconds
  twice in 62% of matches.
* Merging is the biggest gain in action: one clip of a fight shows several kills,
  so the same 5 clips show 23% more points than the simple rule.
* Context and the repeat penalty cost 2.2 points against C, on purpose: they buy
  a fairer spread of players (the busiest player drops from 2.67 to 2.34 clips)
  and moments that changed the match. This is a judgment call, not a free win.

**Blind human check** (`runs/ranking/`). Numbers alone can't say which clips
are more fun to watch, so the 10 clips are also shown to people in a shuffled
order, labelled Clip A to J, with the caption bar (which names the picker)
covered. Each person gives every clip 1 to 5 stars and picks a favourite.
`blind_key.json` maps the letters back to the clips, and
`python runs/ranking/score.py answers.txt` turns the answers into an average
per picker and per clip. Results: still being collected.

## Write-up

### One exciting moment the system captured

**Our #1, 0:56 to 1:07 of seed 29 (`clips/ours_01.mp4`).** RED jumps, turns a
full 360 degrees in the air and lands a headshot on YELLOW. YELLOW was on a
3-kill streak, and the kill puts RED in the lead. Nothing in the picker knows
RED "meant" to do a trick; it sees it from the logs alone:

* `inputs.jsonl`: RED's yaw added up to more than 360 degrees in one direction
  in the 1.5 s before the kill (+4), and RED pressed jump.
* `events.jsonl`: the last hit was to the head (+1), and YELLOW's streak of 3
  ended (shutdown, +2). Base 8 points.
* Context: the score before and after the kill shows a lead change, x1.5 = 12.
* Merging: 5 s earlier RED had already sneaked up behind GREEN for a headshot,
  then killed BLUE. Those moments are chained into the same clip, so it earns
  half of the best one too (+2) = 14, the top score of the match. One clip shows
  RED's whole run: 3 kills in 6 seconds ending in the spin.

The simple rule picks the same kill (8 raw points), but it has no idea that the
next two of its picks repeat the same player doing the same trick.

### One clip ranked too high

**Our #5, 0:15 to 0:25, RED's roll-dodge kill on BLUE at 0:21 (score 8).** The base
moment is ordinary (kill + roll + low health = 5). It made the top 5 because
the kill "takes the lead", which is worth x1.5. But 21 seconds into a 3 minute
match, the score is 3 to 2; taking the lead then means almost nothing. A human
editor would rather show one of the bigger fights later in the match.
The repeat penalty (RED's third clip, x0.8) pulled it down but not out.

The cause is a rule that treats every lead change the same. A fix would be to
scale the lead bonus with match time (x1.1 early, x1.5 in the last minute). We
left it as is so the comparison stays honest: we did not tune rules on the
showcase match to make it look good.

The simple rule has a worse case in the same match: its #3 is a 5 second clip
of RED's spin kill at 0:02. The match had only just started, so there is almost
no lead-in and the spin is half over when the clip begins. It ranks third only
because raw points ignore whether the footage can actually show the move. Our
method does not pick it.

## Training the bots (a negative result we kept)

`python -m replay_highlights train` runs an evolution strategy (no neural
network): each generation it makes 6 mutated copies of the bot settings (speed,
turn rate, preferred distance, headshot chance, aim error, spin chance, each
within +-40% of the hand-made value), plays each on 8 fresh seeds, scores the
match by the quality of our top-5 highlights (+ player variety + lead changes -
blowouts), and keeps the best. 20 generations = 1,120 matches, about 13 minutes.

First run (before the tactical moves): on 40 matches it had never seen, the
trained bots scored 45.5 against 48.4 for the hand-made ones, so they were not
kept. The match-to-match luck was bigger than anything these numbers could
change; the trainer mostly kept settings that got lucky.

Second run (Dec 12, current game, 1,120 matches): on the same 40 unseen matches
the trained bots scored 52.6 against 51.7, a 1.7% gain. Looking inside the
score, the quality of the top 5 highlights did not change at all (41.75 vs
41.74); the gain came from more lead changes (3.7 vs 2.9 per match) and more
long flicks (1.7 vs 0.9). That is too small to trust and does not make better
clips, so the showcase still uses the hand-made bots. The trained settings are
saved in `runs/training/trained_bots_candidate.json`; copy that file to
`src/replay_highlights/trained_bots.json` to play with them.

What did make the clips better was giving the bots new moves (peek, jump-shot,
roll, flank): per match, about 3 mid-air kills, 3 roll-dodge kills and 6
from-behind kills that did not exist before. Lesson: tuning numbers can't beat
luck in a 3 minute match; new behaviour can.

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
pytest                                                # 30 tests
python -m replay_highlights study --seeds 1-200       # ablation: 4 pickers on 200 matches (~4 min, no video)
python -m replay_highlights train                      # optional: evolve the bot settings (see below)
```

Clips are rendered on the CPU (headless Chromium with SwiftShader WebGL, about
3 to 4 frames per second at 1280x720), so it works on any machine without a GPU,
just slowly. Everything is deterministic: the same seed gives the same match, the
same picks and the same clips.

## Output files

Output goes to `runs/seed29/`:

| File | What it is |
| --- | --- |
| `inputs.jsonl` | One row per player per tick (30 ticks/s): alive, keys held (WASD), yaw, pitch, fire, jump, roll |
| `events.jsonl` | One row per event: hits (with headshot and HP left), kills (with headshot, distance, from behind), near misses, respawns, match start and end |
| `demo.json` | Positions, poses and shots for every tick, like a game's demo file. Only the renderer reads it, never the picker |
| `clips/ours_01.mp4` ... | Our top 5 replay clips, each with a caption saying why it was picked |
| `clips/simple_01.mp4` ... | The simple rule's top 5 clips |
| `comparison.md` / `.json` | Side-by-side list, overlap stats, reasons, what got suppressed |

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
