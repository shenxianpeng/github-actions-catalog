"""Compare two weekly CSVs: what moved, what came in, what dropped out.

    python scripts/compare.py history/OLD_actions.csv history/NEW_actions.csv > compare.md
"""

from __future__ import annotations

import csv
import sys

WATCH = ["commit-check/commit-check-action", "cpp-linter/cpp-linter-action"]


def load(path: str) -> dict[str, dict]:
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    rows.sort(key=lambda r: -int(r["dependents"] or 0))
    return {r["name"].lower(): {**r, "rank": n} for n, r in enumerate(rows, 1)}


def row(name: str, old: dict, new: dict) -> str:
    o, n = old.get(name), new.get(name)
    shown = (n or o)["name"]
    before = f"{int(o['dependents']):,} (#{o['rank']})" if o else "not listed"
    after = f"{int(n['dependents']):,} (#{n['rank']})" if n else "dropped"
    eco = f"{int(n['ecosystems_dependents']):,}" if n and n.get("ecosystems_dependents") else ""
    return f"| {shown} | {before} | {after} | {eco} |"


def main() -> None:
    old, new = load(sys.argv[1]), load(sys.argv[2])
    added = [k for k in new if k not in old]
    dropped = [k for k in old if k not in new]
    both = [k for k in new if k in old]
    moves = sorted(both, key=lambda k: new[k]["rank"] - old[k]["rank"])
    github = sum(r.get("used_by_source") == "github" for r in new.values())
    head = ["| Action | Before: used by (rank) | After | ecosyste.ms count |", "| --- | --- | --- | --- |"]
    out = [
        "# Catalog data: before and after",
        "",
        f"- Before: {len(old):,} actions. After: {len(new):,} actions.",
        f"- GitHub's \"Used by\" count read for {github:,} of them; the rest keep the ecosyste.ms count.",
        f"- {len(added):,} actions came in, {len(dropped):,} dropped out.",
        "",
        "## Watched",
        "",
        *head,
        *[row(k.lower(), old, new) for k in WATCH],
        "",
        "## Top 20 after",
        "",
        *head,
        *[row(k, old, new) for k in list(new)[:20]],
        "",
        "## Biggest climbs",
        "",
        *head,
        *[row(k, old, new) for k in moves[:15]],
        "",
        "## Biggest falls",
        "",
        *head,
        *[row(k, old, new) for k in reversed(moves[-10:])],
        "",
        "## Came in (most used first)",
        "",
        *head,
        *[row(k, old, new) for k in added[:30]],
        "",
    ]
    print("\n".join(out))


if __name__ == "__main__":
    main()
