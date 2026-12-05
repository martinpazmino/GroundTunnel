"""Laengsschnitt aus einem vektorisierten PDF (docs/06 §2.2) am synthetischen P00 (erzeugt zur Laufzeit, GT7)."""
import numpy as np
import pytest

from groundtunnel import laengsschnitt_pdf as lp
from groundtunnel import p00


@pytest.fixture(scope="module")
def analyse():
    return lp.analysieren(p00.laengsschnitt_pdf())


def test_kalibrierung_aus_den_beschriftungen(analyse):
    st, h = analyse.station, analyse.hoehe_g
    assert st and h and st.quelle == "automatisch"
    assert len(st.punkte) >= 10 and len(h.punkte) >= 5
    # x der Beschriftung 1+500 → 1500 m auf 5 cm genau; Hoehe 30 m auf 2 cm
    x = next(k for k, v in st.punkte if v == 1500)
    assert float(st.wert(x)) == pytest.approx(1500, abs=0.05)
    y = next(k for k, v in h.punkte if v == 30)
    assert float(h.wert(y)) == pytest.approx(30, abs=0.02)
    assert abs(st.a / h.a) == pytest.approx(11.3, abs=0.3)                  # Ueberhoehung der Zeichnung


def test_vorschlaege_und_namen(analyse):
    d = analyse.als_dict(p00.DURCHMESSER)
    rollen = [k["vorschlag"]["rolle"] for k in d["kandidaten"]]
    assert rollen.count("gelaende") == 1 and rollen.count("firste") == 1 and rollen.count("sohle") == 1
    assert rollen.count("achse") == 1 and rollen.count("grundwasser") == 1 and rollen.count("schichtgrenze") == 3
    assert all(k["vorschlag"]["rolle"] == "ignorieren" for k in d["kandidaten"] if k["raster"])
    namen = sorted(k["vorschlag"].get("name") for k in d["kandidaten"] if k["vorschlag"]["rolle"] == "schichtgrenze")
    assert namen == ["Auffüllung", "Geschiebemergel", "Quartärer Sand"] and d["unterste"] == "Tertiärer Ton"
    gel = next(k for k in d["kandidaten"] if k["vorschlag"]["rolle"] == "gelaende")
    assert gel["vorschlag"]["hoehe_mittel"] < 45                              # nicht der Rahmen


def test_uebernehmen_trifft_die_zeichnung(analyse):
    d = analyse.als_dict(p00.DURCHMESSER)
    rollen = {k["id"]: {"rolle": k["vorschlag"]["rolle"], "name": k["vorschlag"].get("name")} for k in d["kandidaten"]}
    ls = lp.uebernehmen(analyse, rollen, unterste=d["unterste"])
    assert ls.namen == ["Auffüllung", "Geschiebemergel", "Quartärer Sand", "Tertiärer Ton"]
    s = np.array([1100.0, 1500.0, 1900.0])
    for sch, wahr in zip(ls.schichten[:3], p00.basen(s)[:3]):
        assert np.allclose(sch.basis.bei(s), wahr, atol=0.15)
    assert np.allclose(ls.tunnel_mitte(s, p00.DURCHMESSER / 2), p00.achse(s), atol=0.1)
    assert ls.quelle["art"] == "pdf" and ls.quelle["seite"] == 1


def test_manuelle_kalibrierung_und_fehler(analyse):
    g = lp.manuell([[100.0, 1000.0], [600.0, 1500.0]], "Station")
    assert g.wert(350.0) == pytest.approx(1250.0) and g.quelle == "manuell"
    with pytest.raises(lp.PdfFehler):
        lp.manuell([[100.0, 1000.0]], "Station")
    with pytest.raises(lp.PdfFehler):
        lp.uebernehmen(analyse, {"K999": {"rolle": "gelaende"}})
    with pytest.raises(lp.PdfFehler):
        lp.uebernehmen(analyse, {"K1": {"rolle": "fluss"}})


def test_kein_pdf_und_leere_seite():
    with pytest.raises(lp.PdfFehler):
        lp.analysieren(b"kein pdf")
    import pymupdf
    doc = pymupdf.open()
    doc.new_page()
    a = lp.analysieren(doc.tobytes())
    assert not a.kandidaten and any("gescannt" in h for h in a.hinweise) and a.station is None


def test_stationsschreibweisen():
    assert lp.station_wert("1+250,50") == 1250.5 and lp.station_wert("km 0+950") == 950.0
    assert lp.station_wert("35.00") is None and lp.station_wert("B1") is None
