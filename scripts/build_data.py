"""Turn the pages fetched by fetch.py into this week's history CSV.

Reads data/raw/*.json, data/used_by.json (GitHub's "Used by" counts, from
used_by.py) and catalog.yaml, and writes
history/<date>_actions.csv: one row per action, with its category, usage,
runtime and maintenance data. The website generator reads the newest CSV.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
FIELDS = [
    "name", "title", "description", "category", "dependents", "used_by_source", "ecosystems_dependents",
    "stars", "forks",
    "runtime", "archived", "pushed_at", "release", "release_date", "first_release",
    "license", "default_branch", "scorecard", "advisories", "topics", "inputs", "required_inputs",
]


def words_match(text: str, words: list[str]) -> bool:
    """A word matches at the start of a word in text: "lint" matches "linter", not "flint".
    A word written with a trailing space must match whole: " ai " matches "ai", not "aide"."""
    return any(
        re.search(r"(?<![a-z0-9])" + re.escape(w.strip().lower()) + (r"(?![a-z0-9])" if w.endswith(" ") else ""), text)
        for w in words
    )


def categorize(item: dict, categories: list[dict], overrides: dict) -> str:
    if item["name"] in overrides:
        return overrides[item["name"]]
    repo = item.get("repo_metadata") or {}
    meta = item.get("metadata") or {}
    # Name first: "actions/setup-node" is a setup action even if its description says "cache".
    name = " " + item["name"].split("/", 1)[-1].lower().replace("_", "-") + " "
    text = " ".join(
        [
            name,
            (meta.get("name") or "").lower(),
            (item.get("description") or "").lower(),
            " ".join(repo.get("topics") or []).lower(),
        ]
    )
    text = " " + re.sub(r"\s+", " ", text) + " "
    owner = item["name"].lower()
    for c in categories:
        if any(owner == o.lower() or owner.startswith(o.lower() + "/") for o in c.get("owners", [])):
            return c["key"]
    # "git" words (push, commit, file...) appear everywhere, so they only count
    # when nothing more specific matched, first in the name, then in the text.
    specific = [c for c in categories if c["words"] and c["key"] != "git"]
    for scope in (name, text):
        for c in specific:
            if words_match(scope, c["words"]):
                return c["key"]
    for c in categories:
        if c["key"] == "git" and words_match(text, c["words"]):
            return "git"
    return categories[-1]["key"]


def main() -> None:
    config = yaml.safe_load((ROOT / "catalog.yaml").read_text(encoding="utf-8"))
    ignore = set(config.get("ignore") or [])
    items = []
    seen = set()
    used_path = ROOT / "data" / "used_by.json"
    used_by = json.loads(used_path.read_text()) if used_path.exists() else {}
    minimum = config.get("min_used_by", 0)
    for path in sorted((ROOT / "data" / "raw").glob("*.json")):
        for item in json.loads(path.read_text()):
            if not isinstance(item, dict) or "name" not in item:
                continue
            github = (used_by.get(item["name"]) or {}).get("count")
            item["_ecosystems"] = item.get("dependent_repos_count") or 0
            item["_source"] = "github" if github is not None else "ecosyste.ms"
            # GitHub's count is the better one; if it can't be read, keep ecosyste.ms's.
            item["dependent_repos_count"] = max(github or 0, item["_ecosystems"]) if github is not None else item["_ecosystems"]
            if item["dependent_repos_count"] < minimum:
                continue
            # ecosyste.ms lists some actions twice, in different letter case.
            key = item["name"].lower()
            if key in seen or item["name"] in ignore:
                continue
            seen.add(key)
            items.append(item)
    if not items:
        sys.exit("No data in data/raw; run scripts/fetch.py first")
    items.sort(key=lambda i: -i["dependent_repos_count"])

    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out = ROOT / "history" / f"{date}_actions.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        for item in items:
            repo = item.get("repo_metadata") or {}
            meta = item.get("metadata") or {}
            runs = meta.get("runs") if isinstance(meta.get("runs"), dict) else {}
            inputs = meta.get("inputs") if isinstance(meta.get("inputs"), dict) else {}
            required = [
                k for k, v in inputs.items()
                if isinstance(v, dict) and str(v.get("required", "")).lower() == "true" and "default" not in v
            ]
            score = ((repo.get("scorecard") or {}).get("data") or {}).get("score")
            writer.writerow(
                {
                    "name": item["name"],
                    "title": meta.get("name") or "",
                    "description": item.get("description") or meta.get("description") or repo.get("description") or "",
                    "category": categorize(item, config["categories"], config.get("overrides") or {}),
                    "dependents": item.get("dependent_repos_count") or 0,
                    "used_by_source": item["_source"],
                    "ecosystems_dependents": item["_ecosystems"],
                    "stars": repo.get("stargazers_count") or 0,
                    "forks": repo.get("forks_count") or 0,
                    "runtime": str(runs.get("using") or "").lower(),
                    "archived": bool(repo.get("archived")),
                    "pushed_at": repo.get("pushed_at") or "",
                    "release": item.get("latest_release_number") or "",
                    "release_date": item.get("latest_release_published_at") or "",
                    "first_release": item.get("first_release_published_at") or "",
                    "license": item.get("license_expression") or "",
                    "default_branch": repo.get("default_branch") or meta.get("default_branch") or "",
                    "scorecard": score if score is not None else "",
                    "advisories": len(item.get("advisories") or []),
                    "topics": " ".join(repo.get("topics") or []),
                    "inputs": len(inputs),
                    "required_inputs": " ".join(required),
                }
            )
    print(f"Wrote {len(items)} actions to {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
