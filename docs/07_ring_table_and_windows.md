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
| `datensaetze_vortrieb` | records of the ring **in boring only**: `betriebsart = vortrieb`; else the state signals of the control (`vortrieb_aktiv = ja` and `ringbau_aktiv` not `ja`; both `ja` is a contradiction, counted in the report and not used; a missing signal is unknown, never a standstill); else `vortriebsgeschwindigkeit > 0` (and not `ringbau_aktiv = ja`); else all. The rule is in the report (`vortrieb_regel`, GT28) |

**Which ring a record belongs to** (`ring_regel` in the report, GT29): the column `ring` of the TBM data; else the station of the cutterhead (logged station + `abstand_schneidrad_station` in the direction of the drive) inside the ring, a station outside every ring gets none (GT49); else the **time**: the ring list (Thema `ringbau`) gives each ring the interval from *Beginn Vortrieb* (else *Beginn Ringbau*) to *Ende Ringbau* (else *Ende Vortrieb*, else the start of the next ring). A record belongs to the ring whose interval contains its time; at a shared boundary the new ring. Records outside every interval, or inside two overlapping intervals, keep no ring and are counted in the report; rings without start or with an end before the start are named and not used. Logger and ring list are compared in local time without a zone (the repeated hour at the change to winter time is not resolved yet).
| `<größe>_median`, `<größe>_iqr` | for every numeric Größe of the TBM data (and every instance, e.g. `stuetzdruck[oben]`): median and interquartile range over the boring records of the ring (D2.3) |
| `penetration_abgeleitet`, `drehzahl_abgeleitet` | v / n or v / p per record where the logger has no penetration or no speed (D1.3) |
| `fpi`, `tpi`, `se_rot` | per record, then median per ring: FPI = F / p [kN/(mm/U)], TPI = T / p [kNm/(mm/U)], SE_rot = 2πT / (A·p) [MJ/m³] with A the face area from the excavation diameter; only where p ≥ 1 mm/U (no division by almost zero) |
| `vortrieb_beginn`, `vortrieb_ende` | first and last boring record |
| `ortsbrust_anteil[<Schicht>]` | share of each layer of the Längsschnitt in the circular face [%] (§3); with colour areas (06 §2.3) one column per colour name, plus *ohne Farbe* for the part of the circle without a colour |
| `ortsbrust_einheit` | layer with at least 75 % of the face, else *gemischt* |
| `abstand_grenze` | distance along the station to where the dominant layer at the face changes |
| `naechste_bohrung`, `abstand_bohrung` | borehole with the smallest station distance (for the distance curves, H11/H12) |
| `fenster_id` | the reference window of the ring at the primary width; empty outside |
| `geo_quelle` | source of `ortsbrust_einheit`: `prognose` from the Längsschnitt, `interpretation` when interpolated; `beobachtung` only in a reference window whose borehole shows the same unit (GT49). Where they differ the ring keeps the source of the section and a hint names the window; the unit of the borehole is in the window table |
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
  holds (a station without uncertainty before an approximate one, the Lageplan before a label) and brings its own
  offset; the other is noted when the two differ by more than both uncertainties. Coordinates hold before any
  approximate station ([06 §3](06_project_section_and_model.md)). For offset and Ansatzhöhe the first holds and a contradiction is
  noted on the borehole.
- **Layers in heights**: Ansatzhöhe − depth; a missing `tiefe_von` is the previous `tiefe_bis`; consecutive layers of
  the same name are joined. The name is the Homogenbereich, else the description, else the grouped class. When the
  layers of one borehole come from two inputs (a table and the package of Ground Model), the input taken first holds
  and the other is noted on the borehole: two layer sequences on top of each other would be wrong. The same holds for
  the values of one sounding.
- **Ground at the face of the borehole** (step 1 of the method): the face-area weighting of the borehole's own layers
  around the axis height at its station. This is an **observation** (class `beobachtung` in `bohrungsfenster`). A
  borehole that ends above the invert gets the share *unter Endteufe* and a note. Beside it, the dominant layer of the
  Längsschnitt at the same station (prediction) for comparison.
- Without a Längsschnitt, the layers are interpolated linearly between the boreholes (an interpretation, labelled so)
  so that the rings still get a predicted ground.

**Drilled and not drilled** (GT51). `bohrungen.endteufenlinie` joins the ends of the boreholes (straight between them,
horizontal beyond the outermost; at one station the deeper one counts). Below that line nobody has seen the ground: the
page hatches it, whatever the Längsschnitt says there, and the report counts the rings whose invert lies below it
(`ringe_unter_endteufe`). It is a rule for showing: the ring table, the windows and the labels do not change.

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
6. **for an offset study** (GT47): `ausschluss_ohne_versatz` holds every exclusion except the offset limit, so a
   later step can apply any limit (GroundML ML29) without a new Auswertung; the report counts per width the windows
   that would be references without the limit (`ohne_versatzgrenze`);
7. **interpolation without the borehole** (GT47): the layers at the station of the borehole interpolated **linearly
   between its two neighbours** (the nearest borehole before and after it that describes the face, i.e. does not end
   above it, among **all** boreholes as in a drawn section, so the baseline does not depend on the offset limit of the reference; `interpolation_korridor`
   restricts the neighbours; the layer sequences of the two are correlated from top to bottom without crossing, equal
   names at the closest height first, so a soil that occurs twice in a borehole (sand, clay, sand) keeps the layer in
   between, and a layer without a counterpart pinches out towards the other borehole; at the edge the one neighbour continues horizontally), the borehole itself left out, then the face-area
   weighting and the dominance rule. This is how a static calculation or a drawn section interpolates between two
   boreholes; it is independent of the held-out borehole and serves as a baseline (`interpolation_einheit`, the
   neighbours in `interpolation_bohrungen`, the distance to the nearer in `interpolation_abstand`). The report has
   `interpolation` (corridor, `null` = all boreholes; reference windows, how many agree with the observed layer).

`bohrungsfenster` (table): `fenster_id` (`B5±5`), `bohrung_id`, `station`, `station_unsicher`, `versatz`, `versatz_bekannt`, `halbbreite`,
`ringe` (all rings in the window), `ringe_gueltig`, `ausschluss` (empty = reference), `ausschluss_ohne_versatz`, the interpolation without the borehole, the face of the borehole
(`ortsbrust_anteil[…]`, `ortsbrust_einheit`), `laengsschnitt_einheit`, and `<größe>_median` / `<größe>_iqr`.
The window is the unit of analysis (neighbouring rings are not independent), and every result can be repeated with
±2 m and ±10 m to show how much it depends on the choice.

On P00: 8 of 10 windows at ±5 m are references (B1 lies in the learning phase, B4 is 40 m off the axis); at ±2 m only
2 are, because a 2 m ring leaves two rings in a 4 m window — a finding about the window size, not an error.

## 5. Soundings (Sondierungen)

Cone penetration tests (CPT) and dynamic probing (DPH, DPM, DPL) measure the ground, they do not describe layers
(GT22). The Thema `sondierungen` holds one value per row: `bohrung_id`, `tiefe` (m below the Ansatzpunkt) and
`spitzenwiderstand` q_c (MPa = MN/m²), `mantelreibung` f_s, `reibungsverhaeltnis` R_f (%) or `schlagzahl_n10`;
`aufschlussart` when the table names it. Station, offset and Ansatzhöhe come from the Thema `bohrungen` under the
same code (a table, or the Lageplan, [06 §2.5](06_project_section_and_model.md)); the more precise station holds
(§2). `groundtunnel/sondierungen.py` evaluates each sounding:

- **At the face**: the depths between GOK − (axis + r) and GOK − (axis − r) at the station of the sounding; per
  quantity the median, the IQR and the number of values there; the **coverage** (share of the face height the
  sounding reaches). A sounding that ends in the face or above the crown, has no station, no Ansatzhöhe or is not in
  the Thema `bohrungen` is said so (`hinweise`), never filled in.
- **No borehole window**: an entry with sounding values and no layers is not a borehole; it gets no window, so it
  never becomes a reference (a reference layer must be observed in a borehole, D3). Without the sounding values the
  same entry would still be a borehole entry with the exclusion *kein Boden an der Ortsbrust* (test).
- **Context in the windows**: each borehole window lists the soundings inside it (station ± half-width, offset up to
  the limit of the windows) in `sondierungen_kontext` and their median q_c at the face in
  `spitzenwiderstand_ortsbrust`. The exclusion and the reference are unchanged.
- **Context in the ring table**: `sondierung_naechste`, `abstand_sondierung` (station distance, offset within the
  limit) and `spitzenwiderstand_ortsbrust` when the ring lies inside the primary window of that sounding (±5 m), else
  empty: a measured value next to the TBM values, for comparison, never a label.

`auswertung/sondierungen.csv`: per sounding `art` (CPT / DPH), station (with its uncertainty), offset, Ansatzhöhe,
Endteufe, number of values, axis height, `ortsbrust_von` / `ortsbrust_bis` (depths), `abdeckung_prozent`, and median,
IQR and count of q_c, f_s, R_f and N10 at the face, `hinweise`. In the model (06 §4) each sounding is a thin column
from the Ansatzpunkt to the Endteufe, `IfcBorehole` with ObjectType `Sondierung CPT` (IFC 4.3 has no class or type for
soundings), `CPset_Sondierung` with the values at the face, and the curves as `IfcPropertyTableValue`
(`CPset_Sondierung_Werte`, depth → value, as read); they never enter the layers.

Measured on P00 (four CPT: one beside B2 inside its ±5 m window, one beside B5 inside ±10 m, one 31 m off the axis,
one ending above the crown): the median at the face equals the median of the values between crown and invert
computed independently; no window for a sounding; `B2±5` lists `DS 2` and stays a reference; the sounding 31 m off is
never context; the short one has no value and says why (`tests/test_sondierungen.py`).

## 6. Outputs

`<arbeit>/auswertung/`: `ringtabelle.parquet|csv`, `fenster.parquet|csv`, `bohrungen.csv`, `sondierungen.csv`, `bericht.json`
(`groundtunnel-auswertung/0.1`: number of rings, source of the ring positions and of the axis height, the boring rule,
source and class of the ground — `tabelle`, `pdf`, `pdf-flaechen` with `boden_legende`, or the boreholes —, layers,
model base, windows per width (all / reference), soundings (all / with values at the face), parameters, hints,
dictionary version, time) and `ansicht.json` for
the page. **Source of the ground**: taken-over colour areas (06 §2.3) win over the layer lines of the Längsschnitt
(the lines still give the axis); without either, the boreholes are interpolated (§2). Every run recomputes everything from the taken-over inputs
(requirement R4 of the thesis: one command from the inputs to all tables).

The page (*Ringtabelle*): the numbers, the sources, downloads, the Längsschnitt exaggerated with layers, tunnel,
boreholes and windows, and the ring values (TPI, FPI, SE, penetration, advance rate) along the station coloured by the
layer at the face, rings of reference windows drawn larger. *Bohrungsfenster*: the window table with the reasons and the
soundings as context, and the table of the soundings (§5).

| Route | Purpose |
|---|---|
| `POST /api/auswertung` | compute ring table, windows, boreholes and the model; 422 with `befunde` when the project lacks the diameter or the rings cannot be placed |
| `GET /api/auswertung` | the last report, the view for the page and the download links |
| `GET /api/auswertung/datei/{name}` | `ringtabelle.parquet`, `ringtabelle.csv`, `fenster.parquet`, `fenster.csv`, `bohrungen.csv`, `sondierungen.csv`, `bericht.json`, `modell.ifc`, `vorschau.json` |

## 6a. Rings from the machine cycles and the agreement check

Without a ring list and without ring or station in the logger, `groundtunnel/zyklen.py` (GT31) takes the cycle of the
machine: a cycle starts with the first boring record after a ring build and ends with the last ring-build record before
the next boring; a halt or standstill inside boring does not start a ring; records with both signals on are counted
(`widerspruch:n`). A pause without records longer than `luecke_s` (default 3600 s) is a logger gap: the number of
missed cycles is the duration from the start of the cycle with the gap to the start of the next, divided by the median
duration of clean cycles, minus one; the cycle is marked `luecke:<min>`. Other doubts: `ringbau_ohne_vortrieb`,
`vortrieb_ohne_ringbau`, `ohne_ringbau_am_ende`, `lang` (over 1.75 × the usual duration without a gap). Nothing is
dropped. Anchors (`ring n` at a time) give the absolute number; between anchors the preceding one counts, and two
anchors that disagree are reported with the difference.

```
python -m groundtunnel zyklen logger.csv --anker 1=2026-01-05T07:00 [--anker 250=…] --ziel ringliste.csv
```

writes a ring list (Ring, Zyklus, Vortrieb/Ringbau Beginn/Ende, Zweifel) to take over as Thema `ringbau`; the ring
assignment by time (§1, GT29) then uses it. `zyklen.vergleich(abgeleitet, referenz)` (GT32) compares derived rings with
a reference per record or per cycle: share equal, most frequent offset, drift between the first and the last quarter,
and the stretches with an offset. On P00 with time only: 318 cycles for 320 rings (ring 301 lies in the gap), every
boring record outside the merged cycle 300/302 gets its true ring.

## 6b. Ring list from machine reports

Many control systems write one report per advance (PDF with a fixed layout): number, start, end, durations of
excavation, ring build and standstill, values per ring (GT36). `groundtunnel/maschinenberichte.py` holds the known
layouts (`Gestalt`: words that identify page 1 and the labels per field; first reader *advance-report-en*, English
labels) and reads the text layer only (no OCR):

```
python -m groundtunnel berichte reports/ --ziel ringliste.csv [--nummer-ist-ring | --versatz -1000]
```

One row per report, sorted by start: Ring, Bericht Nr, Vortrieb Beginn (= advance start), Vortrieb Ende and Ringbau
Beginn only when the report names them (never derived from durations), Ringbau Ende (= advance end), the durations and
values, file, provenance per field (page and label) and doubts: `fehlwert:<feld>` (−1, ---, n/a; left empty),
`nicht_lesbar:<feld>`, `kurz` (under 5 min: a test of the control system), `ende_vor_beginn`, `fehlt:<feld>`,
`doppelt:ring`. The report number is the ring only when the project says so. PDFs without a known layout are listed
and skipped. Taken over as Thema `ringbau`, the list feeds the ring assignment by time (§1, GT29). A new layout is one
more `Gestalt`; tests build their PDFs at run time (`p00.maschinenberichte`), no real report is in the repository.

### Alarm reports (GT39)

```
python -m groundtunnel alarme reports/ --ziel ereignisse.csv
```

A PDF whose first page names an alarm or message report (*Alarm report*, *Message report*, *Alarmprotokoll*,
*Meldeprotokoll*, *Störmeldungen*) is read line by line: a message starts with a time, then optionally the end (or
`---`), the code and the text. Following lines of the same page continue the text (wrapped text, cells printed one per
line); header and footer lines of each page are skipped. A line that starts with a time but is not a message is listed
as not readable, never dropped silently. The CSV (Beginn, Ende, Meldungsnummer, Meldung, Datei, Seite, Zeile im
Bericht, Berichtsbeginn, Berichtsende: the first and last message of each PDF as its report period, GT46) maps to Thema `ereignisse` without manual work and is classified by the profile of GT34.

## 6c. Downtime per ring (GT40, GT42)

`groundtunnel/stillstaende.py`, run by `auswerten` when shift logs, a ring list with standstill times or events are
taken over. Three sources, kept apart (they overlap, a sum would count twice):

| Column | Source | Rule |
|---|---|---|
| `taetigkeit_dauer[stillstand]`, `[wartung]`, `[werkzeugwechsel]` | shift logs | duration (else Zeit bis − Zeit von) spread evenly over `ring_von … ring_bis`; empty where the ring is in no shift log |
| `ereignis_dauer[<klasse>]` | events (Thema `ereignisse`, classified by the profile of GT34) | minutes of the ring interval (from the boring start of the ring to that of the next) in which at least one event of the class is active, simultaneous events counted once (GT48); events without an end do not count; empty where `ereignis_deckung` is `nein` |
| `schichtbericht_deckung` | shift logs | `ja` if the ring is in any shift log: 0 min with `nein` means "not reported", not "no downtime" |
| `maschinenbericht_stillstand` | machine Advance Reports (GT42): ring list from `berichte`, taken over as Thema `ringbau` (Größe `dauer_stillstand`) | standstill minutes of the ring's report; several reports for one ring are added and reported; −1 in the report (no value) stays empty |
| `maschinenbericht_deckung` | machine Advance Reports | `ja` if the ring has a report with a standstill time; `nein` means "not reported" |
| `ereignis_deckung` | events (GT46) | `ja` if the ring interval lies wholly in a report period of the events: `bericht_beginn` … `bericht_ende` of its messages, else per input file the span from its first message to its latest start or end. `nein` means "not reported": `ereignis_dauer` is empty there, never 0 |

Hints: shift logs of these activities without a duration, rings without shift logs, events without an end, minutes
of events outside every ring interval. The report has `stillstaende` (columns, minutes per column, rings with shift
logs). Dictionary 0.7.0: the Größen are labels (`rolle: label`), so GroundML never uses them as features.

Without shift logs (GT42, the case study): the Advance Reports give the standstill time per ring and the Alarm Reports
(Thema `ereignisse`) the alarms active meanwhile, so the cause of a standstill is an inference from alarms, not a site
record. Only rings with a report are covered. A ring protocol without standstill times is not a source. The report's
`stillstaende` adds the number of rings with a machine report. Dictionary 0.9.0.

Event coverage (GT46, Dictionary 0.10.0): alarm reports often cover only part of a drive (some days or weeks). A
ring outside every report period has no record of its events, so counting it as 0 min would make every gap look like
a ring without standstill and bias any comparison towards the reported periods. `ereignis_deckung` marks the rings
whose interval lies wholly in a report period; a ring only partly covered is `nein` (a false 0 is worse than an empty
value). The periods come from `bericht_beginn`/`bericht_ende` of the messages, else one per input file (first message
to the latest start or end, which can miss the quiet edges of a report: give the period when it is known). The
report's `stillstaende` adds `ringe_mit_ereignisbericht`; a hint names the rings outside every period.

Simultaneous events and gaps (GT48): alarms of one class often overlap; their minutes are the **union** of their
periods, so a ring never has more minutes than its interval. Classes stay separate and may overlap, so they are not to
be added up. Where the next ring numbers are missing in the TBM data (logger gap), the end of the ring before the gap is
unknown: its interval ends with its last boring record, `ereignis_deckung` is `nein` and `ereignis_dauer` empty, and
events in the gap get no ring, also in the package for GroundML. Hints name the minutes counted once and the rings before
a gap. A gap between two consecutive rings is not detected: the time still belongs to the earlier ring.

## 6d. Support pressure at the crown and the band smin–smax (GT41)

`groundtunnel/stuetzdruck.py`, run by `auswerten` when `<arbeit>/zuordnung/stuetzdruck.json` exists (project inputs,
not measurements): slurry density ρ (t/m³) and its error, the height h of each sensor above the axis (m, below
negative; key `""` for a column without instance) and optionally the band per station range from the support pressure
calculation (smin, smax and optionally `soll`, the planned operating pressure), the reference height `soll_hoehe` of the
machine's set value and the tolerance `toleranz` (GT47).

Each boring record, each sensor, hydrostatic in the slurry (ρ constant):

    p_crown = p_sensor − ρ · g · (R − h)          (bar: 0.0981 · ρ · Δz)

| Column | Rule |
|---|---|
| `stuetzdruck_firste[<sensor>]_median`, `_iqr` | per sensor (only with more than one sensor) |
| `stuetzdruck_firste_median`, `_iqr` | mean of the sensors per record, then median and IQR per ring |
| `stuetzdruck_band[smin]`, `[smax]` | the band at the cutter station of the ring (first matching range); empty outside every range |
| `stuetzdruck_band_ausserhalb` | % of boring records of the ring with crown pressure below smin or above smax |

**Holding the support pressure** (GT47): the supervisors named at the midterm (2026-12-16) the difficulty of the
operator to hold the set face pressure as an indicator that the ground differs from the prediction. Per boring record

    stuetzdruck_abweichung = p_crown − p_set,crown

with the machine's set value `stuetzdruck_soll` referred to the crown from its height `soll_hoehe` (project input;
without it the machine's set value is not used, because a set value at another height would show hydrostatics as a
deviation), else the planned operating pressure `soll` of the band at the cutter station. Per ring:

| Column | Rule |
|---|---|
| `stuetzdruck_abweichung_median`, `_iqr` | median and IQR of the deviation over the boring records |
| `stuetzdruck_band[soll]` | the planned operating pressure at the cutter station, when the band names it |
| `stuetzdruck_haltung[soll]` | % of boring records with \|deviation\| above the tolerance (`toleranz`, default 0.1 bar) |
| `stuetzdruck_haltung[median]` | % of boring records more than the tolerance off the ring's own median crown pressure: the fluctuation, measurable without any set value |

A high share says the pressure was hard to hold, not why (the ground, the slurry circuit, a stop). The default
tolerance is an assumption about the control accuracy of a slurry shield with an air cushion; set it per project.
Labels (`rolle: label`): GroundML never uses them as features.

Check: with two or more sensors the median spread between their crown pressures must stay within the density error
(`dichte_fehler` · 0.0981 · height difference). If it does not, the report has a hint: the density or a sensor
height is wrong. The report has `stuetzdruck` (density, radius, sensors, formula, spread, tolerance, band ranges).
Dictionary 0.8.0: the crown pressure is a set-point actually reached (`rolle: sollwert`, `soll_ist: ist`), the band
a set-point (`soll`), the share outside a label; GroundML uses none of them as a feature.

P00 has one sensor at the crown (h = R), so the crown pressure equals the measured one; its band is invented so that
part of the second half lies below smin. `p00.tbm_zwei_sensoren()` has two sensors at ±3 m with slurry density 1.17
(given as 1.15 ± 0.05).

## 7. Not built yet (thesis steps that follow)

Operating states from 1-s records beyond the boring flag, stop classes from the activity log (Annex B of the data
requirements), set-point normalisation by within-zone residuals (D5.1 B), the RQ1 statistics (Cliff's delta,
bootstrap), the classifier with leave-one-borehole-out (RQ2), the deviation check machine → operation → geology (RQ3).
The ring table and the window table carry the columns these steps read.
