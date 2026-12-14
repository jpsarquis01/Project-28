"""Score the blind ranking: which picker's clips did people rate higher?

Input: a text file, one line per person, as the form's "Copy my answers" gives it:
    R28 A4 B3 C5 D2 E4 F1 G3 H2 I4 J5 fav E
(or ratings saved by the form, as JSON lines: {"ratings": {"A": 4, ...}, "best": "E"}).

    python runs/ranking/score.py answers.txt
"""
import json
import sys
from pathlib import Path

KEY = json.loads((Path(__file__).parent / "blind_key.json").read_text())


def parse(line: str):
    line = line.strip()
    if not line:
        return None
    if line.startswith("{"):
        d = json.loads(line)
        return {k: int(v) for k, v in d["ratings"].items()}, d.get("best", "")
    parts = line.split()
    stars = {p[0]: int(p[1:]) for p in parts[1:] if len(p) == 2 and p[0] in KEY and p[1].isdigit()}
    best = parts[parts.index("fav") + 1] if "fav" in parts else ""
    return stars, best


def main(path: str) -> None:
    people = [x for x in map(parse, Path(path).read_text().splitlines()) if x]
    sums = {"ours": [], "simple": []}
    favs = {"ours": 0, "simple": 0}
    for stars, best in people:
        for letter, n in stars.items():
            if n:
                sums[KEY[letter].split("_")[0]].append(n)
        if best in KEY:
            favs[KEY[best].split("_")[0]] += 1
    print(f"{len(people)} people")
    for m in ("ours", "simple"):
        v = sums[m]
        print(f"{m:7s} average {sum(v) / max(1, len(v)):.2f} stars over {len(v)} ratings, favourite of {favs[m]}")
    print("per clip:")
    for letter, clip in sorted(KEY.items(), key=lambda kv: kv[1]):
        v = [s[letter] for s, _ in people if s.get(letter)]
        print(f"  {clip:10s} (clip {letter}) {sum(v) / max(1, len(v)):.2f}")


if __name__ == "__main__":
    main(sys.argv[1])
