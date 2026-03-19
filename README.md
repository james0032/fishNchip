# Fishnote

Data pipeline for extracting, consolidating, and visualizing geographic data from the **W.C. Starnes fish collection** field data sheets. Six AI models independently transcribe handwritten specimen cards; this pipeline reconciles their outputs into consensus records, geocodes missing coordinates, and serves an interactive map dashboard.

## Pipeline

```
FishNotes_Results/        extract_sites.py        consensus.py          geocode.py           dashboard.py
(6 AI transcriptions  -->  sites.json         -->  sites_consensus.tsv  -->  sites_deduce.tsv  -->  localhost:8050
 per site)                 (per-model records)     (one row per site)       (with deduced coords)   (map + charts)
```

## Requirements

- Python 3.11+
- `click` (`pip install click`) — used by `extract_sites.py` only
- Internet access for Nominatim geocoding (step 3) and map tiles (step 4)

## Quick start

```bash
# 1. Extract geographic fields from AI transcriptions
python3 extract_sites.py FishNotes_Results -o sites.json

# 2. Build consensus across models
python3 consensus.py

# 3. Geocode missing/unvalidated coordinates
python3 geocode.py

# 4. Launch interactive dashboard
python3 dashboard.py
# Opens http://localhost:8050 — Ctrl+C to stop
```

## Pipeline details

### 1. Extract (`extract_sites.py`)

Reads each `FishNotes_Results/WCS-XXXX/*.json` file and pulls out geographic fields (latitude, longitude, locality, county, state, country, drainage, date, collectors). Handles multiple coordinate formats (DMS, decimal, embedded in locality text) and auto-corrects positive longitudes for US sites.

| | |
|---|---|
| **Input** | `FishNotes_Results/` — 239 site directories, each with 6 model JSON files |
| **Output** | `sites.json` — one record per model per site (~1,434 records) |

### 2. Consensus (`consensus.py`)

Groups records by site and votes across 5 models (DeepSeek-V3.2 excluded). Coordinates use mode at 4 decimal places with median fallback. Locality uses word-level sequence alignment + majority vote. Other text fields use string-level majority vote.

| | |
|---|---|
| **Input** | `sites.json` |
| **Output** | `sites_consensus.tsv` — 239 rows, 8 columns |

### 3. Geocode (`geocode.py`)

For sites with coordinates: reverse-geocodes via Nominatim and validates against the consensus state, re-geocoding on mismatch. For sites without coordinates: forward-geocodes from locality/county/state with hierarchical fallback. All API responses cached in `geocode_cache.json`.

| | |
|---|---|
| **Input** | `sites_consensus.tsv` |
| **Output** | `sites_deduce.tsv` — 239 rows, 13 columns (adds deduced coords, geocode source/confidence, normalized state) |

Geocode source values: `original_validated`, `original_unvalidated`, `locality`, `county`, `state`, `failed`

Confidence levels: `high`, `medium`, `low`, `none`

### 4. Dashboard (`dashboard.py`)

Serves an interactive web dashboard on port 8050.

- **Map** — Leaflet with clustered markers, color-coded by geocode confidence (red = high, yellow = medium, gray = low/none)
- **Time chart** — Chart.js bar chart of samples per month with drag-to-zoom and pan
- **Site detail** — click any pin to see full record with original vs. deduced coordinates, geocode source, and an editable refinement form
- **Refinements** — form submissions saved to `refinements.json` with timestamps

| | |
|---|---|
| **Input** | `sites_deduce.tsv` |
| **Output** | `refinements.json` (user corrections) |

## Data files

| File | Format | Description |
|---|---|---|
| `sites.json` | JSON | Raw per-model extractions (~5 MB) |
| `sites_consensus.tsv` | TSV | Consensus output: site_id, latitude, longitude, locality, county, state, country, date |
| `sites_deduce.tsv` | TSV | Geocoded output: consensus columns + latitude_deduced, longitude_deduced, geocode_source, geocode_confidence, state_normalized |
| `geocode_cache.json` | JSON | Nominatim API response cache |
| `refinements.json` | JSON | User corrections from the dashboard |

## Project structure

```
202603_Fishnote/
├── extract_sites.py           # Step 1: extract from AI transcriptions
├── consensus.py               # Step 2: multi-model consensus
├── geocode.py                 # Step 3: coordinate deduction + validation
├── dashboard.py               # Step 4: interactive web dashboard
├── sites.json                 # Extracted data (per-model)
├── sites_consensus.tsv        # Consensus output
├── sites_deduce.tsv           # Geocoded output
├── geocode_cache.json         # API cache
├── refinements.json           # User refinements
├── dashboard.html             # Pre-rendered dashboard snapshot
├── FishNotes_Results/         # Input: 239 site directories
│   └── WCS-XXXX/
│       ├── gpt-4.1.json
│       ├── gpt-4.1-mini.json
│       ├── gpt-4o-mini.json
│       ├── gpt-5.json
│       ├── o1-mini.json
│       └── DeepSeek-V3.2.json
└── WCS localities databased.xlsx
```
