---
title: "01 Ground Family and the role of GroundTunnel"
date: 2026-12-05
tags: [ground-family, architecture, scope, roadmap]
aliases: [Ground Family, Architektur]
status: accepted
---

# 01 Ground Family and the role of GroundTunnel

Up: [Index](README.md) · Related: [03 Data Dictionary](03_data_dictionary.md) · [04 Ground package](04_ground_package.md) ·
[05 Decisions](05_decisions.md)

## 1. The family

Five apps in a chain, from the Bohrung to the twin. Each one ends with a package and a button that opens the next;
the Data Dictionary is the common contract, and GroundTwin returns what was observed to correct model and forecast.

```mermaid
flowchart LR
  PDF[PDF Bohrprofile] --> GM[Ground Model]
  GM <--> GA[Ground Analysis]
  GM -- package --> GT[Ground Tunnel]
  TBM[TBM data of the drive] --> GT
  SL[Shift logs, face mapping] --> GT
  GT -- per-ring dataset --> ML[Ground ML]
  ML -- model --> TW[GroundTwin]
  LIVE[Live data of the partial drive] --> TW
  TW -. corrects the forecast .-> ML
  TW -. Bayesian update of the Schichten .-> GM
```

| App | Role | Out | Repository |
|---|---|---|---|
| Ground Model | Deterministic Baugrundmodell from Bohrprofile in PDF and plans; the base package every other app inherits | IFC 4.3, JSON, .frag | [martinpazmino/GroundModel](https://github.com/martinpazmino/GroundModel) (formerly GroundTwin) |
| Ground Analysis | Implicit modelling (GemPy), uncertainty per unit; two-way with Ground Model | probabilities, JSON | today inside GroundModel (`services/analyse`) |
| **Ground Tunnel** | **Ingests and cleans the TBM data of the whole drive; joins everything by Station and Ring in one CRS** | per-ring dataset, labels; Parquet, CSV, JSON | this repository |
| Ground ML | Ground at the face from the machine data, checked at the boreholes (leave-one-borehole-out), with confidence per ring; an add-on for Orange Data Mining | prediction per ring, evaluation; Parquet, JSON | [martinpazmino/GroundML](https://github.com/martinpazmino/GroundML) (started) |
| GroundTwin | Live integration of model, forecast and the partial drive; return packages | IFC, .frag, JSON | planned |
| Data Dictionary | Common contract: variables, units, CRS, Station/Ring key, schema version | JSON Schema, Markdown | [`dictionary/`](../dictionary/ground-dict.json) here until a second app reads it (GT3) |

The **Bachelorarbeit** covers Ground Tunnel and Ground ML (with GroundTwin as the outlook); Ground Model exists.

## 2. What GroundTunnel owns

**In:** the package of Ground Model, the TBM data of the whole drive, ring build and survey, shift logs, face mapping.
**Out:** the per-ring dataset after the Data Dictionary and the ground-truth labels (from shift logs and face mapping),
as a package for Ground ML.

GroundTunnel **does**:
- read each kind of input in its own section (Thema) and map it to the predefined Größen (GT4);
- convert units with the dictionary only (GT6) and mark what is doubtful (GT9);
- join time series, rings and stations on the Trassenachse (GT5);
- aggregate per ring, compute the ground at the face and the borehole reference windows (E2, [07](07_ring_table_and_windows.md));
- show the drive as a straightened 3D model with the layers (IFC 4.3, [06](06_project_section_and_model.md));
- attach labels from shift logs and face mapping (E2, next).

GroundTunnel **does not**:
- change the Baugrundmodell (that is Ground Model's job; GroundTunnel reads its package);
- train or forecast (Ground ML);
- decide the ground class from machine data: labels come from observations (shift logs, face mapping), never from
  the sensor values they will be compared with.

## 3. Keys

Every row of every Thema carries at least one key: **Zeit** (sensor data), **Ring** (ring build, face mapping) or
**Station** (alignment). Ring build links ring and Station; the Trasse links Station and coordinates; the time
windows of Vortrieb per ring link the sensor time series to the ring. Details in [03](03_data_dictionary.md).

## 4. Principles from GroundModel

- A doubtful value is marked, never hidden; a false label is worse than a missing one.
- Rules are checks (`tests/test_hausregeln.py`), not prose.
- General rules, never exceptions per file or per contractor.
- Project data stay out of the repository (GT7).

## 5. Roadmap

| Step | Content | State |
|---|---|---|
| E0 | Base: Data Dictionary 0.1, ground-package/0.1 with checks, CLI, house rules, CI | built |
| E1 | Inputs by Thema: upload Excel/CSV, mapping proposal to the predefined Größen, confirm on a click, normalise, mapping profiles; a page with one section per Thema ([02](02_inputs_by_thema.md)) | built |
| E2 | Ringdatensatz: per ring the window of Vortrieb, aggregated sensor values and indices, the ground at the face, borehole windows ([07](07_ring_table_and_windows.md)) | built; Stillstände and labels from shift logs and face mapping next |
| E3 | Baugrundmodell along the axis: Projekt und TBM, the Längsschnitt as table or vectorised PDF, the unit at the face per ring, the straightened IFC 4.3 model ([06](06_project_section_and_model.md)) | built; the Ground Model package arrives with `?pkg=` and becomes the inputs Bohrungen, Bohrprofile, Sondierungen (GT23); reading its IFC into the section next |
| E4 | Handoff: write the package for Ground ML (Ringtabelle, Bohrungsfenster, the Ground Model package inherited), as a folder or ZIP for Orange ([04 §5](04_ground_package.md#5-what-groundtunnel-puts-in-its-package), GT24) | built |
| E5 | Data Dictionary to its own repository when Ground ML reads it | planned; GroundML reads a byte-identical copy pinned by sha256 until then |
