"""Fetch GitHub Actions and their usage from ecosyste.ms.

Writes data/raw/page-NNN.json, one file per API page, sorted by the number of
repositories that use each action. Stops when an action has fewer than
--min-dependents users, or after --max-pages pages. The actions listed under
`include` in catalog.yaml are fetched one by one into data/raw/include.json,
however few users ecosyste.ms counts for them.

ecosyste.ms refuses the default User-Agent of most HTTP clients, so this sends
a generic one of its own. It is anonymous: 5,000 requests an hour.
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

API = "https://packages.ecosyste.ms/api/v1/registries/github%20actions/packages"
USER_AGENT = "actions-catalog/0.1"
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"


def get(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return json.load(response)
        except Exception as error:  # network hiccups, 5xx, rate limit
            wait = 10 * (attempt + 1)
            print(f"  {error}; retrying in {wait}s")
            time.sleep(wait)
    raise SystemExit(f"Giving up on {url}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--min-dependents", type=int, default=100)
    parser.add_argument("--max-pages", type=int, default=60)
    args = parser.parse_args()
    RAW.mkdir(parents=True, exist_ok=True)
    for page in range(1, args.max_pages + 1):
        path = RAW / f"page-{page:03}.json"
        if path.exists():
            items = json.loads(path.read_text())
        else:
            items = get(f"{API}?sort=dependent_repos_count&order=desc&per_page=100&page={page}")
            path.write_text(json.dumps(items))
        last = items[-1]["dependent_repos_count"] if items else 0
        print(f"page {page}: {len(items)} actions, last used by {last}")
        if not items or last < args.min_dependents:
            break

    config = yaml.safe_load((ROOT / "catalog.yaml").read_text(encoding="utf-8"))
    extra = []
    for name in config.get("include") or []:
        extra.append(get(f"{API}/{urllib.parse.quote(name, safe='')}"))
        print(f"include {name}: used by {extra[-1].get('dependent_repos_count')}")
    (RAW / "include.json").write_text(json.dumps(extra))


if __name__ == "__main__":
    main()
