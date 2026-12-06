"""Sondierungen (docs/07 §5, GT22): Werte an der Ortsbrust, Kontext in Ring und Fenster, nie Referenz; IFC."""
import math

import numpy as np
import pandas as pd
import pytest

from groundtunnel import auswertung as aw
from groundtunnel import bohrungen as bh
from groundtunnel import p00 as P
from groundtunnel import sondierungen as sd


class _Achse:
    def hoehe(self, s):
        return np.full(len(s), 20.0)


def _tabelle(sid, ende, qc_ortsbrust=10.0):
    t = np.round(np.arange(0.2, ende + 1e-9, 0.2), 2)
    return pd.DataFrame({"bohrung_id": sid, "tiefe": t, "spitzenwiderstand": np.where((t >= 15) & (t <= 25), qc_ortsbrust, 2.0)})


def test_werte_im_abschnitt_der_ortsbrust():
    """GOK 40, Achse 20, r = 5: die Ortsbrust liegt 15 bis 25 m unter GOK. Median und Anzahl dort, die Abdeckung,
    und was fehlt, wird gesagt: Ende in der Ortsbrust, Ende ueber der Firste, ohne Lage, ohne Ansatzhoehe."""
    df = pd.concat([_tabelle("DS 1", 30.0), _tabelle("DS 2", 20.0), _tabelle("DS 3", 10.0), _tabelle("DS 9", 30.0),
                    _tabelle("DS 5", 30.0)])
    bohr = [bh.Bohrung("DS 1", 100.0, 2.0, 40.0), bh.Bohrung("DS 2", 200.0, None, 40.0),
            bh.Bohrung("DS 3", 300.0, 0.0, 40.0), bh.Bohrung("DS 5", 500.0, 0.0, None)]
    s = {x.id: x for x in sd.lesen(df, bohr)}
    sd.ortsbrust(list(s.values()), _Achse(), 5.0)
    assert s["DS 1"].ortsbrust["spitzenwiderstand"] == (10.0, 0.0, 51) and s["DS 1"].abdeckung == 1.0
    assert (s["DS 1"].ortsbrust_von, s["DS 1"].ortsbrust_bis) == (15.0, 25.0) and not s["DS 1"].hinweise
    assert s["DS 2"].abdeckung == pytest.approx(0.5) and "endet in der Ortsbrust: 50 %" in s["DS 2"].hinweise[0]
    assert not s["DS 3"].ortsbrust and "endet über der Firste" in s["DS 3"].hinweise[0]
    assert "nicht im Thema Bohrungen" in s["DS 9"].hinweise[0] and not s["DS 9"].ortsbrust
    assert any("ohne Ansatzhöhe" in h for h in s["DS 5"].hinweise)
    assert s["DS 1"].art_text == "CPT" and s["DS 1"].kurven()[0][0] == "q_c"
    t = sd.tabelle(list(s.values()))
    assert len(t) == 5 and t.set_index("bohrung_id").loc["DS 1", "q_c_median"] == 10.0


@pytest.fixture(scope="module")
def p00_tabellen(p00):
    w = p00.wurzel / "auswertung"
    return (pd.read_csv(w / "sondierungen.csv").set_index("bohrung_id"), pd.read_parquet(w / "fenster.parquet"),
            pd.read_parquet(w / "ringtabelle.parquet"))


def test_p00_werte_an_der_ortsbrust(p00_tabellen):
    """Der Median an der Ortsbrust ist der Median der gemessenen Werte zwischen Firste und Sohle (unabhaengig
    nachgerechnet); DS 4 endet ueber der Firste und hat keinen Wert."""
    s, _, _ = p00_tabellen
    r = P.PROJEKT["ausbruchdurchmesser"] / 2
    for sid, st, _, ende in P.SONDIERUNGEN:
        z, gok = s.loc[sid, "achse_hoehe"], s.loc[sid, "gok_hoehe"]
        werte = [qc for t, qc, _, _ in P.sondierung_werte(st, ende) if gok - (z + r) <= t <= gok - (z - r)]
        if werte:
            assert s.loc[sid, "q_c_median"] == pytest.approx(float(np.median(werte)), abs=1e-3), sid
            assert s.loc[sid, "q_c_n"] == len(werte)
        else:
            assert math.isnan(s.loc[sid, "q_c_median"]) and "endet über der Firste" in s.loc[sid, "hinweise"]
    assert s.loc["DS 2", "q_c_median"] > 5 and s.loc["DS 2", "abdeckung_prozent"] == 100.0


def test_p00_kontext_nie_referenz(p00_tabellen, p00):
    """Keine Sondierung bekommt ein Bohrungsfenster; im Fenster einer Bohrung steht sie als Kontext (Station ±
    Halbbreite, Versatz bis 25 m), die Referenz bleibt dieselbe; im Ring nur innerhalb des Fensters."""
    s, f, ringe = p00_tabellen
    assert not f["bohrung_id"].str.startswith("DS").any()
    f = f.set_index("fenster_id")
    assert f.loc["B2±5", "sondierungen_kontext"] == "DS 2" and f.loc["B2±5", "ausschluss"] == ""
    assert f.loc["B2±5", "spitzenwiderstand_ortsbrust"] == pytest.approx(s.loc["DS 2", "q_c_median"])
    assert f.loc["B5±5", "sondierungen_kontext"] == "" and f.loc["B5±10", "sondierungen_kontext"] == "DS 1"
    assert "DS 3" not in set(ringe["sondierung_naechste"])                     # 31 m Versatz: ausserhalb der Grenze
    nah = ringe[(ringe["station_schneidrad"] - 1152.0).abs() <= 5.0]
    assert len(nah) and (nah["spitzenwiderstand_ortsbrust"] == s.loc["DS 2", "q_c_median"]).all()
    weit = ringe[(ringe["station_schneidrad"] - 1152.0).abs().between(5.5, 40.0) & (ringe["sondierung_naechste"] == "DS 2")]
    assert weit["spitzenwiderstand_ortsbrust"].isna().all()
    import json
    b = json.loads((p00.wurzel / "auswertung" / "bericht.json").read_text(encoding="utf-8"))
    assert b["sondierungen"] == 4 and b["sondierungen_an_der_ortsbrust"] == 3 and b["fenster"]["±5"]["referenz"] == 8


def test_ohne_messwerte_waere_es_ein_fenster(p00):
    """Die Regel greift: ohne das Thema Sondierungen sind die DS nur Eintraege im Thema Bohrungen und bekaemen
    Fenster (ausgeschlossen: kein Boden); mit den Messwerten bekommen sie keines."""
    from groundtunnel import projekt as pj
    d = aw.daten_laden(p00)
    p = pj.laden(p00.wurzel, p00.w)
    d.sondierungen = None
    f = aw.auswerten(p, d).fenster
    assert f["bohrung_id"].str.startswith("DS").any()


def test_p00_ifc_sondierungen(p00):
    import ifcopenshell
    import ifcopenshell.util.element as ue
    f = ifcopenshell.open(str(p00.wurzel / "modell" / "modell.ifc"))
    sond = [b for b in f.by_type("IfcBorehole") if b.ObjectType == "Sondierung CPT"]
    assert sorted(b.Name for b in sond) == ["DS 1", "DS 2", "DS 3", "DS 4"]
    ds2 = next(b for b in sond if b.Name == "DS 2")
    ps = ue.get_psets(ds2)
    assert ps["CPset_Sondierung"]["q_c_Ortsbrust_Median"] > 5 and ps["CPset_Sondierung"]["Art"] == "CPT"
    tabellen = f.by_type("IfcPropertyTableValue")
    assert {t.Name for t in tabellen} == {"q_c", "f_s", "R_f"} and len(tabellen) == 12        # 4 Sondierungen × 3
    assert all(len(t.DefiningValues) == len(t.DefinedValues) for t in tabellen)
    assert max(len(t.DefinedValues) for t in tabellen) == 160                              # 32 m je 0,2 m
    import json
    v = json.loads((p00.wurzel / "modell" / "vorschau.json").read_text(encoding="utf-8"))
    assert sum(1 for k in v["koerper"] if k["art"] == "sondierung") == 4
