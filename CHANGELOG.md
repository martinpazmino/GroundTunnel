# Changelog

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
