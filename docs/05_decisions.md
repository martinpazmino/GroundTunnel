---
title: "05 Decisions"
date: 2026-12-05
tags: [decisions, adr]
aliases: [Decisions, Entscheidungen]
status: living
---

# 05 Decisions

Up: [Index](README.md) · Related: [01 Ground Family](01_ground_family.md) · [03 Data Dictionary](03_data_dictionary.md) ·
[04 Ground package](04_ground_package.md) · [02 Inputs by Thema](02_inputs_by_thema.md) ·
[06 Project and model](06_project_section_and_model.md) · [07 Ring table and windows](07_ring_table_and_windows.md)

Decisions of GroundTunnel are numbered **GT1, GT2 …** (GroundModel uses D1 …). A decision changes only by a new one
that names the old.

| # | Date | Decision | Why |
|---|---|---|---|
| GT1 | 2026-12-05 | License **AGPL-3.0-or-later**, like GroundModel. | One license across the family; a service built on it stays open. |
| GT2 | 2026-12-05 | **Python**, the working rules of GroundModel: documentation in English with the German technical terms, code, comments and UI in German, rules as checks (`tests/test_hausregeln.py`), CI from the first commit. | Same habits across the family; a rule that is a test does not get forgotten. |
| GT3 | 2026-12-05 | The **Data Dictionary lives in `dictionary/` of GroundTunnel** until a second app reads it; then it moves to its own repository (GroundDictionary) with the same ids. | GroundTunnel is the first app that needs it in full; a repository without a second reader is overhead. |
| GT4 | 2026-12-05 | Inputs come **by Thema**: one section per kind of data (Trasse, TBM-Sensordaten, Ringbau und Vermessung, Schichtberichte, Ortsbrustdokumentation, Baugrundmodell); a file is mapped to the **predefined Größen** of its Thema. | The user's idea (Excel of the TBM → predefined sensors; shift logs apart); one section, one kind of row. |
| GT5 | 2026-12-05 | Everything joins by **Zeit, Ring and Station**; one coordinate system and one height system per project, named in the package; Station along one Trassenachse. | The per-ring dataset and the Ground Model must meet at the same place without guessing. |
| GT6 | 2026-12-05 | Each Größe has **one unit**; values are converted only with the factors of the dictionary; an unknown unit is marked, never guessed. | A wrong factor gives plausible-looking wrong data, the worst case for ML. |
| GT7 | 2026-12-05 | **Project data never in the repository** (TBM exports, shift logs, face mappings, results); tests generate synthetic data. | TBM data are confidential; checked by `test_keine_projektdaten_im_repository`. |
| GT8 | 2026-12-05 | Handoff by the manifest **ground-package/0.1** with sha256 per file and inherited packages; the dictionary version must fit. | The format of the Ground Family artifact; checkable without the other apps. |
| GT9 | 2026-12-05 | A doubtful value is **marked**, never deleted or hidden (out of range, unreadable, unknown unit or category). | As in GroundModel: the engineer and the model see what was doubtful. |
| GT10 | 2026-12-05 | **No network** in GroundTunnel 0.1; when needed, only through one module `netz.py`. | Offline by default for confidential data; checked by `test_netz_nur_ueber_netz_py`. |
| GT11 | 2026-12-05 | A file is mapped by a **proposal and a click**: GroundTunnel proposes per column a Größe with its unit, level and reason, never applies it by itself; ambiguous columns stay open; the confirmed mapping is kept as a **Zuordnungsprofil** per header signature and dictionary version and proposed again for the next export ([02](02_inputs_by_thema.md)). | A wrong sensor mapping silently poisons every ring; a TBM writes the same export format for the whole drive, so one confirmation should serve all its files. |
| GT12 | 2026-12-05 | The project starts with a **form** (Thema `projekt`): Baugrund, TBM after the machine cover sheet, Tübbingring, Vortrieb; its fields are Größen of the dictionary. The parameters of the analysis are settings with the defaults of the thesis plan ([06 §1](06_project_section_and_model.md)). | The machine data normalise the response (T/Tmax, face area) and place the rings; Ground ML needs them too, so they belong to the contract. |
| GT13 | 2026-12-05 | The **Längsschnitt** comes as a table or from a **vectorised PDF**: calibration from the axis labels (or two clicks per axis), candidate lines and filled areas, roles and layer names proposed, taken over only on a click; the result is the same table as the upload. Scanned PDFs are not read ([06 §2](06_project_section_and_model.md)). | The section is usually only a PDF; vectors carry the exact lines, a raster would need guessing. Same proposal-and-click rule as GT11. |
| GT14 | 2026-12-05 | The **position of the rings** comes from the ring table, else surveyed ring coordinates (projected on the Trasse or unrolled), else the TBM data, else the project; the axis height from surveyed rings, else the Längsschnitt, else the Trasse. The ground is taken at the cutterhead station. Nothing is guessed ([06 §3](06_project_section_and_model.md)). | With ring coordinates alone the rings can be placed exactly without a section; observed (as-built) beats design. |
| GT15 | 2026-12-05 | **Borehole windows** as in the thesis plan: ±5 m primary, ±2 m and ±10 m as checks, offset ≤ 25 m, no predicted boundary inside, learning phase and rings without boring records out, at least 3 rings; values are median and IQR of the ring medians; excluded windows stay in the table with their reason ([07 §4](07_ring_table_and_windows.md)). | The rules decide results, so they are fixed in code before the results are seen (R3) and every exclusion is visible. |
| GT16 | 2026-12-05 | The 3D model is **straightened** (x = Station, the Gradiente kept), representative, without georeference, written as **IFC 4.3** with closed meshes in METRE; the page shows the same geometry with three.js vendored in the repository ([06 §4](06_project_section_and_model.md)). | The user asked for a model of the drive without its curves where the layers are seen; one geometry for IFC and view keeps them equal; no CDN keeps the app offline (GT10). |
| GT17 | 2026-12-05 | The **ground at the face** is the face-area weighting of the layers in the circle of the excavation; dominant from 75 %, else *gemischt*. At a borehole it is an observation, from the Längsschnitt a prediction, interpolated between boreholes an interpretation ([07 §3](07_ring_table_and_windows.md)). | One rule for rings and boreholes makes them comparable; the class keeps observation, interpretation and prediction apart as the thesis requires. |
