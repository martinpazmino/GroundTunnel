"""Exportsatz des Arbeitsplatzes nach Art der Datei (docs/06 §4.1):

    <ziel>/ifc/modell.ifc                 gestrecktes Modell IFC 4.3 (Schichten, Röhre, Ringe, Bohrungen, Bohrungsfenster)
    <ziel>/frag/modell.frag               dasselbe als Fragments von That Open (werkzeuge/frag, braucht Node)
    <ziel>/json/bericht.json, vorschau.json   Bericht der Auswertung, Geometrie der Vorschau
    <ziel>/csv/ringtabelle.csv, fenster.csv, bohrungen.csv, sondierungen.csv
    <ziel>/parquet/ringtabelle.parquet, fenster.parquet   fuer Ground ML
    <ziel>/LIESMICH.md                    was wo liegt, mit sha256 jeder Datei

Gerechnet wird nichts Neues: exportiert wird der letzte Lauf von `auswerten`. Fehlt er, wird das gesagt. Ohne Node
oder ohne die Pakete in werkzeuge/frag fehlt nur das .frag, und das steht im LIESMICH.
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from . import __version__

WERKZEUG = Path(__file__).resolve().parents[1] / "werkzeuge" / "frag"
ORDNER = {"ifc": ["modell.ifc"], "json": ["bericht.json", "vorschau.json"],
          "csv": ["ringtabelle.csv", "fenster.csv", "bohrungen.csv", "sondierungen.csv"],
          "parquet": ["ringtabelle.parquet", "fenster.parquet"]}
QUELLE = {"modell.ifc": "modell", "vorschau.json": "modell"}           # sonst auswertung/


class ExportFehler(Exception):
    pass


def frag_erzeugen(ifc: Path, ordner: Path) -> tuple[Path | None, str | None]:
    """IFC → .frag mit werkzeuge/frag; ohne Node oder Pakete (npm ci) ein Hinweis statt der Datei."""
    node = shutil.which("node")
    if node is None or not (WERKZEUG / "node_modules" / "@thatopen" / "fragments").is_dir():
        return None, "Fragments (.frag) nicht erzeugt: Node oder werkzeuge/frag/node_modules fehlt (npm ci in werkzeuge/frag)"
    r = subprocess.run([node, str(WERKZEUG / "ifc_zu_frag.mjs"), str(ifc), "--ordner", str(ordner)], cwd=WERKZEUG,
                       capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        return None, f"Fragments (.frag) nicht erzeugt: {r.stderr.strip()[-400:]}"
    return ordner / (ifc.stem + ".frag"), None


def exportieren(wurzel: Path | str, ziel: Path | str, frag: bool = True, titel: str = "GroundTunnel") -> dict:
    """Den letzten Lauf des Arbeitsplatzes `wurzel` nach `ziel` kopieren, nach Art geordnet."""
    wurzel, ziel = Path(wurzel), Path(ziel)
    fehlt = [n for namen in ORDNER.values() for n in namen if not (wurzel / QUELLE.get(n, "auswertung") / n).is_file()]
    if "modell.ifc" in fehlt or "bericht.json" in fehlt:
        raise ExportFehler("noch keine Auswertung im Arbeitsplatz: erst auswerten (python -m groundtunnel auswerten)")
    hinweise = [f"nicht im Lauf: {n}" for n in fehlt]
    for art, namen in ORDNER.items():
        for n in namen:
            q = wurzel / QUELLE.get(n, "auswertung") / n
            if q.is_file():
                (ziel / art).mkdir(parents=True, exist_ok=True)
                shutil.copyfile(q, ziel / art / n)
    if frag:
        (ziel / "frag").mkdir(parents=True, exist_ok=True)
        _, h = frag_erzeugen(ziel / "ifc" / "modell.ifc", ziel / "frag")
        if h:
            hinweise.append(h)
    else:
        hinweise.append("Fragments (.frag) auf Wunsch nicht erzeugt")
    dateien = sorted(p for p in ziel.rglob("*") if p.is_file() and p.name != "LIESMICH.md")
    zeilen = [f"# Exportsatz {titel}", "",
              f"Erzeugt {datetime.now(timezone.utc).isoformat(timespec='seconds')} mit GroundTunnel {__version__} "
              "(`python -m groundtunnel export`), aus dem letzten Lauf von `auswerten`. Ordner nach Art der Datei:", "",
              "- `ifc/` gestrecktes Modell IFC 4.3: Schichten (IfcGeotechnicalStratum), Röhre und Ringe, Bohrungen "
              "(IfcBorehole), Bohrungsfenster der Hauptbreite (IfcBuildingElementProxy `Bohrungsfenster`, "
              "`CPset_Bohrungsfenster`)",
              "- `frag/` dasselbe als Fragments von That Open (gleiche Eigenschaften)",
              "- `json/` Bericht der Auswertung (Quellen, Regeln, Fenster) und Geometrie der Vorschau",
              "- `csv/`, `parquet/` Ringtabelle, Bohrungsfenster (alle Breiten, mit Ausschlussgrund), Bohrungen, "
              "Sondierungen (Werte an der Ortsbrust)", ""]
    zeilen += [f"Hinweis: {h}" for h in hinweise] + ([""] if hinweise else [])
    zeilen += ["| Datei | Bytes | sha256 |", "|---|---|---|"]
    zeilen += [f"| `{p.relative_to(ziel).as_posix()}` | {p.stat().st_size} | "
               f"`{hashlib.sha256(p.read_bytes()).hexdigest()}` |" for p in dateien]
    ziel.mkdir(parents=True, exist_ok=True)
    (ziel / "LIESMICH.md").write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    return {"ziel": str(ziel), "dateien": [p.relative_to(ziel).as_posix() for p in dateien], "hinweise": hinweise}
