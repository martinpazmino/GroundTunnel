---
title: "08 Example drive (Beispielvortrieb)"
date: 2026-12-09
tags: [example, ground-family, synthetic]
aliases: [Beispielvortrieb, Example drive]
status: living
---

# 08 Example drive (Beispielvortrieb)

Up: [Index](README.md) · Related: [01 Ground Family](01_ground_family.md) · [04 Ground package](04_ground_package.md) ·
[06 P00](06_project_section_and_model.md#6-p00-and-the-demo) · [05 Decisions](05_decisions.md)

The **Beispielvortrieb** is the main example of the Ground Family: one drive that GroundModel, GroundTunnel and
GroundML all show, so a reader can follow the same Bohrungen from the report to the ring table and on to the learned
prediction. P00 stays the small drive of the tests; the Beispielvortrieb is the one to look at.

## 1 What it is

Everything is **invented** (GT7). No figure, name, place or record comes from a project; only the *kind* of data is
modelled on what a real drive delivers:

| Part | In the example |
|---|---|
| Machine | Mixschild, Ausbruchdurchmesser 7.6 m, 900 rings of 1.5 m, station 2+150 to 3+500, rings built 8 m behind the cutterhead |
| Ground | Auffüllung, Geschiebemergel, Schmelzwassersand (`Sand`), Beckenton (`Baenderton`); at the face Geschiebemergel → Sand → Baenderton in a sag of the alignment → Sand → Geschiebemergel |
| Bohrungen | 16 Kernbohrungen (BK 1 … BK 16) at irregular spacing, BK 5 and BK 12 far off the axis (windows excluded), BK 7 not reviewed in GroundModel |
| Längsschnitt | the prediction of the report as a table; it agrees at the Bohrungen and drifts between them, and it does not draw a **Sandlinse** in the Geschiebemergel between BK 14 and BK 15 |
| Datenlogger | 20 records per ring in Vortrieb and two in Ringbau: speed, penetration, cutterhead speed and torque, thrust, support pressure; torque and thrust per penetration follow the ground at the face and react to the support pressure; the slurry circuit (density and flow in the feed and discharge lines): the discharge carries the feed and the excavated ground (mass balance with an invented wet density per unit), in Ringbau the circuit runs in bypass |
| Operation | the operator sets the support pressure after the Längsschnitt (a little more in predicted sand) and raises it by 1.2 bar for rings 580–586; the cutterhead speed changes in steps; tools wear before a **tool change** at ring 337, a maintenance at ring 452, a **downtime** at ring 660 |
| Gaps | no logger data for rings 700–702, no shift logs for rings 715–730 |
| Shift logs | an Excel workbook as site offices keep it (title rows, one row per shift, activity, tools changed, downtime reason, remark); shift, remark and reason stay in GroundTunnel (GT26) |
| Ringvermessung | surveyed ring centres with grout volume |

## 2 The chain

```
groundtunnel/beispiel.py (the invented truth)
  → groundmodel_json()              GroundModel data/beispiele/beispielvortrieb.json
  → GroundModel scripts/beispiel_paket.py   beispiel/groundmodel/   (the package "Weiter in GroundTunnel" hands over)
  → beispiel.anlegen()               a workspace with every input taken as proposed, computed
  → paket_ml                         GroundML beispiel/paket/       (the package "Weiter in GroundML" hands over)
```

`python werkzeuge/beispiel_kette.py --groundmodel <repo> --groundmodel-python <python> --groundml <repo>` runs it
again; the three repositories are then committed together. Each stage is the real code of its app, so the example also
checks the contracts between them: building it found that GroundModel writes soil classes the dictionary did not know
as `bodenklasse` (fixed in dictionary 0.4.1), that GroundML read the face shares as fractions where the package
holds percent (fixed in GroundML 0.5.0), and that the slurry sensors reached GroundML only as metas because they were
not Größen of the result Themen (fixed in dictionary 0.5.0: every number of the TBM data belongs to them).

Its tables are the only data files the repository may hold: the house rule (GT7) accepts a CSV or Parquet file only under `beispiel/` and only with the sha256 listed in the example's manifest; any other file fails the check.

## 3 Seeing it

| App | How |
|---|---|
| GroundModel | start page: *Beispielvortrieb öffnen*, or `?beispiel=beispielvortrieb` |
| GroundTunnel | `python -m groundtunnel server --beispiel` (workspace `./arbeit_beispiel`, created and computed when empty), or in an empty workspace the button *Beispielvortrieb laden*, or `?beispiel=beispielvortrieb` |
| GroundML | the example is loaded when the workspace is empty and run once; or *Beispielvortrieb laden* in Ground-Paket, or `?beispiel=beispielvortrieb` |

While the example is open, the family switch in the header opens **the same example** in the other app
(`?beispiel=beispielvortrieb`). The example never goes into a workspace that holds another project (409, exit code 2):
`POST /api/beispiel` creates it only in an empty workspace and leaves a workspace that already holds it unchanged.

## 4 What it shows (and the tests check)

- The **windows**: 16 per half-width, BK 1 in the learning phase, BK 5 and BK 12 too far off the axis, BK 7 with a
  layer boundary in the window: 12 valid reference windows at ±5 m.
- In GroundML: the learned prediction beats the Längsschnitt without the held-out Bohrung; the **deviation check**
  puts each invented cause in its place: the tool wear before ring 337 → machine, the pressure step at ring 580 →
  operation, the learning phase → operation, the Sandlinse and the true boundaries behind the drawn ones →
  unexplained, consistent with a possible geological deviation.

## 5 Limits

Synthetic data answers what the methods do with known causes, never how well they work on a real drive. The figures
of the example are not results.
