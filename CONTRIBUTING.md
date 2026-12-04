# Contributing

Thank you for wanting to make this better. Corrections to the data matter as much as code.

## Ways to help

- **Report a wrong number, name or boundary.** Open an issue with the page link, what is shown, what it should be, and the public source that says so. A correction without a source cannot be applied.
- **Suggest a dataset.** It has to be published openly by its owner, with a licence that allows reuse. Say who publishes it, where, how often it changes and what level it goes down to (country, province, district).
- **Review Dari and Pashto text.** The interface text in both languages is a draft. Native speakers are very welcome.
- **Fix a bug or add a feature.** For anything larger than a small fix, open an issue first so the work is not wasted.

## Rules that are not open for change

- **No invented data.** Every value comes from a named dataset. If a source has no figure, the site shows none.
- **The sensitive-site rule stays.** No substations, power lines or masts, and no military, police, intelligence, prison, embassy or consulate locations. A change may only make this rule stricter. The rule is in `backend/naqsha/ingest/sensitive.py` and its tests are in `backend/tests/test_units.py`.
- **No personal data.** No names, phone numbers or addresses of private people, in data, tests or screenshots.
- **Competing figures stay side by side.** When two publishers disagree, both are shown with their source and year. The site does not pick a winner.

## Setting up

Follow "Run it on your computer" in the [README](README.md). You do not need the full data to work on most things: one or two small datasets are enough.

## Before you open a pull request

```bash
# backend (set -a; . ../.env; set +a first, so the tests find the database)
cd backend && ../.venv/bin/python -m pytest -q --ignore tests/test_api.py --ignore tests/test_assistant.py

# frontend
cd web && npx tsc --noEmit && npm test && npm run build
```

The same checks run on GitHub for every pull request, on the database image that `deploy/docker-compose.db.yml` starts (`imresamu/postgis:16-3.4`). Use that one: seven river-naming tests fail on the official `postgis/postgis:16-3.4` image, which is built on an older system, and the reason has not been traced yet. `tests/test_api.py` and `tests/test_assistant.py` read real figures, so they pass only with every dataset loaded (`python -m naqsha.cli ingest all --keep-going`, see the README). If you have that, run plain `pytest -q`; if not, say in the pull request that those two were not run.

- Add or update a test for any change in behaviour.
- Keep the change small and about one thing. No unrelated reformatting.
- A new migration is a new numbered file in `db/migrations/`. Files that have already been applied are never edited.
- Interface text goes in all three languages. If you cannot write Dari or Pashto, say so in the pull request and leave the English in place; do not machine-translate.
- For anything visual, read [docs/DESIGN.md](docs/DESIGN.md) and add a screenshot at 1440 px and 390 px wide.
- Never commit `.env`, anything under `data/`, or a database dump.

## Commit messages

`type: what changed`, for example `fix: count a school on shared grounds once`. Types: feat, fix, refactor, docs, test, chore, perf, ci.

## Licence of contributions

By contributing you agree that your work is released under the [MIT licence](LICENSE) of this repository.
