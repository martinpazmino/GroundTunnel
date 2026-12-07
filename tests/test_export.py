"""Exportsatz nach Art der Datei (docs/06 §4.1) am synthetischen Vortrieb P00."""
import json
import re
import shutil
from pathlib import Path

import pytest

from groundtunnel import export as ex
from groundtunnel.__main__ import main

WURZEL = Path(__file__).resolve().parents[1]


def test_export_ordner_nach_art(p00, tmp_path):
    e = ex.exportieren(p00.wurzel, tmp_path / "satz", frag=False, titel="P00")
    assert {d.split("/")[0] for d in e["dateien"]} == {"ifc", "json", "csv", "parquet"}
    assert "ifc/modell.ifc" in e["dateien"] and "csv/fenster.csv" in e["dateien"]
    b = json.loads((tmp_path / "satz" / "json" / "bericht.json").read_text(encoding="utf-8"))
    assert b["fenster"]["±5"]["gesamt"] == 10
    text = (tmp_path / "satz" / "LIESMICH.md").read_text(encoding="utf-8")
    assert "auf Wunsch nicht erzeugt" in text and re.search(r"`ifc/modell.ifc` \| \d+ \| `[0-9a-f]{64}`", text)


def test_export_ohne_auswertung(tmp_path):
    with pytest.raises(ex.ExportFehler):
        ex.exportieren(tmp_path / "leer", tmp_path / "satz")
    assert main(["export", "--arbeit", str(tmp_path / "leer"), "--ziel", str(tmp_path / "satz")]) == 2


def test_frag_werkzeug_gepinnt_mit_geotechnik():
    """Exakte Versionen wie der Viewer von GroundModel; die Geotechnik-Klassen angemeldet (sonst fehlen Schichten und
    Bohrungen im .frag)."""
    paket = json.loads((ex.WERKZEUG / "package.json").read_text(encoding="utf-8"))
    assert paket["dependencies"] == {"@thatopen/fragments": "3.6.0", "web-ifc": "0.0.77"}
    text = (ex.WERKZEUG / "ifc_zu_frag.mjs").read_text(encoding="utf-8")
    block = re.search(r"GEOTECHNIK\s*=\s*\[(.*?)\]", text, re.S).group(1)
    assert {"IFCBOREHOLE", "IFCGEOMODEL", "IFCGEOTECHNICALSTRATUM"} <= set(re.findall(r"WEBIFC\.(IFC[A-Z]+)", block))


@pytest.mark.skipif(shutil.which("node") is None or not (ex.WERKZEUG / "node_modules" / "@thatopen").is_dir(),
                    reason="Node oder werkzeuge/frag/node_modules fehlt (npm ci in werkzeuge/frag)")
def test_frag_aus_dem_export(p00, tmp_path):
    e = ex.exportieren(p00.wurzel, tmp_path / "satz", titel="P00")
    assert "frag/modell.frag" in e["dateien"] and not e["hinweise"]
    assert (tmp_path / "satz" / "frag" / "modell.frag").stat().st_size > 10000
