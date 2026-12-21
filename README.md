# NSBI open SRI dataset – analysis

Simple Python project (managed with [uv](https://docs.astral.sh/uv/)) to analyse the dataset of Smart Readiness
Indicator (SRI) assessments compiled by the NSBI smart building mapping group, for the SRI overview paper.

## Structure

```
data/raw_data_NSBI_smart_building_mapping_web_app.xlsx   full original database of the web app (raw data)
data/NSBI_SRI_open_dataset.xlsx                          clean dataset used for the analysis
tools/download_raw_data.py                               downloads the raw database from the web app's public GitHub
tools/convert_raw_data_to_sri_dataset.py                 transforms the raw database into the clean dataset
main.py                                                  analysis script (sections 0–7, see below)
tests/                                                   pytest tests (see Tests)
.pre-commit-config.yaml                                  checks run before each commit (see Pre-commit checks)
.github/workflows/ci.yml                                 GitHub Actions: same checks + tests on each push and pull request
outputs/                                                 generated HTML pages (not versioned)
```

## Data flow

```
GitHub: HichamJohra/NSBI_smart_building_mapping_web_app/data/smart_buildings_dataset.xlsx
   │  tools/download_raw_data.py
   ▼
data/raw_data_NSBI_smart_building_mapping_web_app.xlsx   (all buildings, all ~100 parameters, sources, …)
   │  tools/convert_raw_data_to_sri_dataset.py
   ▼
data/NSBI_SRI_open_dataset.xlsx                          (buildings fit for analysis, parameters of interest + location status/comment)
   │  main.py
   ▼
outputs/*.html                                           (summary, data table, map)
```

1. **Raw data** – the full database of the
   [NSBI Smart Building Mapping web app](https://github.com/HichamJohra/NSBI_smart_building_mapping_web_app)
   is public on GitHub (`data/smart_buildings_dataset.xlsx`). `tools/download_raw_data.py` downloads the latest version
   (branch `main` by default, or another branch/tag given as argument) and saves it as
   `data/raw_data_NSBI_smart_building_mapping_web_app.xlsx`. The raw file is never edited by hand.
2. **Clean dataset** – `tools/convert_raw_data_to_sri_dataset.py` removes the buildings not fit for the analysis, keeps only
   the parameters used in the paper and adds two location columns, then writes `data/NSBI_SRI_open_dataset.xlsx` with the
   sheets `buildings`, `data_dictionary` and `readme`. The removed buildings and the reason are printed in the console.
3. **Analysis** – `main.py` reads the clean dataset only and analyses all its buildings.

### Exclusion rules

Set at the top of `tools/convert_raw_data_to_sri_dataset.py` (SETTINGS block, no config file):

| Setting | Default | Removes |
|---|---|---|
| `EXCLUDE_WITHOUT_TOTAL_SRI` | `True` | buildings without a published total SRI score |
| `EXCLUDE_DESIGN_STAGE` | `True` | design-stage assessments (`assessed_state` starting with "Design") |
| `EUROPE_ONLY` + `NON_EUROPEAN_COUNTRIES` | `True`, `{"United States"}` | buildings outside Europe |
| `EXCLUDE_BUILDING_IDS` | `{}` | manual exclusions, `{"building_id": "reason"}` |

With the current database: 463 buildings → 443 kept, 20 excluded (17 design stage, 2 without total score, 1 outside Europe).
Re-run the conversion after changing a rule.

## Setup and run

```bash
uv sync                                          # creates .venv and installs pandas, openpyxl, plotly
uv run python tools/download_raw_data.py         # 1. get the latest raw database from GitHub
uv run python tools/convert_raw_data_to_sri_dataset.py   # 2. build the clean dataset
uv run main.py                                   # 3. run the analysis and open the HTML pages
uv run main.py --no-browser                      #    same without opening the browser
```

Steps 1–2 are only needed when the web-app database has changed. In PyCharm: *Settings → Python Interpreter → Add → uv*
(or select `.venv` after `uv sync`), then run `main.py`.

## Tests

```bash
uv sync                      # installs pytest (dev group)
uv run pytest                # all tests
uv run pytest -k conversion  # a subset
uv run pytest --cov          # with coverage report (lines not run by the tests)
```

| File | What it tests |
|---|---|
| `tests/conftest.py` | shared fixtures: synthetic raw database (valid buildings + one building per exclusion rule), clean workbook built by the conversion, temporary output folder |
| `tests/test_conversion.py` | exclusion rules (each rule, rule order, switching rules off, manual list), location rules, column order, data dictionary, readme sheet, console list of excluded buildings, errors on missing columns or unknown location precision, reproducibility |
| `tests/test_analysis.py` | `main.py` sub-functions: loading, SRI class boundaries and monotonicity, every validity check triggered on purpose, allowed negative scores, statistics, group table, HTML pages (cards, no exclusion text), end-to-end run with and without browser |
| `tests/test_download.py` | download script with a fake network response (URL, branch, rejection of non-Excel content, existing file kept) |
| `tests/test_real_dataset.py` | real files in `data/` (skipped if missing): no validity errors, exclusion rules respected, classes consistent, no e-mail or phone numbers, every location precision has a rule, clean dataset up to date with the raw database |

If `test_clean_dataset_is_up_to_date_with_the_raw_database` fails, re-run the conversion script.

### Pre-commit checks

`.pre-commit-config.yaml` runs these checks before each `git commit`:

| Hook | Purpose |
|---|---|
| pre-commit-hooks | whitespace, end of file, mixed line endings, YAML/TOML/Python syntax, leftover `breakpoint()`, merge-conflict markers, file-name case clashes, private keys, files > 5 MB, no direct commit on `main` |
| Ruff | lint (with auto-fix) and formatting |
| uv-lock | `uv.lock` in step with `pyproject.toml` |
| mypy | static type check of the type hints (settings in `pyproject.toml`) |
| pytest | full test suite (when Python, Excel or TOML files change) |

```bash
uv sync                               # installs pre-commit, Ruff, mypy, pytest and pytest-cov (dev group)
uv run pre-commit install             # once per clone: activates the git hook
uv run pre-commit run --all-files     # run every check by hand
```

If a hook fixes files (Ruff, whitespace), the commit stops: check the changes, `git add` them and commit again.

### GitHub Actions (CI)

`.github/workflows/ci.yml` runs on every push to `main`/`dev` and on every pull request:
the pre-commit checks on all files (Ubuntu), and the test suite with coverage report on Python 3.11–3.13 (Ubuntu) and 3.12 (Windows).
Results are shown in the *Actions* tab of the GitHub repository and on each pull request.

## Script sections (`main.py`)

0. Settings – paths, minimum group size for interpretation (n ≥ 10); exclusion rules are in the conversion script
1. Import dataset
2. Check validity – required columns, unique IDs, score ranges, class consistency, coordinates, location documentation, …
3. Statistics summary – scores, key functionalities, classes, groups, location and validation status,
   missing information
4. Verbose print in the terminal
5. HTML summary page → `outputs/01_dataset_summary.html`
6. HTML data table (sortable, filterable) → `outputs/02_data_table.html`
7. HTML map → `outputs/03_map.html` (needs an internet connection for the map tiles and plotly.js)

## Clean dataset

The clean dataset contains only the buildings fit for the analysis and the parameters of the web-app database used in the paper (identity and location,
building characteristics, total SRI and class, key functionality, impact and domain scores, Smart by Powerhouse level,
method, reference and validation status), plus two location columns:

| Column | Meaning |
|---|---|
| `location_status` | `exact`, `estimated (missing information)` or `estimated (anonymisation)` |
| `location_comment` | how the map position was obtained (geocoded address, campus, city centre, random position within region/country, shifted for privacy, …) |

Values are extracted from public sources and are still being validated: always check `validation_status`,
`location_status` and `notes`.
