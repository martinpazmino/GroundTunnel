# Changelog

## 0.9.0 – unreleased

- **After the thesis midterm** (GT47, Data Dictionary 0.11.0, [docs/07 §4, §6d](docs/07_ring_table_and_windows.md)):
  - windows carry `ausschluss_ohne_versatz`, the exclusions without the offset limit, so GroundML can vary the limit
    (offset study) without a new Auswertung; the report counts the windows that would be references without it;
  - `interpolation_einheit`, `interpolation_bohrungen`, `interpolation_abstand`: the layer at the face of each borehole
    interpolated linearly between its two neighbours, without the borehole itself (the way a static calculation
    interpolates), an independent baseline for GroundML; the neighbours come from all boreholes that
    reach the face, so the baseline does not change with the offset limit (`interpolation_korridor` restricts them); layer
    sequences are correlated, so repeated soil names keep the layer between them;
  - **driven position** ([docs/06 §3.1](docs/06_project_section_and_model.md)): the deviation from the design axis per
    ring (`lageabweichung_horizontal`, `lageabweichung_vertikal` in the ring build or TBM data, else the surveyed ring
    centres) moves the axis height and the offsets of the boreholes, so the face is computed where the tunnel is; a
    borehole keeps `versatz_sollachse`, the report has `navigation`, parameter `navigation` = `nein` turns it off;
  - **positions checked against measurements** (GT47c, [docs/06 §3](docs/06_project_section_and_model.md)): the
    coordinates of a borehole hold before a station read from a Lageplan or a label; without a Trasse, boreholes are
    projected on the surveyed ring centres; a ring whose logged station lies more than two ring widths from the sequence
    of its neighbours takes the place of the sequence; the report asks for the coordinate system when every borehole
    lies more than 200 m beside the axis;
  - **ring clock** (GT47d, [docs/06 §3.2](docs/06_project_section_and_model.md)): where the logger holds an old ring
    number or Tunnelmeter while the machine advances, the records go to the ring their distance bored belongs to; the
    report has `ringuhr`, parameter `ringnummer_pruefen` = `nein` turns it off;
  - Data Dictionary and schemas are always checked out with LF: the byte comparison with GroundML holds on Windows;
  - support pressure holding: `stuetzdruck_abweichung` (crown pressure minus the set value at the crown: the machine's
    set value with its reference height, else the planned operating pressure `soll` of the band) and
    `stuetzdruck_haltung[soll|median]` (share of boring records more than the tolerance, default 0.1 bar, off the set
    value or off the ring median).
- **Project file** (GT53, [docs/02 §8a](docs/02_inputs_by_thema.md)): *Projekt sichern* writes the whole project as one
  file, *Projekt öffnen* checks every file (sha256) and opens it in a folder without a project, never over another one;
  also `projekt-sichern` and `projekt-oeffnen` on the command line. The file holds all project data. An inherited path
  with an unknown address scheme is now checked like any other path.
- **Explanations** (GT54, [docs/03 §6](docs/03_data_dictionary.md)): a **?** beside values and steps opens a card with
  meaning, computation, caution and sources with page and state; *Erklärungen und Begriffe* in the menu lists the cards
  and a glossary. No value or package changes.
- **Chain check** ([docs/08](docs/08_example_drive.md)): `werkzeuge/kette_pruefen.py` passes the example drive through
  the present code of the three apps and names what gets lost or no longer matches the stored examples.
- **3D-Modell: the values of a clicked body stand in the viewer** (GT52, [docs/06 §4](docs/06_project_section_and_model.md)), in a
  panel on the right with names and units, no longer below the window; the selection is outlined, the Bohrungen have clickable
  names, and turning the model no longer selects.
- **What was drilled and what is a forecast** (GT51, [docs/07 §2](docs/07_ring_table_and_windows.md)): the Längsschnitt is
  hatched below the ends of the boreholes; ring values name the source of their colour and are filled only where a
  borehole observed the unit; the report counts the rings below the borehole ends (`ringe_unter_endteufe`).
- **One verdict per package** (GT50): an inherited path outside the package is a finding and is not read;
  `tests/test_paketvertrag.py` holds the same cases as in GroundML.
- **Package from GroundModel** (GT50): coordinates whose system cannot be compared (the package or the project names
  none) and blow counts that are lower bounds (">50") are named as hints; starting in the network without a password
  prints a warning.
- **Input and server** (GT50): a station `0+800,00` in a column in km is 800 m, not 800 km, and `-0+050` keeps its sign;
  overlapping layers of a borehole and gaps between them are named, and an overlap at the face excludes the window; the
  report counts marked records in the medians, repeated times, mixed time zones, far boreholes in the section and a
  pressure sensor that drops out; a ring list with a missing ring no longer stretches the ring before; page and package
  say when the evaluation is older than its input; damaged ZIP and project files give a message; requests that write are
  refused from other sites; text cells that look like formulas are escaped in the CSV files.
- **Which ring a record belongs to, corrected** (GT49, [docs/06 §3.2](docs/06_project_section_and_model.md)): the ring
  clock and the sequence of the rings read the ring width from the data, so a second ring width, skipped numbers or a jump
  of the station no longer rewrite correct records; the report lists every correction (`ringuhr.ringe`); records with a
  station but no ring number go to the ring around the cutterhead instead of half of them to the next; boring records
  without a ring are counted; the place of a ring comes from its boring records only; `geo_quelle` says `beobachtung`
  only where the borehole shows the unit of the ring. Results have to be computed again.
- **Event minutes corrected** (GT48, [docs/07 §6c](docs/07_ring_table_and_windows.md)): simultaneous events of one class
  count once in `ereignis_dauer[...]` instead of being added up; a ring before a logger gap (missing ring numbers) no
  longer gets the time and the events of the missing rings, its minutes stay empty with `ereignis_deckung` = `nein`.
  Results with alarm minutes have to be computed again.
- **Event coverage per ring** (GT46, Data Dictionary 0.10.0, [docs/07 §6c](docs/07_ring_table_and_windows.md)): rings
  outside every report period of the alarm or message reports get `ereignis_deckung` = `nein` and empty
  `ereignis_dauer[...]` instead of 0 min; report periods from `bericht_beginn`/`bericht_ende` (written per PDF by
  `alarme`) or per input file. The package for GroundML carries the column in the ring table.
- **Complete Beispielvortrieb** (GT45, [docs/08](docs/08_example_drive.md)): BK 17 in the Beckenton and BK 3 out of
  a layer boundary (three or more windows per soil class, no mixed face), Geschiebemergel and Beckenton further apart
  at the cutterhead, 13 short downtimes in the shift logs, no gaps in logger or shift logs, every alarm classified:
  GroundML rates every workflow possible and `lernen` ends without a hint.
- **Scripts with a version** (GT44): the page names every file of `/static/` with `?v=<hash of its content>`, so
  after an update the browser never mixes old and new scripts.
- **Weiter in GroundML from the header** (GT43, [docs/04 §4](docs/04_ground_package.md)): after an Auswertung the
  GroundML button of the family switch hands over the package of this run directly; `server --beispiel` recreates the
  example when it was computed with another Data Dictionary, so the family shows one example; page and scripts with
  `Cache-Control: no-cache`.
- **Downtime from the machine Advance Reports** (GT42, Data Dictionary 0.9.0, [docs/07 §6c](docs/07_ring_table_and_windows.md)):
  the standstill time of each report reaches the ring table as `maschinenbericht_stillstand` with its coverage
  `maschinenbericht_deckung`, for projects without shift logs; rings without a report stay empty.
- **Support pressure at the crown** (GT41, Data Dictionary 0.8.0, [docs/07 §6d](docs/07_ring_table_and_windows.md)): each
  sensor referred to the crown from slurry density and sensor heights; band smin–smax per station range and share of
  records outside it per ring; a hint when the sensors disagree beyond the density error.
- **Downtime per ring** (GT40, Data Dictionary 0.7.0, [docs/07 §6c](docs/07_ring_table_and_windows.md)): minutes per
  activity from shift logs and per event class from events, and the coverage by shift logs, in the ring table.
- **Alarm reports (PDF) → Thema ereignisse** (GT39): `python -m groundtunnel alarme` writes a CSV that maps and classifies
  without manual work.
- **Error values per column** (GT37): `fehlwerte` in the mapping (profile, API, stapel) → empty value, mark
  `fehlwert:<ziel>=<raw>`. The page has a *Fehlwerte* field per numeric column; the profile proposes them again.
- **Machine reports (PDF) as a ring list** (GT36, [docs/07 §6b](docs/07_ring_table_and_windows.md)): `python -m
  groundtunnel berichte` reads advance reports of a known layout (first: English labels) with provenance and doubts.
- **Data Dictionary 0.6.0**: Thema `ereignisse` (machine events, GT34) with a classification profile and a table in the
  package for GroundML (time, duration, ring, class, code; never the text); P00 has seven events. New machine Größen:
  set-points, chamber level, dry mass, drive current, crusher pressure, backup pulling force (GT35). GroundModel and
  GroundML must name `ground-dict@0.6`.
- **Large exports in batches** (GT33, [docs/02 §6a](docs/02_inputs_by_thema.md)): `python -m groundtunnel stapel`
  reads CSV or a ZIP of CSV in blocks into Parquet parts with one report; normalisation about 12 × faster (caches for
  category names, unit factors and name normalisation).
- **Rings from the machine cycles** (GT31, [docs/07 §6a](docs/07_ring_table_and_windows.md)): `python -m groundtunnel
  zyklen` writes a ring list from a logger with time only (cycles, gaps with estimated missed cycles, doubts, anchors);
  `zyklen.vergleich` reports the agreement with a reference (GT32).
- **Time quality of logger data** (GT30, [docs/02 §6](docs/02_inputs_by_thema.md)): `doppelt:datensatz`, the report
  section `zeit` (spacing, gaps, backward steps and jumps), `zeit.nach_utc` (repeated hour resolved from the order)
  and `zeit.raster`.
- **Rings by time** (GT29, [docs/07 §1](docs/07_ring_table_and_windows.md#1-ringtabelle)): TBM data with time only are
  assigned to the rings of the ring list by the interval Beginn Vortrieb – Ende Ringbau; records outside or in
  overlapping intervals stay without ring and are counted; `ring_regel` in the report.
- **Operating mode from the state signals of the control** (GT28, [docs/07 §1](docs/07_ring_table_and_windows.md#1-ringtabelle)):
  `vortrieb_aktiv` / `ringbau_aktiv` give *vortrieb*, *ringbau*, *stillstand* or a marked *widerspruch* per record when
  the TBM data have no column `betriebsart`; the rule used is in the report.
- **Data Dictionary 0.5.0**: Größen `vortrieb_aktiv`, `ringbau_aktiv` (Thema `tbm_sensoren`). GroundModel and GroundML
  must name `ground-dict@0.5` too.
- **P00 logger with time only** (`p00.tbm_nur_zeit`, `p00.tbm_csv_nur_zeit`, [docs/06 §6](docs/06_project_section_and_model.md#6-p00-and-the-demo)):
  no ring, station or operating mode; changing record spacing, change to winter time, halt during boring,
  standstills, contradictory signals, duplicates, error value −1, swapped records and a logger gap, with the truth
  for tests.
- `.gitattributes`: `beispiel/** -text`, so a checkout or commit under Windows never changes the bytes the
  manifest of the example pins (as in GroundML).

## 0.8.0 – 2026-12-09

- **Beispielvortrieb, the main example of the Ground Family** ([docs/08](docs/08_example_drive.md), GT27): an
  invented Mixschild drive of 900 rings with 16 Bohrungen from GroundModel's real package (`beispiel/groundmodel/`),
  a Längsschnitt that misses a Sandlinse, a Datenlogger that reacts to the support pressure, tool change, maintenance,
  downtime, a pressure step of the operator, gaps in logger and shift logs, shift logs as Excel. `python -m groundtunnel
  server --beispiel` (own workspace `./arbeit_beispiel`), `python -m groundtunnel beispiel --arbeit <dir>`,
  `POST /api/beispiel`, `?beispiel=beispielvortrieb`; an empty workspace offers it; the family switch opens the same
  example in GroundModel and GroundML. `werkzeuge/beispiel_kette.py` rebuilds the chain across the three repositories.
- 3D model and IFC: a unit whose class colour is taken gets the next palette colour that is visibly different from those already given (two cohesive units were both brown-yellow).
- **Data Dictionary 0.4.1**: the soil classes GroundModel writes (Geschiebemergel, Bänderton, …) are aliases of the
  grouped `bodenklasse`; before, they were marked *kategorie_unbekannt*.

## 0.7.1 – 2026-12-09

- **Shift logs in the package for GroundML** (GT26, [docs/04 §5](docs/04_ground_package.md)): Thema `schichtberichte`
  with time, ring, station, activity and tools changed only; shift, remark, downtime reason and observed geology stay
  in the workspace; marks keep their kind, not the value read. Without shift logs the package says so. GroundML uses
  them to attribute a deviation from the expected band to the machine or the operation.
- P00 has synthetic shift logs (`p00.schichtberichte_csv`, in the demo): Vortrieb in blocks of five rings, a tool
  change, a maintenance and a downtime.

## 0.7.0 – 2026-12-08

- **Package for GroundML** ([docs/04 §5](docs/04_ground_package.md), GT24): `python -m groundtunnel paket-ml --ziel
  <folder>`, `GET /api/paket/ground-ml` (ZIP) and the button *Paket für GroundML* in the *Auswertung* write the last
  run as `ground-package/0.1` for `ground-ml`: Themen `ringtabelle` and `bohrungsfenster` (Parquet), the report, and
  the Ground Model packages the run took tables from as `inherits` with their files and `herkunft.json`. Built beside
  the target and moved into place after the check; 409 / exit code 2 before the first run or into a folder that is not
  empty. The family switch in the header names GroundML.
- **Weiter in GroundML** (GT25): `POST /api/paket/ground-ml/weitergeben` keeps the package one hour under a token
  (`/paket/<token>/…`, no password, CORS) and the button opens GroundML's page with `?pkg=`; `GROUNDTUNNEL_GROUNDML`
  (default `http://localhost:8700`); the family switch links GroundML.
- **Data Dictionary 0.4.0** ([docs/03 §5](docs/03_data_dictionary.md)): the Ringtabelle and the Bohrungsfenster are a
  full contract for GroundML. New Größen `station_ring`, `station_unsicher`, `ringe`, `versatz_bekannt`,
  `laengsschnitt_einheit`; position and machine values belong to both result Themen; rule 4 (one name, one Größe) only
  for Themen read from files. A test checks every column of both tables against its Thema. Packages now name
  `ground-dict@0.4`; GroundModel and GroundML move with it.

## 0.6.0 – 2026-12-07

- **Direct connection to Ground Model** ([docs/04 §4](docs/04_ground_package.md), GT23): GroundModel's *Modell* step
  opens GroundTunnel with `?pkg=<manifest>`; the page fetches the package from GroundModel (CORS, the server stays
  without network, GT10) and hands it to `POST /api/baugrundmodell/dateien`. A valid package's tables become inputs of
  the Themen `bohrungen`, `bohrprofile`, `sondierungen` without a manual mapping (columns named by the Größe, in the
  dictionary's unit), marked where GroundModel says *ungeprüft*; coordinates in another EPSG than the project's are not
  taken. A newer package of the same project replaces the older one with everything taken from it; removing a package
  removes its inputs. The ZIP upload does the same.
- `ground-package/0.1`: `crs` may be `null` when the package holds no coordinates (local system, positions by Station).
- Layers or sounding values of one Kennung from two inputs: the first taken holds, the other is noted
  ([docs/07 §2](docs/07_ring_table_and_windows.md)).
- **Page in the design of the Ground Family**: the header of GroundModel (five steps with their state, the family
  switch GroundModel / GroundTunnel with the link back to the project, menu), the Themen of the step in a side panel,
  the same dark colours and buttons; a band reports the handoff.
- `p00.groundmodel_paket()`: the package GroundModel would write for P00, for tests and the demo.

## 0.5.0 – 2026-12-06

- **Lageplan as PDF** ([docs/06 §2.5](docs/06_project_section_and_model.md), GT21): uploaded to the Thema
  `bohrungen`; station series by CAD layer and font size (several stationings and a band of the height plan shown, the
  one fitting the Längsschnitt proposed, labels that do not fit named); the axis as the line crossing the ticks at a
  fixed distance (the tick on the label's layer when two stationings overlap, the line at the tick's inner end or
  middle when the tube crosses as often), followed between the marks along the drawn line and continued by the scale
  or the tangent where marked; borehole symbols by their reference line (with a bend, or drawn as a narrow area) or
  beside the code, circles and triangles filled or outlined, the crosshair as the point; station, offset and
  uncertainty per code, `(entfallen)` and far-away codes marked and not chosen by default. The page shows the plan with
  the axis and the points, a high-resolution crop per point and the table; taken over on a click.
- Bohrungen from several sources: the more precise station holds (Lageplan before a label in the Längsschnitt), the
  other is noted when they disagree beyond both uncertainties.
- Data Dictionary 0.2.2: Thema `bohrungen` also accepts `pdf` (Lageplan).
- Borehole windows: a borehole that ends above the invert and observes less of the face than the dominance
  threshold needs is no reference (`Bohrung erfasst nur … % der Ortsbrust`); its layer would not be an observation.
- Synthetic `p00.lageplan_pdf()` for tests and the demo.
- **Soundings** (Sondierungen, [docs/07 §5](docs/07_ring_table_and_windows.md), GT22): Data Dictionary 0.3.0 with the Thema
  `sondierungen` (q_c, f_s, R_f, N10 per depth; position and Ansatzhöhe from `bohrungen`, e.g. the Lageplan); values at
  the face (median, IQR, coverage) in `sondierungen.csv`; context in the ring table and the borehole windows, never a
  reference and no window of their own; in the IFC as `IfcBorehole` *Sondierung CPT/DPH* with the curves as
  `IfcPropertyTableValue`; in the 3D view and the export. P00 has four synthetic CPT.
- **Export set** by kind of file (`python -m groundtunnel export`, [docs/06 §4.1](docs/06_project_section_and_model.md)):
  `ifc/`, `frag/`, `json/`, `csv/`, `parquet/` and `LIESMICH.md` with the sha256 of every file; the model also as
  **Fragments (.frag)** of That Open (`werkzeuge/frag`, exact versions, geotechnical classes kept).

## 0.4.0 – 2026-12-05

- Längsschnitt with **colour areas** ([docs/06 §2.3](docs/06_project_section_and_model.md), GT18): the layers drawn as
  filled areas are read as a raster in station and height; names from the legend (a column of boxes outside the
  plot; title block and overview maps do not count); white and black never a layer; colours without a legend entry
  drawn underneath and kept as *ohne Legende*; a colour with several legend entries stays *mehrdeutig* until named;
  a colour marked *keine Schicht* (Tübbing, symbol) takes the nearest layer colour; taken over on a click as the
  ground at the face, in the model and on the page in the colours of the drawing.
- Data Dictionary 0.2.1: a Bohrungen head table with Ansatzhöhe but no position is accepted; entries of one borehole
  from several sources complement each other, contradictions are noted. The PDF analysis is read again after an
  update of the app.
- Colour areas as classes of colour and **CAD layer** when the PDF carries layers (GT20): legend matched by layer, one
  code colour per class in the raster, layer-only classes named `(Ebene)`, legend extra lines (Homogenbereich),
  labels inside each area and the abbreviations the drawing explains.
- **Boreholes labelled in the Längsschnitt** ([docs/06 §2.4](docs/06_project_section_and_model.md), GT19): Kennung and
  station with its uncertainty (half the label width), taken over as Thema `bohrungen` with every station marked; a
  window narrower than the uncertainty is excluded ([docs/07 §4](docs/07_ring_table_and_windows.md)).
- PDF lines: dashes drawn one by one and lines interrupted for labels are joined; the grid is found by its regular
  spacing however far each line reaches; Firste and Sohle at the excavation or the outer or inner ring diameter, the
  tunnel in several pieces; fragmented fills no longer merged into one envelope.
- Results derived from another Thema's file (boreholes from the PDF) are listed, downloadable and removed with it.
- Synthetic drawing `p00.laengsschnitt_flaechen_pdf()` for tests and the demo.

## 0.3.0 – 2026-12-05

- Data Dictionary 0.2 ([docs/03](docs/03_data_dictionary.md)): every Größe with class (beobachtung, interpretation,
  prognose, vorgabe) and role (Schlüssel, Sollwert, Antwort, Kontext, Label, Qualität), every Thema with source and
  time base; data catalogue as CSV; new Themen Projekt und TBM, Längsschnitt, Bohrungen, Bohrprofile and the result
  tables Ringtabelle and Bohrungsfenster; heights in `m NN` read as m.
- Projekt und TBM ([docs/06 §1](docs/06_project_section_and_model.md)): Baugrund, TBM after the machine cover sheet,
  Tübbingring, Vortrieb, parameters of the analysis.
- Längsschnitt as a table or from a vectorised PDF: calibration from the labels, candidate lines and areas, roles and
  layer names proposed, taken over on a click ([docs/06 §2](docs/06_project_section_and_model.md)).
- Axis and ring positions from ring coordinates, the ring table, TBM data or the project; boreholes projected on the
  Trasse (station and offset) ([docs/06 §3](docs/06_project_section_and_model.md)).
- Ringtabelle (medians and IQR in boring, FPI, TPI, specific energy, ground at the face by face-area weighting) and
  borehole reference windows ±5 m (±2 m, ±10 m) with exclusions ([docs/07](docs/07_ring_table_and_windows.md)).
- Straightened 3D model as IFC 4.3 (layers, rings, boreholes, windows) and on the page with three.js (vendored)
  ([docs/06 §4](docs/06_project_section_and_model.md)).
- Synthetic drive P00 and `python -m groundtunnel demo | auswerten`; decisions GT12–GT17.
- Fixed: the delimiter of German CSV files with decimal commas; required groups with instances (`schichtbasis[…]`).

## 0.2.0 – 2026-12-05

- Inputs by Thema ([docs/02](docs/02_inputs_by_thema.md)): read Excel (xlsx, xlsm) and CSV/TXT (sheet, header row,
  units row, encoding, delimiter), read values (German and English numbers, km+m stations, times, dates, categories).
- Mapping proposal to the predefined Größen of the Thema by name, unit and values, with level, reason and hints;
  ambiguous columns stay open; instances for repeated sensors (GT11).
- Normalisation into the units of the dictionary with marks in `_pruefung` (out of range, unreadable, unknown
  category, keys doubled or running back, shifts across midnight); Parquet, CSV and report `groundtunnel-eingabe/0.1`.
- Zuordnungsprofile per header signature; workspace `GROUNDTUNNEL_ARBEIT`.
- Page and API (`python -m groundtunnel server`): one section per Thema, Baugrundmodell package from Ground Model
  (safe ZIP, checked); optional password; CLI `vorschlag`.

## 0.1.0 – 2026-12-05

- Base of GroundTunnel in the Ground Family ([docs/01](docs/01_ground_family.md)).
- Data Dictionary ground-dict 0.1: 6 Themen, 55 Größen, units in 14 dimensions, schema and rules
  ([docs/03](docs/03_data_dictionary.md)).
- Handoff manifest ground-package/0.1 with checks ([docs/04](docs/04_ground_package.md)).
- CLI `python -m groundtunnel woerterbuch | paket-pruefen`.
- House rules as checks and CI; decisions GT1–GT10 ([docs/05](docs/05_decisions.md)).
