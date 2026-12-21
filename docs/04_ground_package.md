---
title: "04 Ground package (ground-package/0.1)"
date: 2026-12-05
tags: [handoff, package, manifest, contract]
aliases: [ground-package, Paket, handoff]
status: accepted
---

# 04 Ground package (ground-package/0.1)

Up: [Index](README.md) · Related: [01 Ground Family](01_ground_family.md) · [03 Data Dictionary](03_data_dictionary.md) ·
[05 Decisions](05_decisions.md)

Every app of the Ground Family ends with a **package**: its files and a manifest `ground-package.json` next to them.
The next app checks the manifest before it starts. The schema is
[`schemas/ground-package-0.1.schema.json`](../schemas/ground-package-0.1.schema.json); the checks are in
`groundtunnel/paket.py` (tests `tests/test_paket.py`).

```bash
python -m groundtunnel paket-pruefen <folder or ground-package.json>
```

## 1. Manifest

```json
{
  "package": "ground-package/0.1",
  "project": "demo-tunnel",
  "from": "ground-model",
  "next": "ground-tunnel",
  "dictionary": "ground-dict@0.11",
  "crs": "EPSG:25832",
  "vertical_crs": "EPSG:7837",
  "chainage_axis": "achse-1",
  "created": "2026-12-05T15:00:00Z",
  "files": [
    {"path": "model.ifc", "type": "IFC4X3"},
    {"path": "model.json", "type": "GroundModel"},
    {"path": "model.frag", "type": "Fragments"}
  ],
  "inherits": []
}
```

An example with a fictitious project and axis; the test checks that it stays valid.

| Field | Meaning |
|---|---|
| `package` | Format and version of the manifest. |
| `project` | Project id (lower case, digits, `.`, `_`, `-`). |
| `from`, `next` | The app that wrote the package and the app it is meant for: `ground-model`, `ground-analysis`, `ground-tunnel`, `ground-ml`, `ground-twin`; `next` may be `null` (GroundTwin's return packages name their target). |
| `dictionary` | Version of the Data Dictionary the data follow (`ground-dict@<major>.<minor>`). |
| `crs`, `vertical_crs` | EPSG codes of the project's coordinate and height systems (one per project, [03 §1](03_data_dictionary.md)). `crs` is `null` only when the package holds no coordinates (a local system; positions as Station). |
| `chainage_axis` | Id of the Trassenachse the Station refers to. |
| `created` | ISO 8601 with time zone. |
| `files[]` | `path` relative to the package folder (never absolute, never `..`), `type`, optional `thema`, `sha256`, `rows`. |
| `inherits[]` | Earlier packages this one builds on: `manifest` (relative path or URL), its `sha256`, optional `from`. GroundTwin receives model, dataset and ML model without asking again. |

## 2. Checks

`paket.pruefen(manifest, folder)` returns findings (empty = valid):

1. the schema;
2. `created` is a timestamp with a time zone;
3. the dictionary version fits the app's ([§3](#3-dictionary-versions));
4. `next` is not `from`; every `thema` exists in the dictionary;
5. with the folder: every file exists and its `sha256` matches; every local inherited manifest exists and matches.
   A remote manifest (URL) is checked by the app that fetches it; GroundTunnel 0.1 has no network (GT10).

`paket.schreiben` writes a manifest only after these checks pass, atomically.

## 3. Dictionary versions

Below 1.0 the package and the app must use the same `0.<minor>`; from 1.0 the same major version and the package not
newer than the app ([03 §5](03_data_dictionary.md)).

## 4. Handoff between the apps

1. When it finishes, an app writes `ground-package.json` next to its files in a shared storage.
2. Its button opens the next app with `?pkg=<URL of the manifest>`; the next app checks it before it starts.
3. Each package inherits the earlier ones (`inherits`).
4. GroundTwin writes return packages to Ground ML and Ground Model: the feedback loop.

**Built between Ground Model and GroundTunnel (GT23).** Ground Model's *Modell* step (*In GroundTunnel öffnen*) keeps
the package for one hour under a random token (`/paket/<token>/…`, no password, CORS) and opens
`<GroundTunnel>/?pkg=<URL of the manifest>`. GroundTunnel's **page** fetches the manifest and every file it lists and
posts them to `POST /api/baugrundmodell/dateien` (paths in `pfade`); the server never fetches (GT10). The page then
drops `?pkg=` from the address, so a reload fetches nothing twice. What Ground Model puts in the package:

| File | `type` | Content |
|---|---|---|
| `themen/bohrungen.csv` | `Thema` (`bohrungen`) | per Bohrung and Sondierung: `bohrung_id`, `station`, `rechtswert`, `hochwert`, `gok_hoehe`, `endteufe`, `aufschlussart` |
| `themen/bohrprofile.csv` | `Thema` (`bohrprofile`) | per layer: depths, description, the **unit of the model** as `homogenbereich`, the soil type as `bodenklasse` |
| `themen/sondierungen.csv` | `Thema` (`sondierungen`) | per value: depth, q_c and f_s in MPa, R_f in %, N10 |
| `modell/baugrundmodell.ifc`, `modell/pruefbericht.json` | `IFC4X3`, `Pruefbericht` | the model and its report |
| `herkunft.json` | `Herkunft` | per Kennung the review state and where Lage and height came from; `ruecklink` to the project |

Only supported values are filled: coordinates with an EPSG, a Station set in the Längsschnitt, heights in m NHN, read
units; an empty field is completed by GroundTunnel's own Lageplan or Längsschnitt under the same Kennung. How
GroundTunnel takes the tables over is [02 §9](02_inputs_by_thema.md#9-baugrundmodell-from-ground-model).

**Built between GroundTunnel and GroundML (GT24, GT25).** GroundML ([martinpazmino/GroundML](https://github.com/martinpazmino/GroundML))
has a page in the style of Orange Data Mining (port 8700) besides its Orange add-on. *Weiter in GroundML* in the
*Auswertung*, and after an Auswertung the GroundML button of the family switch in the header (GT43), (`POST /api/paket/ground-ml/weitergeben`) keeps the package for one hour under a random token in memory
(`/paket/<token>/…`, no password, CORS, the eight newest) and opens `<GroundML>/?pkg=<URL of the manifest>`; GroundML's
page fetches the files and its inherited packages in the browser, as GroundTunnel does with GroundModel's. The address
of GroundML comes from `GROUNDTUNNEL_GROUNDML` (default `http://localhost:8700`). For Orange on the desktop the same
package goes as a folder (`python -m groundtunnel paket-ml --ziel <ordner>`) or a ZIP (*Paket (ZIP)*,
`GET /api/paket/ground-ml`), opened in the widget *Ground-Paket* or with `python -m groundml lernen <paket>`. Its
content is §5. Step 4 waits for GroundTwin (roadmap in
[01 §5](01_ground_family.md)).

## 5. What GroundTunnel puts in its package

The package for GroundML is the **last run** of `auswerten`; nothing is computed again (`groundtunnel/paket_ml.py`).
It is built in a folder next to the target, checked against the schema and moved into place, so a failure leaves no
half package; without a run there is none (409).

| File | `type` | Content |
|---|---|---|
| `tabellen/ringtabelle.parquet` | `Ringtabelle` (`ringtabelle`) | one row per ring: position, medians and IQR in Vortrieb, FPI, TPI, SE, the ground at the face (shares, `ortsbrust_einheit` = prediction of the Längsschnitt), next borehole and distance, learning phase, sounding context, downtime per ring with its coverage (`schichtbericht_deckung`, `maschinenbericht_deckung`, `ereignis_deckung`: `nein` means *not reported*, the minutes of that source are then empty, never 0; GT46) ([07](07_ring_table_and_windows.md)) |
| `tabellen/bohrungsfenster.parquet` | `Bohrungsfenster` (`bohrungsfenster`) | per borehole and half-width (±2/±5/±10 m): station, offset, rings, valid rings, **exclusion** with its reason, the observed unit at the face (`ortsbrust_einheit` = observation here), the unit of the Längsschnitt, medians and IQR |
| `tabellen/schichtberichte.parquet` | `Schichtberichte` (`schichtberichte`) | every accepted shift log, reduced to **time, ring, station and activity** (`datum`, `zeit_von`, `zeit_bis`, `dauer`, `ring_von`, `ring_bis`, `station_von`, `station_bis`, `taetigkeit`, `werkzeugwechsel_anzahl`) and the kind of each mark without the value read (GT26); GroundML uses it to attribute a deviation from the expected band to the machine or the operation. Missing when no shift log was taken (with a hint) |
| `tabellen/ereignisse.parquet` | `Ereignisse` (`ereignisse`) | every accepted machine event, reduced to **time, duration, ring, class and code** (`zeit_von`, `zeit_bis`, `dauer`, `ring_von`, `ring_bis`, `ereignis_klasse`, `ereignis_code`) and the kind of each mark; never the event text (GT34). The class comes from the file or from the classification profile `zuordnung/ereignisse/klassen.json` (code or text → class), else *unklassifiziert* (with a hint). The ring is the one whose interval in the ring table (first boring record to the first of the next ring) holds the time. Missing when no events were taken (with a hint) |
| `bericht.json` | `Bericht` | the report of the run: sources, rules, windows, hints |
| `geerbt/ground-model/…` | (in `inherits`) | every valid Ground Model package the run took tables from, with its files and `herkunft.json` (review state per Kennung) |

`project` is the project code in lower case without blanks (`P00` → `p00`), `crs` the project's EPSG (empty, with a
hint, when the ring table holds coordinates but the project names no EPSG). Without a Ground Model package the
package says so: GroundML then cannot tell reviewed from unreviewed boreholes.

Shift, remark, downtime reason and observed geology never leave the workspace: they are free text or name a shift
(GDPR, § 87 BetrVG; the thesis vault's rule for shift logs). A mark keeps its kind and column
(`kategorie_unbekannt:taetigkeit`), never the value read, because that value can be free text.

Later (E2): labels from face mapping as further columns, the normalised inputs per Thema and the confirmed
Zuordnungsprofile.
