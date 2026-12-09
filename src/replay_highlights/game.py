"""A tiny top-down arena shooter, played by four scripted bots.

The simulation is deterministic for a given seed. While it runs it records:

* ``inputs``: one row per player per tick (keys held, aim angle, scope, fire)
* ``events``: one row per thing that happened (kill, near miss, respawn...)
* ``snapshots``: what the screen shows each tick, used by the renderer

Nothing in here decides what a highlight is. The game only reports.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

ARENA_W, ARENA_H = 960, 540
TICK_RATE = 30
DT = 1.0 / TICK_RATE
RADIUS = 12.0
NEAR_MISS_PX = 14.0
RESPAWN_S = 3.5
FIRE_COOLDOWN_S = 0.7
SCOPE_TIME_S = 0.35

# Cover blocks: (x, y, w, h)
OBSTACLES = [
    (200, 110, 120, 34),
    (640, 110, 120, 34),
    (200, 396, 120, 34),
    (640, 396, 120, 34),
    (440, 220, 80, 100),
    (90, 240, 30, 60),
    (840, 240, 30, 60),
]

SPAWNS = [
    (60, 60), (480, 50), (900, 60), (60, 480),
    (480, 490), (900, 480), (300, 270), (660, 270),
]

COLORS = {
    "red": (235, 87, 87),
    "blue": (86, 156, 235),
    "green": (95, 200, 120),
    "yellow": (240, 200, 80),
}


@dataclass(frozen=True)
class Personality:
    name: str
    speed: float          # px/s when not scoped
    turn_rate: float      # deg/s
    keep_dist: float      # preferred distance to target
    scopes: bool          # uses the scope at range
    spin_chance: float    # chance per tick to start a 360 when a target is in range


PERSONALITIES = {
    "red": Personality("show-off", 150, 560, 200, False, 0.035),
    "blue": Personality("sniper", 120, 320, 360, True, 0.0),
    "green": Personality("rusher", 185, 500, 110, False, 0.0),
    "yellow": Personality("camper", 90, 260, 420, True, 0.0),
}


@dataclass
class Bot:
    name: str
    p: Personality
    x: float = 0.0
    y: float = 0.0
    aim: float = 0.0           # degrees, 0 = right, 90 = down
    alive: bool = True
    respawn_at: float = 0.0
    cooldown_until: float = 0.0
    scoped: bool = False
    scope_ready_at: float = 0.0
    spin_left: float = 0.0     # degrees still to spin
    spin_dir: int = 1
    last_spin_t: float = -99.0
    waypoint: tuple[float, float] | None = None
    strafe_dir: int = 1
    strafe_flip_at: float = 0.0
    streak: int = 0


@dataclass
class Match:
    seed: int
    duration: float
    inputs: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    snapshots: list[dict] = field(default_factory=list)


# --------------------------------------------------------------------------- geometry

def _ray_aabb(ox, oy, dx, dy, rect) -> float | None:
    """Distance along a unit ray to an axis-aligned box, or None."""
    x, y, w, h = rect
    tmin, tmax = 0.0, math.inf
    for o, d, lo, hi in ((ox, dx, x, x + w), (oy, dy, y, y + h)):
        if abs(d) < 1e-12:
            if o < lo or o > hi:
                return None
        else:
            t1, t2 = (lo - o) / d, (hi - o) / d
            if t1 > t2:
                t1, t2 = t2, t1
            tmin, tmax = max(tmin, t1), min(tmax, t2)
            if tmin > tmax:
                return None
    return tmin


def _ray_wall(ox, oy, dx, dy) -> float:
    """Distance along a unit ray to the first obstacle or arena edge."""
    best = math.inf
    for rect in OBSTACLES:
        t = _ray_aabb(ox, oy, dx, dy, rect)
        if t is not None and t < best:
            best = t
    for t in (
        (0 - ox) / dx if dx < 0 else math.inf,
        (ARENA_W - ox) / dx if dx > 0 else math.inf,
        (0 - oy) / dy if dy < 0 else math.inf,
        (ARENA_H - oy) / dy if dy > 0 else math.inf,
    ):
        best = min(best, t)
    return best


def _line_of_sight(a: Bot, b: Bot) -> bool:
    dx, dy = b.x - a.x, b.y - a.y
    dist = math.hypot(dx, dy)
    if dist < 1e-6:
        return True
    return _ray_wall(a.x, a.y, dx / dist, dy / dist) >= dist


def _blocked(x, y) -> bool:
    if x < RADIUS or y < RADIUS or x > ARENA_W - RADIUS or y > ARENA_H - RADIUS:
        return True
    for ox, oy, w, h in OBSTACLES:
        cx, cy = min(max(x, ox), ox + w), min(max(y, oy), oy + h)
        if (x - cx) ** 2 + (y - cy) ** 2 < RADIUS ** 2:
            return True
    return False


def _angle_to(a: Bot, b: Bot) -> float:
    return math.degrees(math.atan2(b.y - a.y, b.x - a.x)) % 360


def _wrap(deg: float) -> float:
    """Wrap an angle difference into [-180, 180)."""
    return (deg + 180) % 360 - 180


# --------------------------------------------------------------------------- simulation

def simulate(seed: int = 7, duration: float = 180.0) -> Match:
    rng = random.Random(seed)
    m = Match(seed=seed, duration=duration)
    bots = [Bot(name, PERSONALITIES[name]) for name in COLORS]
    scores = {b.name: 0 for b in bots}
    tracers: list[dict] = []
    feed: list[dict] = []

    spawn_order = SPAWNS[:]
    rng.shuffle(spawn_order)
    for b, (sx, sy) in zip(bots, spawn_order):
        b.x, b.y = sx, sy
        b.aim = rng.uniform(0, 360)

    m.events.append({"t": 0.0, "type": "match_start", "players": [b.name for b in bots]})

    n_ticks = int(duration * TICK_RATE)
    for tick in range(n_ticks):
        t = round(tick * DT, 4)

        for b in bots:
            fire = False
            keys = ""

            if not b.alive:
                if t >= b.respawn_at:
                    _respawn(b, bots, rng, t)
                    m.events.append({"t": t, "type": "respawn", "player": b.name})
                m.inputs.append(_input_row(t, b, keys, fire))
                continue

            enemies = [o for o in bots if o is not b and o.alive and _line_of_sight(b, o)]
            target = min(enemies, key=lambda o: math.hypot(o.x - b.x, o.y - b.y), default=None)

            # ---- movement
            mx, my = _choose_move(b, target, rng, t)
            speed = b.p.speed * (0.5 if b.scoped else 1.0)
            nx, ny = b.x + mx * speed * DT, b.y + my * speed * DT
            if not _blocked(nx, ny):
                b.x, b.y = nx, ny
            elif not _blocked(nx, b.y):
                b.x = nx
            elif not _blocked(b.x, ny):
                b.y = ny
            else:
                b.waypoint = None
            keys = _keys(mx, my)

            # ---- scope
            if b.p.scopes and target is not None:
                want = math.hypot(target.x - b.x, target.y - b.y) > 200
            else:
                want = False
            if want and not b.scoped:
                b.scoped, b.scope_ready_at = True, t + SCOPE_TIME_S
            elif not want and b.scoped:
                b.scoped = False

            # ---- aim
            if b.spin_left > 0:
                step = min(b.spin_left, 1050 * DT)
                b.aim = (b.aim + b.spin_dir * step) % 360
                b.spin_left -= step
            elif target is not None:
                dist = math.hypot(target.x - b.x, target.y - b.y)
                if (
                    b.p.spin_chance > 0
                    and dist < 330
                    and t - b.last_spin_t > 4.0
                    and t >= b.cooldown_until
                    and rng.random() < b.p.spin_chance
                ):
                    b.spin_left, b.spin_dir, b.last_spin_t = 360.0, rng.choice((-1, 1)), t
                else:
                    desired = _angle_to(b, target) + rng.gauss(0, 1.5)
                    turn = b.p.turn_rate * (0.5 if b.scoped else 1.0) * DT
                    diff = _wrap(desired - b.aim)
                    b.aim = (b.aim + max(-turn, min(turn, diff))) % 360
            else:
                b.aim = (b.aim + rng.gauss(0, 2)) % 360

            # ---- fire
            if target is not None and b.spin_left <= 0 and t >= b.cooldown_until:
                ready_scope = b.scoped and t >= b.scope_ready_at
                tol = 2.5 if ready_scope else 7.0
                if abs(_wrap(_angle_to(b, target) - b.aim)) < tol:
                    fire = True
                    b.cooldown_until = t + FIRE_COOLDOWN_S
                    spread = 2.0 if ready_scope else 13.0
                    _shoot(b, bots, b.aim + rng.gauss(0, spread / 2), t, m, scores, tracers, feed)

            m.inputs.append(_input_row(t, b, keys, fire))

        tracers[:] = [tr for tr in tracers if t - tr["t"] < 0.25]
        feed[:] = [f for f in feed if t - f["t"] < 4.0][-4:]
        m.snapshots.append({
            "t": t,
            "players": [
                {"name": b.name, "x": b.x, "y": b.y, "aim": b.aim,
                 "alive": b.alive, "scoped": b.scoped}
                for b in bots
            ],
            "tracers": [dict(tr) for tr in tracers],
            "feed": [dict(f) for f in feed],
            "scores": dict(scores),
        })

    m.events.append({"t": round(duration, 4), "type": "match_end", "scores": dict(scores)})
    return m


def _input_row(t, b: Bot, keys: str, fire: bool) -> dict:
    return {
        "t": t,
        "player": b.name,
        "alive": b.alive,
        "keys": keys,
        "aim_deg": round(b.aim, 2),
        "scoped": b.scoped,
        "fire": fire,
    }


def _keys(mx: float, my: float) -> str:
    keys = []
    if my < -0.3:
        keys.append("W")
    if mx < -0.3:
        keys.append("A")
    if my > 0.3:
        keys.append("S")
    if mx > 0.3:
        keys.append("D")
    return ",".join(keys)


def _choose_move(b: Bot, target: Bot | None, rng: random.Random, t: float) -> tuple[float, float]:
    if t >= b.strafe_flip_at:
        b.strafe_dir = rng.choice((-1, 1))
        b.strafe_flip_at = t + rng.uniform(0.8, 2.0)

    if target is None:
        if b.waypoint is None or math.hypot(b.waypoint[0] - b.x, b.waypoint[1] - b.y) < 20:
            b.waypoint = (rng.uniform(40, ARENA_W - 40), rng.uniform(40, ARENA_H - 40))
        dx, dy = b.waypoint[0] - b.x, b.waypoint[1] - b.y
    else:
        dx, dy = target.x - b.x, target.y - b.y
        dist = math.hypot(dx, dy) or 1.0
        ux, uy = dx / dist, dy / dist
        px, py = -uy * b.strafe_dir, ux * b.strafe_dir
        if dist > b.p.keep_dist + 40:
            dx, dy = ux + 0.4 * px, uy + 0.4 * py
        elif dist < b.p.keep_dist - 40:
            dx, dy = -ux + 0.4 * px, -uy + 0.4 * py
        else:
            hold = 0.3 if b.p.name == "camper" else 1.0
            dx, dy = px * hold, py * hold
    n = math.hypot(dx, dy)
    return (dx / n, dy / n) if n > 1e-6 else (0.0, 0.0)


def _respawn(b: Bot, bots: list[Bot], rng: random.Random, t: float) -> None:
    others = [o for o in bots if o is not b and o.alive]

    def safety(s):
        return min((math.hypot(s[0] - o.x, s[1] - o.y) for o in others), default=1e9)

    options = sorted(SPAWNS, key=safety, reverse=True)[:3]
    b.x, b.y = rng.choice(options)
    b.aim = rng.uniform(0, 360)
    b.alive, b.scoped, b.spin_left, b.waypoint = True, False, 0.0, None
    b.cooldown_until = t + 0.5


def _shoot(b: Bot, bots, angle, t, m: Match, scores, tracers, feed) -> None:
    rad = math.radians(angle)
    dx, dy = math.cos(rad), math.sin(rad)
    wall_t = _ray_wall(b.x, b.y, dx, dy)

    hit, hit_t = None, wall_t
    for o in bots:
        if o is b or not o.alive:
            continue
        # ray-circle intersection
        fx, fy = b.x - o.x, b.y - o.y
        bq = fx * dx + fy * dy
        c = fx * fx + fy * fy - RADIUS * RADIUS
        disc = bq * bq - c
        if disc >= 0:
            th = -bq - math.sqrt(disc)
            if 0 <= th < hit_t:
                hit, hit_t = o, th

    tracers.append({"t": t, "player": b.name, "x1": b.x, "y1": b.y,
                    "x2": b.x + dx * hit_t, "y2": b.y + dy * hit_t})

    # near misses: anyone the bullet passed close to but did not hit
    for o in bots:
        if o is b or o is hit or not o.alive:
            continue
        along = (o.x - b.x) * dx + (o.y - b.y) * dy
        if 0 < along < hit_t:
            perp = abs((o.x - b.x) * dy - (o.y - b.y) * dx)
            if RADIUS < perp <= RADIUS + NEAR_MISS_PX:
                m.events.append({"t": t, "type": "near_miss", "player": b.name,
                                 "target": o.name, "miss_px": round(perp - RADIUS, 1)})

    if hit is not None:
        hit.alive = False
        hit.respawn_at = t + RESPAWN_S
        hit.scoped = False
        victim_streak = hit.streak
        hit.streak = 0
        b.streak += 1
        scores[b.name] += 1
        m.events.append({
            "t": t, "type": "kill", "player": b.name, "victim": hit.name,
            "weapon": "sniper", "distance": round(math.hypot(hit.x - b.x, hit.y - b.y), 1),
            "victim_streak": victim_streak, "scores": dict(scores),
        })
        feed.append({"t": t, "killer": b.name, "victim": hit.name})
