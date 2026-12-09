# Find the Moment Worth Replaying

VGP338-AI final project #28. A small simulated shooter records every player input
and game event, a selector turns those timestamps into replay clips, and the
result is compared with a simple rule that always takes the highest-scoring events.

The picker never looks inside the bots. It reads only the two logs the game
writes, the same way a tool plugged into a real game (Steam Timeline, Overwolf,
Medal) would.

## How to run

Needs Python 3.10+ and `ffmpeg` on the PATH (only for video and clips).

```bash
pip install -e .            # installs Pillow
python -m replay_highlights run --seed 3          # play, log, pick, cut clips
python -m replay_highlights pick --out runs/seed3  # re-pick from existing logs only
python -m replay_highlights scan --seeds 1-20      # compare seeds, no video
pip install -e .[dev] && pytest                    # 16 tests
```

A full run takes about 30 seconds and writes to `runs/seed3/`:

| File | What it is |
| --- | --- |
| `inputs.jsonl` | One row per player per tick (30 ticks/s): keys held, aim angle, scope on/off, fire |
| `events.jsonl` | One row per event: kills, near misses, respawns, match start and end |
| `match.mp4` | The whole 3-minute match |
| `clips/ours_01.mp4` ... | Our top 5 replay clips, each with a caption saying why it was picked |
| `clips/simple_01.mp4` ... | The simple rule's top 5 clips |
| `comparison.md` / `.json` | Side-by-side list, overlap stats, reasons, what got suppressed |

## How it works

```
game (bots) -> inputs.jsonl + events.jsonl + match.mp4
            -> layer 1: move detectors (detect.py)
            -> layer 2: context multipliers (select.py)
            -> layer 3: merge + overlap suppression (select.py)
            -> clips (clips.py) + comparison (compare.py)
```

**The game** (`game.py`): 2D top-down arena, four bots, free-for-all, 3 minutes,
sniper rifle with a scope toggle, fixed random seed. Each bot has a personality:
red is a show-off who sometimes spins 360 before shooting, blue a sniper, green a
rusher, yellow a camper.

**Layer 1, move detectors** (`detect.py`), from the logs only:

| Move | Points | Detected from |
| --- | --- | --- |
| Kill | 1 | kill event |
| No-scope kill | +2 | kill from 300 px or more while the killer's `scoped` input is off |
| 360 spin kill | +4 (so 5 total) | the killer's aim turned 360 degrees or more in one direction during the 1 s before the kill; turns the other way cancel, so wiggling never counts |
| Triple kill | 5 | same player, 3 kills within 2 s |
| Shutdown | +2 | the victim had a streak of 3 or more |
| Near miss | 1 | a shot passed within 14 px of a player |

Kill = 1, 360 spin kill = 5 and triple kill = 5 are the professor's example values.

**Layer 2, context:** a kill that gives the player the sole lead is worth x1.5; a
kill in the last 30 s while the top two are within 1 kill is worth x1.5.

**Layer 3, selection:** moments under 2 s apart become one candidate clip (6 s
before, 3 s after). A clip scores its best fully visible moment plus half of the
runner-up. Then greedy picking: take the best clip, drop every other candidate
that overlaps it, repeat until 5.

**The simple rule:** same detectors, same point values, each event on its own,
top 5 by points. No context, no merging, no overlap suppression. That makes the
comparison fair: only the graded parts differ.

## Results, seed 3

| Rank | Simple rule (top raw points) | Our method |
| --- | --- | --- |
| 1 | 0:33 RED 360 spin kill on GREEN, 5 | 1:32 BLUE triple kill, plus RED's no-scope shutdown in the same clip, 7.5 |
| 2 | 1:07 RED 360 spin kill on BLUE, 5 | 0:33 RED 360 spin kill on GREEN, 6.5 |
| 3 | 1:30 BLUE triple kill, 5 | 1:06 RED 360 spin kill on BLUE, 6.5 |
| 4 | 1:32 RED no-scope shutdown kill on BLUE, 5 | 2:35 RED no-scope shutdown kill on BLUE, 6.5 |
| 5 | 2:36 RED no-scope shutdown kill on BLUE, 5 | 0:50 GREEN no-scope kill on YELLOW, 4.5 |

| Measure | Simple rule | Our method |
| --- | --- | --- |
| Footage shown twice or more | 5.7 s | 0 s |
| Pairs of clips that overlap | 1 | 0 |
| Players featured | blue, red | blue, green, red |

The simple rule spends two of its five slots (#3 and #4) on the same fight at
1:30 to 1:41, and five-way ties at 5 points are broken only by time. Our method
shows that fight once, in one clip that contains both the triple kill and red's
no-scope shutdown, which frees a slot for a fifth, different moment.

### One exciting moment we captured (draft, to confirm by watching the clips)

`ours_01.mp4`: blue's triple kill at 1:34 to 1:35 and red's long no-scope
shutdown of blue at 1:38 in one 13-second clip. The simple rule cut the same fight
into two overlapping clips and missed how they connect.

### One clip ranked poorly or too high (draft, to confirm by watching the clips)

`ours_05.mp4`: an ordinary long no-scope by green scores 4.5 mostly because
another no-scope happens nearby. Also, the lead-change bonus never reached the top
5: every lead change in this match happened in the first 30 seconds, when the
score was 1 to 0, which says the bonus should depend on how big the lead is and
how late it is.

## Where everything came from

- The game, the bots, the matches and all logs are generated by this code. No
  outside game footage or data is used.
- Font: Pillow's built-in default font. Video encoding: ffmpeg (libx264).
- Inspiration for the "game reports its own events" design: Valve's
  [Steam Timeline](https://partner.steamgames.com/doc/features/timeline) and
  [Overwolf game events](https://dev.overwolf.com/ow-native/live-game-data-gep/supported-games/counter-strike-2).
  No code was taken from them.
- Built with help from Claude (Anthropic) as a coding assistant.

## Planned next

A "watch party": 2 or 3 people watch `match.mp4` in a simple page and press a
hype button. That adds a third column, "what real people reacted to", and
measures how many seconds a crowd reacts after a kill.
