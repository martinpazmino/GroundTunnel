"""Die Pruefung der Kette (werkzeuge/kette_pruefen.py) schlaegt an, wenn ein abgelegtes Beispiel nicht mehr passt. Der
ganze Lauf braucht die drei Repositorien mit ihren Abhaengigkeiten; hier laufen nur seine Vergleiche."""
from __future__ import annotations

import json
import shutil
import sys

import pandas as pd
import pytest

from groundtunnel import beispiel, paket

sys.path.insert(0, str(beispiel.GROUNDMODEL_PAKET.parents[1]))
from werkzeuge import kette_pruefen as kp  # noqa: E402  (Suchpfad oben)


def test_gleiches_paket_hat_keinen_befund_und_ein_anderer_wert_einen(tmp_path):
    neu = tmp_path / "neu"
    shutil.copytree(beispiel.GROUNDMODEL_PAKET, neu)
    assert kp.pakete_vergleichen(neu, beispiel.GROUNDMODEL_PAKET, "Beispiel") == []
    p = neu / "themen" / "bohrungen.csv"
    zeilen = p.read_text(encoding="utf-8").splitlines(keepends=True)
    p.write_text("".join(zeilen[:-1]), encoding="utf-8")
    assert kp.pakete_vergleichen(neu, beispiel.GROUNDMODEL_PAKET, "Beispiel") == ["Beispiel: themen/bohrungen.csv: 16 statt 17 Zeilen"]
    m = json.loads((neu / paket.MANIFEST).read_text(encoding="utf-8"))
    m["dictionary"], m["files"] = "ground-dict@0.1", m["files"][1:]
    (neu / paket.MANIFEST).write_text(json.dumps(m), encoding="utf-8")
    befunde = kp.pakete_vergleichen(neu, beispiel.GROUNDMODEL_PAKET, "Beispiel")
    assert any("nur in dem abgelegten" in b for b in befunde) and any("ground-dict@0.1" in b for b in befunde)


def test_unterschiede_je_spalte():
    a = pd.DataFrame({"ring": [1, 2], "wert": [0.1, None]})
    assert kp.unterschiede(a, a + 0) == []
    assert kp.unterschiede(a.assign(wert=[0.1 + 1e-12, None]), a) == []                       # Rundungsrest
    assert kp.unterschiede(a.assign(wert=[0.1, 0.0]), a) == ["Spalte wert: 1 Werte anders"]    # leer ist nicht null
    assert "neu: x" in kp.unterschiede(a.rename(columns={"wert": "x"}), a)[0]


def test_eine_gescheiterte_app_wird_genannt(tmp_path):
    with pytest.raises(kp.KetteGerissen, match="GroundML lehnt das Paket ab .Code 3.: kaputt"):
        kp._lauf([sys.executable, "-c", "import sys; print('kaputt', file=sys.stderr); sys.exit(3)"], tmp_path, "GroundML lehnt das Paket ab")
