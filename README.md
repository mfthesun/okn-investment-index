# okn-investment-index

[![Checks](https://github.com/mfthesun/okn-investment-index/actions/workflows/check.yml/badge.svg)](https://github.com/mfthesun/okn-investment-index/actions/workflows/check.yml)
[![OSA-improved](https://img.shields.io/badge/improved%20by-OSA-yellow)](https://github.com/aimclub/OSA)

## Table of Contents

- [Overview](#overview)
- [Core Features](#core-features)
- [Installation](#installation)
- [Getting Started](#getting-started)
- [Testing](#testing)
- [Examples](#examples)
- [Documentation](#documentation)
- [Contributing](#contributing)
- [License](#license)
- [Citation](#citation)

## Overview

`okn-investment-index` is a Python research and analytics repository for the ITMO University master's study (НИР 2, НИР 3, and master's thesis / ВКР). It reproduces calculations of the integral investment attractiveness index (ИИП ОКН) for cultural heritage objects requiring conservation works, while preserving the original НИР 2 baseline (`nir2_legacy`) unchanged.

The repository combines reproducible command-line calculation pipelines, open-data calibration tables for Saint Petersburg, offline OSM walkability routing, automated verification tests, and a local-only web application (`app.py`) for interactive scenario comparison. Previously (during НИР 2) this repository was named `nir2-okn-investment-index`.

## Core Features

- **Preserved НИР 2 baseline and dataset diagnostics:** Computes pilot CAPEX, payback periods, aggregate ИИП ОКН scores, cost sensitivity, and KGIOP registry applicability statistics.
- **НИР 3 conservation scope and 2026 lending rules:** Separates physical wear from eligibility for DOM.RF preferential lending (PP RF No. 175 of 21.02.2026; Ministry of Culture Decision No. 24-67441-01986-Р of 24.08.2026, rev. 16.11.2026) and evaluates 0–6 confirmed criteria, 2 criteria with interagency list inclusion, and critical 7–9 criteria.
- **Eight adaptation scenarios:** Evaluates private museum, contemporary art gallery, boutique hotel (2★+, 6% loan), headquarters, restaurant house, creative cluster, private school/campus, and wellness retreat (6% loan), checking area corridors, land-use keywords, and the 31.12.2030 deadline.
- **SPb restoration cost calibration and offline OSM walkability:** Separates full 2023–2026 restoration projects indexed to late-2026 prices from partial facade contracts and 2026 lot acquisition prices; computes shortest walking routes to transit nodes with Dijkstra over Overpass API data and caches results in `data/reference/walkability.json`.
- **Exact rank stability and local web stand:** Computes exact Kendall `τ-b` with proper tie handling (verified against `scipy.stats.kendalltau`) and provides a local-only web app on `127.0.0.1` with provenance snapshots.

## Installation

**Requirements:** Python `>= 3.10`.

1. Open the repository root:

```sh
cd okn-investment-index
```

2. Create and activate a virtual environment:

```sh
python3 -m venv .venv
source .venv/bin/activate
```

3. Install dependencies:

```sh
pip install -r requirements.txt
```

Optional extras for browser checks or map rendering are listed in `requirements-dev.txt`, `requirements-map.txt`, and `pyproject.toml`.

## Getting Started

1. **Reproduce the НИР 2 pilot baseline** (tables 10–12):

```bash
python run_pilot.py
```

Outputs: `results/table10_finance.csv`, `results/table11_scores.csv`, `results/table12_sensitivity.csv`.

2. **Reproduce the KGIOP dataset diagnostics** (reads `data/raw/dataset.xlsx` if passed):

```bash
python run_stats.py data/raw/dataset.xlsx
```

Outputs: `results/stats_applicability.csv`, `results/stats_regimes.csv`, `results/stats_completeness.csv`, `results/stats_summary.json`.

3. **Run the НИР 3 pipeline** (8 adaptation scenarios, criteria threshold check, OSM vs manual walkability comparison, procurement calibration, and human-readable object cards):

```bash
python run_nir3.py
```

Outputs: `results/nir3_scenarios_matrix.csv`, `results/nir3_criteria_threshold.csv`, `results/nir3_walkability_comparison.csv`, `results/nir3_procurement_calibration.csv`, `results/nir3_human_cards.json`.

4. **Refresh the offline OSM walkability cache** (optional, requires internet access to Overpass API):

```bash
python scripts/calc_walkability.py
```

Updates `data/reference/walkability.json` using standard library Python only.

5. **Replay frozen example scenarios:**

```bash
python scripts/replay.py examples/scenario_a.json
python scripts/replay.py examples/scenario_b.json
```

6. **Launch the local comparison web app** (binds to `127.0.0.1` only):

```bash
python app.py
```

Saved interactive runs are stored under `results/runs/`.

7. **Interactive GitHub Pages showcase (НИР 3 prototype):**

A self-contained static prototype of the scenario-based ИИП ОКН tab (`docs/index.html`, deployable via `.github/workflows/pages.yml` to `https://mfthesun.github.io/okn-investment-index/`) demonstrates all 4 pilot objects, 8 adaptation scenarios, portal field-gap comparison, the 173-object SPb Leaflet map with OSM walking routes, restoration cost calibration (`n = 12`), the 108-case sensitivity stress test, and the `Urbanomy` cross-check. Regenerate and validate its anonymized data bundle with:

```bash
python scripts/build_pages.py
python scripts/build_pages.py --check
```

## Testing

Run the full test suite with:

```bash
python -m unittest discover -s tests -v
```

Test modules:

- `tests/test_scenarios.py` — 14 baseline tests covering normalization boundaries, coordinates, filters, isolation, provenance export, report baseline, sensitivity, ties, and zero-income handling.
- `tests/test_nir3.py` — 5 НИР 3 tests covering exact Kendall `τ-b` with base and joint ties, DOM.RF 0/1/2/3/critical eligibility thresholds, multi-owner MKD exclusion, threshold jump strictly at 2 criteria with list inclusion, and the 8 adaptation scenarios with loan limits.

## Examples

Runnable scripts live in the repository root (`run_pilot.py`, `run_stats.py`, `run_nir3.py`, `app.py`) and in `scripts/calc_walkability.py`. Precomputed reproducible exports and weight-perturbation stability outputs live in `examples/` (`baseline.{json,csv}`, `scenario_a.{json,csv}`, `scenario_b.{json,csv}`, `stability.json`) and are regenerated with `python scripts/build_examples.py`.

## Documentation

Methodology notes, data dictionary, and verification records are available in [./docs](./docs).

## Contributing

- [Report Issues](./.github/ISSUE_TEMPLATE/BUG_ISSUE.md)
- [Feature Requests](./.github/ISSUE_TEMPLATE/FEATURE_ISSUE.md)
- [Contributing Guidelines](./.github/CONTRIBUTING.md)

## License

This project is licensed under the MIT License. See [LICENSE](./LICENSE) for details.

## Citation

### APA format

```text
Denis Yakovlev (2026). okn-investment-index repository [Computer software]. https://github.com/mfthesun/okn-investment-index
```

### BibTeX format

```bibtex
@misc{okn-investment-index,
  author = {Denis Yakovlev},
  title = {okn-investment-index repository},
  year = {2026},
  url = {https://github.com/mfthesun/okn-investment-index}
}
```
