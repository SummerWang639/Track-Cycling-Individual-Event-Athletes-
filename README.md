# Data S1: athlete-level data and analysis scripts

Supplement to: "Age at Medal and Duration of Top-8 Performance Among Track Cycling
Individual-Event Athletes: A Retrospective Cohort Study".

## Layout
- `data/` input data
  - `events_top8.csv`: places 1-8 of individual events, World Championships 2021-2025 and Olympic Games 2012-2024 (extracted from Wikipedia event pages; Wikidata identifiers and birth years).
  - `events_coverage.csv`: which ranks and which result table were obtained for each event-year.
  - `medallists_clean_2012_2026.csv`: medal tables, World Championships 2012-2026 and Olympic Games 2012-2024.
  - `manual_birth_years.csv`: birth years collected manually (Table S4).
  - `old_worlds_elite.csv`: NOT included (see below).
- `scripts/` analysis code, run in this order by `scripts/run_all.sh`:
  `v4_build.py` (identity resolution, cohort), `v4_analysis.py` (Kaplan-Meier, Cox, RMST, Tables 2-4), `v4_age.py` (age at medal, age-scale models), `v4_robust.py` (matching sensitivity, Table 5), `v4_stress.py` (worst-case merge, age-noise simulation), `v4_figs.py` (Figures 1-4).
  `validate2.py` (medal-table validation; run from this folder: `python scripts/validate2.py`), `fetch_events.py` and `fetch_worlds.py` (page retrieval, for documentation; they need network access).
- `results/` output folder, written by the scripts (empty here).

## The 2010-2020 World Championship results (not included)
These come from the public dataset "UCI race results 2010-2020" (Korf J. Mendeley Data, V2, 2023, DOI 10.17632/mkzht8948x.2, licence CC BY 4.0). `v4_build.py` and `validate2.py` read it from `data/old_worlds_elite.csv`.
To reproduce the full analysis, download the dataset, keep the columns `discipline`, `year`, `rank`, `fullname`, `gender`, `age`, save it as `data/old_worlds_elite.csv` and run `bash scripts/run_all.sh`.

## Software and seeds
Python 3.13.18, pandas 2.3.3, NumPy 2.5.3, SciPy 1.18.1, lifelines 0.30.3, matplotlib 3.11.2 (Pillow for figure thumbnails). Seeds: 20261104 (span analyses), 7 (age analyses, worst-case merge), 0-7 (random deletion), random_state 1 (80-row audit sample).

## Notes
- Names and birth years are from public sources (Wikipedia, Wikidata, CyclingArchives and others); see Tables S3 and S4. Wikipedia text is licensed CC BY-SA 4.0, Wikidata CC0.
- Event-years with fewer than eight places are listed in Table S1 (men's sprint 2011 and 2012).
