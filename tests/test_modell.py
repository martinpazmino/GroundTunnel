"""Gestrecktes Modell (docs/06 §4): geschlossene Koerper, Volumen, gueltiges IFC 4.3 in Metern."""
import json
import re
from pathlib import Path

import numpy as np
import pytest

from groundtunnel import modell as md


def test_baender_und_rohre_sind_geschlossen():
    x = np.array([0.0, 1.0, 2.0, 3.0])
    netz = md._band(x, np.array([5.0, 5.0, 5.0, 5.0]), np.array([5.0, 3.0, 3.0, 5.0]), -1.0, 1.0)
    assert md.geschlossen(netz[1]) and md.volumen(*netz) == pytest.approx(2 * (1 + 2 + 1))
    r = md._rohr(np.array([0.0, 2.0]), np.array([0.0, 0.0]), 5.0, 4.0, n=64)
    assert md.geschlossen(r[1]) and md.volumen(*r) == pytest.approx(np.pi * 9 * 2, rel=0.01)
    assert md._band(x, np.zeros(4), np.zeros(4), -1, 1) is None


def test_p00_modell(p00):
    v = json.loads((p00.wurzel / "modell" / "vorschau.json").read_text(encoding="utf-8"))
    arten = [k["art"] for k in v["koerper"]]
    assert arten.count("ring") == 500 and arten.count("fenster") == 10 and arten.count("bohrung") == 40
    for k in v["koerper"]:
        d = np.array(k["dreiecke"]).reshape(-1, 3)
        p = np.array(k["knoten"]).reshape(-1, 3)
        assert md.geschlossen(d), k["name"]
        assert md.volumen(p, d) > 0, k["name"]
    ring = next(k for k in v["koerper"] if k["art"] == "ring")
    assert {"Ring", "Station_Ring", "Ortsbrust_Einheit", "tpi_median"} <= set(ring["eigenschaften"])


def test_p00_ifc(p00):
    import ifcopenshell
    import ifcopenshell.validate
    f = ifcopenshell.open(str(p00.wurzel / "modell" / "modell.ifc"))
    assert f.schema == "IFC4X3"
    assert {u.Name for u in f.by_type("IfcSIUnit") if u.UnitType == "LENGTHUNIT"} == {"METRE"}
    sond = [b for b in f.by_type("IfcBorehole") if (b.ObjectType or "").startswith("Sondierung")]
    assert len(f.by_type("IfcGeomodel")) == 1 and len(f.by_type("IfcBorehole")) - len(sond) == 10 and len(sond) == 4
    assert len([e for e in f.by_type("IfcBuildingElementProxy") if e.ObjectType == "Tübbingring"]) == 500
    assert not f.by_type("IfcMapConversion")                                    # gestreckt: keine Georeferenz
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, log)
    assert log.statements == []


def test_jede_eigenschaft_hat_auf_der_seite_eine_bezeichnung(p00):
    """GT52: das Feld im Viewer nennt jede Eigenschaft mit Namen und Einheit. Ein neuer Schluessel ohne Bezeichnung steht
    dort unter „Weitere“ mit seinem Rohnamen und faellt hier auf."""
    js = (Path(md.__file__).parent / "web" / "ansichten.js").read_text(encoding="utf-8")
    tabelle = js[js.index("const EIGENSCHAFT = {"):js.index("const GRUPPEN")]
    bekannt = set(re.findall(r"(\w+): \[\"", tabelle))
    groessen = {g["id"] for g in json.loads((Path(md.__file__).parents[1] / "dictionary" / "ground-dict.json").read_text(encoding="utf-8"))["groessen"]}
    v = json.loads((p00.wurzel / "modell" / "vorschau.json").read_text(encoding="utf-8"))
    offen = {(k["art"], e) for k in v["koerper"] for e in k["eigenschaften"]
             if e not in bekannt and e not in {"Ring", "Sondierung"} and not e.startswith("Anteil_")
             and not (e.endswith("_median") and e[:-7] in groessen)}
    # Kennwerte der Sondierungen (q_c, f_s, R_f, N10) tragen ihren Namen schon im Schluessel
    assert {(a, e) for a, e in offen if not re.search(r"_Ortsbrust_(Median|IQR)$", e)} == set()


def test_eigenschaften_stehen_im_viewer(p00):
    """GT52: das Feld haengt im Viewer; ein Block darunter lag ausserhalb des Fensters."""
    js = (Path(md.__file__).parent / "web" / "ansichten.js").read_text(encoding="utf-8")
    assert re.search(r"leinwand\.append\([^;]*\bfeld\)", js) and "viewer-info" not in js
