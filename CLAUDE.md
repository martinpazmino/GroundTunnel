# GroundTunnel — project memory

## Goal
GroundTunnel is the tunnelling app of the **Ground Family** (docs/01): it ingests and cleans the TBM data of a whole
drive (sensor data, ring build and survey, shift logs, face mapping), joins everything by **Zeit, Ring and Station**
along the Trassenachse in one CRS, and hands a per-ring dataset with ground-truth labels to Ground ML.
Repository `github.com/martinpazmino/GroundTunnel`, license **AGPL-3.0-or-later** (GT1). The Baugrundmodell comes from
**GroundModel** (`github.com/martinpazmino/GroundModel`, formerly GroundTwin/CAD_Extract) as a ground-package.
The Bachelorarbeit covers Ground Tunnel + Ground ML (GroundTwin as outlook).

## Read before changing
- `docs/01_ground_family.md`: the five apps, what GroundTunnel owns and does not, keys, roadmap E0–E5.
- `docs/03_data_dictionary.md`: the Data Dictionary `dictionary/ground-dict.json` (schema
  `dictionary/ground-dict.schema.json`, check `groundtunnel/woerterbuch.py`): keys, coordinates, units per
  dimension, Themen (input sections), Größen (predefined variables), change and version rules (§5).
- `docs/04_ground_package.md`: manifest `ground-package.json` (`schemas/ground-package-0.1.schema.json`,
  `groundtunnel/paket.py`): fields, checks, dictionary versions, handoff `?pkg=`.
- `docs/02_inputs_by_thema.md`: inputs by Thema (reading, proposal, units, marks, profiles, page and API).
- `docs/06_project_section_and_model.md`: Projekt und TBM, Längsschnitt (table and vectorised PDF), axis and ring
  positions, straightened IFC 4.3 model, P00.
- `docs/07_ring_table_and_windows.md`: Ringtabelle, boreholes, face-area weighting, borehole windows (thesis D3–D4).
- `docs/05_decisions.md`: decisions GT1–GT54.
- `docs/08_example_drive.md`: the Beispielvortrieb, the main example of the whole family (`groundtunnel/beispiel.py`, `beispiel/groundmodel/`, `werkzeuge/beispiel_kette.py`).

## Working rules
- **Rules are checks** (`tests/test_hausregeln.py`): no project data in the repository (GT7), nothing swallowed
  silently, env vars `GROUNDTUNNEL_*`/`PORT`, no network outside `netz.py` (GT10), no secrets or model ids, docs with
  frontmatter + `Up:` and no dead links. A correction becomes a check, not prose. Each check also proves it fires.
- **Data Dictionary**: a name leads to one Größe within a Thema; ambiguous names (X, Y, Druck) are not aliases; ids are
  never renamed silently; raise the version as in docs/03 §5; docs/03 lists every Größe (test). Units only through the
  dictionary's factors; an unknown unit is marked, never guessed (GT6).
- A doubtful value is **marked**, never deleted or hidden (GT9). Labels come from observations (shift logs, face
  mapping), never from the sensor values they are compared with. A false label is worse than a missing one.
- General rules, never exceptions per file or contractor.
- Project data (TBM exports, shift logs, face mappings, results) **never** in the repository; tests build synthetic
  data at run time.
- **Documentation in English** keeping the German technical terms (`docs/glossary.md`); linked notes (frontmatter,
  Up/Related); **code, comments and UI texts in German**.
- `main` was initialised directly (empty repository); every later change goes by branch and pull request; merge only
  when the user asks.

## Commands
- `python -m groundtunnel woerterbuch [--thema <id>]`, `python -m groundtunnel paket-pruefen <folder|manifest>`,
  `python -m groundtunnel vorschlag <thema> <file>`, `python -m groundtunnel server [--port 8600 --arbeit <folder>]`,
  `python -m groundtunnel export --ziel <folder>` (ifc/, frag/, json/, csv/, parquet/; `.frag` via `werkzeuge/frag`,
  once `npm ci` there), `python -m groundtunnel paket-ml --ziel <folder>` (package for GroundML, GT24, docs/04 §5;
  `groundtunnel/paket_ml.py`, route `GET /api/paket/ground-ml`, tests `tests/test_paket_ml.py`; shift logs only
  with time, ring, station and activity, GT26); *Weiter in GroundML*
  (GT25; also the GroundML button of the header after an Auswertung, GT43): `POST /api/paket/ground-ml/weitergeben` → `/paket/<token>/…` one hour, no password, CORS → GroundML `?pkg=`
  (`GROUNDTUNNEL_GROUNDML`, default :8700).
- Inputs by Thema (docs/02, GT11): `einlesen.py` (file → raw table), `werte.py` (values), `zuordnung.py` (proposal,
  never applied by itself), `normalisieren.py` (units of the dictionary, marks in `_pruefung`), `arbeitsplatz.py`
  (workspace `GROUNDTUNNEL_ARBEIT`, Zuordnungsprofile, Baugrundmodell ZIP), `server.py` + `web/` (page, API). Every
  `/api` route is listed in docs/02 §7 (`test_jede_route_steht_in_docs_02`).
- Projekt and analysis (docs/06, 07): `projekt.py` (form), `laengsschnitt.py` (layer cake, face-area weighting),
  `laengsschnitt_pdf.py` (PyMuPDF: calibration, candidates, proposals), `laengsschnitt_flaechen.py` (colour areas as a
  raster of classes colour + CAD layer with legend names, labelled boreholes with station uncertainty, GT18–GT20), `lageplan.py`
  (Lageplan PDF: station series, axis followed along the drawn line, borehole symbols → station and offset, GT21), `achse.py` (axis, ring positions,
  projection), `bohrungen.py`, `sondierungen.py` (CPT/DPH values at the face, context in rings and windows, GT22),
  `auswertung.py` (ring table, windows), `modell.py` (closed meshes, IFC 4.3, preview),
  `ablauf.py` (workspace: PDF takeover, `auswerten`), `p00.py` + `demo.py` (synthetic drive; `python -m groundtunnel
  demo --arbeit <dir> --rechnen`). Main example: `python -m groundtunnel server --beispiel` (GT27, docs/08). Web: `web/app.js` (five steps in the header like GroundModel, Themen of the step
  in the side panel, family switch, `?pkg=` handoff), `web/ansichten.js` (Projekt, PDF, Auswertung, 3D-Modell),
  `web/karten.js` and `web/karten.css` (explanations from `dictionary/ground-cards.json`, `karten.py`, GT54; same files in GroundML),
  `web/stil.css` (the dark colours of the Ground Family), three.js vendored in `web/vendor/` (no CDN, GT10).
- Ground Model package (GT23, docs/04 §4, 02 §9): `?pkg=<manifest>` → the page fetches the files →
  `POST /api/baugrundmodell/dateien` → `ablauf.paket_themen_uebernehmen` (tables as inputs without mapping,
  `ungeprueft` marks, coordinates only in the project's EPSG, a newer package of the project replaces the older;
  `crs` null without coordinates). `GROUNDTUNNEL_GROUNDMODEL` = address of GroundModel (default :8500). Tests
  `tests/test_paket_familie.py`, synthetic package `p00.groundmodel_paket()`.
- The thesis (Bachelorarbeit) documents are the user's (Google Drive `BA/Orga`, vault); never copy W&F or P01 data
  into the repository (GT7).
- Tests: `python -m pytest` (CI `.github/workflows/pruefungen.yml`, Python 3.13, `constraints.txt`).

## Environment (cloud sessions)
- Dependencies in a venv in the scratchpad (`gtvenv`); pypi reachable.
- The GitHub tools of the session only accept repositories in the session scope; use `gh api` REST.
