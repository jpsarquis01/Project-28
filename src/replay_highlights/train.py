"""Train the bots to play more exciting matches.

No neural network: this is an evolution strategy (keep the best, mutate, repeat).
Each generation makes a few mutated copies of the current bot settings, plays a
match with each on fresh seeds, scores how good the highlights from that match
are, and keeps the winner. Only the bots' settings change; the highlight picker
and its points stay fixed, so the comparison with the simple rule stays fair.

What "exciting" means here (the fitness):

* the sum of our top-5 clip scores (more and bigger moments),
* +3 for every different player in those 5 clips (not one bot hogging the reel),
* +1 per lead change, up to 12 (a real race, not a runaway),
* -1 per point the final scores spread beyond 6 (no blowouts).

Each bot keeps its personality: every number may only move within +-40% of the
hand-made value and inside sane limits, so RED stays the show-off and YELLOW the
anchor. Only RED is allowed to spin.
"""

from __future__ import annotations

import json
import random
from dataclasses import asdict, replace
from pathlib import Path

from .detect import detect
from .fps import COLORS, PERSONALITIES, Personality, simulate
from .select import our_method

FIELDS = ["speed", "turn_rate", "keep_dist", "head_aim", "aim_error", "spin_chance"]
LIMITS = {
    "speed": (2.5, 7.5), "turn_rate": (220, 950), "keep_dist": (4, 24),
    "head_aim": (0.05, 0.45), "aim_error": (0.45, 2.2), "spin_chance": (0.0, 0.12),
}
SWING = 0.4          # each number stays within +-40% of the hand-made value
TRAINED_FILE = Path(__file__).with_name("trained_bots.json")


def bounds(name: str, field: str) -> tuple[float, float]:
    base = getattr(PERSONALITIES[name], field)
    lo, hi = LIMITS[field]
    if field == "spin_chance":
        return (0.0, 0.0) if name != "red" else (lo, hi)
    return max(lo, base * (1 - SWING)), min(hi, base * (1 + SWING))


def mutate(pers: dict[str, Personality], rng: random.Random, strength: float) -> dict:
    out = {}
    for name, p in pers.items():
        changes = {}
        for f in FIELDS:
            lo, hi = bounds(name, f)
            if hi <= lo:
                continue
            if rng.random() < 0.5:
                v = getattr(p, f) + rng.gauss(0, strength * (hi - lo))
                changes[f] = round(min(hi, max(lo, v)), 3)
        out[name] = replace(p, **changes)
    return out


def match_report(seed: int, pers: dict, duration: float = 180.0) -> dict:
    m = simulate(seed, duration, pers)
    moments = detect(m.inputs, m.events)
    picks, _ = our_method(moments, duration, 5)
    kills = [e for e in m.events if e["type"] == "kill"]
    leader, changes = None, 0
    for e in kills:
        s = e["scores"]
        best = max(s.values())
        top = [p for p, v in s.items() if v == best]
        if len(top) == 1 and top[0] != leader:
            if leader is not None:
                changes += 1
            leader = top[0]
    final = sorted(kills[-1]["scores"].values(), reverse=True) if kills else [0, 0, 0, 0]
    tags = {}
    for mo in moments:
        for t in mo.tags:
            tags[t] = tags.get(t, 0) + 1
    return {
        "seed": seed,
        "top5": round(sum(p.score for p in picks), 2),
        "players": len({p.player for p in picks}),
        "lead_changes": changes,
        "spread": final[0] - final[-1],
        "kills": len(kills),
        "tags": tags,
    }


def fitness(r: dict) -> float:
    return (r["top5"] + 3 * r["players"] + min(r["lead_changes"], 12)
            - max(0, r["spread"] - 6))


def evaluate(pers: dict, seeds: list[int]) -> tuple[float, list[dict]]:
    reports = [match_report(s, pers) for s in seeds]
    return sum(fitness(r) for r in reports) / len(reports), reports


def train(generations: int = 20, children: int = 6, seeds_per_eval: int = 8,
          rng_seed: int = 0, log=print) -> dict:
    rng = random.Random(rng_seed)
    best = dict(PERSONALITIES)
    history, matches = [], 0
    for g in range(generations):
        seeds = [1000 + g * seeds_per_eval + i for i in range(seeds_per_eval)]  # fresh every time
        best_fit, _ = evaluate(best, seeds)
        matches += len(seeds)
        strength = 0.25 * (1 - g / generations) + 0.05   # big steps first, small ones later
        winner, winner_fit = best, best_fit
        for _ in range(children):
            child = mutate(best, rng, strength)
            f, _ = evaluate(child, seeds)
            matches += len(seeds)
            if f > winner_fit:
                winner, winner_fit = child, f
        best = winner
        history.append({"generation": g + 1, "matches": matches,
                        "parent": round(best_fit, 2), "best": round(winner_fit, 2)})
        log(f"gen {g + 1:2d}  matches {matches:3d}  parent {best_fit:6.2f}  best {winner_fit:6.2f}")
    return {"personalities": {n: asdict(p) for n, p in best.items()},
            "history": history, "matches_played": matches}


def test(pers: dict, seeds: list[int]) -> dict:
    """Score bot settings on seeds the training never saw."""
    f, reports = evaluate(pers, seeds)
    avg = lambda k: round(sum(r[k] for r in reports) / len(reports), 2)  # noqa: E731
    tags = {}
    for r in reports:
        for t, c in r["tags"].items():
            tags[t] = tags.get(t, 0) + c
    return {"fitness": round(f, 2), "top5": avg("top5"), "players": avg("players"),
            "lead_changes": avg("lead_changes"), "spread": avg("spread"),
            "kills": avg("kills"),
            "per_match": {t: round(c / len(reports), 2) for t, c in sorted(tags.items())}}


def load_trained() -> dict[str, Personality] | None:
    if not TRAINED_FILE.exists():
        return None
    data = json.loads(TRAINED_FILE.read_text(encoding="utf-8"))["personalities"]
    return {n: Personality(**data[n]) for n in COLORS}


def run(out: Path, generations: int, children: int, test_seeds: range,
        seeds_per_eval: int = 8) -> Path:
    result = train(generations, children, seeds_per_eval)
    trained = {n: Personality(**d) for n, d in result["personalities"].items()}
    result["test_seeds"] = [test_seeds.start, test_seeds.stop - 1]
    result["test"] = {"original": test(dict(PERSONALITIES), list(test_seeds)),
                      "trained": test(trained, list(test_seeds))}
    # only keep the new settings if they beat the hand-made ones on unseen matches
    result["kept"] = result["test"]["trained"]["fitness"] > result["test"]["original"]["fitness"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "training.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    if result["kept"]:
        TRAINED_FILE.write_text(json.dumps({"personalities": result["personalities"]}, indent=2),
                                encoding="utf-8")
    return out / "training.json"
