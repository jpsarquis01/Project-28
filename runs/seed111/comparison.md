# Highlight comparison, seed 111

| Rank | Simple rule (top raw points) | Our method (context + merge + no overlaps) |
| --- | --- | --- |
| 1 | 2:46-2:55 GREEN roll-dodge from-behind low-health shutdown kill on RED, 9 | 2:33-2:43 RED triple kill (+7 more moments), 14.25 |
| 2 | 0:51-1:00 RED headshot 360 spin low-health kill on GREEN, 8 | 2:45-2:58 GREEN roll-dodge from-behind low-health shutdown kill on RED (+14 more moments), 14.25 |
| 3 | 2:09-2:18 BLUE roll-dodge from-behind low-health kill on GREEN, 7 | 2:11-2:24 BLUE roll-dodge from-behind low-health kill on GREEN (+6 more moments), 10 |
| 4 | 1:54-2:03 RED headshot 360 spin kill on BLUE, 6 | 0:56-1:07 RED headshot 360 spin low-health kill on GREEN (+9 more moments), 9.5 |
| 5 | 0:00-0:04 RED mid-air low-health kill on GREEN, 5 | 0:00-0:11 RED mid-air low-health kill on GREEN (+16 more moments), 9 |

| Measure | Simple rule | Our method |
| --- | --- | --- |
| Footage, s | 40.4 | 57.0 |
| Footage shown twice or more, s | 0.0 | 0.0 |
| Pairs of clips that overlap | 0 | 0 |
| Players featured | blue, green, red | blue, green, red |
| Moves shown | air_shot, behind, headshot, kill, low_hp, roll, shutdown, spin360 | air_shot, behind, headshot, kill, low_hp, near_miss, roll, shutdown, spin360, triple_kill |

## Why each of our picks scored what it did

- **#1 RED triple kill (+7 more moments)** (2:33-2:43, 14.25): base 5 (triple_kill); takes the lead x1.5; close race, last 30s x1.5; also shows RED headshot from-behind kill on GREEN (+half of 6)
- **#2 GREEN roll-dodge from-behind low-health shutdown kill on RED (+14 more moments)** (2:45-2:58, 14.25): base 9 (kill, roll, behind, low_hp, shutdown); close race, last 30s x1.5; also shows YELLOW kill on BLUE (+half of 1.5)
- **#3 BLUE roll-dodge from-behind low-health kill on GREEN (+6 more moments)** (2:11-2:24, 10): base 7 (kill, roll, behind, low_hp); also shows BLUE headshot low-health kill on GREEN (+half of 6)
- **#4 RED headshot 360 spin low-health kill on GREEN (+9 more moments)** (0:56-1:07, 9.5): base 8 (kill, headshot, spin360, low_hp); also shows RED shutdown kill on YELLOW (+half of 3)
- **#5 RED mid-air low-health kill on GREEN (+16 more moments)** (0:00-0:11, 9): base 5 (kill, air_shot, low_hp); takes the lead x1.5; also shows RED headshot kill on BLUE (+half of 3)

## Suppressed because they overlapped a better pick

- 2:59 BLUE headshot kill on RED (5.25): overlaps pick #2 (GREEN roll-dodge from-behind low-health shutdown kill on RED (+14 more moments))
- 2:25 GREEN headshot kill on RED (3): overlaps pick #3 (BLUE roll-dodge from-behind low-health kill on GREEN (+6 more moments))
