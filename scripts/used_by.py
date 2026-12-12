"""Read each action's "Used by" count from GitHub's dependents page.

ecosyste.ms only counts the public repositories it has indexed, which leaves
some actions far too low (one showed 2 users where GitHub shows hundreds).
GitHub's dependency graph is the better number, but it has no API: it is on
the page https://github.com/<owner>/<repo>/network/dependents.

Reads the actions in data/raw/*.json and writes data/used_by.json:

    {"owner/repo": {"count": 1234, "package": "owner/repo"}, ...}

An action whose page can't be read gets {"count": null, "error": "..."}, and
build_data.py falls back to the ecosyste.ms number for it. Pages are fetched
one at a time, with a pause between them, and are cached in data/used_by.json,
so a run that stops can continue where it left off.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "used_by.json"
DEBUG = ROOT / "data" / "used_by_debug"
USER_AGENT = "Mozilla/5.0 (compatible; actions-catalog/0.1)"

COUNT = re.compile(r"([\d,]+)\s+Repositor(?:y|ies)\b")
PACKAGE_LINK = re.compile(
    r'<a[^>]+href="(/[^"]+/network/dependents\?[^"]*package_id=[^"]+)"[^>]*>(.*?)</a>', re.S
)


def get(url: str) -> str | None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            if error.code in (429, 403, 500, 502, 503, 504):
                wait = int(error.headers.get("Retry-After") or 0) or 30 * (attempt + 1)
                print(f"  {error.code} on {url}; waiting {wait}s")
                time.sleep(wait)
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as error:
            print(f"  {error} on {url}; retrying")
            time.sleep(15 * (attempt + 1))
    raise RuntimeError(f"giving up on {url}")


def plain(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def repositories(page: str) -> int | None:
    match = COUNT.search(plain(page))
    return int(match.group(1).replace(",", "")) if match else None


def packages(page: str) -> dict[str, str]:
    """The package menu: package name -> its dependents URL."""
    found = {}
    for href, inner in PACKAGE_LINK.findall(page):
        name = plain(inner)
        if name and "/" in name and " " not in name:
            found.setdefault(name.lower(), "https://github.com" + html.unescape(href))
    return found


def used_by(name: str) -> dict:
    owner_repo = "/".join(name.split("/")[:2])
    page = get(f"https://github.com/{owner_repo}/network/dependents")
    if page is None:
        return {"count": None, "error": "no dependents page"}
    menu = packages(page)
    wanted = name.lower()
    # A repository can publish several packages (an action per folder, an npm
    # package...). Count the one named like the action.
    if len(menu) > 1 and wanted in menu:
        page = get(menu[wanted]) or page
    elif len(name.split("/")) > 2:
        return {"count": None, "error": "action folder not in the package menu"}
    count = repositories(page)
    if count is None:
        DEBUG.mkdir(parents=True, exist_ok=True)
        (DEBUG / (owner_repo.replace("/", "__") + ".html")).write_text(page)
        return {"count": None, "error": "no count on the page"}
    return {"count": count, "package": name if wanted in menu else owner_repo}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pause", type=float, default=1.0, help="seconds between requests")
    parser.add_argument("--limit", type=int, default=0, help="only this many actions (for testing)")
    args = parser.parse_args()

    names, seen = [], set()
    for path in sorted(RAW.glob("*.json")):
        for item in json.loads(path.read_text()):
            if item["name"].lower() not in seen:
                seen.add(item["name"].lower())
                names.append(item["name"])
    if args.limit:
        names = names[: args.limit]

    results = json.loads(OUT.read_text()) if OUT.exists() else {}
    started = time.time()
    for n, name in enumerate(names, 1):
        if name in results and results[name].get("count") is not None:
            continue
        try:
            results[name] = used_by(name)
        except Exception as error:  # keep going; build_data.py falls back to ecosyste.ms
            results[name] = {"count": None, "error": str(error)[:200]}
        if n % 50 == 0:
            OUT.write_text(json.dumps(results, indent=1, sort_keys=True))
            print(f"{n}/{len(names)} in {time.time() - started:.0f}s")
        time.sleep(args.pause)
    OUT.write_text(json.dumps(results, indent=1, sort_keys=True))
    ok = sum(r.get("count") is not None for r in results.values())
    print(f"Used by counts for {ok} of {len(results)} actions")


if __name__ == "__main__":
    main()
