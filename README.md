# GitHub Actions Catalog

Live at **[shenxianpeng.dev/github-actions-catalog](https://shenxianpeng.dev/github-actions-catalog/)**.

GitHub Actions ranked by how many repositories use them, with their runtime and
maintenance status. Updated every week.

[awesome-actions](https://github.com/sdras/awesome-actions) stopped in 2024, and
the Marketplace sorts by stars without showing whether an action is still
maintained. This catalog ranks about 1,700 actions by real use and marks the
ones that need attention:

- **Still on Node 20 or older**: GitHub
  [removed Node 20](https://github.blog/changelog/2026-09-23-node-20-is-no-longer-available-in-github-actions)
  from its runners on 2026-09-23, but hundreds of widely used actions still
  declare `node20`, `node16` or `node12` in `action.yml`.
- **Archived**: the repository is read-only and gets no more fixes.
- **Inactive**: no commit in the last year.

## How it works

| Step | File | What it does |
| --- | --- | --- |
| Fetch | [scripts/fetch.py](scripts/fetch.py) | Downloads every action used by about 100+ public repositories from the [ecosyste.ms](https://packages.ecosyste.ms/registries/github%20actions/packages) API, with its `action.yml` metadata and repository data. |
| Build | [scripts/build_data.py](scripts/build_data.py) | Sorts each action into a category and writes `history/<date>_actions.csv`. |
| Site | [website/generate.py](website/generate.py) | Writes one page per action, a page per category and the overview pages, built with [MkDocs NG](https://mkdocs-ng.org/) and [Sumi](https://sumi.mkdocs-ng.org/). |

The [update](.github/workflows/update.yml) workflow runs every Friday and the
[website](.github/workflows/website.yml) workflow publishes the result.

Usage counts come from ecosyste.ms and only cover public repositories it has
indexed, so they are lower than GitHub's own "Used by" numbers. Use them to
compare actions, not as absolute counts.

## Build locally

```sh
pip install -r website/requirements.txt
python scripts/fetch.py          # about 17 API pages, cached in data/raw/
python scripts/build_data.py
python website/generate.py && mkdocs serve -f website/mkdocs.yml
```

## Fix a category

Categories come from keywords in [catalog.yaml](catalog.yaml). To move an
action, add it under `overrides`; to drop one, add it under `ignore`. Or
[open an issue](https://github.com/shenxianpeng/github-actions-catalog/issues/new).

Not affiliated with GitHub. Content licensed under [CC BY-SA 4.0](LICENSE).
