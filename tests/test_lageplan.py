"""Lageplan als PDF (docs/06 §2.5, GT21): Stationsreihen, Achse, Aufschluesse – am synthetischen Plan von P00."""
import numpy as np
import pytest

from groundtunnel import lageplan as L
from groundtunnel import p00


@pytest.fixture(scope="module")
def analyse():
    return L.analysieren(p00.lageplan_pdf(), 0, (p00.S0 - p00.RAND, p00.S1 + p00.RAND))


def _reihe(an, ebene):
    return next(r for r in an.reihen if r.ebene == ebene)


def test_reihen_und_vorschlag(analyse):
    """Drei Reihen: die neue Stationierung (vorgeschlagen), die alte auf ihrer Ebene, ein Band ohne Achse."""
    neu, alt, band = (_reihe(analyse, e) for e in ("Stationierung", "Stationierung 2019", "Hoehenplan Band"))
    assert analyse.vorschlag == neu.id
    assert neu.bereich == (1000.0, 2000.0) and alt.bereich == (1000.0, 1900.0)
    assert band.abstand is None and any("keine Stationsstriche" in h for h in band.hinweise)
    assert neu.massstab == pytest.approx(1 / p00.LAGEPLAN_PT_JE_M, rel=1e-3)
    assert neu.abweichung < 0.2 and alt.abweichung < 0.2
    # die falsch gesetzte Beschriftung ist genannt, nicht still verworfen
    assert any("1050.000" in h and "nicht in der Reihe" in h for h in neu.hinweise)


def test_achse_folgt_dem_bogen(analyse):
    """Zwischen den Stationsmarken folgt die Achse der gezeichneten Linie (Bogen R = 800 m), nicht der Sehne; vor und
    hinter den Marken ist sie fortgeschrieben und das ist vermerkt."""
    r = _reihe(analyse, "Stationierung")
    assert not r.sehnen
    assert len(r.achse) > 100                                  # dichte Linie, nicht nur die elf Marken
    assert r.fortgeschrieben and r.fortgeschrieben[0][1] == 1000.0
    k = p00.LAGEPLAN_PT_JE_M
    for s in (1350.0, 1500.0, 1650.0):                         # mitten im Bogen
        x, y = p00.lage([s])
        q = r.projizieren((150 + (float(x[0]) - p00.lage(np.arange(950.0, 2050.1, 5.0))[0].min()) * k,
                           150 + (p00.lage(np.arange(950.0, 2050.1, 5.0))[1].max() - float(y[0])) * k))
        assert q[0] == pytest.approx(s, abs=0.3) and abs(q[1]) < 0.3


def test_achsenpunkte_an_den_neuen_strichen(analyse):
    """Die Striche der alten Stationierung stehen 6 m neben den neuen: jeder Achsenpunkt einer Marke liegt am Strich
    der neuen Stationierung (die Ebene der Beschriftung entscheidet)."""
    r = _reihe(analyse, "Stationierung")
    ss = np.arange(p00.S0 - p00.RAND, p00.S1 + p00.RAND + 0.1, 5.0)
    X, Y = p00.lage(ss)
    k = p00.LAGEPLAN_PT_JE_M
    marken = [(s, x, y) for s, x, y in r.achse if abs(s - round(s / 100) * 100) < 1e-6]
    assert len(marken) == 11
    for s, x, y in marken:
        xs, ys = p00.lage([s])
        assert x == pytest.approx(150 + (float(xs[0]) - X.min()) * k, abs=0.2)
        assert y == pytest.approx(150 + (Y.max() - float(ys[0])) * k, abs=0.2)


def test_aufschluesse_station_und_versatz(analyse):
    """Jede Bohrung und die Sondierung auf 0,3 m genau (Station und Versatz rechts positiv): Kreis und Dreieck mit
    Fadenkreuz, Bezugslinie mit Knick, Bezugslinie als schmale Flaeche an der zweiten Zeile, weisse Maske hinter der
    Kennung, schwarze Bohrung neben einer blauen Sondierung."""
    liste = {e["bohrung_id"]: e for e in analyse.bohrungen[analyse.vorschlag]}
    for bid, (s, v) in p00.lageplan_wahr().items():
        e = liste[bid]
        assert e["station"] == pytest.approx(s, abs=0.3), bid
        assert e["versatz"] == pytest.approx(v, abs=0.3), bid
        assert "Fadenkreuz" in e["symbol"], bid
        assert 0 < e["unsicherheit"] < 3.0
    assert liste["B4"]["symbol"].startswith("Bezugslinie") and liste["B6"]["symbol"].startswith("Bezugslinie")
    assert liste["B1"]["symbol"].startswith("neben der Kennung")


def test_entfallen_mehrfach_und_weit(analyse):
    liste = {e["bohrung_id"]: e for e in analyse.bohrungen[analyse.vorschlag]}
    assert liste["B7"]["entfallen"] and "entfallen" in liste["B7"]["hinweis"]
    assert not liste["B1"]["entfallen"]
    assert "mehrfach" in liste["B9"]["hinweis"] and not liste["B9"]["weit"]          # die Stelle nahe der Achse gilt
    aus = liste[p00.LAGEPLAN_NUR_ANSICHT]
    assert aus["weit"] and "andere Ansicht" in aus["hinweis"]


def test_regeln_greifen(monkeypatch):
    """Jede Regel wird gebraucht (wie die Ablation in GroundModel): ohne die Wahl am inneren Ende des Strichs gilt die
    Roehre als Achse (Versatz um den Radius falsch), ohne Fuellgrad wird die Bezugslinie als Flaeche mit dem Kreis zu
    einer "Schraffur" und B6 bleibt ohne Symbol, ohne die Ebene der Beschriftung geraten alte und neue Striche
    durcheinander."""
    daten = p00.lageplan_pdf()
    wahr = p00.lageplan_wahr()

    def fehler():
        an = L.analysieren(daten, 0, (950.0, 2050.0))
        liste = {e["bohrung_id"]: e for e in an.bohrungen.get(an.vorschlag, [])}
        return {b for b, (s, v) in wahr.items() if b not in liste or abs(liste[b]["station"] - s) > 0.3
                or abs(liste[b]["versatz"] - v) > 0.3}
    assert fehler() == set()
    with monkeypatch.context() as m:
        m.setattr(L, "_achsstil_waehlen", lambda bewertet, stile, *_: max(bewertet, key=lambda s_: (bewertet[s_][0], stile[s_], -bewertet[s_][1])))
        assert len(fehler()) >= 8
    with monkeypatch.context() as m:
        m.setattr(L, "_fuellgrad", lambda z: 1.0)
        assert "B6" in fehler()
    with monkeypatch.context() as m:
        echt = L._beschriftungen
        m.setattr(L, "_beschriftungen", lambda page: [e | {"ebene": ""} for e in echt(page)])
        assert fehler()


def test_kein_plan():
    with pytest.raises(Exception):
        L.analysieren(b"kein pdf")
