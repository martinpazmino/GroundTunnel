---
title: "03 Data Dictionary (ground-dict 0.1)"
date: 2026-12-05
tags: [data-dictionary, contract, units, keys]
aliases: [Data Dictionary, ground-dict, Woerterbuch]
status: accepted
---

# 03 Data Dictionary (ground-dict 0.1)

Up: [Index](README.md) · Related: [01 Ground Family](01_ground_family.md) · [04 Ground package](04_ground_package.md) ·
[05 Decisions](05_decisions.md) · [Glossary](glossary.md)

The Data Dictionary is the **common contract** of the Ground Family: every app reads and writes against the same
version. It is one JSON file, [`dictionary/ground-dict.json`](../dictionary/ground-dict.json), checked against
[`dictionary/ground-dict.schema.json`](../dictionary/ground-dict.schema.json) and against the rules of §4 by
`groundtunnel.woerterbuch.pruefen` (tests `tests/test_woerterbuch.py`). It lives here until a second app reads it,
then it moves to its own repository (GroundDictionary) with the same ids (GT3).

```bash
python -m groundtunnel woerterbuch                 # all Themen and Größen
python -m groundtunnel woerterbuch --thema ringbau
```

## 1. Structure

| Part | Content |
|---|---|
| `schluessel` | The keys that join everything: `zeit` (timestamp), `ring` (ring number), `station` (chainage in m). |
| `koordinaten` | One coordinate system per project (EPSG code in the package, never mixed); heights in m NHN in the project's height system; Station along the project's Trassenachse, `1+234,50` read as 1234.50 m. |
| `dimensionen` | Per physical dimension its SI unit and the known units with their factor to it (`druck`: Pa, kPa, MPa, mbar, bar …). |
| `themen` | The input sections (§2): what one row is, accepted formats, which Größen must be mapped. |
| `groessen` | The predefined variables (§3): id, German and English name, type, dimension, unit, range, aliases, Themen. |

Ids are lower case German without umlauts (`stuetzdruck`), like the code. Names keep the umlauts
(`Stützdruck`); `name_en` gives the English term.

## 2. Themen (input sections)

A Thema is one section of input: the user uploads a file of that kind (an Excel export of the TBM, a table of shift
logs …) and maps its columns to the Größen of the Thema. A Thema is ready when **one group** of its required Größen is
mapped (`pflicht`, groups joined by *or*). The Baugrundmodell is a package from Ground Model, checked and taken over,
not mapped.

| # | Thema | One row is | Required (one group) | Größen |
|---|---|---|---|---|
| 1 | **Trasse** (`trasse`, alignment) | ein Achspunkt | `station` + `rechtswert` + `hochwert` | 4 |
| 2 | **TBM-Sensordaten** (`tbm_sensoren`, TBM sensor data) | ein Zeitschritt oder ein Ring | `zeit` or `ring` or `station` | 26 |
| 3 | **Ringbau und Vermessung** (`ringbau`, ring build and survey) | ein Ring | `ring` | 15 |
| 4 | **Schichtberichte** (`schichtberichte`, shift logs) | eine Tätigkeit oder eine Schicht | `datum` or `zeit_von` | 14 |
| 5 | **Ortsbrustdokumentation** (`ortsbrust`, face mapping) | eine Aufnahme der Ortsbrust | `ring` or `station` | 11 |
| 6 | **Baugrundmodell** (`baugrundmodell`, ground model) | keine Tabelle | — (package) | 0 |

## 3. Größen (predefined variables)

| Id | Name | English | Type | Unit | Range | Themen |
|---|---|---|---|---|---|---|
| `zeit` | Zeitstempel | timestamp | zeit | — | — | tbm_sensoren, ortsbrust |
| `datum` | Datum | date | datum | — | — | schichtberichte, ortsbrust |
| `ring` | Ringnummer | ring number | ganzzahl | — | 0 … 100000 | tbm_sensoren, ringbau, ortsbrust |
| `station` | Station | chainage | zahl | m | -10000 … 1e+06 | trasse, tbm_sensoren, ringbau, ortsbrust |
| `rechtswert` | Rechtswert | easting | zahl | m | 0 … 1e+08 | trasse |
| `hochwert` | Hochwert | northing | zahl | m | 0 … 1e+08 | trasse |
| `hoehe` | Höhe der Gradiente | alignment elevation | zahl | m | -1000 … 5000 | trasse |
| `vortriebsgeschwindigkeit` | Vortriebsgeschwindigkeit | advance rate | zahl | mm/min | 0 … 300 | tbm_sensoren |
| `penetration` | Penetration | penetration per revolution | zahl | mm/U | 0 … 100 | tbm_sensoren |
| `schneidraddrehzahl` | Schneidraddrehzahl | cutterhead speed | zahl | U/min | 0 … 20 | tbm_sensoren |
| `schneidraddrehmoment` | Schneidraddrehmoment | cutterhead torque | zahl | MNm | 0 … 100 | tbm_sensoren |
| `vorschubkraft` | Gesamtvorschubkraft | total thrust force | zahl | kN | 0 … 300000 | tbm_sensoren |
| `pressendruck` | Pressendruck | thrust cylinder pressure | zahl (mehrfach) | bar | 0 … 700 | tbm_sensoren |
| `pressenweg` | Pressenweg | thrust cylinder stroke | zahl (mehrfach) | mm | 0 … 4000 | tbm_sensoren |
| `stuetzdruck` | Stützdruck | face support pressure | zahl (mehrfach) | bar | 0 … 15 | tbm_sensoren |
| `schneckendrehzahl` | Schneckendrehzahl | screw conveyor speed | zahl | U/min | 0 … 40 | tbm_sensoren |
| `schneckendrehmoment` | Schneckendrehmoment | screw conveyor torque | zahl | kNm | 0 … 2000 | tbm_sensoren |
| `schaum_fir` | Schauminjektionsrate (FIR) | foam injection ratio | zahl | % | 0 … 300 | tbm_sensoren |
| `schaum_fer` | Schaumexpansionsrate (FER) | foam expansion ratio | zahl | - | 1 … 40 | tbm_sensoren |
| `schaum_cf` | Tensidkonzentration (cf) | surfactant concentration | zahl | % | 0 … 10 | tbm_sensoren |
| `suspension_dichte_zulauf` | Dichte Zulauf | feed line density | zahl | t/m³ | 0.9 … 2.5 | tbm_sensoren |
| `suspension_dichte_ablauf` | Dichte Ablauf | discharge line density | zahl | t/m³ | 0.9 … 2.5 | tbm_sensoren |
| `suspension_durchfluss_zulauf` | Durchfluss Zulauf | feed flow | zahl | m³/h | 0 … 5000 | tbm_sensoren |
| `suspension_durchfluss_ablauf` | Durchfluss Ablauf | discharge flow | zahl | m³/h | 0 … 5000 | tbm_sensoren |
| `foerdermasse` | Abbaumasse | excavated mass | zahl | t | 0 … 10000 | tbm_sensoren, ringbau |
| `ringspalt_verpressmenge` | Verpressmenge Ringspalt | annular grout volume | zahl | m³ | 0 … 100 | tbm_sensoren, ringbau |
| `ringspalt_verpressdruck` | Verpressdruck Ringspalt | annular grout pressure | zahl (mehrfach) | bar | 0 … 20 | tbm_sensoren, ringbau |
| `lageabweichung_horizontal` | Lageabweichung horizontal | horizontal deviation | zahl | mm | -2000 … 2000 | tbm_sensoren, ringbau |
| `lageabweichung_vertikal` | Lageabweichung vertikal | vertical deviation | zahl | mm | -2000 … 2000 | tbm_sensoren, ringbau |
| `betriebsart` | Betriebsart | operating mode | kategorie: `vortrieb`, `ringbau`, `stillstand` | — | — | tbm_sensoren |
| `ringbreite` | Ringbreite | ring width | zahl | m | 0.5 … 3 | ringbau |
| `vortrieb_beginn` | Beginn Vortrieb | excavation start | zeit | — | — | ringbau |
| `vortrieb_ende` | Ende Vortrieb | excavation end | zeit | — | — | ringbau |
| `ringbau_beginn` | Beginn Ringbau | ring build start | zeit | — | — | ringbau |
| `ringbau_ende` | Ende Ringbau | ring build end | zeit | — | — | ringbau |
| `ringtyp` | Ringtyp | ring type | text | — | — | ringbau |
| `schlusssteinlage` | Schlusssteinlage | key segment position | text | — | — | ringbau |
| `schicht` | Schicht | shift | kategorie: `frueh`, `spaet`, `nacht`, `tag` | — | — | schichtberichte |
| `zeit_von` | Zeit von | start time | zeit | — | — | schichtberichte |
| `zeit_bis` | Zeit bis | end time | zeit | — | — | schichtberichte |
| `dauer` | Dauer | duration | zahl | min | 0 … 1440 | schichtberichte |
| `ring_von` | Ring von | ring from | ganzzahl | — | 0 … 100000 | schichtberichte |
| `ring_bis` | Ring bis | ring to | ganzzahl | — | 0 … 100000 | schichtberichte |
| `station_von` | Station von | chainage from | zahl | m | -10000 … 1e+06 | schichtberichte |
| `station_bis` | Station bis | chainage to | zahl | m | -10000 … 1e+06 | schichtberichte |
| `taetigkeit` | Tätigkeit | activity | kategorie: `vortrieb`, `ringbau`, `stillstand`, `wartung`, `werkzeugwechsel`, `sonstiges` | — | — | schichtberichte |
| `stillstandsgrund` | Stillstandsgrund | downtime reason | text | — | — | schichtberichte |
| `werkzeugwechsel_anzahl` | Gewechselte Werkzeuge | tools changed | ganzzahl | — | 0 … 500 | schichtberichte |
| `geologie_beobachtet` | Beobachtete Geologie | observed geology | text | — | — | schichtberichte, ortsbrust |
| `bemerkung` | Bemerkung | remark | text | — | — | ringbau, schichtberichte, ortsbrust |
| `einheit_beobachtet` | Beobachtete Einheit | observed unit | text | — | — | ortsbrust |
| `anteil_fels` | Felsanteil | rock proportion | zahl | % | 0 … 100 | ortsbrust |
| `wasserzutritt` | Wasserzutritt | water inflow | kategorie: `trocken`, `feucht`, `tropfend`, `fliessend` | — | — | ortsbrust |
| `standfestigkeit` | Standfestigkeit der Ortsbrust | face stability | kategorie: `standfest`, `nachbruechig`, `instabil` | — | — | ortsbrust |
| `foto` | Foto | photo | text | — | — | ortsbrust |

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
   export (`X`, `Y`, `Druck`) are therefore **not** aliases: the user picks them.
5. A value name of a `kategorie` leads to exactly one value.
6. A Thema with tables has at least one Größe.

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
aliases that are unambiguous (rule 4) and the Themen. Propose it in a pull request; the check and the tests must pass.
