# Contributing to GroundTunnel

GroundTunnel turns the data of a TBM drive into a per-ring dataset for the Ground Family. A wrong unit or a false label
gives plausible-looking wrong data, the worst case for a forecast; that is why the rules below are checks.

## Set up

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -c constraints.txt   # Python 3.13; with another version, without -c
python -m pytest
```

## Before every pull request

1. `python -m pytest` passes (GitHub runs it on every push: [Prüfungen](.github/workflows/pruefungen.yml)).
2. **Data Dictionary changed** (`dictionary/`): the check passes (`python -m groundtunnel woerterbuch`), the version is
   raised as in [docs/03 §5](docs/03_data_dictionary.md), and the tables of docs/03 list the new Größen.
3. **Dependencies changed:** `requirements.txt` and the exact versions in `constraints.txt` (`pip freeze`).
4. A decision goes into [docs/05](docs/05_decisions.md) (GT…).

## Project rules (checked by `tests/test_hausregeln.py`)

- **No project data in the repository** (TBM exports, shift logs, face mappings, results; GT7): tests build synthetic
  data at run time.
- **Nothing swallowed silently:** no `except` without a type or with an empty body.
- **Environment variables** start with `GROUNDTUNNEL_` (or `PORT`).
- **No network** outside a module `netz.py` (GT10).
- **No secrets and no ids of language models** in the files.
- **Documentation as linked notes:** frontmatter with `title`, a line `Up:`, no dead relative links.

And, as in GroundModel:
- a doubtful value is **marked**, never deleted or hidden (GT9);
- general rules, never exceptions for one file or one contractor;
- documentation in **English** with the German technical terms; code, comments and interface texts in **German**.

## License

By contributing you agree that your contribution is licensed under AGPL-3.0-or-later.
