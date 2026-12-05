# GroundTunnel

GroundTunnel is the tunnelling app of the **Ground Family**. It ingests and cleans the data of a TBM drive (sensor data
of the machine, ring build and survey, shift logs, face mapping), joins everything by **Ring** and **Station** along the
Trassenachse in one coordinate system, and hands a per-ring dataset with ground-truth labels to Ground ML.

| App | Role | Repository |
|---|---|---|
| Ground Model | Baugrundmodell from Bodengutachten in PDF → IFC 4.3, JSON | [GroundModel](https://github.com/martinpazmino/GroundModel) |
| Ground Analysis | Uncertainty (GemPy), two-way with Ground Model | inside GroundModel |
| **Ground Tunnel** | **TBM data per Ring and Station** | this repository |
| Ground ML | Forecast of the ground at the face | planned |
| GroundTwin | Live integration and feedback | planned |
| Data Dictionary | The common contract of all apps | [`dictionary/`](dictionary/ground-dict.json) (GT3) |

More in [docs/01 Ground Family](docs/01_ground_family.md).

## State (0.2)

- **Data Dictionary 0.1**: 6 Themen (input sections) and 55 predefined Größen with type, unit, plausibility range and
  aliases; checked against its schema and its rules ([docs/03](docs/03_data_dictionary.md)).
- **ground-package/0.1**: the handoff manifest with sha256 per file, inherited packages and the dictionary version
  ([docs/04](docs/04_ground_package.md)).
- **Inputs by Thema** (0.2): one section per Thema on a local page; upload an Excel or CSV (a TBM export, the ring
  list, shift logs …), GroundTunnel proposes which column is which predefined Größe with its unit, you confirm on a
  click; the file is normalised into the units of the dictionary as Parquet and CSV with a report, every doubtful
  value marked; the confirmed mapping is kept as a Zuordnungsprofil for the next export
  ([docs/02](docs/02_inputs_by_thema.md)). The Baugrundmodell section takes a package of Ground Model and checks it.
- Next: the per-ring dataset (E2), roadmap in [docs/01 §5](docs/01_ground_family.md).

## Quick start

```bash
python -m venv .venv && . .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt -c constraints.txt     # Python 3.13; with another version, without -c
python -m groundtunnel woerterbuch                      # Themen and Größen of the Data Dictionary
python -m groundtunnel paket-pruefen <folder>           # check a ground-package.json
python -m groundtunnel server                           # the page of the inputs, http://127.0.0.1:8600
python -m groundtunnel vorschlag tbm_sensoren export.xlsx   # the mapping proposal on the console
python -m pytest
```

## Rules

GroundTunnel follows the working rules of GroundModel ([CONTRIBUTING](CONTRIBUTING.md)): documentation in English
with the German technical terms ([glossary](docs/glossary.md)), code and UI in German, rules as checks
(`tests/test_hausregeln.py`), doubtful values marked, never hidden, and **no project data in the repository**: the
workspace (`GROUNDTUNNEL_ARBEIT`, default `./arbeit`) stays on your machine.

## License

AGPL-3.0-or-later ([LICENSE](LICENSE)), like GroundModel (GT1).
