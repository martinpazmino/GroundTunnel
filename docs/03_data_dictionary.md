---
title: "03 Data Dictionary (ground-dict 0.4)"
date: 2026-12-08
tags: [data-dictionary, contract, units, keys]
aliases: [Data Dictionary, ground-dict, Woerterbuch]
status: accepted
---

# 03 Data Dictionary (ground-dict 0.4)

Up: [Index](README.md) · Related: [01 Ground Family](01_ground_family.md) · [04 Ground package](04_ground_package.md) ·
[05 Decisions](05_decisions.md) · [Glossary](glossary.md)

The Data Dictionary is the **common contract** of the Ground Family: every app reads and writes against the same
version. It is one JSON file, [`dictionary/ground-dict.json`](../dictionary/ground-dict.json), checked against
[`dictionary/ground-dict.schema.json`](../dictionary/ground-dict.schema.json) and against the rules of §4 by
`groundtunnel.woerterbuch.pruefen` (tests `tests/test_woerterbuch.py`). It lives here; GroundML reads a byte-identical
copy pinned by sha256 (GroundML docs/04 §3) until it moves to its own repository (GroundDictionary) with the same ids
(GT3, roadmap E5).

```bash
python -m groundtunnel woerterbuch                 # all Themen and Größen
python -m groundtunnel woerterbuch --thema ringbau
python -m groundtunnel woerterbuch --format csv    # the data catalogue: one row per Thema and Größe
python -m groundtunnel woerterbuch --format markdown   # the tables of §2 and §3 below
```

Version 0.2 adds what the Bachelorarbeit asks of the data dictionary (Exposé Z1, Data Requirements §5.7): **every
field has a unit, a source, a time base and an epistemic class** (observation, interpretation, prediction), plus its
role in the analysis; the result tables (Ringtabelle, Bohrungsfenster) are described like the inputs.

## 1. Structure

| Part | Content |
|---|---|
| `schluessel` | The keys that join everything: `zeit` (timestamp), `ring` (ring number), `station` (chainage in m). |
| `koordinaten` | One coordinate system per project (EPSG code in the package, never mixed); heights in m NHN in the project's height system; Station along the project's Trassenachse, `1+234,50` read as 1234.50 m. |
| `dimensionen` | Per physical dimension its SI unit and the known units with their factor to it (`druck`: Pa, kPa, MPa, mbar, bar …). |
| `themen` | The input sections and result tables (§2): what one row is, accepted formats, **source** (`quelle`), **time base** (`zeitbasis`: `datensatz` = one logger record, `ring`, `ereignis` = an event with start and end, `statisch`), which Größen must be mapped. |
| `groessen` | The predefined variables (§3): id, German and English name, type, dimension, unit, range, aliases, Themen, **class** (`klasse`) and **role** (`rolle`), optionally `soll_ist` and a class per Thema (`klasse_thema`). |

**Class** (epistemic class, `klasse`): `beobachtung` = observed or measured (machine log, borehole log, face
mapping); `interpretation` = derived or classified (indices, grouped ground classes, the window of a ring);
`prognose` = stated before excavation (layers of the Längsschnitt, design groundwater level); `vorgabe` = design and
machine data (Trasse, Maschinen-Deckblatt), known but not about the ground. The first three are the classes O / I / P
of the thesis; `vorgabe` keeps design values out of them. A Größe can change class with the Thema: the coordinates are
`vorgabe` in the Trasse and `beobachtung` when surveyed per ring; the share of a layer at the face is `prognose` for a
ring and `beobachtung` at a borehole.

**Role** (`rolle`): `schluessel` key · `sollwert` set-point or control input of the operator (cutterhead speed,
support pressure, feed flow, conditioning) · `antwort` response of the machine (advance rate, thrust, torque,
penetration) · `kontext` · `label` event or label (activity, observed geology) · `qualitaet` data quality. The split
of set-points and responses follows the control–monitoring framework the normalisation builds on.

Ids are lower case German without umlauts (`stuetzdruck`), like the code. Names keep the umlauts
(`Stützdruck`); `name_en` gives the English term.

## 2. Themen (input sections)

A Thema is one section of input: the user uploads a file of that kind (an Excel export of the TBM, a table of shift
logs …) and maps its columns to the Größen of the Thema. A Thema is ready when **one group** of its required Größen is
mapped (`pflicht`, groups joined by *or*). Some are not uploaded tables: **Projekt und TBM** is a form filled in at the
start, the **Längsschnitt** also comes from a vectorised PDF (both [06](06_project_section_and_model.md)), the
**Ringtabelle** and the **Bohrungsfenster** are results ([07](07_ring_table_and_windows.md)), and the
**Baugrundmodell** is a package from Ground Model, checked and taken over, not mapped.

| # | Thema | One row is | Source | Time base | Required (one group) | Größen |
|---|---|---|---|---|---|---|
| 1 | **Projekt und TBM** (`projekt`, project and TBM) | ein Projekt | Maschinen-Deckblatt, Pflichtenheft der TBM | statisch | `projekt_code` + `baugrund_art` + `tbm_typ` + `ausbruchdurchmesser` + `ringbreite` | 27 |
| 2 | **Trasse** (`trasse`, alignment) | ein Achspunkt | Trassierung (Planung) | statisch | `station` + `rechtswert` + `hochwert` | 4 |
| 3 | **Längsschnitt** (`laengsschnitt`, longitudinal section) | eine Station | Baugrundgutachten (Längsschnitt) | statisch | `station` + `schichtbasis` or `station` + `achse_hoehe` or `station` + `firste_hoehe` + `sohle_hoehe` | 7 |
| 4 | **Bohrungen** (`bohrungen`, boreholes) | eine Bohrung | Baugrundgutachten (Schichtenverzeichnisse, Lageplan) | statisch | `bohrung_id` + `station` or `bohrung_id` + `rechtswert` + `hochwert` or `bohrung_id` + `gok_hoehe` | 9 |
| 5 | **Bohrprofile** (`bohrprofile`, borehole logs) | eine Schicht einer Bohrung | Baugrundgutachten (Schichtenverzeichnisse) | statisch | `bohrung_id` + `tiefe_bis` | 7 |
| 6 | **Sondierungen** (`sondierungen`, soundings (CPT, DPH)) | ein Messwert einer Sondierung in einer Tiefe | Baugrundgutachten (Sondierdiagramme, z. B. von Ground Model gelesen) | statisch | `bohrung_id` + `tiefe` + `spitzenwiderstand` or `bohrung_id` + `tiefe` + `schlagzahl_n10` | 7 |
| 7 | **TBM-Sensordaten** (`tbm_sensoren`, TBM sensor data) | ein Zeitschritt oder ein Ring | Datenerfassung der TBM | datensatz | `zeit` or `ring` or `station` | 37 |
| 8 | **Ringbau und Vermessung** (`ringbau`, ring build and survey) | ein Ring | Ringtabelle und Vermessung der TBM | ring | `ring` | 18 |
| 9 | **Schichtberichte** (`schichtberichte`, shift logs) | eine Tätigkeit oder eine Schicht | Schicht- und Stillstandsberichte | ereignis | `datum` or `zeit_von` | 14 |
| 10 | **Ereignisse der Maschine** (`ereignisse`, machine events) | eine Meldung oder ein Alarm | Alarm- und Meldungsprotokoll der Steuerung | ereignis | `zeit_von` | 9 |
| 11 | **Ortsbrustdokumentation** (`ortsbrust`, face mapping) | eine Aufnahme der Ortsbrust | Ortsbrustaufnahmen | ereignis | `ring` or `station` | 11 |
| 12 | **Baugrundmodell** (`baugrundmodell`, ground model) | keine Tabelle | Ground Model (Paket) | statisch | — (package) | 0 |
| 13 | **Ringtabelle (Ergebnis)** (`ringtabelle`, ring table (result)) | ein Ring | GroundTunnel (abgeleitet) | ring | `ring` | 49 |
| 14 | **Bohrungsfenster (Ergebnis)** (`bohrungsfenster`, borehole windows (result)) | ein Fenster | GroundTunnel (abgeleitet) | statisch | `fenster_id` | 32 |

## 3. Größen (predefined variables)

| Id | Name | English | Type | Unit | Range | Class | Role | Themen |
|---|---|---|---|---|---|---|---|---|
| `ringbreite` | Ringbreite | ring width | zahl | m | 0.5 … 3 | beobachtung; projekt: vorgabe | kontext | projekt, ringbau |
| `projekt_code` | Projektcode | project code | text | — | — | vorgabe | schluessel | projekt |
| `vortrieb_bezeichnung` | Vortrieb | drive | text | — | — | vorgabe | schluessel | projekt |
| `vortriebsrichtung` | Vortriebsrichtung | direction of drive | kategorie: `steigend`, `fallend` | — | — | vorgabe | kontext | projekt |
| `koordinatensystem` | Koordinatensystem | coordinate reference system | text | — | — | vorgabe | kontext | projekt |
| `hoehensystem` | Höhensystem | height system | text | — | — | vorgabe | kontext | projekt |
| `baugrund_art` | Baugrund | ground type | kategorie: `lockergestein`, `fels`, `gemischt` | — | — | vorgabe | kontext | projekt |
| `tbm_typ` | TBM-Typ | TBM type | kategorie: `fluessigkeitsschild`, `erddruckschild`, `variabel`, `einfachschild`, `doppelschild`, `gripper` | — | — | vorgabe | kontext | projekt |
| `tbm_bezeichnung` | Maschine | machine | text | — | — | vorgabe | kontext | projekt |
| `ausbruchdurchmesser` | Ausbruchdurchmesser | excavation diameter | zahl | m | 1 … 20 | vorgabe | kontext | projekt |
| `schildlaenge` | Schildlänge | shield length | zahl | m | 2 … 30 | vorgabe | kontext | projekt |
| `abstand_schneidrad_station` | Abstand Schneidrad – Bezugspunkt der Station | cutterhead to chainage reference | zahl | m | -100 … 300 | vorgabe | kontext | projekt |
| `abstand_schneidrad_ringbau` | Abstand Schneidrad – Ringbau | cutterhead to ring erection | zahl | m | 0 … 300 | vorgabe | kontext | projekt |
| `oeffnungsgrad` | Öffnungsgrad des Schneidrads | cutterhead opening ratio | zahl | % | 0 … 100 | vorgabe | kontext | projekt |
| `max_drehmoment` | Max. Schneidraddrehmoment | maximum cutterhead torque | zahl | MNm | 0 … 200 | vorgabe | kontext | projekt |
| `max_vorschubkraft` | Max. Vorschubkraft | maximum thrust | zahl | kN | 0 … 500000 | vorgabe | kontext | projekt |
| `max_drehzahl` | Max. Schneidraddrehzahl | maximum cutterhead speed | zahl | U/min | 0 … 30 | vorgabe | kontext | projekt |
| `max_stuetzdruck` | Max. Stützdruck | maximum support pressure | zahl | bar | 0 … 20 | vorgabe | kontext | projekt |
| `antriebsleistung` | Antriebsleistung des Schneidrads | cutterhead drive power | zahl | kW | 0 … 50000 | vorgabe | kontext | projekt |
| `ring_aussendurchmesser` | Außendurchmesser des Rings | ring outer diameter | zahl | m | 1 … 20 | vorgabe | kontext | projekt |
| `ring_innendurchmesser` | Innendurchmesser des Rings | ring inner diameter | zahl | m | 1 … 20 | vorgabe | kontext | projekt |
| `segmente_je_ring` | Segmente je Ring | segments per ring | ganzzahl | — | 3 … 12 | vorgabe | kontext | projekt |
| `konizitaet` | Konizität des Rings | ring taper | zahl | mm | 0 … 200 | vorgabe | kontext | projekt |
| `vortrieb_station_start` | Station am Start | start chainage | zahl | m | -10000 … 1e+06 | vorgabe | kontext | projekt |
| `vortrieb_station_ende` | Station am Ziel | end chainage | zahl | m | -10000 … 1e+06 | vorgabe | kontext | projekt |
| `ring_erster` | Erste Ringnummer | first ring number | ganzzahl | — | -1000 … 100000 | vorgabe | kontext | projekt |
| `ring_anzahl` | Anzahl der Ringe | number of rings | ganzzahl | — | 1 … 100000 | vorgabe | kontext | projekt |
| `station` | Station | chainage | zahl | m | -10000 … 1e+06 | beobachtung | schluessel | trasse, laengsschnitt, bohrungen, tbm_sensoren, ringbau, ortsbrust, bohrungsfenster |
| `rechtswert` | Rechtswert | easting | zahl | m | 0 … 1e+08 | beobachtung; trasse: vorgabe | kontext | trasse, ringbau, bohrungen, ringtabelle |
| `hochwert` | Hochwert | northing | zahl | m | 0 … 1e+08 | beobachtung; trasse: vorgabe | kontext | trasse, ringbau, bohrungen, ringtabelle |
| `hoehe` | Höhe der Gradiente | alignment elevation | zahl | m | -1000 … 5000 | beobachtung; trasse: vorgabe | kontext | trasse, ringbau, ringtabelle |
| `gelaende_hoehe` | Geländehöhe | ground surface elevation | zahl | m | -1000 … 5000 | beobachtung | kontext | laengsschnitt |
| `achse_hoehe` | Höhe der Tunnelachse | tunnel axis elevation | zahl | m | -1000 … 5000 | vorgabe | kontext | laengsschnitt, ringtabelle |
| `firste_hoehe` | Höhe der Firste | crown elevation | zahl | m | -1000 … 5000 | vorgabe | kontext | laengsschnitt |
| `sohle_hoehe` | Höhe der Sohle | invert elevation | zahl | m | -1000 … 5000 | vorgabe | kontext | laengsschnitt |
| `grundwasser_hoehe` | Grundwasserstand | groundwater level | zahl | m | -1000 … 5000 | prognose | kontext | laengsschnitt |
| `schichtbasis` | Unterkante der Schicht | layer base | zahl (mehrfach) | m | -1000 … 5000 | prognose | kontext | laengsschnitt |
| `bohrung_id` | Bohrung | borehole | text | — | — | beobachtung | schluessel | bohrungen, bohrprofile, sondierungen, bohrungsfenster |
| `datum` | Datum | date | datum | — | — | beobachtung | schluessel | bohrungen, schichtberichte, ereignisse, ortsbrust |
| `versatz` | Seitlicher Versatz zur Achse | lateral offset | zahl | m | -1000 … 1000 | beobachtung; ringtabelle: interpretation | kontext | bohrungen, ringtabelle, bohrungsfenster |
| `gok_hoehe` | Ansatzhöhe | ground level at borehole | zahl | m | -1000 … 5000 | beobachtung | kontext | bohrungen |
| `endteufe` | Endteufe | final depth | zahl | m | 0 … 2000 | beobachtung | kontext | bohrungen |
| `aufschlussart` | Art des Aufschlusses | type of investigation | kategorie: `kernbohrung`, `rammkernbohrung`, `drucksondierung`, `rammsondierung`, `schurf`, `sonstige` | — | — | beobachtung | kontext | bohrungen, sondierungen |
| `tiefe` | Tiefe | depth | zahl | m | 0 … 200 | beobachtung | kontext | sondierungen |
| `spitzenwiderstand` | Spitzenwiderstand | cone resistance | zahl | MPa | 0 … 120 | beobachtung | kontext | sondierungen |
| `mantelreibung` | Mantelreibung | sleeve friction | zahl | MPa | 0 … 5 | beobachtung | kontext | sondierungen |
| `reibungsverhaeltnis` | Reibungsverhältnis | friction ratio | zahl | % | 0 … 30 | beobachtung | kontext | sondierungen |
| `schlagzahl_n10` | Schlagzahl N10 | blow count N10 | zahl | 1/10 cm | 0 … 300 | beobachtung | kontext | sondierungen |
| `tiefe_von` | Tiefe von | depth from | zahl | m | 0 … 2000 | beobachtung | kontext | bohrprofile |
| `tiefe_bis` | Tiefe bis | depth to | zahl | m | 0 … 2000 | beobachtung | kontext | bohrprofile |
| `schicht_bezeichnung` | Benennung der Schicht | layer description | text | — | — | beobachtung | kontext | bohrprofile |
| `bodenklasse` | Bodenklasse (gruppiert) | ground class (grouped) | kategorie: `bindig`, `sand`, `kies_steine`, `fels`, `organisch`, `auffuellung` | — | — | interpretation | label | bohrprofile |
| `homogenbereich` | Homogenbereich | homogeneous zone | text | — | — | interpretation | kontext | bohrprofile |
| `bodengruppe` | Bodengruppe DIN 18196 | soil group DIN 18196 | text | — | — | interpretation | kontext | bohrprofile |
| `zeit` | Zeitstempel | timestamp | zeit | — | — | beobachtung | schluessel | tbm_sensoren, ortsbrust |
| `ring` | Ringnummer | ring number | ganzzahl | — | 0 … 100000 | beobachtung | schluessel | tbm_sensoren, ringbau, ortsbrust, ringtabelle |
| `vortriebsgeschwindigkeit` | Vortriebsgeschwindigkeit | advance rate | zahl | mm/min | 0 … 300 | beobachtung | antwort (ist) | tbm_sensoren, ringtabelle, bohrungsfenster |
| `penetration` | Penetration | penetration per revolution | zahl | mm/U | 0 … 100 | beobachtung | antwort | tbm_sensoren, ringtabelle, bohrungsfenster |
| `schneidraddrehzahl` | Schneidraddrehzahl | cutterhead speed | zahl | U/min | 0 … 20 | beobachtung | sollwert (ist) | tbm_sensoren, ringtabelle, bohrungsfenster |
| `schneidraddrehmoment` | Schneidraddrehmoment | cutterhead torque | zahl | MNm | 0 … 100 | beobachtung | antwort | tbm_sensoren, ringtabelle, bohrungsfenster |
| `vorschubkraft` | Gesamtvorschubkraft | total thrust force | zahl | kN | 0 … 300000 | beobachtung | antwort | tbm_sensoren, ringtabelle, bohrungsfenster |
| `pressendruck` | Pressendruck | thrust cylinder pressure | zahl (mehrfach) | bar | 0 … 700 | beobachtung | antwort | tbm_sensoren |
| `pressenweg` | Pressenweg | thrust cylinder stroke | zahl (mehrfach) | mm | 0 … 4000 | beobachtung | kontext | tbm_sensoren |
| `stuetzdruck` | Stützdruck | face support pressure | zahl (mehrfach) | bar | 0 … 15 | beobachtung | sollwert (ist) | tbm_sensoren, ringtabelle, bohrungsfenster |
| `schneckendrehzahl` | Schneckendrehzahl | screw conveyor speed | zahl | U/min | 0 … 40 | beobachtung | sollwert | tbm_sensoren |
| `schneckendrehmoment` | Schneckendrehmoment | screw conveyor torque | zahl | kNm | 0 … 2000 | beobachtung | antwort | tbm_sensoren |
| `schaum_fir` | Schauminjektionsrate (FIR) | foam injection ratio | zahl | % | 0 … 300 | beobachtung | sollwert | tbm_sensoren |
| `schaum_fer` | Schaumexpansionsrate (FER) | foam expansion ratio | zahl | - | 1 … 40 | beobachtung | sollwert | tbm_sensoren |
| `schaum_cf` | Tensidkonzentration (cf) | surfactant concentration | zahl | % | 0 … 10 | beobachtung | sollwert | tbm_sensoren |
| `suspension_dichte_zulauf` | Dichte Zulauf | feed line density | zahl | t/m³ | 0.9 … 2.5 | beobachtung | sollwert | tbm_sensoren |
| `suspension_dichte_ablauf` | Dichte Ablauf | discharge line density | zahl | t/m³ | 0.9 … 2.5 | beobachtung | antwort | tbm_sensoren |
| `suspension_durchfluss_zulauf` | Durchfluss Zulauf | feed flow | zahl | m³/h | 0 … 5000 | beobachtung | sollwert | tbm_sensoren |
| `suspension_durchfluss_ablauf` | Durchfluss Ablauf | discharge flow | zahl | m³/h | 0 … 5000 | beobachtung | antwort | tbm_sensoren |
| `foerdermasse` | Abbaumasse | excavated mass | zahl | t | 0 … 10000 | beobachtung | antwort | tbm_sensoren, ringbau |
| `ringspalt_verpressmenge` | Verpressmenge Ringspalt | annular grout volume | zahl | m³ | 0 … 100 | beobachtung | kontext | tbm_sensoren, ringbau |
| `ringspalt_verpressdruck` | Verpressdruck Ringspalt | annular grout pressure | zahl (mehrfach) | bar | 0 … 20 | beobachtung | kontext | tbm_sensoren, ringbau |
| `lageabweichung_horizontal` | Lageabweichung horizontal | horizontal deviation | zahl | mm | -2000 … 2000 | beobachtung | kontext | tbm_sensoren, ringbau |
| `lageabweichung_vertikal` | Lageabweichung vertikal | vertical deviation | zahl | mm | -2000 … 2000 | beobachtung | kontext | tbm_sensoren, ringbau |
| `betriebsart` | Betriebsart | operating mode | kategorie: `vortrieb`, `ringbau`, `stillstand` | — | — | beobachtung | kontext | tbm_sensoren |
| `vortrieb_aktiv` | Vortrieb aktiv | advance active | kategorie: `ja`, `nein` | — | — | beobachtung | kontext | tbm_sensoren |
| `ringbau_aktiv` | Ringbau aktiv | ring build active | kategorie: `ja`, `nein` | — | — | beobachtung | kontext | tbm_sensoren |
| `vortriebsgeschwindigkeit_soll` | Vortriebsgeschwindigkeit Soll | advance rate set-point | zahl | mm/min | 0 … 300 | vorgabe | sollwert (soll) | tbm_sensoren, ringtabelle, bohrungsfenster |
| `schneidraddrehzahl_soll` | Schneidraddrehzahl Soll | cutterhead speed set-point | zahl | U/min | 0 … 20 | vorgabe | sollwert (soll) | tbm_sensoren, ringtabelle, bohrungsfenster |
| `stuetzdruck_soll` | Stützdruck Soll | support pressure set-point | zahl (mehrfach) | bar | 0 … 15 | vorgabe | sollwert (soll) | tbm_sensoren, ringtabelle, bohrungsfenster |
| `kammer_niveau` | Niveau Arbeitskammer | working chamber level | zahl | m | -20 … 20 | beobachtung | sollwert (ist) | tbm_sensoren, ringtabelle, bohrungsfenster |
| `trockenmasse_ist` | Trockenmasse Ist | dry mass, measured | zahl | t | 0 … 10000 | beobachtung | antwort (ist) | tbm_sensoren, ringtabelle, bohrungsfenster |
| `trockenmasse_soll` | Trockenmasse Soll | dry mass, theoretical | zahl | t | 0 … 10000 | prognose | kontext (soll) | tbm_sensoren, ringtabelle, bohrungsfenster |
| `antriebsstrom` | Strom Hauptantrieb | main drive current | zahl (mehrfach) | A | 0 … 100000 | beobachtung | antwort | tbm_sensoren, ringtabelle, bohrungsfenster |
| `brecherdruck` | Brecherdruck | crusher pressure | zahl | bar | 0 … 500 | beobachtung | antwort | tbm_sensoren, ringtabelle, bohrungsfenster |
| `nachlaeuferzugkraft` | Zugkraft Nachläufer | backup pulling force | zahl | kN | 0 … 50000 | beobachtung | kontext | tbm_sensoren |
| `ereignis_text` | Meldetext | event text | text | — | — | beobachtung | kontext | ereignisse |
| `ereignis_code` | Meldungsnummer | event code | text | — | — | beobachtung | kontext | ereignisse |
| `ereignis_klasse` | Ereignisklasse | event class | kategorie: `maschine`, `sicherheit`, `logistik`, `betrieb`, `sonstiges`, `unklassifiziert` | — | — | interpretation | label | ereignisse |
| `vortrieb_beginn` | Beginn Vortrieb | excavation start | zeit | — | — | beobachtung | schluessel | ringbau, ringtabelle |
| `vortrieb_ende` | Ende Vortrieb | excavation end | zeit | — | — | beobachtung | schluessel | ringbau, ringtabelle |
| `ringbau_beginn` | Beginn Ringbau | ring build start | zeit | — | — | beobachtung | kontext | ringbau |
| `ringbau_ende` | Ende Ringbau | ring build end | zeit | — | — | beobachtung | kontext | ringbau |
| `dauer_stillstand` | Dauer Stillstand | standstill time | zahl | min | 0 … 100000 | beobachtung | kontext | ringbau |
| `ringtyp` | Ringtyp | ring type | text | — | — | beobachtung | kontext | ringbau |
| `schlusssteinlage` | Schlusssteinlage | key segment position | text | — | — | beobachtung | kontext | ringbau |
| `bemerkung` | Bemerkung | remark | text | — | — | beobachtung | kontext | ringbau, schichtberichte, ortsbrust |
| `schicht` | Schicht | shift | kategorie: `frueh`, `spaet`, `nacht`, `tag` | — | — | beobachtung | kontext | schichtberichte |
| `zeit_von` | Zeit von | start time | zeit | — | — | beobachtung | schluessel | schichtberichte, ereignisse |
| `zeit_bis` | Zeit bis | end time | zeit | — | — | beobachtung | schluessel | schichtberichte, ereignisse |
| `bericht_beginn` | Beginn des Berichtszeitraums | report period start | zeit | — | — | beobachtung | qualitaet | ereignisse |
| `bericht_ende` | Ende des Berichtszeitraums | report period end | zeit | — | — | beobachtung | qualitaet | ereignisse |
| `dauer` | Dauer | duration | zahl | min | 0 … 1440 | beobachtung | label | schichtberichte, ereignisse |
| `ring_von` | Ring von | ring from | ganzzahl | — | 0 … 100000 | beobachtung | schluessel | schichtberichte, ereignisse |
| `ring_bis` | Ring bis | ring to | ganzzahl | — | 0 … 100000 | beobachtung | schluessel | schichtberichte, ereignisse |
| `station_von` | Station von | chainage from | zahl | m | -10000 … 1e+06 | beobachtung | schluessel | schichtberichte, ringtabelle |
| `station_bis` | Station bis | chainage to | zahl | m | -10000 … 1e+06 | beobachtung | schluessel | schichtberichte, ringtabelle |
| `taetigkeit` | Tätigkeit | activity | kategorie: `vortrieb`, `ringbau`, `stillstand`, `wartung`, `werkzeugwechsel`, `sonstiges` | — | — | beobachtung | label | schichtberichte |
| `stillstandsgrund` | Stillstandsgrund | downtime reason | text | — | — | beobachtung | label | schichtberichte |
| `werkzeugwechsel_anzahl` | Gewechselte Werkzeuge | tools changed | ganzzahl | — | 0 … 500 | beobachtung | label | schichtberichte |
| `geologie_beobachtet` | Beobachtete Geologie | observed geology | text | — | — | beobachtung | label | schichtberichte, ortsbrust |
| `einheit_beobachtet` | Beobachtete Einheit | observed unit | text | — | — | beobachtung | label | ortsbrust |
| `anteil_fels` | Felsanteil | rock proportion | zahl | % | 0 … 100 | beobachtung | label | ortsbrust |
| `wasserzutritt` | Wasserzutritt | water inflow | kategorie: `trocken`, `feucht`, `tropfend`, `fliessend` | — | — | beobachtung | label | ortsbrust |
| `standfestigkeit` | Standfestigkeit der Ortsbrust | face stability | kategorie: `standfest`, `nachbruechig`, `instabil` | — | — | beobachtung | label | ortsbrust |
| `foto` | Foto | photo | text | — | — | beobachtung | kontext | ortsbrust |
| `station_schneidrad` | Station des Schneidrads | cutterhead chainage | zahl | m | -10000 … 1e+06 | interpretation | schluessel | ringtabelle |
| `penetration_abgeleitet` | Penetration (abgeleitet) | penetration (derived) | zahl | mm/U | 0 … 100 | interpretation | antwort | ringtabelle |
| `drehzahl_abgeleitet` | Schneidraddrehzahl (abgeleitet) | cutterhead speed (derived) | zahl | U/min | 0 … 20 | interpretation | sollwert | ringtabelle |
| `fpi` | Vorschubkraft je Penetration (FPI) | field penetration index | zahl | kN/(mm/U) | 0 … 100000 | interpretation | antwort | ringtabelle, bohrungsfenster |
| `tpi` | Drehmoment je Penetration (TPI) | torque penetration index | zahl | kNm/(mm/U) | 0 … 100000 | interpretation | antwort | ringtabelle, bohrungsfenster |
| `se_rot` | Spezifische Energie (Rotation) | rotational specific energy | zahl | MJ/m³ | 0 … 1000 | interpretation | antwort | ringtabelle, bohrungsfenster |
| `ortsbrust_anteil` | Anteil an der Ortsbrust | share of the face | zahl (mehrfach) | % | 0 … 100 | prognose; bohrungsfenster: beobachtung | kontext | ringtabelle, bohrungsfenster |
| `ortsbrust_einheit` | Schicht an der Ortsbrust | dominant layer at the face | text | — | — | prognose; bohrungsfenster: beobachtung | label | ringtabelle, bohrungsfenster |
| `abstand_grenze` | Abstand zur nächsten Schichtgrenze | distance to the nearest boundary | zahl | m | 0 … 1e+06 | interpretation | kontext | ringtabelle |
| `naechste_bohrung` | Nächste Bohrung | nearest borehole | text | — | — | interpretation | kontext | ringtabelle |
| `abstand_bohrung` | Abstand zur nächsten Bohrung | distance to the nearest borehole | zahl | m | 0 … 1e+06 | interpretation | kontext | ringtabelle |
| `sondierung_naechste` | Nächste Sondierung | nearest sounding | text | — | — | interpretation | kontext | ringtabelle |
| `abstand_sondierung` | Abstand zur nächsten Sondierung | distance to the nearest sounding | zahl | m | 0 … 1e+06 | interpretation | kontext | ringtabelle |
| `spitzenwiderstand_ortsbrust` | Spitzenwiderstand an der Ortsbrust | cone resistance at the face | zahl | MPa | 0 … 120 | beobachtung | kontext | ringtabelle, bohrungsfenster |
| `sondierungen_kontext` | Sondierungen im Fenster | soundings in the window | text | — | — | beobachtung | kontext | bohrungsfenster |
| `fenster_id` | Bohrungsfenster | borehole window | text | — | — | interpretation | schluessel | ringtabelle, bohrungsfenster |
| `geo_quelle` | Quelle des Bodens | source of the ground | kategorie: `beobachtung`, `prognose`, `interpretation` | — | — | interpretation | qualitaet | ringtabelle |
| `anlaufphase` | Anlaufphase | learning phase | kategorie: `ja`, `nein` | — | — | interpretation | qualitaet | ringtabelle |
| `taetigkeit_dauer` | Dauer je Tätigkeit | duration per activity | zahl (mehrfach) | min | 0 … 100000 | beobachtung | label | ringtabelle |
| `ereignis_dauer` | Dauer je Ereignisklasse | duration per event class | zahl (mehrfach) | min | 0 … 100000 | beobachtung | label | ringtabelle |
| `schichtbericht_deckung` | Schichtbericht vorhanden | covered by shift logs | kategorie: `ja`, `nein` | — | — | beobachtung | qualitaet | ringtabelle |
| `maschinenbericht_stillstand` | Stillstand laut Maschinenbericht | standstill per machine report | zahl | min | 0 … 100000 | beobachtung | label | ringtabelle |
| `maschinenbericht_deckung` | Maschinenbericht vorhanden | covered by machine reports | kategorie: `ja`, `nein` | — | — | beobachtung | qualitaet | ringtabelle |
| `ereignis_deckung` | Ereignisbericht vorhanden | covered by event reports | kategorie: `ja`, `nein` | — | — | beobachtung | qualitaet | ringtabelle |
| `stuetzdruck_firste` | Stützdruck an der Firste | support pressure at the crown | zahl (mehrfach) | bar | 0 … 15 | interpretation | sollwert (ist) | ringtabelle, bohrungsfenster |
| `stuetzdruck_band` | Stützdruckband | support pressure band | zahl (mehrfach) | bar | 0 … 15 | vorgabe | sollwert (soll) | ringtabelle |
| `stuetzdruck_band_ausserhalb` | Anteil außerhalb des Stützdruckbands | share outside the support pressure band | zahl | % | 0 … 100 | interpretation | label | ringtabelle |
| `stuetzdruck_abweichung` | Abweichung des Stützdrucks vom Soll | support pressure deviation from the set value | zahl | bar | -15 … 15 | interpretation | label | ringtabelle, bohrungsfenster |
| `stuetzdruck_haltung` | Anteil ohne gehaltenen Stützdruck | share of records off the held support pressure | zahl (mehrfach) | % | 0 … 100 | interpretation | label | ringtabelle |
| `datensaetze_vortrieb` | Datensätze im Vortrieb | boring records | ganzzahl | — | 0 … 1e+06 | interpretation | qualitaet | ringtabelle |
| `halbbreite` | Halbe Fensterbreite | window half-width | zahl | m | 0 … 100 | vorgabe | schluessel | bohrungsfenster |
| `ringe_gueltig` | Gültige Ringe im Fenster | valid rings in the window | ganzzahl | — | 0 … 100000 | interpretation | qualitaet | bohrungsfenster |
| `ausschluss` | Ausschlussgrund | exclusion reason | text | — | — | interpretation | qualitaet | bohrungsfenster |
| `ausschluss_ohne_versatz` | Ausschlussgrund ohne Versatzgrenze | exclusion reason without the offset limit | text | — | — | interpretation | qualitaet | bohrungsfenster |
| `interpolation_einheit` | Schicht aus der Interpolation ohne diese Bohrung | layer interpolated without this borehole | text | — | — | interpretation | label | bohrungsfenster |
| `interpolation_bohrungen` | Nachbarbohrungen der Interpolation | neighbouring boreholes of the interpolation | text | — | — | interpretation | kontext | bohrungsfenster |
| `interpolation_abstand` | Abstand zur näheren Nachbarbohrung | distance to the nearer neighbouring borehole | zahl | m | 0 … 1e+06 | interpretation | kontext | bohrungsfenster |
| `station_ring` | Station des Rings | ring chainage | zahl | m | -10000 … 1e+06 | interpretation | schluessel | ringtabelle |
| `station_unsicher` | Unsicherheit der Station | chainage uncertainty | zahl | m | 0 … 10000 | interpretation | qualitaet | bohrungsfenster |
| `ringe` | Ringe im Fenster | rings in the window | text | — | — | interpretation | kontext | bohrungsfenster |
| `versatz_bekannt` | Versatz bekannt | offset known | kategorie: `ja`, `nein` | — | — | interpretation | qualitaet | bohrungsfenster |
| `laengsschnitt_einheit` | Schicht des Längsschnitts an der Bohrung | layer of the section at the borehole | text | — | — | prognose | label | bohrungsfenster |

Types: `zahl` (number, needs dimension, unit, range), `ganzzahl` (integer), `zeit` (timestamp), `datum` (date),
`text`, `kategorie` (one of the listed values; each value has aliases, e.g. *Bohren*, *Boring* → `vortrieb`).
`mehrfach`: several columns may map to the same Größe (e.g. one Stützdruck sensor per height); they stay separate
columns with an instance label.

The ranges are **plausibility bounds**, not design values: a value outside is marked, never removed (GT9).

## 4. Rules the check enforces

1. The file is valid against the schema; ids of Themen and Größen are unique.
2. Every key is a Größe; every Thema named by a Größe exists; every required Größe belongs to its Thema.
3. A Größe of type `zahl` has a dimension and a unit from that dimension's table; the SI unit has the factor 1; the
   same unit (`m³` = `m3`) never has two factors.
4. **A name leads to exactly one Größe within a Thema** (id, name, English name, aliases, compared without case,
   umlauts or punctuation). Otherwise a mapping proposal would be a guess. Names whose meaning changes from export to
   export (`X`, `Y`, `Druck`) are therefore **not** aliases: the user picks them. A result Thema (Ringtabelle, Bohrungsfenster) is never read
   from a file and has no proposal; its columns are named by the id, so the rule does not apply there (0.4.0: the
   height of the ring and of the axis both answer to *Gradiente*).
5. A value name of a `kategorie` leads to exactly one value.
6. A Thema with tables has at least one Größe.
7. `klasse_thema` names only Themen of its Größe; `soll_ist` only on numbers.

## 5. Versions and changes

`version` follows semantic versioning; a package names the dictionary as `ground-dict@<major>.<minor>`
([04 §3](04_ground_package.md)).

| Change | Version |
|---|---|
| New alias, better description, new unit in a dimension | patch (0.1.0 → 0.1.1) |
| New Größe, new Thema, new value of a `kategorie` | minor |
| Rename or remove an id, change a unit or a type | major (from 1.0); **ids are never renamed silently** |

Below 1.0 every minor version may break: a package must name the same `0.<minor>` as the app. From 1.0 the major
version must match and the package may be older than the app, never newer.

A new Größe needs: an id, both names, the type, for numbers the dimension, unit and a range with its source, the
aliases that are unambiguous (rule 4), the Themen, its class and its role.

| Version | Date | Change |
|---|---|---|
| 0.1.0 | 2026-12-05 | 6 Themen, 55 Größen |
| 0.2.0 | 2026-12-05 | Class and role per Größe, source and time base per Thema, data catalogue (CSV); new Themen Projekt und TBM, Längsschnitt, Bohrungen, Bohrprofile and the result tables Ringtabelle and Bohrungsfenster; dimensions `leistung`, `kraftindex`, `momentindex`, unit MJ/m³ |
| 0.2.1 | 2026-12-05 | Bohrungen: a head table with Ansatzhöhe but no position is accepted (`bohrung_id` + `gok_hoehe`); the station then comes from another entry of the same borehole, e.g. the Längsschnitt labels ([07 §2](07_ring_table_and_windows.md)) |
| 0.2.2 | 2026-12-06 | Bohrungen also from a Lageplan as PDF (format `pdf`): station and offset of each borehole symbol from the stationing of the axis ([06 §2.5](06_project_section_and_model.md)) |
| 0.3.0 | 2026-12-06 | New Thema **Sondierungen** (`tiefe`, `spitzenwiderstand`, `mantelreibung`, `reibungsverhaeltnis`, `schlagzahl_n10`, `aufschlussart`; position and Ansatzhöhe from `bohrungen` under the same `bohrung_id`); dimension `schlagzahl`; units MN/m², kN/m²; results `sondierung_naechste`, `abstand_sondierung`, `spitzenwiderstand_ortsbrust`, `sondierungen_kontext` ([07 §5](07_ring_table_and_windows.md)) |
| 0.4.0 | 2026-12-08 | The result tables are a full contract for GroundML: new Größen `station_ring` (ringtabelle), `station_unsicher`, `ringe`, `versatz_bekannt`, `laengsschnitt_einheit` (bohrungsfenster); the position (`rechtswert`, `hochwert`, `hoehe`, `achse_hoehe`, `versatz`; the offset of a ring is an interpretation) and the machine values (`vortriebsgeschwindigkeit`, `penetration`, `schneidraddrehzahl`, `schneidraddrehmoment`, `vorschubkraft`, `stuetzdruck` as `_median`/`_iqr`) now belong to the Themen `ringtabelle` and `bohrungsfenster`; `station` and `versatz` to `bohrungsfenster`. Rule 4 is not applied to result Themen. A test checks that every column of both tables is a Größe of its Thema ([07](07_ring_table_and_windows.md)) |
| 0.4.1 | 2026-12-09 | `bodenklasse`: the soil classes GroundModel writes (Geschiebemergel, Geschiebelehm, Mergel, Löss, Lösslehm, Bänderton, Beckenton, Glimmerton, Lauenburger Ton → `bindig`; Blöcke → `kies_steine`) are aliases of the grouped classes; before, the package of GroundModel left them marked *kategorie_unbekannt* (seen with the Beispielvortrieb, [08](08_example_drive.md)) |
| 0.5.0 | 2026-12-11 | `tbm_sensoren`: the state signals of the control, `vortrieb_aktiv` and `ringbau_aktiv` (`ja`/`nein`; 1/0, true/false, ein/aus read as such). Without a column `betriebsart` they give the operating mode of each record ([07 §1](07_ring_table_and_windows.md#1-ringtabelle), GT28) |
| 0.6.0 | 2026-12-12 | New Thema `ereignisse` (machine events: `zeit_von`, `zeit_bis`, `dauer`, `ring_von`, `ring_bis`, `ereignis_text`, `ereignis_code`, `ereignis_klasse`; GT34). `tbm_sensoren` (and the result tables): set-points `vortriebsgeschwindigkeit_soll`, `schneidraddrehzahl_soll`, `stuetzdruck_soll` (class *vorgabe*, role *sollwert*, *soll*), `kammer_niveau`, `trockenmasse_ist`, `trockenmasse_soll`, `antriebsstrom` (new dimension `strom`, A), `brecherdruck`, and `nachlaeuferzugkraft` (input only) (GT35). The Themen after `schichtberichte` move up by one |
| 0.7.0 | 2026-12-12 | Downtime per ring in `ringtabelle` (GT40): `taetigkeit_dauer[<taetigkeit>]` (minutes of stillstand, wartung, werkzeugwechsel from shift logs), `ereignis_dauer[<klasse>]` (minutes of events per class), `schichtbericht_deckung` (is the ring in any shift log). |
| 0.8.0 | 2026-12-13 | Support pressure at the crown (GT41): `stuetzdruck_firste[<sensor>]` and `stuetzdruck_firste` (each sensor referred to the crown hydrostatically, p − ρ·g·(R − h), from slurry density and sensor heights given per project), `stuetzdruck_band[smin\|smax]` (band from the support pressure calculation at the cutter station, soll) and `stuetzdruck_band_ausserhalb` (% of boring records outside the band). |
| 0.9.0 | 2026-12-13 | Downtime from the machine's Advance Reports when there are no shift logs (GT42): `dauer_stillstand` in `ringbau` (standstill time of the ring from its report, read by `berichte`), `maschinenbericht_stillstand` (min) and `maschinenbericht_deckung` (`ja`/`nein`) in `ringtabelle`; without a report the ring is not reported, never 0. |
| 0.10.0 | 2026-12-14 | Event coverage per ring (GT46): `ereignis_deckung` (ringtabelle, `ja`/`nein`: the ring interval lies wholly in a report period of the events); `ereignis_dauer` stays empty without it instead of 0. `bericht_beginn`, `bericht_ende` in `ereignisse` (the period the alarm or message report of a message covers; without them each file covers the span of its messages; `alarme` writes them per PDF) ([07 §6c](07_ring_table_and_windows.md)) |
| 0.11.0 | 2026-12-21 | After the thesis midterm (GT47): `ausschluss_ohne_versatz` (bohrungsfenster: the exclusions without the offset limit, so an offset study needs no new evaluation); `interpolation_einheit`, `interpolation_bohrungen`, `interpolation_abstand` (bohrungsfenster: the layer at the face linearly interpolated between the two neighbouring boreholes without this one, the planner's interpolation as an independent baseline); `stuetzdruck_abweichung` (ringtabelle, bohrungsfenster: crown pressure minus the set value at the crown) and `stuetzdruck_haltung[soll|median]` (ringtabelle: share of records more than the tolerance off the set value or off the ring median); `stuetzdruck_band` gets the instance `soll` (planned operating pressure) ([07 §4, §6d](07_ring_table_and_windows.md)) |

Propose a change in a pull request; the check and the tests must pass.

## 6. Explanation cards and glossary

`dictionary/ground-cards.json` (format `ground-cards/0.1`, check [`karten.py`](../groundtunnel/karten.py)) explains the
values, settings and steps of GroundTunnel and GroundML (GT54). It stands beside the dictionary, not in it: a new text
changes no dictionary version, no package and no result.

| Part of a card | Content |
|---|---|
| `titel`, `groessen` | name; the Größen of the dictionary it explains (empty for a step such as the Bohrungsfenster) |
| `bedeutung` | what the value says, in plain words |
| `rechnung` | how the app computes it, with its limits |
| `vorsicht` | what it does not say, and what else moves it |
| `quellen` | each with `werk` (key in the list of works), `stelle` (printed page, equation or section), `wofuer` (the one statement it supports) and `stand` |
| `implementierung` | the code it describes, `module:name`; a test looks it up |

**State of a source** (`stand`), always shown on the page:

| `stand` | Meaning |
|---|---|
| `seite_bestaetigt` | a person compared the statement with the page of the original; needs `bestaetigt_am` (date) |
| `seite_offen` | the page is given, no person has confirmed it yet |
| `nur_kurzfassung` | only the abstract was read |
| `eigene_festlegung` | a choice of this project, no literature (`werk` is `null`, `stelle` names the document that records it) |

No program sets `seite_bestaetigt`: a person opens the original, enters the state and the date in this file and copies
the file to GroundML. `glossar` holds the terms, some with the card that says more. Texts carry no internal
identifiers (decisions, hypotheses). A value offered under *Ringwerte* without a card, or a source without place and
state, fails the test.

On the page the **?** beside a value or step opens its card; the menu entry *Erklärungen und Begriffe* lists all of
them with a search. `web/karten.js` and `web/karten.css` are the same files in GroundML.
