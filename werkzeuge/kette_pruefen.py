"""Prueft die Kette der drei Apps mit dem Beispielvortrieb: GroundModel → GroundTunnel → GroundML (docs/08).

    python werkzeuge/kette_pruefen.py --groundmodel ../GroundModel --groundmodel-python <python mit dessen
                                      Abhaengigkeiten> --groundml ../GroundML --groundml-python <ebenso>

Jede App erzeugt ihr Paket mit ihrem eigenen Code, die naechste liest es. Geschrieben wird nur in einen
voruebergehenden Ordner; die Repositorien bleiben, wie sie sind (neu erzeugen: werkzeuge/beispiel_kette.py). Befunde:

1. ein Paket besteht die Pruefung der App nicht, die es liest
2. eine Bohrung oder ein Ring geht unterwegs verloren, oder die Pruefung einer Bohrung kommt nicht an
3. ein abgelegtes Beispiel ist aelter als der Code: die Apps zeigten dann Verschiedenes
4. GroundML lernt aus dem neuen Paket etwas anderes als aus dem abgelegten
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL))

import pandas as pd  # noqa: E402  (Suchpfad oben)

from groundtunnel import beispiel, paket, paket_ml  # noqa: E402
from groundtunnel.woerterbuch import standard  # noqa: E402


class KetteGerissen(RuntimeError):
    """Eine App ist gescheitert: danach gibt es nichts mehr zu vergleichen."""


def _lauf(befehl: list[str], ordner: Path, was: str) -> str:
    e = subprocess.run(befehl, cwd=ordner, capture_output=True, text=True, encoding="utf-8")
    if e.returncode:
        raise KetteGerissen(f"{was} (Code {e.returncode}): {(e.stderr or e.stdout).strip()[-1500:]}")
    return e.stdout


def _tabelle(p: Path) -> pd.DataFrame:
    return pd.read_parquet(p) if p.suffix == ".parquet" else pd.read_csv(p, sep=None, engine="python")


def unterschiede(neu: pd.DataFrame, alt: pd.DataFrame) -> list[str]:
    """Worin sich zwei Tabellen unterscheiden; Zahlen gelten bis auf Rundungsreste als gleich."""
    if list(neu.columns) != list(alt.columns):
        fehlt, dazu = sorted(set(alt.columns) - set(neu.columns)), sorted(set(neu.columns) - set(alt.columns))
        return [f"Spalten anders (neu: {', '.join(dazu) or '–'}; weg: {', '.join(fehlt) or '–'})"]
    if len(neu) != len(alt):
        return [f"{len(neu)} statt {len(alt)} Zeilen"]
    out = []
    for c in neu.columns:
        try:
            pd.testing.assert_series_equal(neu[c], alt[c], check_dtype=False, rtol=1e-9, atol=1e-9)
        except AssertionError:
            anders = int((neu[c].astype("string").fillna("") != alt[c].astype("string").fillna("")).sum())
            out.append(f"Spalte {c}: {anders} Werte anders")
    return out


def pakete_vergleichen(neu: Path, alt: Path, name: str) -> list[str]:
    """Tabellen des neuen Pakets gegen das abgelegte Beispiel."""
    m, a = (json.loads((o / paket.MANIFEST).read_text(encoding="utf-8")) for o in (neu, alt))
    pfade = {f["path"] for f in m["files"]}
    befunde = [f"{name}: Datei {p} nur in {wo}" for p, wo in
               [(p, "dem neuen Paket") for p in sorted(pfade - {f["path"] for f in a["files"]})]
               + [(p, "dem abgelegten Beispiel") for p in sorted({f["path"] for f in a["files"]} - pfade)]]
    if m["dictionary"] != a["dictionary"]:
        befunde.append(f"{name}: Wörterbuch {a['dictionary']}, jetzt {m['dictionary']}")
    for p in sorted(x for x in pfade if x.endswith((".csv", ".parquet")) and (alt / x).is_file()):
        befunde += [f"{name}: {p}: {u}" for u in unterschiede(_tabelle(neu / p), _tabelle(alt / p))]
    return befunde


def _bohrungen(ordner: Path) -> dict[str, bool]:
    """Bohrungen eines Pakets von GroundModel mit ihrem Pruefstand (herkunft.json)."""
    h = json.loads((ordner / "herkunft.json").read_text(encoding="utf-8"))
    return {k: bool(v.get("geprueft")) for k, v in h["bohrungen"].items()}


def _gelernt(python: str, repo: Path, quelle: Path, ziel: Path) -> tuple[dict, pd.DataFrame]:
    _lauf([python, "-m", "groundml", "lernen", str(quelle), "--ziel", str(ziel), "--bootstrap", "200"], repo,
          "GroundML lernt nicht aus dem Paket")
    return json.loads((ziel / "bewertung.json").read_text(encoding="utf-8")), _tabelle(ziel / "vorhersage.parquet")


def pruefen(groundmodel: Path, gm_python: str, groundml: Path, gml_python: str, sagen=print) -> list[str]:
    befunde: list[str] = []
    with tempfile.TemporaryDirectory(prefix="kette-") as tmp:
        t = Path(tmp)
        _lauf([gm_python, str(groundmodel / "scripts" / "beispiel_paket.py"), "--ziel", str(t / "gm")], groundmodel,
              "GroundModel schreibt kein Paket")
        befunde += [f"Paket aus GroundModel: {b}" for b in paket.pruefen(
            json.loads((t / "gm" / paket.MANIFEST).read_text(encoding="utf-8")), t / "gm", standard())]
        befunde += pakete_vergleichen(t / "gm", beispiel.GROUNDMODEL_PAKET, "Beispiel in GroundTunnel")
        bohrungen = _bohrungen(t / "gm")
        sagen(f"1 GroundModel   {len(bohrungen)} Bohrungen, {sum(bohrungen.values())} geprüft")

        abgelegt, beispiel.GROUNDMODEL_PAKET = beispiel.GROUNDMODEL_PAKET, t / "gm"
        try:
            ap = beispiel.anlegen(t / "arbeit")
        finally:
            beispiel.GROUNDMODEL_PAKET = abgelegt
        e = paket_ml.schreiben(ap, t / "gt")
        ringe = pd.read_parquet(t / "gt" / "tabellen" / "ringtabelle.parquet")
        uebernommen = set(pd.read_csv(ap.wurzel / "auswertung" / "bohrungen.csv")["bohrung_id"].astype(str))
        if weg := sorted(set(bohrungen) - uebernommen):
            befunde.append(f"GroundTunnel verliert Bohrungen: {', '.join(weg)}")
        geerbt = _bohrungen(t / "gt" / "geerbt" / "ground-model")
        if geerbt != bohrungen:
            befunde.append("Der Prüfstand der Bohrungen kommt nicht unverändert im Paket für GroundML an")
        befunde += pakete_vergleichen(t / "gt", groundml / "beispiel" / "paket", "Beispiel in GroundML")
        sagen(f"2 GroundTunnel  {len(ringe)} Ringe, {len(uebernommen)} Bohrungen"
              + (f", Hinweise: {'; '.join(e['hinweise'])}" if e["hinweise"] else ""))

        _lauf([gml_python, "-m", "groundml", "paket-pruefen", str(t / "gt")], groundml, "GroundML lehnt das Paket ab")
        with ThreadPoolExecutor(2) as pool:
            (b_neu, v_neu), (b_alt, v_alt) = pool.map(lambda x: _gelernt(gml_python, groundml, *x), [
                (t / "gt", t / "ml-neu"), (groundml / "beispiel" / "paket", t / "ml-alt")])
        if sorted(v_neu["ring"]) != sorted(ringe["ring"]):
            befunde.append(f"GroundML sagt {len(v_neu)} Ringe vorher, das Paket hat {len(ringe)}")
        befunde += [f"Vorhersage aus dem neuen Paket: {u}" for u in unterschiede(v_neu, v_alt)]
        befunde += [f"Bericht aus dem neuen Paket: {k} ist anders" for k in ("gewaehlt", "bewertung", "band", "konform")
                    if b_neu.get(k) != b_alt.get(k)]
        sagen(f"3 GroundML      {len(v_neu)} Ringe vorhergesagt, gewählt: {b_neu['gewaehlt'] or 'kein Modell'}")
    return befunde


def main(argv: list[str] | None = None) -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--groundmodel", type=Path, required=True, help="Repository von GroundModel")
    a.add_argument("--groundmodel-python", default=sys.executable)
    a.add_argument("--groundml", type=Path, required=True, help="Repository von GroundML")
    a.add_argument("--groundml-python", default=sys.executable)
    args = a.parse_args(argv)
    try:
        befunde = pruefen(args.groundmodel.resolve(), args.groundmodel_python, args.groundml.resolve(), args.groundml_python)
    except KetteGerissen as e:
        befunde = [str(e)]
    for b in befunde:
        print(f"✗ {b}")
    print("Kette unterbrochen" if befunde else "✓ Die drei Apps zeigen denselben Vortrieb")
    return 1 if befunde else 0


if __name__ == "__main__":
    sys.exit(main())
