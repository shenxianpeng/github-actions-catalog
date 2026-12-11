"""Generate the catalog website's Markdown pages.

Reads the newest ``history/*_actions.csv`` (written every week by
``scripts/build_data.py``) and ``catalog.yaml`` (for the categories), and writes
into ``website/docs/``, next to the files from ``website/static/``:

- ``actions/<owner>/<repo>.md``: one page per action, with a usage snippet;
- ``categories/<key>.md``: one table per category;
- ``all.md``: every action in one table, with filters (``static/js/catalog.js``);
- ``badge/<owner>/<repo>.svg`` and ``.json``: rank badges for READMEs;
- ``old-node.md`` and ``archived.md``: widely used actions that need attention;
- the home page.

Run it before ``mkdocs build``:

    python website/generate.py && mkdocs build -f website/mkdocs.yml
"""

from __future__ import annotations

import csv
import html
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DOCS = Path(__file__).resolve().parent / "docs"
STATIC = Path(__file__).resolve().parent / "static"
REPO = "https://github.com/shenxianpeng/github-actions-catalog"
SITE_URL = "https://shenxianpeng.dev/github-actions-catalog/"
BADGE_LABEL = "Actions Catalog"
BADGE_COLOR = "0f766e"
NODE20_URL = "https://github.blog/changelog/2026-09-23-node-20-is-no-longer-available-in-github-actions"
METADATA_URL = "https://docs.github.com/en/actions/reference/workflows-and-actions/metadata-syntax"
ECOSYSTEMS_URL = "https://packages.ecosyste.ms/registries/github%20actions/packages"
INACTIVE_DAYS = 365
MAX_ALTERNATIVES = 5
MAX_REQUIRED_INPUTS = 6
SHORT_DESCRIPTION = 110

RUNTIMES = {
    "node24": "Node 24",
    "old-node": "Old Node",
    "docker": "Docker",
    "composite": "Composite",
    "": "Unknown",
}


def as_date(value: str) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value[:19]).replace(tzinfo=timezone.utc)


def short_number(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}".removesuffix(".0") + "M"
    if n >= 10_000:
        return f"{n / 1000:.0f}k"
    if n >= 1000:
        return f"{n / 1000:.1f}".removesuffix(".0") + "k"
    return str(n)


def text(value: str) -> str:
    """Keep descriptions from injecting HTML or Markdown into the page."""
    value = html.escape(" ".join(value.split()), quote=False)
    return re.sub(r"([\\`*_\[\]<>])", r"\\\1", value)


def cell(value: str) -> str:
    return value.replace("|", "\\|")


def shorten(value: str, limit: int = SHORT_DESCRIPTION) -> str:
    if len(value) <= limit:
        return value
    return value[: limit - 1].rsplit(" ", 1)[0].rstrip(",.;:\\") + "…"


def runtime_kind(runtime: str, old_node: list[str]) -> str:
    if runtime in old_node:
        return "old-node"
    if runtime.startswith("node"):
        return "node24"
    if runtime in ("docker", "composite"):
        return runtime
    return ""


def load():
    config = yaml.safe_load((ROOT / "catalog.yaml").read_text(encoding="utf-8"))
    categories = {c["key"]: c for c in config["categories"]}
    old_node = config["old_node"]
    csv_path = sorted((ROOT / "history").glob("*_actions.csv"))[-1]
    data_date = csv_path.name.split("_")[0]
    now = datetime.now(timezone.utc)
    actions = []
    with csv_path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            pushed = as_date(row["pushed_at"])
            a = {
                "name": row["name"],
                "title": text(row["title"]),
                "description": text(row["description"]),
                "category": row["category"] if row["category"] in categories else list(categories)[-1],
                "dependents": int(row["dependents"] or 0),
                "stars": int(row["stars"] or 0),
                "forks": int(row["forks"] or 0),
                "runtime": row["runtime"],
                "kind": runtime_kind(row["runtime"], old_node),
                "archived": row["archived"] == "True",
                "pushed": pushed,
                "active": bool(pushed) and (now - pushed).days <= INACTIVE_DAYS,
                "release": row["release"],
                "release_date": as_date(row["release_date"]),
                "license": row["license"],
                "branch": row["default_branch"] or "main",
                "scorecard": row["scorecard"],
                "advisories": int(row["advisories"] or 0),
                "required": row["required_inputs"].split(),
                "url": "https://github.com/" + "/".join(row["name"].split("/")[:2]),
            }
            path = row["name"].split("/", 2)
            if len(path) == 3:
                a["url"] += f"/tree/{a['branch']}/{path[2]}"
            a["slug"] = re.sub(r"[^a-z0-9/._-]", "-", row["name"].lower())
            a["ok"] = not a["archived"] and a["active"] and a["kind"] != "old-node"
            actions.append(a)
    actions.sort(key=lambda a: (-a["dependents"], -a["stars"], a["name"].lower()))
    return categories, actions, data_date


# Verdana advances at 11px, as shields.io measures badges. Characters not listed
# count as 7px; textLength in the SVG keeps the drawing exact anyway.
# Same drawing as mkdocs-catalog's badges.
_WIDTHS = {
    **dict.fromkeys("ijl|.,:;'!", 3.1), **dict.fromkeys("frt()[]", 4.4), " ": 3.9, "-": 5.0,
    **dict.fromkeys("abcdeghknopqsuvxyz", 6.6), "m": 10.7, "w": 9.0,
    **dict.fromkeys("0123456789", 7.0), "#": 9.0, "&": 7.9, "·": 4.0,
    **dict.fromkeys("ABCDEFGHKNOPRSUVXYZ", 7.8), "I": 4.6, "J": 5.0, "L": 6.1, "M": 9.3, "Q": 8.7, "T": 6.8, "W": 10.9,
}


def _text_width(value: str) -> float:
    return sum(_WIDTHS.get(ch, 7.0) for ch in value)


def badge_svg(label: str, message: str, color: str = "#" + BADGE_COLOR) -> str:
    """A flat shields-style badge."""
    lw, mw = round(_text_width(label)) + 12, round(_text_width(message)) + 12
    width = lw + mw
    label_e, message_e = html.escape(label), html.escape(message)

    def run(x: float, value: str, text_width: int) -> str:
        return (
            f'<text x="{x * 10:.0f}" y="150" fill="#010101" fill-opacity=".3" transform="scale(.1)" '
            f'textLength="{text_width * 10}">{value}</text>'
            f'<text x="{x * 10:.0f}" y="140" transform="scale(.1)" fill="#fff" textLength="{text_width * 10}">{value}</text>'
        )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="20" role="img" '
        f'aria-label="{label_e}: {message_e}"><title>{label_e}: {message_e}</title>'
        '<linearGradient id="s" x2="0" y2="100%"><stop offset="0" stop-color="#bbb" stop-opacity=".1"/>'
        '<stop offset="1" stop-opacity=".1"/></linearGradient>'
        f'<clipPath id="r"><rect width="{width}" height="20" rx="3" fill="#fff"/></clipPath>'
        f'<g clip-path="url(#r)"><rect width="{lw}" height="20" fill="#555"/>'
        f'<rect x="{lw}" width="{mw}" height="20" fill="{color}"/>'
        f'<rect width="{width}" height="20" fill="url(#s)"/></g>'
        '<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" '
        'text-rendering="geometricPrecision" font-size="110">'
        f"{run(lw / 2, label_e, lw - 12)}{run(lw + mw / 2, message_e, mw - 12)}</g></svg>\n"
    )


def badge_message(a: dict, categories: dict) -> str:
    c = categories[a["category"]]
    return f"#{a['category_rank']} in {c.get('short', c['title'])}"


def badge_section(a: dict, categories: dict, up: str) -> list[str]:
    image = f"{SITE_URL}badge/{a['slug']}.svg"
    page = f"{SITE_URL}actions/{a['slug']}/"
    alt = f"{BADGE_LABEL} {badge_message(a, categories)}"
    return [
        "## Badge",
        "",
        f"Show where {a['name']} ranks in the catalog. The badge updates every week.",
        "",
        f'<p class="catalog-badge"><img src="{up}badge/{a["slug"]}.svg" alt="{html.escape(alt)}"></p>',
        "",
        "Markdown:",
        "",
        "```markdown",
        f"[![{alt}]({image})]({page})",
        "```",
        "",
        "HTML:",
        "",
        "```html",
        f'<a href="{page}"><img src="{image}" alt="{html.escape(alt)}"></a>',
        "```",
        "",
    ]


def write_badges(actions: list[dict], categories: dict) -> None:
    for a in actions:
        message = badge_message(a, categories)
        write(f"badge/{a['slug']}.svg", badge_svg(BADGE_LABEL, message))
        write(
            f"badge/{a['slug']}.json",
            json.dumps({"schemaVersion": 1, "label": BADGE_LABEL, "message": message, "color": BADGE_COLOR}) + "\n",
        )


def ref(a: dict) -> str:
    """The ref to put after @: the major version of the latest release, or the default branch."""
    match = re.match(r"^(v?\d+)(\.\d+)*$", a["release"])
    if match:
        return match.group(1)
    return a["release"] or a["branch"]


def status_badges(a: dict) -> list[str]:
    badges = []
    if a["archived"]:
        badges.append("**Archived**{.badge .danger}")
    if a["kind"] == "old-node":
        badges.append(f"**Declares {a['runtime']}**{{.badge .warning}}")
    elif a["kind"]:
        badges.append(f"**{RUNTIMES[a['kind']]}**{{.badge .accent}}")
    if a["pushed"] and not a["active"] and not a["archived"]:
        badges.append("**Inactive**{.badge .warning}")
    if a["ok"]:
        badges.append("**Maintained**{.badge .tip}")
    return badges


def action_page(a: dict, categories: dict, alternatives: list[dict], data_date: str, depth: int) -> str:
    up = "../" * depth
    category = categories[a["category"]]["title"]
    description = a["description"] or "A GitHub Action."
    page = [
        "---",
        "description: " + yaml.safe_dump(html.unescape(shorten(description, 160)), default_style='"', width=1000).strip(),
        "---",
        "",
        f"# {a['name']}",
        "",
        description,
        "",
        " ".join(status_badges(a)),
        "",
        '<div class="lb-facts">'
        f'<div><b>#{a["rank"]}</b><span>of {a["total"]:,} actions</span></div>'
        f'<div><b>#{a["category_rank"]}</b><span>in <a href="{up}categories/{a["category"]}/">{html.escape(category)}</a></span></div>'
        f'<div><b>{short_number(a["dependents"])}</b><span>repositories use it</span></div>'
        + (f'<div><b>{short_number(a["stars"])}</b><span>GitHub stars</span></div>' if a["stars"] else "")
        + "</div>",
        "",
    ]
    if a["archived"]:
        page += [
            "> [!WARNING]",
            "> The repository is archived: its owner no longer accepts changes, so bugs and security issues stay unfixed. "
            f"See the [alternatives](#alternatives) below.",
            "",
        ]
    if a["kind"] == "old-node":
        page += [
            "> [!WARNING]",
            f"> Its `action.yml` still declares `using: {a['runtime']}`. GitHub [removed Node 20]({NODE20_URL}) "
            "from its runners on 2026-09-23, so the action now runs on Node 24, a version its author never declared. "
            "Check that it still works, or pick a maintained alternative.",
            "",
        ]
    elif a["pushed"] and not a["active"] and not a["archived"]:
        page += [
            "> [!NOTE]",
            f"> No commits since {a['pushed']:%Y-%m-%d}. Check that it still fits your workflow.",
            "",
        ]

    snippet = [f"- uses: {a['name']}@{ref(a)}"]
    if a["required"]:
        snippet.append("  with:")
        snippet += [f"    {name}: ..." for name in a["required"][:MAX_REQUIRED_INPUTS]]
    page += [
        "## Usage",
        "",
        "```yaml",
        *snippet,
        "```",
        "",
        f"For a stable workflow, pin the full commit SHA of a release instead of `@{ref(a)}`. "
        f"See the [README]({a['url']}#readme) for every input.",
        "",
    ]

    facts = [("Used by", f"{a['dependents']:,} public repositories")]
    if a["stars"]:
        facts.append(("GitHub stars", f"{a['stars']:,}"))
    runtime = f"`{a['runtime']}`" if a["runtime"] else "unknown"
    if a["kind"] == "old-node":
        runtime += " (Node 20 and older were removed from GitHub's runners)"
    facts.append(("Runtime", runtime))
    if a["release"]:
        when = f" ({a['release_date']:%Y-%m-%d})" if a["release_date"] else ""
        facts.append(("Latest release", f"{text(a['release'])}{when}"))
    if a["pushed"]:
        facts.append(("Last commit", f"{a['pushed']:%Y-%m-%d}"))
    if a["scorecard"]:
        facts.append(("OpenSSF Scorecard", f"{float(a['scorecard']):.1f} / 10"))
    if a["advisories"]:
        facts.append(("Security advisories", str(a["advisories"])))
    if a["license"]:
        facts.append(("License", text(a["license"])))
    facts.append(("Links", f"[:brand-github: GitHub]({a['url']})"))
    page += ["## Action data", "", "| | |", "| --- | --- |"]
    page += [f"| {label} | {cell(value)} |" for label, value in facts]
    page += [
        "{.catalog-facts}",
        "",
        f"Data from {data_date}, refreshed every week. Usage counts public repositories whose workflows "
        f"use the action, from [ecosyste.ms]({ECOSYSTEMS_URL}); GitHub's own numbers are higher.",
        "",
    ]

    page += badge_section(a, categories, up)

    if alternatives:
        page += [
            "## Alternatives",
            "",
            f"The most used maintained actions in {category}:",
            "",
            "| Action | Description | Used by |",
            "| --- | --- | --- |",
        ]
        page += [
            f"| [{cell(b['name'])}]({up}actions/{b['slug']}.md) | {cell(shorten(b['description']))} | {short_number(b['dependents'])} |"
            for b in alternatives
        ]
        page += ["{.compact}", ""]

    page += [
        "---",
        "",
        f"Something wrong, or in the wrong category? [Open an issue]({REPO}/issues/new) "
        f"or edit [catalog.yaml]({REPO}/blob/main/catalog.yaml).",
        "",
    ]
    return "\n".join(page)


def status_cell(a: dict) -> str:
    parts = []
    if a["archived"]:
        parts.append("archived")
    if a["kind"] == "old-node":
        parts.append(a["runtime"])
    if a["pushed"] and not a["active"] and not a["archived"]:
        parts.append("inactive")
    return ", ".join(parts) if parts else "✓"


def summary_table(items: list[dict], prefix: str) -> list[str]:
    rows = ["| # | Action | Description | Used by | Stars | Runtime | Last commit | Status |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    top = items[0]["dependents"] if items else 1
    for n, a in enumerate(items, 1):
        last = f"{a['pushed']:%Y-%m-%d}" if a["pushed"] else ""
        if a["pushed"] and not a["active"]:
            last = f"*{last}*"
        rows.append(
            f"| {n} | [{cell(a['name'])}]({prefix}actions/{a['slug']}.md) | {cell(shorten(a['description']))} "
            f"| {short_number(a['dependents'])}{usage_bar(a['dependents'], top)} | {short_number(a['stars']) if a['stars'] else ''} "
            f"| {a['runtime']} | {last} | {status_cell(a)} |"
        )
    return rows + ["{.compact .wide .catalog-summary .lb-ranked}"]


def all_table(actions: list[dict], categories: dict) -> list[str]:
    options = "".join(f'<option value="{k}">{html.escape(c["title"])}</option>' for k, c in categories.items())
    runtimes = "".join(f'<option value="{k}">{v}</option>' for k, v in RUNTIMES.items() if k)
    controls = (
        '<div class="catalog-filters" hidden>'
        '<input type="search" name="q" placeholder="Filter by name or description" aria-label="Filter by name or description">'
        f'<select name="category" aria-label="Category"><option value="">All categories</option>{options}</select>'
        f'<select name="runtime" aria-label="Runtime"><option value="">All runtimes</option>{runtimes}</select>'
        '<label><input type="checkbox" name="ok"> Maintained only</label>'
        '<span class="catalog-count" aria-live="polite"></span>'
        "</div>"
    )
    head = (
        "<thead><tr>"
        '<th data-sort="number">#</th><th data-sort="text">Action</th><th data-sort="text">Category</th>'
        '<th data-sort="number">Used by</th><th data-sort="number">Stars</th>'
        '<th data-sort="text">Runtime</th><th data-sort="number">Last commit</th><th data-sort="text">Status</th>'
        "</tr></thead>"
    )
    rows = []
    for index, a in enumerate(actions):
        name = html.escape(a["name"])
        description = shorten(a["description"]).replace("\\", "")
        last = a["pushed"]
        title = html.escape(categories[a["category"]]["title"])
        rows.append(
            f'<tr data-rank="{index}" data-category="{a["category"]}" data-runtime="{a["kind"]}" data-ok="{int(a["ok"])}">'
            f'<td class="catalog-rank" data-value="{-index}">{index + 1}</td>'
            f'<td data-value="{name.lower()}"><a href="../actions/{a["slug"]}/">{name}</a>'
            + (f"<br><small>{description}</small>" if description else "")
            + "</td>"
            f'<td data-value="{title}"><a href="../categories/{a["category"]}/">{title}</a></td>'
            f'<td data-value="{a["dependents"]}">{short_number(a["dependents"])}</td>'
            f'<td data-value="{a["stars"]}">{short_number(a["stars"]) if a["stars"] else ""}</td>'
            f'<td{" class=catalog-warn" if a["kind"] == "old-node" else ""}>{a["runtime"]}</td>'
            f'<td data-value="{int(last.timestamp()) if last else 0}"'
            + ("" if a["active"] or not last else ' class="catalog-inactive"')
            + f'>{f"{last:%Y-%m-%d}" if last else ""}</td>'
            f'<td{"" if a["ok"] else " class=catalog-warn"}>{status_cell(a)}</td>'
            "</tr>"
        )
    table = (
        '<div class="sumi-table sumi-table--compact sumi-table--wide catalog-all">'
        f"<table>{head}<tbody>{''.join(rows)}</tbody></table></div>"
    )
    return [controls, "", table]


def usage_bar(value: int, top: int) -> str:
    """A small bar after a usage number, relative to the first row of its table."""
    return f' <span class="lb-bar" style="--w: {100 * value / max(top, 1):.0f}%"></span>'


def avatar_url(name: str) -> str:
    return f"https://avatars.githubusercontent.com/{name.split('/')[0]}?size=96"


def status_of(a: dict) -> tuple[str, str]:
    """The status dot of a ranking row: its colour and its words."""
    if a["archived"]:
        return "bad", "Archived"
    if a["kind"] == "old-node":
        return "warn", f"On {a['runtime']}"
    if a["pushed"] and not a["active"]:
        return "warn", "Inactive"
    return "ok", "Maintained"


def home_row(rank: int, a: dict, categories: dict, top: int) -> dict:
    owner, _, repo = a["name"].partition("/")
    status, status_text = status_of(a)
    return {
        "rank": rank,
        "owner": owner,
        "repo": repo,
        "link": f"actions/{a['slug']}.md",
        "avatar": avatar_url(a["name"]),
        "text": html.unescape(shorten(a["description"]).replace("\\", "")),
        "value": short_number(a["dependents"]),
        "bar": round(100 * a["dependents"] / top, 1),
        "category": categories[a["category"]]["title"],
        "category_link": f"categories/{a['category']}.md",
        "status": status,
        "status_text": status_text,
    }


def write(name: str, content: str) -> None:
    path = DOCS / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def main() -> None:
    categories, actions, data_date = load()
    if DOCS.exists():
        shutil.rmtree(DOCS)
    shutil.copytree(STATIC, DOCS)

    for n, a in enumerate(actions, 1):
        a["rank"], a["total"] = n, len(actions)
    by_category = {key: [a for a in actions if a["category"] == key] for key in categories}
    for items in by_category.values():
        for n, a in enumerate(items, 1):
            a["category_rank"] = n
    write_badges(actions, categories)
    for a in actions:
        depth = a["slug"].count("/") + 1
        alternatives = [b for b in by_category[a["category"]] if b is not a and b["ok"]][:MAX_ALTERNATIVES]
        write(f"actions/{a['slug']}.md", action_page(a, categories, alternatives, data_date, depth))

    total = len(actions)
    old = [a for a in actions if a["kind"] == "old-node"]
    archived = [a for a in actions if a["archived"]]
    ok = [a for a in actions if a["ok"]]

    for key, c in categories.items():
        items = by_category[key]
        if not items:
            continue
        maintained = sum(a["ok"] for a in items)
        write(
            f"categories/{key}.md",
            "\n".join(
                [
                    "---",
                    f"description: {len(items)} GitHub Actions for {c['title'].lower()}, ranked by how many repositories use them.",
                    "---",
                    "",
                    f"# {c['title']}",
                    "",
                    f"{len(items)} actions, most used first. {maintained} of them are maintained: not archived, "
                    f"a commit in the last year, and not on a retired Node runtime.",
                    "",
                    *summary_table(items, "../"),
                    "",
                    f"Data from {data_date}. Dates in *italics* are more than a year old. "
                    "[Filter all actions](../all.md) by runtime or status.",
                    "",
                ]
            ),
        )

    write(
        "all.md",
        "\n".join(
            [
                "---",
                f"description: All {total:,} GitHub Actions in the catalog in one table, with usage, runtime and status.",
                "layout: wide",
                "---",
                "",
                "# All actions",
                "",
                f"{total:,} actions, most used first. Click a column to sort it. Data from {data_date}.",
                "",
                *all_table(actions, categories),
                "",
            ]
        ),
    )

    users = sum(a["dependents"] for a in old)
    old_rows = [
        f"| {n} | [{cell(a['name'])}](actions/{a['slug']}.md) | {short_number(a['dependents'])}{usage_bar(a['dependents'], old[0]['dependents'])} | `{a['runtime']}` "
        f"| {a['pushed'].strftime('%Y-%m-%d') if a['pushed'] else ''} "
        f"| {'archived' if a['archived'] else ''} |"
        for n, a in enumerate(old, 1)
    ]
    write(
        "old-node.md",
        "\n".join(
            [
                "---",
                f"description: {len(old):,} widely used GitHub Actions still declare Node 20 or older, after GitHub removed Node 20 from its runners.",
                "---",
                "",
                "# Still on Node 20 or older",
                "",
                f"GitHub [removed Node 20]({NODE20_URL}) from its runners on 2026-09-23. JavaScript actions now run "
                "on Node 24, whatever their `action.yml` says. These "
                f"{len(old)} actions still declare `node20`, `node16` or `node12` in `runs.using`. Together they are "
                f"used by {users:,} public repositories.",
                "",
                "Most of them keep working, but nobody has checked them on Node 24, and many have not had a commit in years. "
                "If one of them breaks your workflow, its page lists maintained alternatives.",
                "",
                "| # | Action | Used by | Declares | Last commit | |",
                "| --- | --- | --- | --- | --- | --- |",
                *old_rows,
                "{.compact .lb-ranked}",
                "",
                f"The runtime comes from the `action.yml` on the default branch ([metadata syntax]({METADATA_URL})). "
                "A repository that pins an old tag may run older code than this.",
                "",
            ]
        ),
    )

    arch_rows = [
        f"| {n} | [{cell(a['name'])}](actions/{a['slug']}.md) | {categories[a['category']]['title']} "
        f"| {short_number(a['dependents'])}{usage_bar(a['dependents'], archived[0]['dependents'])} "
        f"| {a['pushed']:%Y-%m-%d} |"
        if a["pushed"]
        else f"| {n} | [{cell(a['name'])}](actions/{a['slug']}.md) | {categories[a['category']]['title']} | {short_number(a['dependents'])} | |"
        for n, a in enumerate(archived, 1)
    ]
    write(
        "archived.md",
        "\n".join(
            [
                "---",
                f"description: {len(archived)} GitHub Actions whose repositories are archived but still used by thousands of projects.",
                "---",
                "",
                "# Archived, still in use",
                "",
                f"The repositories of these {len(archived)} actions are archived: read-only, with no more fixes. "
                f"Together they are still used by {sum(a['dependents'] for a in archived):,} public repositories.",
                "",
                "| # | Action | Category | Used by | Last commit |",
                "| --- | --- | --- | --- | --- |",
                *arch_rows,
                "{.compact .lb-ranked}",
                "",
            ]
        ),
    )

    top = actions[:12]
    worst = [a for a in old if not a["archived"]][:5]
    used = {key: sum(a["dependents"] for a in items) for key, items in by_category.items()}
    biggest = max(used.values())
    front_matter = {
        "template": "home.html",
        "title": "GitHub Actions Catalog",
        "description": f"{total} GitHub Actions ranked by how many repositories use them, "
        "with runtime and maintenance status. Updated every week.",
        "home": {
            "eyebrow": f"Updated weekly · data from {data_date}",
            "title": "The GitHub Actions",
            "accent": "the world actually runs.",
            "text": f"{total:,} actions ranked by how many public repositories use them, not by stars. Each one is "
            "checked every week for an archived repository, inactivity and a Node runtime GitHub has already removed.",
            "search": f"Search {total:,} actions…",
            "stats": [
                {"value": f"{total:,}", "label": "actions ranked", "link": "all.md"},
                {"value": short_number(sum(a["dependents"] for a in actions)), "label": "workflow uses counted"},
                {"value": f"{len(old):,}", "label": "still on Node 20 or older", "tone": "warn", "link": "old-node.md"},
                {"value": f"{len(archived):,}", "label": "archived, still in use", "tone": "bad", "link": "archived.md"},
            ],
            "board": {
                "title": "Most used this week",
                "text": "Public repositories whose workflows use the action.",
                "unit": "repos use it",
                "link": "all.md",
                "more": f"See all {total:,} actions",
                "items": [home_row(n, a, categories, top[0]["dependents"]) for n, a in enumerate(top, 1)],
            },
            "categories": {
                "title": "Browse by category",
                "text": f"{sum(1 for items in by_category.values() if items)} categories, the bar shows how much each one is used.",
                "items": [
                    {
                        "title": c["title"],
                        "link": f"categories/{key}.md",
                        "count": len(by_category[key]),
                        "noun": "actions",
                        "bar": round(100 * used[key] / biggest, 1),
                    }
                    for key, c in sorted(categories.items(), key=lambda kc: -used[kc[0]])
                    if by_category[key]
                ],
            },
            "alert": {
                "value": f"{len(old):,}",
                "title": "Still on Node 20",
                "text": f"actions still declare a Node runtime that GitHub [removed]({NODE20_URL}) from its runners on "
                f"2026-09-23. {sum(a['dependents'] for a in old):,} repositories use them. The most used ones:",
                "link": "old-node.md",
                "more": "All actions on old Node",
                "items": [
                    {
                        "name": a["name"],
                        "link": f"actions/{a['slug']}.md",
                        "avatar": avatar_url(a["name"]),
                        "tag": a["runtime"],
                        "value": short_number(a["dependents"]),
                    }
                    for a in worst
                ],
            },
            "notes": {
                "title": "How the catalog works",
                "items": [
                    {
                        "title": "Ranked by real use",
                        "text": "How many public repositories use each action in their workflows, from "
                        f"[ecosyste.ms]({ECOSYSTEMS_URL}). Actions used by fewer than about 100 are left out.",
                    },
                    {
                        "title": "Checked for upkeep",
                        "text": "Maintained means: the repository is not archived, had a commit in the last year, "
                        "and its `action.yml` declares a Node runtime GitHub still runs.",
                    },
                    {
                        "title": "Fix a category",
                        "text": f"Categories come from keywords. Pin an action to the right one in "
                        f"[catalog.yaml]({REPO}/blob/main/catalog.yaml), or [open an issue]({REPO}/issues/new).",
                    },
                ],
            },
        },
    }
    body = [
        "GitHub Actions ranked by how many repositories use them, with their runtime and maintenance status. "
        "Browse by [category](#categories), see [every action](all.md), or the ones "
        "[still on Node 20](old-node.md).",
        "",
        "Not affiliated with GitHub.",
        "",
    ]
    write("index.md", "---\n" + yaml.safe_dump(front_matter, sort_keys=False, allow_unicode=True) + "---\n\n" + "\n".join(body))
    print(f"Wrote {total} action pages from {data_date}: {len(ok)} maintained, {len(old)} on old Node, {len(archived)} archived.")


if __name__ == "__main__":
    main()
