"""Gestrecktes Modell (docs/06 §4): geschlossene Koerper, Volumen, gueltiges IFC 4.3 in Metern."""
import json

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
