"""A small first-person shooter match, played by four scripted bots, in 3D.

The game runs at 30 ticks per second and is deterministic for a given seed.
While it runs it records:

* ``inputs``: one row per player per tick (keys, yaw, pitch, fire, jump)
* ``events``: one row per thing that happened (kill, hit, near miss, respawn...)
* ``frames``: what each player looks like each tick (position, aim, animation),
  which the three.js replay renderer reads, like a game's demo file

Nothing in here decides what a highlight is. The game only reports.

Units are meters and degrees. X is right, Z is forward, Y is up.
Yaw 0 looks along +X, yaw 90 along +Z. Pitch is positive looking up.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

TICK_RATE = 30
DT = 1.0 / TICK_RATE

ARENA_X, ARENA_Z = 48.0, 32.0          # the arena runs from -24..24 and -16..16
EYE = 1.6
HEAD_Y, HEAD_R = 1.62, 0.16
BODY = ((0.45, 0.30), (0.85, 0.32), (1.22, 0.30))   # (center y, radius) spheres
BODY_R = 0.35                                        # for movement collision

RESPAWN_S = 3.5
FIRE_COOLDOWN_S = 0.28
MAG = 10
RELOAD_S = 1.6
BODY_DMG, HEAD_DMG = 25, 100
NEAR_MISS_M = 0.45      # a shot passing this close to a head, without hitting, is a near miss
JUMP_S, JUMP_H = 0.6, 0.55
ROLL_S, ROLL_SPEED = 1.0, 6.0     # a combat roll: 1 s, moving sideways, body low
ROLL_LOW = 0.5                    # hit spheres shrink to half height while rolling

# Cover: (x0, z0, x1, z1, height). Low crates (1.2 m) can be shot over.
OBSTACLES = [
    (-3.0, -1.2, 3.0, 1.2, 2.6),        # center container
    (-17.0, -9.0, -11.0, -6.6, 2.6),     # containers
    (11.0, 6.6, 17.0, 9.0, 2.6),
    (-17.0, 7.0, -15.8, 8.2, 1.2),       # crates
    (-15.8, 7.0, -14.6, 8.2, 1.2),
    (14.6, -8.2, 15.8, -7.0, 1.2),
    (15.8, -8.2, 17.0, -7.0, 1.2),
    (-6.6, 8.4, -5.4, 9.6, 1.2),
    (5.4, -9.6, 6.6, -8.4, 1.2),
    (-1.5, -10.5, -0.5, -9.5, 3.4),      # pillars
    (0.5, 9.5, 1.5, 10.5, 3.4),
    (-22.0, -1.0, -21.0, 1.0, 1.2),
    (21.0, -1.0, 22.0, 1.0, 1.2),
    (-8.0, -14.0, -4.0, -13.0, 2.0),     # low walls
    (4.0, 13.0, 8.0, 14.0, 2.0),
]
WALL_H = 4.0

SPAWNS = [(-21, -13), (0, -14.5), (21, -13), (-21, 13), (0, 14.5), (21, 13), (-9, 0), (9, 0)]

COLORS = {"red": (235, 87, 87), "blue": (86, 156, 235), "green": (95, 200, 120), "yellow": (240, 200, 80)}
MODELS = {"red": "male", "blue": "female", "green": "male", "yellow": "female"}

ANIMS = ["Idle_Loop", "Pistol_Idle_Loop", "Jog_Fwd_Loop", "Sprint_Loop", "Pistol_Shoot",
         "Pistol_Reload", "Hit_Chest", "Hit_Head", "Death01", "Jump_Loop", "Crouch_Idle_Loop",
         "Roll"]
A = {name: i for i, name in enumerate(ANIMS)}


@dataclass(frozen=True)
class Personality:
    name: str
    speed: float          # m/s
    turn_rate: float      # deg/s
    keep_dist: float      # preferred distance to target, m
    head_aim: float       # chance to aim at the head
    aim_error: float      # deg, standard deviation
    spin_chance: float    # chance per tick to start a 360 when a target is close
    jump_shot: float = 0.0    # chance to jump before a shot, and shoot at the top
    roll: float = 0.0         # chance to combat-roll away after being hurt
    peek: float = 0.0         # chance to duck behind cover to reload or heal, then peek out
    flank: float = 0.0        # chance to circle behind a target that is busy with someone else


PERSONALITIES = {
    "red": Personality("show-off", 5.0, 620, 9, 0.2, 1.1, 0.12, jump_shot=0.12, roll=0.5, peek=0.2),
    "blue": Personality("marksman", 4.0, 380, 18, 0.3, 0.6, 0.0, roll=0.3, peek=0.9),
    "green": Personality("rusher", 6.2, 560, 5, 0.08, 1.6, 0.0, jump_shot=0.06, roll=0.6,
                         flank=0.8),
    "yellow": Personality("anchor", 3.2, 300, 20, 0.25, 0.8, 0.0, roll=0.2, peek=0.9),
}


@dataclass
class Bot:
    name: str
    p: Personality
    x: float = 0.0
    z: float = 0.0
    yaw: float = 0.0
    pitch: float = 0.0
    hp: int = 100
    alive: bool = True
    respawn_at: float = 0.0
    cooldown_until: float = 0.0
    ammo: int = MAG
    reload_until: float = 0.0
    spin_left: float = 0.0
    spin_dir: int = 1
    last_spin_t: float = -99.0
    jump_start: float = -99.0
    target: str | None = None
    react_at: float = 0.0
    aim_head: bool = False
    waypoint: tuple[float, float] | None = None
    strafe_dir: int = 1
    strafe_flip_at: float = 0.0
    streak: int = 0
    anim: int = 0
    anim_start: float = 0.0
    last_hit_t: float = -99.0
    last_hit_head: bool = False
    speed_now: float = 0.0
    roll_start: float = -99.0
    roll_dir: tuple[float, float] = (0.0, 0.0)
    want_roll: bool = False
    want_cover: bool = False
    cover: tuple[float, float] | None = None
    hide_until: float = 0.0
    threat: tuple[float, float] | None = None
    peek_until: float = 0.0
    flanking: bool = False
    yaw_vel: float = 0.0          # deg/s, so turning speeds up and slows down smoothly
    pitch_vel: float = 0.0
    off_yaw: float = 0.0          # aim error, drifting slowly instead of jumping every tick
    off_pitch: float = 0.0
    off_goal: tuple[float, float] = (0.0, 0.0)
    off_next: float = 0.0
    body_yaw: float = 0.0         # which way the body faces (differs from aim during a roll)

    def rolling(self, t: float) -> bool:
        return 0 <= t - self.roll_start < ROLL_S

    def low(self, t: float) -> float:
        """Height scale of the body: half while rolling."""
        return ROLL_LOW if self.rolling(t) else 1.0

    @property
    def y(self) -> float:
        return 0.0

    def jump_h(self, t: float) -> float:
        u = (t - self.jump_start) / JUMP_S
        return 4 * JUMP_H * u * (1 - u) if 0 <= u <= 1 else 0.0


@dataclass
class Match:
    seed: int
    duration: float
    inputs: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    frames: list[dict] = field(default_factory=list)

    def demo(self) -> dict:
        """Everything the replay renderer needs, as plain JSON."""
        return {
            "tick_rate": TICK_RATE, "duration": self.duration, "seed": self.seed,
            "arena": [ARENA_X, ARENA_Z, WALL_H], "obstacles": OBSTACLES,
            "players": [{"name": n, "color": COLORS[n], "model": MODELS[n]} for n in COLORS],
            "anims": ANIMS, "frames": self.frames,
            "kills": [{"t": e["t"], "player": e["player"], "victim": e["victim"],
                       "headshot": e["headshot"]} for e in self.events if e["type"] == "kill"],
        }


# --------------------------------------------------------------------------- geometry

def _dir(yaw: float, pitch: float) -> tuple[float, float, float]:
    cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    cp, sp = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))
    return cy * cp, sp, sy * cp


def _ray_box(o, d, box) -> float | None:
    x0, z0, x1, z1, h = box
    tmin, tmax = 0.0, math.inf
    for oo, dd, lo, hi in ((o[0], d[0], x0, x1), (o[1], d[1], 0.0, h), (o[2], d[2], z0, z1)):
        if abs(dd) < 1e-12:
            if oo < lo or oo > hi:
                return None
        else:
            a, b = (lo - oo) / dd, (hi - oo) / dd
            if a > b:
                a, b = b, a
            tmin, tmax = max(tmin, a), min(tmax, b)
            if tmin > tmax:
                return None
    return tmin


def _ray_world(o, d) -> float:
    """Distance to the first obstacle, outer wall or floor."""
    best = math.inf
    for box in OBSTACLES:
        t = _ray_box(o, d, box)
        if t is not None and t < best:
            best = t
    hx, hz = ARENA_X / 2, ARENA_Z / 2
    for oo, dd, lo, hi in ((o[0], d[0], -hx, hx), (o[2], d[2], -hz, hz)):
        if dd > 1e-12:
            best = min(best, (hi - oo) / dd)
        elif dd < -1e-12:
            best = min(best, (lo - oo) / dd)
    if d[1] < -1e-12:
        best = min(best, -o[1] / d[1])
    return best


def _ray_sphere(o, d, c, r) -> float | None:
    fx, fy, fz = o[0] - c[0], o[1] - c[1], o[2] - c[2]
    b = fx * d[0] + fy * d[1] + fz * d[2]
    cc = fx * fx + fy * fy + fz * fz - r * r
    disc = b * b - cc
    if disc < 0:
        return None
    t = -b - math.sqrt(disc)
    return t if t >= 0 else None


def _closest(o, d, c, t_max) -> float:
    """Closest distance between the ray segment [0, t_max] and a point."""
    t = max(0.0, min(t_max, (c[0] - o[0]) * d[0] + (c[1] - o[1]) * d[1] + (c[2] - o[2]) * d[2]))
    p = (o[0] + d[0] * t, o[1] + d[1] * t, o[2] + d[2] * t)
    return math.dist(p, c)


def _eye(b: Bot, t: float):
    return (b.x, EYE + b.jump_h(t), b.z)


def _head(b: Bot, t: float):
    return (b.x, HEAD_Y * b.low(t) + b.jump_h(t), b.z)


def _chest(b: Bot, t: float):
    return (b.x, 1.15 * b.low(t) + b.jump_h(t), b.z)


def _steer(b: Bot, want_yaw: float, want_pitch: float, rate: float) -> None:
    """Turn toward an angle like a hand on a mouse: speed up, then ease in.

    The target turn speed is proportional to the remaining angle (capped at the
    bot's turn rate) and the speed itself can only change so fast, so the view
    never jerks from one tick to the next.
    """
    accel = rate * 9.0
    err = _wrap(want_yaw - b.yaw)
    goal = max(-rate, min(rate, err * 11.0))
    b.yaw_vel += max(-accel * DT, min(accel * DT, goal - b.yaw_vel))
    b.yaw = (b.yaw + b.yaw_vel * DT) % 360
    perr = want_pitch - b.pitch
    pgoal = max(-rate, min(rate, perr * 11.0))
    b.pitch_vel += max(-accel * DT, min(accel * DT, pgoal - b.pitch_vel))
    b.pitch = max(-60.0, min(60.0, b.pitch + b.pitch_vel * DT))


def _drift_aim_error(b: Bot, rng, t: float) -> None:
    """Aim error that wanders smoothly: a new goal every 0.25-0.5 s, eased toward."""
    if t >= b.off_next:
        b.off_goal = (rng.gauss(0, b.p.aim_error), rng.gauss(0, b.p.aim_error * 0.5))
        b.off_next = t + rng.uniform(0.25, 0.5)
    b.off_yaw += (b.off_goal[0] - b.off_yaw) * 0.2
    b.off_pitch += (b.off_goal[1] - b.off_pitch) * 0.2


def _cover_spots() -> list[tuple[float, float]]:
    """Places to stand next to tall cover (containers, pillars, low walls)."""
    out = []
    for x0, z0, x1, z1, h in OBSTACLES:
        if h < 2.0:
            continue
        cx, cz, g = (x0 + x1) / 2, (z0 + z1) / 2, 0.75
        for px, pz in ((x0 - g, cz), (x1 + g, cz), (cx, z0 - g), (cx, z1 + g),
                       (x0 - g, z0 - g), (x1 + g, z0 - g), (x0 - g, z1 + g), (x1 + g, z1 + g)):
            if not _blocked(px, pz):
                out.append((px, pz))
    return out


def _hidden_from(spot, threat) -> bool:
    o = (threat[0], EYE, threat[1])
    c = (spot[0], HEAD_Y, spot[1])
    v = (c[0] - o[0], c[1] - o[1], c[2] - o[2])
    dist = math.sqrt(sum(x * x for x in v)) or 1e-6
    return _ray_world(o, tuple(x / dist for x in v)) < dist - 0.3


def _find_cover(b: Bot, threat) -> tuple[float, float] | None:
    best, best_d = None, 9.0
    for spot in COVER_SPOTS:
        d = math.hypot(spot[0] - b.x, spot[1] - b.z)
        if d < best_d and _hidden_from(spot, threat):
            best, best_d = spot, d
    return best


def _visible(a: Bot, b: Bot, t: float) -> bool:
    o = _eye(a, t)
    for c in (_head(b, t), _chest(b, t)):
        v = (c[0] - o[0], c[1] - o[1], c[2] - o[2])
        dist = math.sqrt(sum(x * x for x in v))
        d = tuple(x / dist for x in v)
        if _ray_world(o, d) >= dist:
            return True
    return False


def _blocked(x, z) -> bool:
    hx, hz = ARENA_X / 2 - BODY_R, ARENA_Z / 2 - BODY_R
    if abs(x) > hx or abs(z) > hz:
        return True
    for x0, z0, x1, z1, _ in OBSTACLES:
        cx, cz = min(max(x, x0), x1), min(max(z, z0), z1)
        if (x - cx) ** 2 + (z - cz) ** 2 < BODY_R ** 2:
            return True
    return False


def _wrap(deg: float) -> float:
    return (deg + 180.0) % 360.0 - 180.0


def _aim_angles(a: Bot, point, t) -> tuple[float, float]:
    o = _eye(a, t)
    dx, dy, dz = point[0] - o[0], point[1] - o[1], point[2] - o[2]
    yaw = math.degrees(math.atan2(dz, dx)) % 360
    pitch = math.degrees(math.atan2(dy, math.hypot(dx, dz)))
    return yaw, pitch


# --------------------------------------------------------------------------- simulation

def simulate(seed: int = 3, duration: float = 180.0,
             personalities: dict[str, Personality] | None = None) -> Match:
    """Play one match. ``personalities`` overrides the bots' settings (see train.py)."""
    rng = random.Random(seed)
    m = Match(seed=seed, duration=duration)
    pers = personalities or PERSONALITIES
    bots = [Bot(n, pers[n]) for n in COLORS]
    scores = {b.name: 0 for b in bots}

    spawns = SPAWNS[:]
    rng.shuffle(spawns)
    for b, (sx, sz) in zip(bots, spawns):
        b.x, b.z, b.yaw = sx, sz, rng.uniform(0, 360)
        b.body_yaw = b.yaw

    m.events.append({"t": 0.0, "type": "match_start", "players": list(COLORS)})

    for tick in range(int(duration * TICK_RATE)):
        t = round(tick * DT, 4)
        shots: list[dict] = []

        for b in bots:
            fire, jump, keys = False, False, ""

            roll = False
            if not b.alive:
                if t >= b.respawn_at:
                    _respawn(b, bots, rng, t)
                    m.events.append({"t": t, "type": "respawn", "player": b.name})
                m.inputs.append(_input_row(t, b, keys, fire, jump, roll))
                continue

            # ---- reload
            if b.ammo == 0 and b.reload_until <= t:
                b.reload_until = t + RELOAD_S
                b.ammo = MAG
                _set_anim(b, "Pistol_Reload", t)
            reloading = t < b.reload_until

            # ---- target selection, with a short reaction time on a new target
            seen = [o for o in bots if o is not b and o.alive and _visible(b, o, t)]
            target = min(seen, key=lambda o: math.hypot(o.x - b.x, o.z - b.z), default=None)
            if target is not None and target.name != b.target:
                b.target = target.name
                # coming out of cover pre-aimed: much faster reaction
                b.react_at = t + (rng.uniform(0.06, 0.12) if t < b.peek_until
                                  else rng.uniform(0.18, 0.35))
                b.aim_head = rng.random() < b.p.head_aim
                b.flanking = rng.random() < b.p.flank
            elif target is None:
                b.target = None

            if target is not None:
                b.threat = (target.x, target.z)

            # ---- duck behind cover to reload or after taking damage, then peek out
            just_reloading = reloading and t - (b.reload_until - RELOAD_S) < 1.5 * DT
            needs_cover = just_reloading or b.want_cover
            if (needs_cover and b.cover is None and b.threat is not None
                    and rng.random() < b.p.peek):
                spot = _find_cover(b, b.threat)
                if spot is not None:
                    b.cover = spot
                    b.hide_until = max(b.reload_until, t + rng.uniform(1.2, 2.0)) \
                        + rng.uniform(0.2, 0.6)
            b.want_cover = False
            if b.cover is not None and t >= b.hide_until:
                b.cover, b.peek_until = None, t + 1.5
                b.waypoint = b.threat           # step back out toward the enemy
                b.target = None                 # re-acquire with the quick peek reaction

            # ---- combat roll after getting hurt
            if b.want_roll:
                b.want_roll = False
                if (t - b.roll_start > 4.0 and b.jump_h(t) == 0 and rng.random() < b.p.roll
                        and b.threat is not None):
                    ux, uz = b.threat[0] - b.x, b.threat[1] - b.z
                    n = math.hypot(ux, uz) or 1.0
                    side = rng.choice((-1, 1))
                    b.roll_dir = (-uz / n * side, ux / n * side)
                    b.roll_start, roll = t, True
                    b.spin_left = 0.0
                    _set_anim(b, "Roll", t)

            # ---- movement
            if b.rolling(t):
                mx, mz = b.roll_dir
                speed = ROLL_SPEED
            elif b.cover is not None:
                dx, dz = b.cover[0] - b.x, b.cover[1] - b.z
                n = math.hypot(dx, dz)
                mx, mz = ((dx / n, dz / n) if n > 0.3 else (0.0, 0.0))
                speed = b.p.speed * 1.15
            else:
                mx, mz = _choose_move(b, target, rng, t)
                speed = b.p.speed * (0.6 if reloading else 1.0)
                if b.flanking and target is not None:
                    speed *= 1.15
            nx, nz = b.x + mx * speed * DT, b.z + mz * speed * DT
            moved = True
            if not _blocked(nx, nz):
                b.x, b.z = nx, nz
            elif not _blocked(nx, b.z):
                b.x = nx
            elif not _blocked(b.x, nz):
                b.z = nz
            else:
                b.waypoint, moved = None, False
            b.speed_now = speed if moved and (mx or mz) else 0.0
            keys = _keys(b, mx, mz)

            # ---- aim
            _drift_aim_error(b, rng, t)
            if b.rolling(t):
                if b.threat is not None:   # keep the eyes on the enemy while rolling
                    want_yaw, _ = _aim_angles(b, (b.threat[0], EYE, b.threat[1]), t)
                    _steer(b, want_yaw, 0.0, b.p.turn_rate)
            elif b.spin_left > 0:
                step = min(b.spin_left, 1100 * DT)
                b.yaw = (b.yaw + b.spin_dir * step) % 360
                b.yaw_vel = b.spin_dir * (150.0 if b.spin_left - step <= 0 else 1100.0)
                b.spin_left -= step
            elif target is not None and t >= b.react_at:
                dist = math.hypot(target.x - b.x, target.z - b.z)
                # the show-off likes to finish a weakened enemy with a jumping 360 headshot
                chance = b.p.spin_chance * (4 if target.hp <= 50 else 1)
                if (chance > 0 and dist < 12 and t - b.last_spin_t > 5.0
                        and not reloading and b.ammo > 0 and rng.random() < chance):
                    b.spin_left, b.spin_dir, b.last_spin_t = 360.0, rng.choice((-1, 1)), t
                    b.jump_start, jump, b.aim_head = t, True, True
                else:
                    point = _head(target, t) if b.aim_head else _chest(target, t)
                    want_yaw, want_pitch = _aim_angles(b, point, t)
                    _steer(b, want_yaw + b.off_yaw, want_pitch + b.off_pitch, b.p.turn_rate)
            elif b.cover is not None and b.threat is not None:
                # behind cover: keep the crosshair on the corner where the enemy will be
                want_yaw, _ = _aim_angles(b, (b.threat[0], EYE, b.threat[1]), t)
                _steer(b, want_yaw, 0.0, b.p.turn_rate)
            else:
                if b.speed_now > 0:
                    want = math.degrees(math.atan2(mz, mx)) % 360
                    _steer(b, want, 0.0, 180.0)
                else:
                    _steer(b, b.yaw, 0.0, 180.0)

            # ---- fire
            if target is not None and not reloading and b.spin_left <= 0 and t >= b.cooldown_until \
                    and t >= b.react_at and not b.rolling(t):
                point = _head(target, t) if b.aim_head else _chest(target, t)
                want_yaw, want_pitch = _aim_angles(b, point, t)
                on_target = abs(_wrap(want_yaw - b.yaw)) < 4.0 and abs(want_pitch - b.pitch) < 4.0
                if (on_target and b.jump_h(t) == 0 and t - b.jump_start > 1.5
                        and rng.random() < b.p.jump_shot):
                    # jump first, shoot near the top of the jump
                    b.jump_start, jump = t, True
                    b.cooldown_until = t + 0.22
                elif on_target:
                    fire = True
                    b.cooldown_until = t + FIRE_COOLDOWN_S
                    b.ammo -= 1
                    spread = 1.0 if b.speed_now < 0.5 else 2.0
                    _shoot(b, bots, b.yaw + rng.gauss(0, spread / 2),
                           b.pitch + rng.gauss(0, spread / 3), t, m, scores, shots)
                    _set_anim(b, "Pistol_Shoot", t)

            _update_anim(b, t, target is not None)
            m.inputs.append(_input_row(t, b, keys, fire, jump, roll))

        for b in bots:   # the body follows the aim, except while rolling
            want = (math.degrees(math.atan2(b.roll_dir[1], b.roll_dir[0])) % 360
                    if b.alive and b.rolling(t) else b.yaw)
            if not b.alive:
                pass
            elif abs(_wrap(want - b.body_yaw)) < 1e-6:
                b.body_yaw = want
            else:
                b.body_yaw = (b.body_yaw + max(-30.0, min(30.0, _wrap(want - b.body_yaw)))) % 360
        m.frames.append({
            "t": t,
            "p": [[round(b.x, 3), round(b.jump_h(t), 3), round(b.z, 3), round(b.yaw, 2),
                   round(b.pitch, 2), int(b.alive), b.hp, b.anim, round(b.anim_start, 4),
                   round(b.body_yaw, 2)]
                  for b in bots],
            "shots": shots,
            "scores": dict(scores),
        })

    m.events.append({"t": round(duration, 4), "type": "match_end", "scores": dict(scores)})
    return m


def _set_anim(b: Bot, name: str, t: float) -> None:
    b.anim, b.anim_start = A[name], t


def _update_anim(b: Bot, t: float, engaged: bool) -> None:
    current = ANIMS[b.anim]
    busy = {"Pistol_Shoot": 0.25, "Pistol_Reload": RELOAD_S, "Hit_Chest": 0.35, "Hit_Head": 0.35,
            "Roll": ROLL_S}
    if current in busy and t - b.anim_start < busy[current]:
        return
    if b.jump_h(t) > 0:
        want = "Jump_Loop"
    elif b.speed_now > 5.5:
        want = "Sprint_Loop"
    elif b.speed_now > 0.5:
        want = "Jog_Fwd_Loop"
    elif engaged:
        want = "Pistol_Idle_Loop"
    else:
        want = "Idle_Loop"
    if want != current:
        _set_anim(b, want, t)


def _input_row(t, b: Bot, keys: str, fire: bool, jump: bool, roll: bool = False) -> dict:
    return {"t": t, "player": b.name, "alive": b.alive, "keys": keys,
            "yaw_deg": round(b.yaw, 2), "pitch_deg": round(b.pitch, 2),
            "fire": fire, "jump": jump, "roll": roll}


def _keys(b: Bot, mx: float, mz: float) -> str:
    """Translate the world move direction into WASD relative to where the bot looks."""
    if not (mx or mz):
        return ""
    fx, fz = math.cos(math.radians(b.yaw)), math.sin(math.radians(b.yaw))
    fwd = mx * fx + mz * fz
    right = mx * -fz + mz * fx
    keys = []
    if fwd > 0.3:
        keys.append("W")
    if fwd < -0.3:
        keys.append("S")
    if right > 0.3:
        keys.append("D")
    if right < -0.3:
        keys.append("A")
    return ",".join(keys)


def _choose_move(b: Bot, target: Bot | None, rng, t) -> tuple[float, float]:
    if t >= b.strafe_flip_at:
        b.strafe_dir = rng.choice((-1, 1))
        b.strafe_flip_at = t + rng.uniform(0.7, 1.8)
    if target is None:
        if b.waypoint is None or math.hypot(b.waypoint[0] - b.x, b.waypoint[1] - b.z) < 1.0:
            b.waypoint = (rng.uniform(-21, 21), rng.uniform(-14, 14))
        dx, dz = b.waypoint[0] - b.x, b.waypoint[1] - b.z
    elif b.flanking and target.target not in (None, b.name) \
            and math.hypot(target.x - b.x, target.z - b.z) > 6.0:
        # circle round to the back of a target that is fighting someone else
        ty = math.radians(target.yaw)
        bx, bz = target.x - math.cos(ty) * 4.5, target.z - math.sin(ty) * 4.5
        bx, bz = max(-22.0, min(22.0, bx)), max(-14.5, min(14.5, bz))
        dx, dz = bx - b.x, bz - b.z
    else:
        dx, dz = target.x - b.x, target.z - b.z
        dist = math.hypot(dx, dz) or 1.0
        ux, uz = dx / dist, dz / dist
        px, pz = -uz * b.strafe_dir, ux * b.strafe_dir
        if dist > b.p.keep_dist + 3:
            dx, dz = ux + 0.4 * px, uz + 0.4 * pz
        elif dist < b.p.keep_dist - 3:
            dx, dz = -ux + 0.4 * px, -uz + 0.4 * pz
        else:
            hold = 0.0 if b.p.name == "anchor" else 1.0
            dx, dz = px * hold, pz * hold
    n = math.hypot(dx, dz)
    return (dx / n, dz / n) if n > 1e-6 else (0.0, 0.0)


def _respawn(b: Bot, bots, rng, t) -> None:
    others = [o for o in bots if o is not b and o.alive]

    def safety(s):
        return min((math.hypot(s[0] - o.x, s[1] - o.z) for o in others), default=1e9)

    b.x, b.z = rng.choice(sorted(SPAWNS, key=safety, reverse=True)[:3])
    b.yaw, b.pitch = math.degrees(math.atan2(-b.z, -b.x)) % 360, 0.0
    b.alive, b.hp, b.ammo, b.reload_until = True, 100, MAG, 0.0
    b.spin_left, b.waypoint, b.target = 0.0, None, None
    b.body_yaw, b.yaw_vel, b.pitch_vel = b.yaw, 0.0, 0.0
    b.cover, b.threat, b.flanking, b.roll_start = None, None, False, -99.0
    b.want_roll = b.want_cover = False
    b.cooldown_until = t + 0.5
    _set_anim(b, "Idle_Loop", t)


def _shoot(b: Bot, bots, yaw, pitch, t, m: Match, scores, shots) -> None:
    o = _eye(b, t)
    d = _dir(yaw, pitch)
    wall_t = _ray_world(o, d)

    hit, hit_t, head = None, wall_t, False
    for v in bots:
        if v is b or not v.alive:
            continue
        th = _ray_sphere(o, d, _head(v, t), HEAD_R)
        if th is not None and th < hit_t:
            hit, hit_t, head = v, th, True
        for cy, r in BODY:
            tb = _ray_sphere(o, d, (v.x, cy * v.low(t) + v.jump_h(t), v.z), r)
            if tb is not None and tb < hit_t:
                hit, hit_t, head = v, tb, False

    end = [round(o[i] + d[i] * min(hit_t, 80.0), 3) for i in range(3)]
    shots.append({"from": b.name, "to": end, "hit": hit.name if hit else None, "head": head})

    for v in bots:
        if v is b or v is hit or not v.alive:
            continue
        miss = _closest(o, d, _head(v, t), hit_t)
        if HEAD_R < miss <= NEAR_MISS_M:
            m.events.append({"t": t, "type": "near_miss", "player": b.name, "target": v.name,
                             "miss_m": round(miss - HEAD_R, 2)})

    if hit is None:
        return
    hit.hp -= HEAD_DMG if head else BODY_DMG
    m.events.append({"t": t, "type": "hit", "player": b.name, "target": hit.name,
                     "headshot": head, "hp_left": max(0, hit.hp)})
    if hit.hp > 0:
        if not hit.rolling(t):
            _set_anim(hit, "Hit_Head" if head else "Hit_Chest", t)
        if hit.hp <= 50:
            hit.want_roll = hit.want_cover = True
        hit.threat = (b.x, b.z)
        return

    hit.alive, hit.respawn_at, hit.hp = False, t + RESPAWN_S, 0
    _set_anim(hit, "Death01", t)
    victim_streak, hit.streak = hit.streak, 0
    b.streak += 1
    scores[b.name] += 1
    m.events.append({
        "t": t, "type": "kill", "player": b.name, "victim": hit.name, "weapon": "blaster",
        "headshot": head, "distance": round(math.dist(o, _head(hit, t)), 2),
        "victim_streak": victim_streak, "from_behind": _from_behind(b, hit),
        "scores": dict(scores),
    })


def _from_behind(killer: Bot, victim: Bot) -> bool:
    """The victim was looking more than 110 degrees away from the killer."""
    to_killer = math.degrees(math.atan2(killer.z - victim.z, killer.x - victim.x))
    return abs(_wrap(to_killer - victim.yaw)) > 110.0


COVER_SPOTS = _cover_spots()
