# GroundTunnel

GroundTunnel is the tunnelling app of the **Ground Family**. It ingests and cleans the data of a TBM drive (sensor data
of the machine, ring build and survey, shift logs, face mapping), joins everything by **Ring** and **Station** along the
Trassenachse in one coordinate system, and hands a per-ring dataset with ground-truth labels to Ground ML.

| App | Role | Repository |
|---|---|---|
| Ground Model | Baugrundmodell from Bodengutachten in PDF → IFC 4.3, JSON | [GroundModel](https://github.com/martinpazmino/GroundModel) |
| Ground Analysis | Uncertainty (GemPy), two-way with Ground Model | inside GroundModel |
| **Ground Tunnel** | **TBM data per Ring and Station** | this repository |
| Ground ML | Ground at the face from the machine data, an add-on for Orange Data Mining | [GroundML](https://github.com/martinpazmino/GroundML) |
| GroundTwin | Live integration and feedback | planned |
| Data Dictionary | The common contract of all apps | [`dictionary/`](dictionary/ground-dict.json) (GT3) |

More in [docs/01 Ground Family](docs/01_ground_family.md).

## State (0.3)

- **Data Dictionary 0.1**: 6 Themen (input sections) and 55 predefined Größen with type, unit, plausibility range and
  aliases; checked against its schema and its rules ([docs/03](docs/03_data_dictionary.md)).
- **ground-package/0.1**: the handoff manifest with sha256 per file, inherited packages and the dictionary version
  ([docs/04](docs/04_ground_package.md)).
- **Inputs by Thema** (0.2): one section per Thema on a local page; upload an Excel or CSV (a TBM export, the ring
  list, shift logs …), GroundTunnel proposes which column is which predefined Größe with its unit, you confirm on a
  click; the file is normalised into the units of the dictionary as Parquet and CSV with a report, every doubtful
  value marked; the confirmed mapping is kept as a Zuordnungsprofil for the next export
  ([docs/02](docs/02_inputs_by_thema.md)). The Baugrundmodell section takes a package of Ground Model and checks it.
- **Projekt, Längsschnitt, Ringtabelle, Bohrungsfenster, 3D-Modell** (0.3): the project and TBM as a form; the
  Längsschnitt as a table or from a vectorised PDF (calibrated from its labels, lines and layer names proposed, taken
  over on a click); rings placed from ring coordinates, the ring table or the TBM data; per ring the medians in boring,
  FPI, TPI, specific energy and the ground at the face; borehole reference windows (±5 m, ±2 m and ±10 m as checks);
  a straightened 3D model of the drive as IFC 4.3 with the layers, the rings and the boreholes
  ([docs/06](docs/06_project_section_and_model.md), [docs/07](docs/07_ring_table_and_windows.md)).
- **Farbflächen und Bohrungen aus dem Längsschnitt** (0.4): layers drawn as colour areas read as a raster with their
  names from the legend (a colour shared by several legend entries stays marked until named); boreholes labelled in
  the section with their station and its uncertainty ([docs/06 §2.3–2.4](docs/06_project_section_and_model.md)).
- **Sondierungen** (0.5): CPT/DPH values at the face per sounding, as context next to the rings and the borehole
  windows, never a reference; in the IFC with their curves ([docs/07 §5](docs/07_ring_table_and_windows.md)).
- **Lageplan** (0.5): station and offset of every borehole and sounding from the stationing of the axis in a Lageplan
  as PDF (series by layer, axis followed through curves, symbol by its reference line and crosshair), several
  stationings shown and the fitting one proposed, every doubtful point marked; the more precise station holds
  ([docs/06 §2.5](docs/06_project_section_and_model.md)).
- **Export** (0.5): `python -m groundtunnel export --ziel <folder>` sorts the last run by kind (IFC, Fragments `.frag`,
  JSON, CSV, Parquet) with a `LIESMICH.md` listing the sha256 of every file ([docs/06 §4.1](docs/06_project_section_and_model.md)).
- **Package for GroundML** (0.7): `python -m groundtunnel paket-ml --ziel <folder>` or the button in the *Auswertung*
  (ZIP) writes the Ringtabelle, the Bohrungsfenster and the report with the Ground Model package inherited; GroundML
  opens it in Orange ([docs/04 §5](docs/04_ground_package.md)).
- Next: stop classes and labels from shift logs and face mapping (E2), roadmap in
  [docs/01 §5](docs/01_ground_family.md).

## Quick start

```bash
python -m venv .venv && . .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt -c constraints.txt     # Python 3.13; with another version, without -c
python -m groundtunnel woerterbuch                      # Themen and Größen of the Data Dictionary
python -m groundtunnel paket-pruefen <folder>           # check a ground-package.json
python -m groundtunnel server                           # the page of the inputs, http://127.0.0.1:8600
python -m groundtunnel server --beispiel                # the Beispielvortrieb of the Ground Family (docs/08)
python -m groundtunnel vorschlag tbm_sensoren export.xlsx   # the mapping proposal on the console
python -m groundtunnel demo --arbeit p00 --rechnen      # synthetic drive P00 with all inputs, computed
python -m groundtunnel server --arbeit p00              # … and shown on the page
python -m pytest
```

## Rules

GroundTunnel follows the working rules of GroundModel ([CONTRIBUTING](CONTRIBUTING.md)): documentation in English
with the German technical terms ([glossary](docs/glossary.md)), code and UI in German, rules as checks
(`tests/test_hausregeln.py`), doubtful values marked, never hidden, and **no project data in the repository**: the
workspace (`GROUNDTUNNEL_ARBEIT`, default `./arbeit`) stays on your machine.

## Third parties

PyMuPDF (AGPL-3.0), IfcOpenShell (LGPL-3.0), three.js (MIT, in `groundtunnel/web/vendor/`) and the Python packages in
`requirements.txt`: [THIRD_PARTY_LICENSES](THIRD_PARTY_LICENSES.md).

## License

AGPL-3.0-or-later ([LICENSE](LICENSE)), like GroundModel (GT1).
