---
title: "06 Project, Längsschnitt and straightened model"
date: 2026-12-05
tags: [project, tbm, longitudinal-section, pdf, alignment, ifc, model]
aliases: [Projekt, Längsschnitt, Modell, IFC]
status: accepted
---

# 06 Project, Längsschnitt and straightened model

Up: [Index](README.md) · Related: [02 Inputs by Thema](02_inputs_by_thema.md) · [03 Data Dictionary](03_data_dictionary.md) ·
[07 Ring table and windows](07_ring_table_and_windows.md) · [05 Decisions](05_decisions.md) · [Glossary](glossary.md)

What is set at the start of a project (§1), the Längsschnitt as a table or from a vectorised PDF (§2), how the axis
and the position of every ring are found (§3), and the straightened 3D model in IFC 4.3 (§4). The analysis on top of
it, the Ringtabelle and the Bohrungsfenster, is [07](07_ring_table_and_windows.md).

```bash
python -m groundtunnel demo --arbeit p00 --rechnen     # synthetic drive P00 with all inputs (§6)
python -m groundtunnel server --arbeit p00             # the page: Projekt, Themen, Ringtabelle, 3D-Modell
python -m groundtunnel auswerten --arbeit p00          # ring table, windows and model from the command line
```

## 1. Projekt und TBM

The first section of the page is a form (Thema `projekt`, GT12). Its fields are Größen of the dictionary with type,
unit and range, grouped as on the machine cover sheet of the data requirements (Maschinen-Deckblatt):

| Group | Größen |
|---|---|
| Projekt | `projekt_code` (coded, P00 …), `vortrieb_bezeichnung`, `vortriebsrichtung` (station rising or falling), `koordinatensystem`, `hoehensystem` |
| Baugrund | `baugrund_art`: Lockergestein, Fels, gemischt |
| TBM | `tbm_typ` (Flüssigkeitsschild, Erddruckschild, VD, Einfach-, Doppelschild, Gripper), `tbm_bezeichnung`, `ausbruchdurchmesser`, `schildlaenge`, `abstand_schneidrad_station` (cutterhead to the reference point of the logged chainage), `abstand_schneidrad_ringbau` (cutterhead to ring erection), `oeffnungsgrad`, `antriebsleistung`, the design limits `max_drehmoment`, `max_vorschubkraft`, `max_drehzahl`, `max_stuetzdruck` |
| Tübbingring | `ringbreite` (ring length), `ring_aussendurchmesser`, `ring_innendurchmesser`, `segmente_je_ring`, `konizitaet` |
| Vortrieb | `vortrieb_station_start`, `vortrieb_station_ende`, `ring_erster`, `ring_anzahl` |

Required: Projektcode, Baugrund, TBM-Typ, Ausbruchdurchmesser and Ringbreite. A value that cannot be read is refused
(the form says which); a value outside the range, or values that contradict each other (inner ring diameter not
smaller than the outer one, end station against the direction, rings × width against the length of the drive), are
saved and **marked** (GT9).

Parameters of the analysis (not Größen, settings of this app; defaults from the Procedure Plan of the thesis):

| Parameter | Default | Meaning |
|---|---|---|
| `fenster_halbbreite` | 5 m | half-width of the borehole window (primary, D4.1) |
| `fenster_kontrolle` | 2 m, 10 m | further half-widths as sensitivity checks |
| `max_versatz` | 25 m | largest lateral offset of a borehole from the axis (D3.2) |
| `min_ringe` | 3 | valid rings needed for a window (Phase 4 check) |
| `dominanz` | 75 % | share at the face from which one layer is dominant, otherwise *gemischt* |
| `anlaufphase_ringe` | 0 | rings of the learning phase from the first ring, kept out of the reference (D4.3) |
| `modell_breite` | 0 = 4 × D | width of the model across the axis |
| `modell_ringe` | `alle` | tunnel as one body per ring (`alle`), one tube (`roehre`) or none (`keine`) |

Stored in `<arbeit>/projekt.json` (`groundtunnel-projekt/0.1`, with the dictionary version).

## 2. Längsschnitt

### 2.1 As a table

Thema `laengsschnitt`, one row per Station: `gelaende_hoehe`, the tunnel as `achse_hoehe` or `firste_hoehe` +
`sohle_hoehe`, `grundwasser_hoehe`, and per layer its **base** `schichtbasis[<name>]` (mehrfach; the instance is the
name of the layer, from headers like *Basis Geschiebemergel*). Heights in m NHN (`m NN`, `m NHN`, `m ü. NN` are read
as m).

The layers form a **layer cake** (`laengsschnitt.py`): ordered top to bottom by the mean height of their base; where
a base is missing (the layer pinches out) it lies on the base of the layer above; no base lies above the previous
one. Below the deepest given base the model shows *unterhalb der Erkundung*. The class of the Längsschnitt is
`prognose`; when no section exists and it is interpolated between boreholes it is `interpretation`
([07 §2](07_ring_table_and_windows.md)).

### 2.2 From a vectorised PDF

A PDF uploaded in the Längsschnitt section opens the PDF editor (`laengsschnitt_pdf.py`, GT13). PyMuPDF reads the
words and the vector paths of the page:

1. **Calibration.** Station labels (`1+200`, `km 1+250,00`) give x → Station; a column of height labels (`35.00`,
   `NN+30`) gives y → height. Each is the straight line through the most labels (all pairs tried, then least squares
   on the labels that fit), so other numbers of the drawing do not disturb it. Shown: number of labels, largest
   residual, vertical exaggeration (Überhöhung). Where it fails, the user clicks two points per axis and types their
   values.
2. **Candidates.** Stroked segments of the same style (colour, width, dash) are joined into polylines and split where
   they run backwards in x; filled areas of the same colour are merged and their lower edge becomes a candidate
   (the base of that layer). Kept is what runs over at least 8 % of the labelled station range and lies within the
   labelled heights: borehole columns, frame, title block and legend fall away. At least three equal horizontal lines
   of one style are marked as grid.
3. **Proposal** (GT11: a proposal, confirmed by a click): two lines at the distance of the excavation diameter are
   Firste and Sohle; a dashed line in their middle is the Achse; a blue line is Grundwasser; the topmost long
   remaining line is Gelände; the other long lines are Schichtgrenzen; grid lines are ignored. A Schichtgrenze is the
   base of the layer above it; its name comes from the labels between it and the line above; the layer below the
   deepest boundary (it has no base in the drawing) is proposed from the labels under it.
4. **Takeover.** The confirmed roles become the same table as in §2.1 and go through the same normalisation
   (`groundtunnel-eingabe/0.1` report with `quelle_pdf`: page, calibration, roles). Nothing is taken over that the
   user did not confirm.

Measured on the synthetic P00 drawing (A3, exaggeration 1 : 11): station within 5 cm, heights within 2 cm, every
role and every layer name proposed correctly (`tests/test_laengsschnitt_pdf.py`). Not read: scanned PDFs (no vector
paths: the editor says so; use the table), rotated pages, labels drawn as paths instead of text. One page per file.

## 3. Axis and position of the rings

`achse.py` (GT14). **Height of the axis** (Gradiente), first available of: surveyed ring coordinates (Thema
`ringbau` with `rechtswert`, `hochwert`, `hoehe`), the Längsschnitt (Achse, else the middle of Firste and Sohle, else
Firste − r or Sohle + r), the Trasse (`station` + `hoehe`). Outside its range the height is kept constant, never
extrapolated.

**Station of every ring** (the middle of the ring), first available of:

| Source | Rule |
|---|---|
| Ringtabelle with `station` | as given |
| Ringtabelle with coordinates | projected on the Trasse (station and offset); without a Trasse, unrolled along the ring centres from the start station |
| TBM data with `ring` and `station` | median station of the ring's records, moved by the cutterhead offsets of the project |
| Project | start station + (ring − first ring + ½) × ring width − cutterhead-to-ring distance |

Without any of them the analysis stops with a message: the position of a ring is never guessed. The ground is taken
at the **cutterhead** while the ring is bored: `station_schneidrad = station_ring + direction × abstand_schneidrad_ringbau`
(D2.1 of the thesis plan; without the distance the ring's station is used and the report says so).

Boreholes with coordinates are projected on the Trasse polyline: their **station and lateral offset** follow (right
of the direction of rising station positive). This fills the gap the thesis plan names (offsets missing in the
exports, D3.1).

## 4. Straightened 3D model (IFC 4.3)

`modell.py` (GT16). The alignment is laid straight: **x = Station − reference station**, y across the axis (left
positive), z = height in m NHN; curves in plan disappear, the Gradiente stays. It is a representative model, not a
model in place: no georeference, the reference station and the rule are in the Pset of the site.

| Content | IFC | Geometry | Properties |
|---|---|---|---|
| Layers of the Längsschnitt (or interpolated from boreholes) | `IfcGeomodel` ⊃ `IfcGeotechnicalStratum` (Description *Modelleinheit*) | closed body per continuous piece, extruded across the model width; exact contacts (shared boundaries) | `CPset_Schicht`: name, class (prognose / interpretation), station range, source |
| Tunnel | `IfcBuildingElementProxy` ObjectType *Tübbingring* (one per ring) or *Tunnelröhre* | hollow cylinder between outer and inner ring diameter along the Gradiente | `CPset_Ring`: ring, stations, layer at the face and its shares, window, medians of TPI, FPI, SE, penetration … |
| Boreholes | `IfcBorehole` ⊃ `IfcGeotechnicalStratum` (*Bohrsaeule*) | column per layer at its offset | `CPset_Bohrschicht`: layer, ground class, top, base, station, offset |
| Borehole windows (primary width) | `IfcBuildingElementProxy` ObjectType *Bohrungsfenster* | box around the face, green = reference, red = excluded, transparent | `CPset_Bohrungsfenster`: id, half-width, valid rings, reason, layer, TPI median |

Every body is a closed triangle mesh (`IfcTriangulatedFaceSet`, each edge once in each direction), with positive
volume; the layer volumes add up exactly to width × ∫ (Gelände − model base) dS; the file is valid
(`ifcopenshell.validate`) and in **METRE** (`tests/test_modell.py`). The page shows the same geometry
(`modell/vorschau.json`) with three.js (MIT, vendored in `groundtunnel/web/vendor/`, no CDN, GT10): layers cut open
(front half away) so that the rings show, rings coloured by the layer at the face, vertical exaggeration 1–20×, a
click shows the properties.

## 5. Page and API

The page: *Projekt und TBM* first (form), the input Themen (the Längsschnitt with its PDF editor), the results
*Ringtabelle* and *Bohrungsfenster* ([07](07_ring_table_and_windows.md)), and *3D-Modell*. The data catalogue of the
dictionary (CSV) is linked in the footer.

| Route | Purpose |
|---|---|
| `GET /api/projekt` | the form: values, analysis parameters, groups, parameter ranges, missing required fields, hints |
| `PUT /api/projekt` | save `{werte, auswertung}`; 422 with `befunde` when a value cannot be read |
| `GET /api/woerterbuch/katalog.csv` | the data catalogue: one row per Thema and Größe with unit, source, time base, class, role |
| `GET /api/laengsschnitt/pdf/{id}` | analysis of an uploaded PDF (`?seite=`): calibration, candidates with proposal, name of the deepest layer |
| `GET /api/laengsschnitt/pdf/{id}/bild` | the page as PNG (cached in the workspace) |
| `POST /api/laengsschnitt/pdf/{id}/uebernehmen` | confirmed `{rollen, unterste, kalibrierung?}` → normalised Längsschnitt; 422 with `befunde` |

## 6. P00 and the demo

`p00.py` builds a synthetic slurry-shield drive from the schema only (GT7): 500 rings of 2 m from station 1000 to
2000, four layers (Auffüllung, Geschiebemergel, Quartärer Sand, Tertiärer Ton), a Längsschnitt as a table **and** as a
vector PDF (grid, labels, borehole columns, title block), a Trasse with an 800 m curve in plan, surveyed ring
centres, ten boreholes (one 40 m off the axis) whose layers deviate from the section with the distance to the
boreholes (the section is a prediction), and TBM data whose torque and thrust per penetration follow the ground at
the face (Mergel about 420 kNm/(mm/U), sand about 170) while the operator changes the cutterhead speed.
`python -m groundtunnel demo` takes every proposal over as a click would and, with `--rechnen`, computes everything.
The tests use the same drive.

## 7. Limits

- The PDF reader needs vectors and text; a scanned Längsschnitt goes in as a table.
- The model is straightened and representative: it shows the order and thickness of the layers along the drive, not
  the ground beside a curve. Lateral variation is not modelled (each layer is the same across the width).
- Ground Model's own package (IFC with boreholes) is checked and kept ([04](04_ground_package.md)) but not yet read
  into the section; the borehole tables are the input for now.
