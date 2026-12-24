---
title: "02 Inputs by Thema"
date: 2026-12-05
tags: [inputs, mapping, units, normalisation, api]
aliases: [Eingaben, Inputs, Zuordnung, Mapping]
status: accepted
---

# 02 Inputs by Thema

Up: [Index](README.md) · Related: [01 Ground Family](01_ground_family.md) · [03 Data Dictionary](03_data_dictionary.md) ·
[06 Project and model](06_project_section_and_model.md) ·
[04 Ground package](04_ground_package.md) · [05 Decisions](05_decisions.md) · [Glossary](glossary.md)

The input of GroundTunnel is a set of **sections, one per Thema** (GT4): Trasse, TBM-Sensordaten, Ringbau und
Vermessung, Schichtberichte, Ortsbrustdokumentation and Baugrundmodell. In each section the user uploads a file
(Excel or CSV), GroundTunnel **proposes** which column is which predefined Größe of that Thema, the user **confirms
on a click** (or changes a row), and the file is normalised into one table in the units of the Data Dictionary, with
every doubtful value **marked** (GT9). A confirmed mapping is kept as a **Zuordnungsprofil**, so the next export of
the same machine is mapped at once (GT11).

```bash
python -m groundtunnel server [--port 8600] [--arbeit <folder>]      # the page, http://127.0.0.1:8600
python -m groundtunnel vorschlag tbm_sensoren export.xlsx [--blatt Daten] [--kopfzeile 4]   # proposal on the console
```

## 1. What an input is

| Thema | One row is | Pflicht (one group is enough) | Order of the key |
|---|---|---|---|
| `projekt` | not a table: the form of the project and the TBM ([06 §1](06_project_section_and_model.md)) | Projektcode, Baugrund, TBM-Typ, Ausbruchdurchmesser, Ringbreite | — |
| `trasse` | one point of the Trassenachse | Station + Rechtswert + Hochwert | Station unique, increasing |
| `laengsschnitt` | one station of the section; also from a vectorised PDF ([06 §2](06_project_section_and_model.md)) | Station + a Schichtbasis, or Station + Achse, or Station + Firste + Sohle | Station unique, increasing |
| `bohrungen` | one borehole; also from a Lageplan as PDF ([06 §2.5](06_project_section_and_model.md)) | Bohrung + Station, or Bohrung + Rechtswert + Hochwert, or Bohrung + Ansatzhöhe (position from another entry) | Bohrung unique |
| `bohrprofile` | one layer of a borehole | Bohrung + Tiefe bis | — |
| `sondierungen` | one value of a sounding at a depth (CPT, DPH); position and Ansatzhöhe from `bohrungen` ([07 §5](07_ring_table_and_windows.md)) | Bohrung + Tiefe + Spitzenwiderstand, or Bohrung + Tiefe + Schlagzahl N10 | — |
| `tbm_sensoren` | one time step of the TBM log | Zeit, or Ring, or Station | Zeit increasing |
| `ringbau` | one built ring | Ring | Ring unique, increasing |
| `schichtberichte` | one activity of a shift | Datum, or Zeit von | — |
| `ortsbrust` | one face mapping | Ring, or Station | — |
| `baugrundmodell` | not a table: a package of Ground Model | — (the manifest is checked, [04](04_ground_package.md)) | — |
| `ringtabelle`, `bohrungsfenster` | results, computed ([07](07_ring_table_and_windows.md)) | — | Ring |

The Größen of each Thema, their units, ranges and aliases are in the [Data Dictionary](03_data_dictionary.md). A
column that is not mapped is **not taken over** and is listed as such in the report; nothing in the file is changed.

## 2. Flow

1. **Upload** (`POST /api/thema/{thema}/datei`): the file is stored unchanged under its sha256 (§8).
2. **Read** (§3): sheet, header row, units row and data rows are found; the user can override sheet and header row.
3. **Proposal** (§5): per column the best Größe with its unit, a level (hoch / mittel / niedrig / keine / profil), the
   reason and hints. With a Zuordnungsprofil of the same export format the profile is the proposal.
4. **Confirm**: the user checks the table, changes rows, chooses an instance for repeated sensors (Stützdruck oben /
   mitte / unten) and presses *Übernehmen*. A Pflicht group must be complete; the button says what is missing.
5. **Normalise** (§6): every row in the units of the dictionary, marks in `_pruefung`; Parquet, CSV and a report.
6. **Profile** (§8): the confirmed mapping is stored for the header signature of the file (can be switched off).

## 3. Reading a file

`groundtunnel/einlesen.py`, tests `tests/test_einlesen.py`. Reading never interprets the values.

- **Formats**: `.xlsx`, `.xlsm` (openpyxl, read-only, values not formulas) and `.csv`, `.txt`. Other formats are
  refused with the list of accepted ones (`.xls` and PDF are not read).
- **Sheet**: the sheet that has a header row and the most rows below it, so an *Info* or *Legende* sheet in front is
  skipped; the user can choose another one.
- **Header row**: the first row within the first 40 that is nearly as wide as the table and nearly only text
  (metadata lines of a TBM export above it are skipped); the user can set it.
- **Units**: in the header (`Vorschub [mm/min]`, `Druck (bar)`, `Drehmoment in kNm`) or in a **units row** directly
  below the header (half or more of its cells are units known to the dictionary).
- **Text files**: encoding UTF-8 (with or without BOM), else cp1252, else latin-1; the delimiter is the one of
  `;` tab `,` `|` with which the first 40 lines have the same number of fields (at least two), `;` on a tie (the
  German Excel export). Counting alone fails: `40,00;12,5` has more commas (decimal commas) than semicolons.
- **Columns** are addressed by their position, so two columns with the same header stay apart; an empty header cell
  above values becomes `Spalte <n>`, an empty column without a header is left out.

## 4. Reading values

`groundtunnel/werte.py`, tests `tests/test_werte.py`. Each reader returns the value or a short finding; nothing is
guessed.

| Type | Read | Marked |
|---|---|---|
| `zahl` | `1.234,5`, `1,234.5`, `1,5`, `1e3`, spaces as thousands | `nicht_lesbar` (the original text stays in the mark) |
| `ganzzahl` (Ring) | integers, `101,0` | `keine_ganzzahl` for `101,5` |
| Station | `1+234,50`, `km 1+234.5` → 1234,5 m; else a number in the unit of the column | `nicht_lesbar` |
| `zeit` | ISO 8601, `05.12.2026 14:30[:15]`, Excel date values; a time of day only with a Datum column of the same row | `zeitzone` (converted to UTC without zone), `uhrzeit_ohne_datum`, `nicht_lesbar` |
| `datum` | ISO, `05.12.2026`, `5.12.26`, Excel dates | `nicht_lesbar` |
| `kategorie` | the key or one of its names in the dictionary (`Bohren` → `vortrieb`) | `kategorie_unbekannt` |
| `text` | as it is, trimmed | — |

Empty is `""`, `-`, `—`, `n/a`, `NaN`, `#NV`, `k.A.` and the like; a row that is empty in all mapped columns is
counted and skipped.

## 5. The mapping proposal

`groundtunnel/zuordnung.py`, tests `tests/test_zuordnung.py`. The rule: **better no proposal than a wrong one**.

Score of a column for a Größe of the Thema:

| Evidence | Score |
|---|---|
| Name equal to the name, the English name, an alias or the id | 1.0 |
| Equal without spaces (`Vorschubgeschwindigkeit` / `Vorschub geschwindigkeit`) | 0.95 |
| All words of a name are in the header (`Vorschub Ist [mm/min]`) | 0.8 + 0.1 · share of the header |
| Similar spelling (ratio ≥ 0.85) | 0.75 · ratio |
| Names of up to 3 characters (`FIR`, `RW`) | only when the header is exactly that name |
| Unit of the Größe's dimension in the file | +0.05 |
| Unit of another dimension (`Druck [kN]` for Stützdruck) | the Größe is dropped |
| Unknown unit | −0.1 and the hint *bitte wählen* |
| No unit in the file | the unit of the dictionary is assumed; the score is capped at 0.89 (never *hoch*) with a hint |
| Station written `km+m` without a unit | m |
| Fewer than 80 % of the sample readable for a number, time or date | dropped (a text column is no sensor) |
| `Zeit [s]` for a Zeitpunkt | dropped (a duration, not a time) |
| Fewer than half the values in the range of the Größe | −0.2, the hint names the units that would fit (`Werte passen zu: kNm`) |
| Header with *Soll*, *Max*, *Grenzwert* … | −0.2 (*nur die Messung zuordnen*) |

Then:

- **Levels**: hoch ≥ 0.9, mittel ≥ 0.75, niedrig ≥ 0.6; below no proposal.
- **Ambiguous**: when the two best Größen of a column are closer than 0.03, there is no proposal and both are named.
- **Assignment**: greedy from the best score; a Größe that is not `mehrfach` goes to one column only.
- **Instances**: a `mehrfach` Größe (Stützdruck, Pressenkraft) on several columns gets an instance from the headers
  without their common leading words (`Stützdruck oben` → `oben`).
- **X / Y / Druck** are not aliases (dictionary rule): such columns stay open and the user chooses.

The proposal is never applied by itself: *Übernehmen* is always a click of the user.

## 6. Confirm and normalise

`groundtunnel/normalisieren.py`, tests `tests/test_normalisieren.py`.

A confirmed mapping is refused (HTTP 422 with the findings) when a column or Größe does not exist, a Größe that is
not `mehrfach` is used twice, two columns have the same target (`stuetzdruck[oben]` twice), several columns of a
`mehrfach` Größe lack an instance, the unit does not fit the dimension, or no Pflicht group is complete.

Otherwise every row is taken over:

- **Units**: converted with the factor of the dictionary only (GT6): m/h → mm/min, kNm → MNm, MN → kN, bar → kPa.
- **Columns**: `_zeile` (the row number in the file), one column per target (`groesse` or `groesse[instanz]`) in
  the order of the dictionary, `_pruefung` (the marks, separated by `; `).
- **Marks** (GT9), the value is never deleted:

| Mark | Meaning | Value |
|---|---|---|
| `ausserhalb:<ziel>` | outside the range of the Größe | kept |
| `nicht_lesbar:<ziel>=<text>` | not readable | empty, the text stays in the mark |
| `fehlwert:<ziel>=<text>` | one of the error values of this export for the column (mapping field `fehlwerte`, e.g. `-1`, `---`; equal as text or as number; GT37) | empty, the text stays in the mark |
| `kategorie_unbekannt:<ziel>=<text>` | not a known value of the category | empty |
| `keine_ganzzahl:<ziel>=<text>` | a Ring that is not an integer | empty |
| `uhrzeit_ohne_datum:<ziel>=<text>` | a time of day without a Datum in the row | empty |
| `zeitzone:<ziel>` | the time had a zone; converted to UTC | converted |
| `ende_vor_beginn` | Zeit bis before Zeit von (not a shift across midnight) | kept |
| `ohne_schluessel` | no Pflicht group complete in this row | kept |
| `doppelt:<key>` / `ruecklaeufig:<key>` | the key of the Thema repeats or runs back (§1) | kept |
| `doppelt:datensatz` | a record of a logger (time base `datensatz`) appears more than once with the same values; the same time with other values is not marked (the repeated hour of the change to winter time) | kept |

- **Error values** (GT37): a control system writes e.g. −1 when a sensor gives nothing. They belong to the export,
  not to the Größe, so they are part of the mapping (`Zuordnung.fehlwerte`, stored in the mapping profile, accepted by
  `POST …/uebernehmen` and used by `stapel`), not of the dictionary. On the page each numeric column has a field
  *Fehlwerte* next to unit and instance (comma separated); a stored profile fills it for the next export (GT38). Without them −1 stays a value (marked
  `ausserhalb:` where the range excludes it) and would pull every median.
- **Across midnight**: a shift `22:00 – 06:00` with times of day only gets the next day for its end; counted as the
  hint `ueber_mitternacht` in the report, not marked.
- **Station** (GT50): a value written `0+800,00` is in metres whatever unit the header names; `-0+050` is −50 m. A point
  followed by three digits (`1.234`) in a column that otherwise has decimal commas is read as 1.234 and named in the
  report (`punkt_als_tausender:<Größe>`), because it may mean 1234.
- **Output**: `<id>.parquet` (typed: float, Int64, datetime, string), `<id>.csv` (UTF-8, `.` as decimal point) and
  `<id>.bericht.json` (profile `groundtunnel-eingabe/0.1`): file and sha256, dictionary, Thema, sheet and rows,
  mapping with unit and factor, columns not taken over, rows read / taken over / empty / marked, marks per kind and
  target with up to three examples (row and text of the file), range of Zeit, Ring and Station.
- **Time quality** (GT30, Themen with time base `datensatz`): the report has `zeit`: records, first and last time,
  median spacing and the five most frequent spacings with their shares, records with the same time, backward steps,
  backward jumps over 30 min (likely the change to winter time), gaps over 60 s with count, total length and the 50
  longest. `groundtunnel/zeit.py` also gives `nach_utc(zeit, zone)` (local time without zone → UTC; the repeated hour
  is resolved per change from the order of the records, before the backward jump summer time, from it winter time;
  without exactly one jump, and for times that do not exist in the zone, NaT and marked as ambiguous) and
  `raster(df, s)` (median per cell of a fixed grid, `_datensaetze` per cell; no cell is made inside a gap).

## 6a. Large exports in batches

Logger exports of weeks or months (millions of rows, GB, often several CSV files in a ZIP) do not go through the page
(GT33):

```
python -m groundtunnel stapel export.zip --thema tbm_sensoren --ziel stapel/ [--profil zuordnung/tbm_sensoren/<sig>.json] [--block 200000]
```

`groundtunnel/stapel.py` reads the files in the order of their names (CSV/TXT, or the CSV/TXT inside a ZIP, without
unpacking), takes head, unit row, separator and encoding from the start of the first file, streams the rest in blocks
and takes each block over with the same normalisation as the page (§6). All files need the same head. The mapping is a
saved Zuordnungsprofil or the proposal. Output: `teil-00001.parquet` … (each with `_quelle` = file and `_zeile` = row
in its file) and `bericht.json` (profile `groundtunnel-stapel/0.1`: files with sha256, bytes and rows, mapping, rows,
marks summed over the blocks, the time quality of §6 over all blocks). Limit: duplicated and backward keys are marked
within a block, a pair across a block boundary is not. Memory is bounded by the block; about 8 700 rows/s on a laptop
(P00 logger with 200 000 rows: 23 s).

## 7. Page and API

`groundtunnel/server.py` (FastAPI) and `groundtunnel/web/` (one page without libraries), tests
`tests/test_server.py`. No network to the outside (GT10). With `GROUNDTUNNEL_PASSWORT` every request except
`/gesund` needs HTTP Basic (user `GROUNDTUNNEL_BENUTZER`, default `groundtunnel`).

The page has the design of the Ground Family (the same header, colours and buttons as GroundModel): five steps in the
header (*Projekt*, *Baugrund*, *Vortrieb*, *Auswertung*, *Modell*) with their state (✓ all taken, ! something open),
the family switch *GroundModel ↗ / GroundTunnel* (the link back goes to the project of the newest package, else to
`GROUNDTUNNEL_GROUNDMODEL`, default `http://localhost:8500`) and a menu (data catalogue, source code). The side panel
lists the Themen of the step with their state; per Thema the files (those from a package carry *aus GroundModel*), a
drop zone, the mapping table (column of the file, example values, Größe with level and reason, unit of the file and
instance), the Pflicht indicator, *Übernehmen*, the result with downloads and the marks with examples, and the list of
the Größen of the Thema. A band under the header reports a handoff from GroundModel (`?pkg=`, §9).

Every route (the test `test_jede_route_steht_in_docs_02` keeps this table complete):

| Route | Purpose |
|---|---|
| `GET /gesund` | liveness, without password |
| `GET /api/info` | app, version, dictionary, *Quellcode* link (AGPL), address of GroundModel and GroundML, the example drive and whether this workspace is empty, holds it or another project |
| `POST /api/beispiel` | create and compute the Beispielvortrieb ([08](08_example_drive.md)) in an empty workspace; unchanged when it is already there; 409 when the workspace holds another project |
| `GET /api/projektdatei` | what the project file would hold: files, bytes, what else lies in the folder, whether the workspace is free (§8a) |
| `GET /api/projektdatei/zip` | the whole project as one file; 409 when there is no project |
| `POST /api/projektdatei` | open a project file (form field `datei`) in a workspace without a project; 409 when it holds one, 422 with `befunde` |
| `GET /api/woerterbuch` | Themen and Größen with units, ranges, values |
| `GET /api/karten` | explanation cards and glossary with their sources ([03 §6](03_data_dictionary.md)) |
| `GET /api/stand` | per Thema the files with state, rows, range, marks; the packages of the Baugrundmodell |
| `POST /api/thema/{thema}/datei` | upload (form field `datei`); answers with the preview and proposal |
| `GET /api/thema/{thema}/datei/{id}/vorschau` | preview again, optionally `?blatt=&kopfzeile=` |
| `POST /api/thema/{thema}/datei/{id}/uebernehmen` | confirmed mapping (`blatt`, `kopfzeile`, `zuordnung[]`, `profil_speichern`) → report; 422 with `befunde` |
| `GET /api/thema/{thema}/datei/{id}/ergebnis/{art}` | download `parquet`, `csv` or `bericht` |
| `DELETE /api/thema/{thema}/datei/{id}` | remove the file and its result |
| `POST /api/baugrundmodell` | ZIP with `ground-package.json`, extracted safely and checked; a valid package's tables become inputs (§9) |
| `POST /api/baugrundmodell/dateien` | the same package as single files (`dateien`, their paths in `pfade` as a JSON list, `quelle` = address of the manifest): what the page fetched with `?pkg=` |
| `DELETE /api/baugrundmodell/{id}` | remove a package and the inputs taken from it |
| `GET /api/paket/ground-ml` | the package for GroundML from the last run as a ZIP ([04 §5](04_ground_package.md#5-what-groundtunnel-puts-in-its-package)); 409 before the first run |
| `POST /api/paket/ground-ml/weitergeben` | the same package for one hour under a token: `pkg` (manifest at `/paket/<token>/ground-package.json`, no password, CORS) and `ziel` (GroundML with `?pkg=`); 409 before the first run |

Ids are sha256 (64 hex characters); anything else is refused with 400, an unknown Thema too.

## 8. Workspace and Zuordnungsprofile

`groundtunnel/arbeitsplatz.py`. Folder from `GROUNDTUNNEL_ARBEIT` (default `./arbeit`, ignored by git, GT7):

```text
eingaben/<thema>/<sha256>.<endung>     the uploaded file, unchanged
eingaben/<thema>/<sha256>.json         name, size, time of upload
ergebnisse/<thema>/<sha256>.*          Parquet, CSV, report
zuordnung/<thema>/<signatur>.json      Zuordnungsprofile
baugrundmodell/<sha256>/               extracted package + pruefung.json
```

The user's file names are never used as paths. Uploads above `GROUNDTUNNEL_MAX_MB` (default 200) are refused.

A **Zuordnungsprofil** (`groundtunnel-zuordnung/0.1`) is stored for the **header signature** of a file: the sha256 of
its column positions and normalised headers, i.e. the export format of one machine. It holds sheet, header row, the
headers and the confirmed mapping with units and instances. It is used again only when the signature and the
dictionary version (`ground-dict@<major>.<minor>`) are the same and all its Größen still belong to the Thema;
otherwise a new proposal is made. Profile rows are shown with the level *profil* and the date; the user still
confirms.

## 8a. Projektdatei: the whole project as one file

`groundtunnel/projektdatei.py` (GT53), tests `tests/test_projektdatei.py`. A ZIP named `<projekt>_<date>.groundtunnel.zip`
with the folders of the workspace as they are (`projekt.json`, `eingaben`, `ergebnisse`, `zuordnung`, `baugrundmodell`,
`auswertung`, `modell`) and `ground-project.json`: format `groundtunnel-projekt/0.1`, version of the app and of the
dictionary, time, and every file with size, sha256 and time of change. Nothing is computed or converted.

- **Save**: *Projekt sichern* in the step *Projekt*, or `python -m groundtunnel projekt-sichern`. The file holds **all
  project data**, the uploaded originals too; it may only go where these data may be. Other things in the folder are
  named, not packed.
- **Open**: *Projekt öffnen* in an empty workspace, or `python -m groundtunnel projekt-oeffnen <file> --arbeit <new
  folder>`. A folder that already holds a project is refused; nothing is ever overwritten.
- **Checked before anything is stored**: format, safe paths, the list against the content of the ZIP, size and sha256 of
  every file, free space and unpacked size (at most 40 × `GROUNDTUNNEL_MAX_MB`), paths inside the JSON files (they must
  stay in the project), and one read of the whole project as the page does it. With any finding the folder stays as it
  was.
- **Another version**: the project opens, a hint names both versions, and the stored Auswertung counts as out of date
  (GT50) until it is computed again.
- The checksums show damage and changes, they are **no signature**: whoever changes a file on purpose can change the list.

## 9. Baugrundmodell from Ground Model

The package arrives in two ways: GroundModel's button opens GroundTunnel with `?pkg=<URL of the manifest>` and the
page fetches it (GT23, [04 §4](04_ground_package.md#4-handoff-between-the-apps)), or the user uploads the ZIP. Both end
in the same check: the files are packed into a ZIP on the server, and a ZIP is refused when a path is absolute, has a
drive letter, a backslash, `..` or is a link, or when it unpacks to more than four times the upload limit. The package
is then checked as in [04](04_ground_package.md) (schema, sha256 per file, dictionary version) and its findings are
stored and shown; an invalid package is kept with its findings so the user sees why.

A **valid** package's tables (`files` with `thema` in `bohrungen`, `bohrprofile`, `sondierungen`) become inputs of
their Themen (`ablauf.paket_themen_uebernehmen`):

- **Without a manual mapping**: a column named like a Größe of the Thema is mapped to it in the dictionary's unit;
  everything else (values, units, categories, keys) goes through the normal normalisation and its marks.
- **Review state**: rows of a Kennung that `herkunft.json` names as not reviewed carry `ungeprueft:bohrung_id` (the
  value stays, the mark shows). A missing `herkunft.json` marks nothing.
- **Coordinates**: when the project's `koordinatensystem` names an EPSG and the package's `crs` is another, Rechts- and
  Hochwert are not taken (a hint says so); the Lage then comes from the Lageplan or the Längsschnitt.
- **Replace, never pile up**: a newer package from the same app and project replaces the older one together with the
  inputs taken from it; removing a package removes its inputs.
- The inputs are named `Ground Model <project> · <file>`, carry `quelle_paket` in their report and the tag *aus
  GroundModel* on the page; the package list shows the rows per Thema, the hints of GroundModel and the link back.

GroundTunnel does not read the IFC yet (E3 places it on the Trasse).

## 10. Limits and next steps

- `.xls`, PDF shift logs and photos of the Ortsbrust are not read (E1 reads tables); a PDF shift log needs an
  extraction stage of its own, as in GroundModel. The Längsschnitt and the Lageplan are the exceptions: a vectorised
  PDF is read ([06 §2.2](06_project_section_and_model.md), [§2.5](06_project_section_and_model.md)).
- One file is one Thema; a workbook with sensor data and ring data on two sheets is uploaded twice.
- The per-ring dataset and the borehole windows are [07](07_ring_table_and_windows.md); labels from shift logs and
  face mapping are the next part of E2 ([01](01_ground_family.md)).
