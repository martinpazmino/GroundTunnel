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
| `interpolation_korridor` | 0 = all | largest offset of the neighbouring boreholes used by the interpolation without the borehole ([07 §4](07_ring_table_and_windows.md)) |
| `navigation` | `ja` | apply the driven position (deviation per ring, §3.1) to the axis height and the offsets |
| `navigation_vorzeichen_h`, `navigation_vorzeichen_v` | 1, 1 | sign of the source: 1 = right in the direction of drive / up is positive, −1 = left / down |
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
   they run backwards in x. Pieces of one style that continue after a small gap in the same direction (at most 2 % of
   the labelled width, height on the extrapolated line) are joined: a dashed line whose dashes are drawn one by one,
   or a line interrupted for a label. Filled areas of one colour in at most 20 pieces are merged and their lower edge
   becomes a candidate (the base of that layer); a colour in more pieces is a colour area and read as in §2.3; white
   and black fills are never a layer. Kept is what runs over at least 8 % of the labelled station range and lies
   within the labelled heights: borehole columns, frame, title block and legend fall away. **Grid**: horizontal lines
   of one style at a regular spacing (the spacing that occurs most often, at least three lines), however far each
   reaches — grid lines often stop at the Gelände.
3. **Proposal** (GT11: a proposal, confirmed by a click): two lines at the distance of a tunnel diameter are Firste
   and Sohle — the excavation diameter or the outer or inner ring diameter of the project, since drawings show either;
   the relative error must stay under 5 %. Where the tunnel is drawn in pieces, further pairs of the same diameter
   follow that do not overlap in station. A line in the middle of a pair (dashed or not) is the Achse; a blue line is
   Grundwasser; the topmost long remaining line is Gelände; the other long lines are Schichtgrenzen; grid lines are
   ignored. A Schichtgrenze is the base of the layer above it; its name comes from the labels between it and the line
   above; the layer below the deepest boundary (it has no base in the drawing) is proposed from the labels under it.
   When the page has colour areas (§2.3), fill candidates are proposed as *ignorieren*: the raster reads them, and a
   fill without a legend entry is a tunnel lining or a symbol.
4. **Takeover.** The confirmed roles become the same table as in §2.1 and go through the same normalisation
   (`groundtunnel-eingabe/0.1` report with `quelle_pdf`: page, calibration, roles). Nothing is taken over that the
   user did not confirm.

Measured on the synthetic P00 drawing (A3, exaggeration 1 : 11): station within 5 cm, heights within 2 cm, every
role and every layer name proposed correctly (`tests/test_laengsschnitt_pdf.py`). Not read: scanned PDFs (no vector
paths: the editor says so; use the table), rotated pages, labels drawn as paths instead of text. One page per file.

### 2.3 Colour areas (Farbflächen) and the legend

Many Längsschnitte draw the layers not as lines but as filled areas, often in thousands of pieces (GT18). A layer is
then a **class**: the fill colour and, when the PDF carries it, the **CAD layer** of the path (GT20). PDFs exported
from CAD name the layer of every path; units that share a colour (and are told apart by hatching) usually lie on
different layers. The same PDF analysis reads them (`laengsschnitt_flaechen.py`):

1. **Plot**: the range of the station and height labels, extended to the fills that reach into it (drawings often go
   beyond the last label). Legend, title block and overview maps do not reach into it and stay outside.
2. **Legend**: small simple boxes outside the plot that stand in a **column** (same left edge and size within 1 pt, at
   least two on different lines) with text to their right: the line next to the box is the name, the lines below it
   up to the next box are the *Zusatz* (often the Homogenbereich). A coloured box in the title block or an overview map
   is not in such a column; letters and hatching drawn as paths have too many elements to be a box. An entry belongs
   to the class on the **same layer** (the legend box is often a slightly different shade than the plan); without
   layers to the class of the same colour (±2 per channel).
3. **Colours**: white is background or a mask behind text, black is text, symbol or hatching; neither is ever a layer.
   Classes without a legend entry are drawn **first, underneath**: a tunnel lining, text or a symbol then hides no
   layer of the legend; where nothing lies above them they stay. A class covered everywhere drops out (named in the
   hints). The user can mark a class as **keine Schicht** (Tübbing, symbol): its cells take the nearest layer class of
   the same station above or below, at most 1 m away; further away they stay *ohne Farbe*.
4. **Raster**: every class is drawn in its own code colour on a page of its own, without anti-aliasing, at 5 cm height
   per pixel (at most 8000 × 4000 pixels): every pixel belongs to exactly one class and is a cell in station and height
   through the calibration.
5. **Names**: a confirmed name first, else the single legend entry of the class. Several different entries →
   `<layer or colour> (mehrdeutig)`; no entry but a layer → `<layer name> (Ebene)` (the layer name without its leading
   numbers); neither → `<colour> (ohne Legende)`. These stay marked until the user names them; never guessed. Labels
   written inside an area (e.g. `qw`) are counted per class and shown with the abbreviations the drawing explains
   (`Weichselzeitlich (qw)`).

On the page the block *Farbflächen* lists each class with its colour, layer, legend entries and Zusatz, its share of
the plot, the labels written inside it, a name field (pre-filled with the legend entry or the layer name) and
*keine Schicht*;
*Flächen als Boden übernehmen* stores the raster with the names in the workspace (`<id>.boden.npz` next to the PDF,
removed with it). From then on the **ground** comes from the areas: the face of each ring is the circle-area share of
every colour run at its station (§3 of 07); a part of the circle without colour is *ohne Farbe* (e.g. hatched units).
The **axis** still comes from the lines of §2.2, the Trasse or the measured rings: the areas carry no tunnel. The
analysis report names the source (`boden: pdf-flaechen`, `boden_legende`), the model draws one body per connected
colour strip in the colour of the drawing, and the page draws the same strips.

### 2.4 Boreholes labelled in the Längsschnitt

The analysis also lists every labelled exploration point with its station (GT19): codes `B`, `BK`, `KB`, `KRB`,
`RKS`, `BS`, `GWM`, `SCH`, `DS`, `DPH`, `CPT` with a number and an optional year (`B 12/20`, `DS 3/21`), kept as
written; the station is the middle of the label through the calibration. The middle of a label is not the borehole
column: the **uncertainty** is half the label width in metres of station — at a strong vertical exaggeration this
reaches tens of metres. The code does not say what kind of exploration it is (a `DS` is a cone penetration test in
one report and something else in another): `aufschlussart` stays empty. *Als Bohrungen übernehmen* writes the
chosen ones as the Thema `bohrungen` (Kennung and station) with every station marked `unsicher:station=±… m`; the
result belongs to the PDF and is removed with it. Offset, Ansatzhöhe and layers come from the report (Thema
`bohrprofile`, e.g. the borehole logs read by Ground Model) or a table. A borehole window narrower than the
uncertainty is excluded (07 §4).

Measured on the synthetic P00 drawing with colour areas (`p00.laengsschnitt_flaechen_pdf`, 20-m pieces, legend
column, grey lining without legend, axis in single dashes, grid to the Gelände, a white mask, a coloured box in the
title block): all four layer names from the legend, every base within 10 cm, the face shares within 1 percentage point
of the circle-area weighting of the drawn layers, the ambiguous colour (`mehrdeutig=True`) marked; with CAD layers
(`ebenen=True`: Ton drawn in the colour of the sand, legend boxes in another shade, an area with a layer but no legend)
both units apart with their legend names, the extra line and the explained abbreviation read, the layer-only area named
`Kalkstein (Ebene)` and left open; Firste/Sohle found
at the outer ring diameter and the axis from the dashes within 15 cm, the ten borehole stations within their
uncertainty (`tests/test_laengsschnitt_flaechen.py`). Not read: hatching (it is what tells apart units that share a
colour), text inside the areas as unit names.

### 2.5 Lageplan: station and offset of the boreholes

Without coordinates the most exact position of a borehole is its symbol in the **Lageplan**, measured against the
stationing of the axis (GT21). A Lageplan as PDF is uploaded to the Thema `bohrungen` (format `pdf`,
`groundtunnel/lageplan.py`) and read in three steps:

1. **Station series**: labels such as `0+100.000`, grouped by CAD layer (when the PDF carries layers) and font size,
   ordered by station, with the spacing of two labels fitting the station difference (one scale, ±10 %). A label
   that does not fit is named, not dropped silently. A plan often carries several series (new and old stationing, a
   band of the height plan); all are shown and the one whose range fits the Längsschnitt of the project is proposed.
2. **Axis**: every label stands on its station tick, a straight line in the writing direction; when two series draw
   their ticks almost at the same place, the tick on the label's layer counts, else the one closest to the label.
   The axis is the line style (colour, width, layer) that crosses the ticks at a fixed distance from the labels;
   when the tube or another line of the drawing crosses as often, the one at the inner end or the middle of the tick
   counts (a station tick starts at the axis or stands centred on it). Each crossing is a point of the axis with a
   known station; two lines of the axis style side by side are told apart by the straight line between the
   unambiguous neighbours. Between two points the **drawn axis line is followed** (shortest way along lines of that
   style, small gaps of a dashed line bridged), so the station runs with the arc length through a curve; a point that
   does not fit the scale of the rest is named and not used. Where the line cannot be followed the chord counts and
   this is marked (`sehnen`); before the first and after the last fitting mark the station is continued along the line
   by the scale (`fortgeschrieben`, marked), beyond the end of the drawn line along its tangent (marked).
3. **Exploration points**: the codes as in the Längsschnitt (§2.4). A label block is the code and the lines of the same
   colour right below it (`+ GWM`, `(entfallen)`). The symbol is the end of a reference line (a polyline in the code's
   colour, also drawn as a narrow filled area, starting at the block), else the nearest symbol beside it (in the code's
   colour when it is coloured). A symbol is a circle, triangle or square, filled or only outlined; touching parts of
   one colour are one symbol, white-only shapes (masks behind labels) and narrow filled areas are none. Its point is
   the crossing of its **crosshair** when it has one, else its centre. Station and **offset** (right of increasing
   station positive) are the projection of that point on the axis; the uncertainty is two points of the drawing in
   metres plus the largest deviation of the axis points from the scale. A code found several times counts where it
   is closest to the axis; `(entfallen)` is marked and not chosen by default; a point farther from the axis than three
   times the label distance is marked *vermutlich eine andere Ansicht* and not chosen by default.

The page shows the series to choose from, the plan with the axis as read and every point, a high-resolution crop
around the chosen point, and the table. *Als Bohrungen übernehmen* writes Kennung, station and offset as the Thema
`bohrungen`, every station marked `unsicher:station=±… m (Symbol im Lageplan, …)` and the notes kept. When a borehole
also has a station from the Längsschnitt labels, the more precise one holds and the other is noted when they disagree
beyond both uncertainties ([07 §2](07_ring_table_and_windows.md)).

Measured on the synthetic P00 plan (`p00.lageplan_pdf`, scale 1:2500, an 800-m curve, an old stationing 6 m off on
another layer with its own ticks, a band without axis, a misplaced label, the tube in the style of the axis, a
second line 1.2 m beside the axis, circles and triangles with crosshairs, a reference line with a bend and one drawn as
a filled area, a white mask, a black borehole next to a blue sounding, `(entfallen)`, a repeated and a far-away code):
the new stationing proposed, axis deviation below 0.2 m, every station and offset within 0.3 m of the truth, the
misplaced label, `(entfallen)` and the far-away code marked (`tests/test_lageplan.py`, with an ablation of each rule).
A real CAD plan was checked against the labels of its own Längsschnitt outside the repository (project data and
figures stay out, GT7); a large plan takes some seconds to read.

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

Without any of them the analysis stops with a message: the position of a ring is never guessed.

A station from the TBM data is checked against the **sequence of the rings** (GT47c). A logger can hold an old
Tunnelmeter while the machine stands still, and the median of such a ring lies many metres from its neighbours. Rings
follow each other at a steady distance, so the running median of their steps and of their stations (41 rings, fewer
towards the ends) gives the place a ring belongs to; a ring more than two ring widths off takes that place, and the
report names how many and how far. Smaller differences stay as logged. The distance comes from the data, not from the
ring width of the project, so a change of the ring width is no outlier (GT49). The station of a ring is the median of its
**boring** records, the middle of the stroke; the standstill afterwards, at the end of the ring, no longer pulls it.

The ground is taken
at the **cutterhead** while the ring is bored: `station_schneidrad = station_ring + direction × abstand_schneidrad_ringbau`
(D2.1 of the thesis plan; without the distance the ring's station is used and the report says so).

Boreholes with coordinates are projected on the Trasse polyline: their **station and lateral offset** follow (right
of the direction of rising station positive). This fills the gap the thesis plan names (offsets missing in the
exports, D3.1). Without a Trasse the **surveyed ring centres** (Thema `ringbau` with `rechtswert`, `hochwert`) are the
line (GT47c): the offset is then to the driven axis and is not corrected a second time (§3.1). A point beside a gap in
the rings (more than five ring widths) or beyond their end gets no station from them, and single rings far beside
their neighbours are left out as survey errors.

**Coordinates hold before an approximate station** (symbol in the Lageplan, label in the Längsschnitt; GT47c); the
replaced station is noted when it lies outside its own uncertainty. A station without uncertainty (a table) stays and
a difference above 5 m is noted. When every borehole with coordinates lies more than 200 m beside the axis, the
report asks for the coordinate system (UTM and Gauß-Krüger differ by such amounts).

### 3.1 Driven position (navigation)

The Längsschnitt gives the **design** axis. Where the machine drove off it, the face composition and the offsets are
those of another place. `navigation.py` (GT47) uses the deviation per ring, first available of:

1. `lageabweichung_horizontal` / `lageabweichung_vertikal` (mm) in the ring build data, at the station of the ring;
2. the same Größen in the TBM data, median per ring while advancing, at the station of the cutterhead;
3. the offset of the surveyed ring centres from the Trasse (lateral only).

Positive is right in the direction of drive and up; `navigation_vorzeichen_h` / `_v` = −1 turns a source with the
other convention. Then: height of the axis = design height + vertical deviation (not when the heights are already
surveyed), offset of a borehole = offset to the design axis − lateral deviation at its station. A borehole keeps the
original as `versatz_sollachse`. Beyond the driven rings nothing is known and the design axis holds. Deviations above
2 m are reported as a probable unit error. The report has `navigation` (source, median and largest deviation, what
was corrected); `navigation` = `nein` computes on the design axis, which shows how much the position matters.

### 3.2 Ring clock (which ring was bored when)

A logger that misses a value often repeats an old one. When the **ring number** stands still, one ring collects the
records of many others and those stay empty; when the **Tunnelmeter** stands still, the ring lies in the wrong place.
Neither shows in the statistics of a single column. `ringuhr.py` (GT47d) uses a physical condition: while the machine
advances, the Tunnelmeter moves with the distance bored, the sum of the Vortriebsgeschwindigkeit over time.

1. **Anchors** are the records while advancing whose Tunnelmeter follows the distance (slope 0.6–1.4 over ±0.1 m) and
   does not jump back in time (longest non-decreasing sequence).
2. Between anchors the Tunnelmeter follows from the distance bored.
3. The **limits of the rings** in Tunnelmeter come from the rings whose number and anchors agree over about one ring
   width. The width is the one bored, read from the data (GT49): a second ring width, skipped numbers or a jump of the
   station datum are not held values.
4. A ring number is held when more than two ring widths were bored under it and records of it lie more than one ring
   beside their Tunnelmeter: its records go to the ring of their Tunnelmeter. All other ring numbers stay as logged.

It needs `zeit`, `ring`, `station` and `vortriebsgeschwindigkeit`, and does nothing when fewer than half of the records
are anchors (another unit, too coarse a raster). The report has `ringuhr` (share of anchors, corrected records, held and
newly filled rings, and under `ringe` every correction with logged ring, new ring and number of records) and a hint; `ringnummer_pruefen` = `nein` keeps the logger as it is. The input files are never
changed. A second count of the rings, such as the navigation system, is the independent check: compare the ring in
progress when a ring is first surveyed.

## 4. Straightened 3D model (IFC 4.3)

`modell.py` (GT16). The alignment is laid straight: **x = Station − reference station**, y across the axis (left
positive), z = height in m NHN; curves in plan disappear, the Gradiente stays. It is a representative model, not a
model in place: no georeference, the reference station and the rule are in the Pset of the site.

| Content | IFC | Geometry | Properties |
|---|---|---|---|
| Layers of the Längsschnitt (or interpolated from boreholes) | `IfcGeomodel` ⊃ `IfcGeotechnicalStratum` (Description *Modelleinheit*) | closed body per continuous piece, extruded across the model width; exact contacts (shared boundaries) | `CPset_Schicht`: name, class (prognose / interpretation), station range, source |
| Tunnel | `IfcBuildingElementProxy` ObjectType *Tübbingring* (one per ring) or *Tunnelröhre* | hollow cylinder between outer and inner ring diameter along the Gradiente | `CPset_Ring`: ring, stations, layer at the face and its shares, window, medians of TPI, FPI, SE, penetration … |
| Boreholes | `IfcBorehole` ⊃ `IfcGeotechnicalStratum` (*Bohrsaeule*) | column per layer at its offset | `CPset_Bohrschicht`: layer, ground class, top, base, station, offset |
| Soundings (CPT, DPH) | `IfcBorehole` ObjectType *Sondierung CPT* / *Sondierung DPH* (no IFC class for soundings) | thin column from the Ansatzpunkt to the Endteufe at its offset | `CPset_Sondierung`: art, station, offset, GOK, Endteufe, face depths, coverage, median and IQR of q_c, f_s, R_f or N10 at the face, hints; `CPset_Sondierung_Werte`: each curve as `IfcPropertyTableValue` (depth → value), [07 §5](07_ring_table_and_windows.md) |
| Borehole windows (primary width) | `IfcBuildingElementProxy` ObjectType *Bohrungsfenster* | box around the face, green = reference, red = excluded, transparent | `CPset_Bohrungsfenster`: id, half-width, valid rings, reason, layer, TPI median |

Every body is a closed triangle mesh (`IfcTriangulatedFaceSet`, each edge once in each direction), with positive
volume; the layer volumes add up exactly to width × ∫ (Gelände − model base) dS; the file is valid
(`ifcopenshell.validate`) and in **METRE** (`tests/test_modell.py`). The page shows the same geometry
(`modell/vorschau.json`) with three.js (MIT, vendored in `groundtunnel/web/vendor/`, no CDN, GT10): layers cut open
(front half away) so that the rings show, rings coloured by the layer at the face, vertical exaggeration 1–20×.

**Selecting** (GT52): a click outlines the body and opens its values in a panel **inside the viewer**, on the right as in
GroundModel. The viewer is as high as the window allows, so nothing has to be scrolled. The values stand in groups
(Boden, Referenz, Lage, Maschine, Messung, Daten) with the name and unit of the Data Dictionary; a value without a label
stands under *Weitere*, never missing. A Bohrung shows its whole column; its name stands over the model and can be
clicked, because the columns are thinner than a pixel when the whole drive is in view. *Heranholen* moves the camera,
*‹ Ring ›* goes along the drive, *Ganze Trasse* goes back. Dragging turns the model and selects nothing; Esc closes.

### 4.1 Export set and Fragments (.frag)

`python -m groundtunnel export --arbeit <workspace> --ziel <folder>` (`groundtunnel/export.py`) copies the last run of
`auswerten`, sorted by kind of file; nothing is computed again:

```text
<ziel>/ifc/modell.ifc                    the straightened model (§4), borehole windows included
<ziel>/frag/modell.frag                  the same as Fragments of That Open
<ziel>/json/bericht.json, vorschau.json  report of the analysis (sources, rules, windows) and preview geometry
<ziel>/csv/ringtabelle.csv, fenster.csv, bohrungen.csv
<ziel>/parquet/ringtabelle.parquet, fenster.parquet     for Ground ML
<ziel>/LIESMICH.md                       what lies where, with the sha256 of every file
```

The `.frag` is written by `werkzeuge/frag/ifc_zu_frag.mjs` with `@thatopen/fragments` 3.6.0 and web-ifc 0.0.77
(exact versions in `werkzeuge/frag/package.json`, the same as the viewer of GroundModel); it adds the geotechnical
classes the importer drops otherwise (`IfcBorehole`, `IfcGeomodel`, `IfcGeoslice`, `IfcGeotechnicalStratum`,
`IfcGeographicElement`) and keeps the property sets. It needs Node and, once, `npm ci` in `werkzeuge/frag` (a
development step, not part of the app: GT10). Without them only the `.frag` is missing, and `LIESMICH.md` says so.
Measured on P00: IFC 4.5 MB → `.frag` 0.6 MB with 45 layer bodies, 10 boreholes, 510 rings, tube and windows and all
property sets. Without a Längsschnitt the layers come from the boreholes (linear between them, class
*interpretation*); from a colour PDF they come from its areas: the three sources give three exports of the same drive.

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
| `POST /api/laengsschnitt/pdf/{id}/flaechen` | take over the colour areas of a page as the ground `{seite, namen: {colour: name}, ignorieren: [colour]}` (§2.3); 422 for a colour not on the page or when every colour is ignored |
| `DELETE /api/laengsschnitt/pdf/{id}/flaechen` | discard the taken-over colour areas of that PDF |
| `POST /api/laengsschnitt/pdf/{id}/bohrungen` | take over labelled boreholes `{seite, auswahl?}` as Thema `bohrungen`, stations marked uncertain (§2.4); 422 when none is chosen |
| `GET /api/lageplan/pdf/{id}` | analysis of a Lageplan uploaded to `bohrungen` (`?seite=`): series with axis, proposal, exploration points per series (§2.5) |
| `GET /api/lageplan/pdf/{id}/bild` | the page of the Lageplan as PNG (cached in the workspace) |
| `GET /api/lageplan/pdf/{id}/ausschnitt` | a crop `?x0=&y0=&x1=&y1=` (PDF points, at most 2000) in high resolution, to check a symbol |
| `POST /api/lageplan/pdf/{id}/uebernehmen` | take over `{seite, reihe, auswahl?}` as Thema `bohrungen` (station, offset, marks); without `auswahl` all but *entfallen* and far away; 422 for an unknown series or code |

## 6. P00 and the demo

`p00.py` builds a synthetic slurry-shield drive from the schema only (GT7): 500 rings of 2 m from station 1000 to
2000, four layers (Auffüllung, Geschiebemergel, Quartärer Sand, Tertiärer Ton), a Längsschnitt as a table **and** as a
vector PDF (grid, labels, borehole columns, title block), a Trasse with an 800 m curve in plan, surveyed ring
centres, ten boreholes (one 40 m off the axis) whose layers deviate from the section with the distance to the
boreholes (the section is a prediction), and TBM data whose torque and thrust per penetration follow the ground at
the face (Mergel about 420 kNm/(mm/U), sand about 170) while the operator changes the cutterhead speed, and shift
logs (Vortrieb in blocks of five rings, a tool change at ring 210, a maintenance at 320, a downtime at 400; shift and
remark are in the file only to show that they stay in the workspace, GT26).
`python -m groundtunnel demo` takes every proposal over as a click would and, with `--rechnen`, computes everything.
The tests use the same drive.

**Logger with time only** (`p00.tbm_nur_zeit`, `p00.tbm_csv_nur_zeit`, GT28): the same drive as many real exports
deliver it, without ring, station and operating mode, only the time and the state signals `Vortrieb aktiv` /
`Ringbau aktiv` (1/0). The time runs in UTC and is written as local time without a zone, so across the change to
winter time one hour repeats (`beginn` e.g. 24.10.2026). The disturbances are fixed and listed in
`p00.STOERUNGEN`: the spacing of the records changes, a halt in the middle of boring, standstills after the ring
build, one record with both signals on, five duplicated records, the error value −1 in the support pressure, two
records swapped, and the logger off from the middle of ring 300 to ring 302. The truth (`_ring`, `_zustand`,
`_zeit_utc`) stays in the frame for tests and is not written to the CSV. It is the test bed for assigning rings by
time and from the machine cycles (still to be built).

## 7. Limits

- The PDF reader needs vectors and text; a scanned Längsschnitt goes in as a table.
- Colour areas without CAD layers are read by colour only: units that share a colour and differ by hatching stay one
  ambiguous class until the user names them; a borehole station read from a label is only as good as half the label
  width.
- The Lageplan reader needs a stationing with ticks and the axis drawn as lines; symbols without a code nearby and
  codes written in another way than §2.4 are not found; a plan with a station equation (two stationings on one axis)
  shows the marks that do not fit as named, not as a second scale. Scanned plans are not read.
- The model is straightened and representative: it shows the order and thickness of the layers along the drive, not
  the ground beside a curve. Lateral variation is not modelled (each layer is the same across the width).
- Ground Model's own package (IFC with boreholes) is checked and kept ([04](04_ground_package.md)) but not yet read
  into the section; the borehole tables are the input for now.
