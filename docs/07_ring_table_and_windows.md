---
title: "07 Ring table and borehole windows"
date: 2026-12-05
tags: [ring-table, borehole-windows, face-area-weighting, indices, thesis]
aliases: [Ringtabelle, Bohrungsfenster, Borehole windows, Reference windows]
status: accepted
---

# 07 Ring table and borehole windows

Up: [Index](README.md) · Related: [06 Project, Längsschnitt and model](06_project_section_and_model.md) ·
[03 Data Dictionary](03_data_dictionary.md) · [05 Decisions](05_decisions.md) · [01 Ground Family](01_ground_family.md)

The analysis that the Bachelorarbeit needs on top of the inputs (roadmap step E2): the **Ringtabelle**, one row per
ring with the machine response, indices and the predicted ground at the face, and the **Bohrungsfenster**, the rings
close to a borehole where the ground is known best (the reference windows of the thesis, its Procedure Plan §2 and
decisions D3–D4). Both are result Themen of the dictionary: every column has its unit, class and role
(`ringtabelle`, `bohrungsfenster` in [03](03_data_dictionary.md)). Code: `auswertung.py`, `bohrungen.py`; tests
`tests/test_auswertung.py`, `tests/test_bohrungen.py`.

```bash
python -m groundtunnel auswerten --arbeit <folder>     # or the button on the page (Ringtabelle)
```

## 1. Ringtabelle

| Column | Rule |
|---|---|
| `ring`, `station_ring`, `station_von`, `station_bis` | position of the ring ([06 §3](06_project_section_and_model.md)); von/bis = station ± ring width / 2 |
| `station_schneidrad` | station of the cutterhead while the ring is bored; the ground is taken here |
| `achse_hoehe` | height of the axis at the cutterhead |
| `datensaetze_vortrieb` | records of the ring **in boring only**: `betriebsart = vortrieb`, else `vortriebsgeschwindigkeit > 0`, else all (the rule is in the report) |
| `<größe>_median`, `<größe>_iqr` | for every numeric Größe of the TBM data (and every instance, e.g. `stuetzdruck[oben]`): median and interquartile range over the boring records of the ring (D2.3) |
| `penetration_abgeleitet`, `drehzahl_abgeleitet` | v / n or v / p per record where the logger has no penetration or no speed (D1.3) |
| `fpi`, `tpi`, `se_rot` | per record, then median per ring: FPI = F / p [kN/(mm/U)], TPI = T / p [kNm/(mm/U)], SE_rot = 2πT / (A·p) [MJ/m³] with A the face area from the excavation diameter; only where p ≥ 1 mm/U (no division by almost zero) |
| `vortrieb_beginn`, `vortrieb_ende` | first and last boring record |
| `ortsbrust_anteil[<Schicht>]` | share of each layer of the Längsschnitt in the circular face [%] (§3); with colour areas (06 §2.3) one column per colour name, plus *ohne Farbe* for the part of the circle without a colour |
| `ortsbrust_einheit` | layer with at least 75 % of the face, else *gemischt* |
| `abstand_grenze` | distance along the station to where the dominant layer at the face changes |
| `naechste_bohrung`, `abstand_bohrung` | borehole with the smallest station distance (for the distance curves, H11/H12) |
| `fenster_id` | the reference window of the ring at the primary width; empty outside |
| `geo_quelle` | `beobachtung` in a reference window, `prognose` from the Längsschnitt, `interpretation` when interpolated |
| `anlaufphase` | ring within the learning phase set in the project |

Values are never interpolated over gaps and nothing is deleted: a ring without boring records keeps its row with
`datensaetze_vortrieb = 0`.

## 2. Boreholes

From the Themen `bohrungen` (one row per borehole) and `bohrprofile` (one row per layer):

- **Position**: the station from the table, or from the coordinates projected on the Trasse (§3 of 06); the lateral
  offset likewise. A disagreement of more than 5 m between both is noted. A station marked `unsicher:station=±u m`
  (read from a label in the Längsschnitt, 06 §2.4) is kept with its uncertainty `station_unsicher` and the source
  *ungefähr (±u m)*; from a Lageplan (06 §2.5) the station and the offset come with ±u of a few metres. Several entries
  of one borehole (head data from the report without a station, the station from the Längsschnitt labels or the
  Lageplan) complement each other: a later entry fills what is missing. For the station the **more precise** entry
  holds (a station without uncertainty before an approximate one, the Lageplan before a label); the other is noted when
  the two differ by more than both uncertainties. For offset and Ansatzhöhe the first holds and a contradiction is
  noted on the borehole.
- **Layers in heights**: Ansatzhöhe − depth; a missing `tiefe_von` is the previous `tiefe_bis`; consecutive layers of
  the same name are joined. The name is the Homogenbereich, else the description, else the grouped class.
- **Ground at the face of the borehole** (step 1 of the method): the face-area weighting of the borehole's own layers
  around the axis height at its station. This is an **observation** (class `beobachtung` in `bohrungsfenster`). A
  borehole that ends above the invert gets the share *unter Endteufe* and a note. Beside it, the dominant layer of the
  Längsschnitt at the same station (prediction) for comparison.
- Without a Längsschnitt, the layers are interpolated linearly between the boreholes (an interpretation, labelled so)
  so that the rings still get a predicted ground.

## 3. Face-area weighting

The face is a circle of radius r = D/2 around the axis height z. The share of a layer between the heights a and b is
the area of the circle between them divided by πr², with the area below a height h (relative to the centre)
F(h) = r²·acos(−h/r) + h·√(r² − h²). Shares add up to 1; a layer is dominant from 75 % (setting `dominanz`),
otherwise the face is *gemischt* (the thesis plan, D3.3: composition vector, dominant class derived from it).

## 4. Borehole windows

The method of the thesis in GroundTunnel (GT15):

1. reference ground at each borehole (§2);
2. **window** W(b, w) = all rings whose cutterhead station lies within ±w of the borehole: w = 5 m primary, 2 m and
   10 m as sensitivity checks (D4.1);
3. **valid rings**: not in the learning phase, with boring records (D4.3);
4. **exclusions** (the window stays in the table with its reason, it is just not a reference):
   - lateral offset of the borehole above 25 m (D3.2; an unknown offset is kept and flagged `versatz_bekannt = nein`);
   - station uncertainty larger than the half-width (`Station unsicher (±u m > w m)`): the window may not contain the
     borehole at all (GT19);
   - the dominant layer of the Längsschnitt changes inside the window (D4.2 A: a reference window must not cross a
     predicted boundary);
   - no ground at the face of the borehole;
   - the borehole ends above the invert so that it observes less of the face than the dominance threshold needs
     (`Bohrung erfasst nur … % der Ortsbrust`): its reference layer would not be an observation;
   - all rings in the learning phase;
   - fewer valid rings than 3;
5. **values of a window**: median and IQR of the ring medians of its valid rings, every ring weighted equally (D4.4).

`bohrungsfenster` (table): `fenster_id` (`B5±5`), `bohrung_id`, `station`, `station_unsicher`, `versatz`, `versatz_bekannt`, `halbbreite`,
`ringe` (all rings in the window), `ringe_gueltig`, `ausschluss` (empty = reference), the face of the borehole
(`ortsbrust_anteil[…]`, `ortsbrust_einheit`), `laengsschnitt_einheit`, and `<größe>_median` / `<größe>_iqr`.
The window is the unit of analysis (neighbouring rings are not independent), and every result can be repeated with
±2 m and ±10 m to show how much it depends on the choice.

On P00: 8 of 10 windows at ±5 m are references (B1 lies in the learning phase, B4 is 40 m off the axis); at ±2 m only
2 are, because a 2 m ring leaves two rings in a 4 m window — a finding about the window size, not an error.

## 5. Outputs

`<arbeit>/auswertung/`: `ringtabelle.parquet|csv`, `fenster.parquet|csv`, `bohrungen.csv`, `bericht.json`
(`groundtunnel-auswertung/0.1`: number of rings, source of the ring positions and of the axis height, the boring rule,
source and class of the ground — `tabelle`, `pdf`, `pdf-flaechen` with `boden_legende`, or the boreholes —, layers,
model base, windows per width (all / reference), parameters, hints, dictionary version, time) and `ansicht.json` for
the page. **Source of the ground**: taken-over colour areas (06 §2.3) win over the layer lines of the Längsschnitt
(the lines still give the axis); without either, the boreholes are interpolated (§2). Every run recomputes everything from the taken-over inputs
(requirement R4 of the thesis: one command from the inputs to all tables).

The page (*Ringtabelle*): the numbers, the sources, downloads, the Längsschnitt exaggerated with layers, tunnel,
boreholes and windows, and the ring values (TPI, FPI, SE, penetration, advance rate) along the station coloured by the
layer at the face, rings of reference windows drawn larger. *Bohrungsfenster*: the window table with the reasons.

| Route | Purpose |
|---|---|
| `POST /api/auswertung` | compute ring table, windows, boreholes and the model; 422 with `befunde` when the project lacks the diameter or the rings cannot be placed |
| `GET /api/auswertung` | the last report, the view for the page and the download links |
| `GET /api/auswertung/datei/{name}` | `ringtabelle.parquet`, `ringtabelle.csv`, `fenster.parquet`, `fenster.csv`, `bohrungen.csv`, `bericht.json`, `modell.ifc`, `vorschau.json` |

## 6. Not built yet (thesis steps that follow)

Operating states from 1-s records beyond the boring flag, stop classes from the activity log (Annex B of the data
requirements), set-point normalisation by within-zone residuals (D5.1 B), the RQ1 statistics (Cliff's delta,
bootstrap), the classifier with leave-one-borehole-out (RQ2), the deviation check machine → operation → geology (RQ3).
The ring table and the window table carry the columns these steps read.
