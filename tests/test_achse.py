"""Achse und Lage der Ringe (docs/06 §3): Projektion, Reihenfolge der Quellen, keine geratene Lage."""
import numpy as np
import pandas as pd
import pytest

from groundtunnel import achse as ac
from groundtunnel import projekt as pj
from groundtunnel.woerterbuch import standard


def _projekt(**werte):
    return pj.pruefen({"ausbruchdurchmesser": 8.0, **werte}, {}, standard())


def test_projizieren_station_und_versatz():
    g = ac.Grundriss(np.array([0.0, 100.0]), np.array([0.0, 100.0]), np.array([0.0, 0.0]), "Trasse")
    assert g.projizieren(30.0, -5.0) == pytest.approx((30.0, 5.0))          # rechts der Richtung: positiv
    assert g.projizieren(30.0, 5.0) == pytest.approx((30.0, -5.0))
    assert g.projizieren(150.0, 0.0) == pytest.approx((100.0, 50.0))         # hinter dem Ende: Abstand zum Ende


def test_ringlage_reihenfolge_der_quellen():
    p = _projekt(ringbreite=2.0, ring_anzahl=3, vortrieb_station_start=100.0, ring_erster=1,
                 abstand_schneidrad_ringbau=10.0)
    r, quelle, _ = ac.ringlage(p, None, None, None)
    assert quelle.startswith("Projekt") and list(r["station_ring"]) == [91.0, 93.0, 95.0]
    tbm = pd.DataFrame({"ring": [1, 1, 2], "station": [101.0, 102.0, 104.0]})
    r, quelle, _ = ac.ringlage(p, None, tbm, None)
    assert quelle.startswith("TBM") and list(r["station_ring"]) == [91.5, 94.0]
    ringe = pd.DataFrame({"ring": [1, 2], "rechtswert": [0.0, 3.0], "hochwert": [0.0, 4.0]})
    r, quelle, _ = ac.ringlage(p, ringe, tbm, None)
    assert "abgewickelt" in quelle and list(r["station_ring"]) == [100.0, 105.0]
    ringe["station"] = [7.0, 9.0]
    r, quelle, _ = ac.ringlage(p, ringe, tbm, None)
    assert quelle.startswith("Ringtabelle") and list(r["station_ring"]) == [7.0, 9.0]


def test_ohne_jede_quelle_kein_raten():
    with pytest.raises(ac.AchseFehler):
        ac.ringlage(_projekt(), None, None, None)


def test_gradiente_aus_vermessenen_ringen_vor_trasse():
    p = _projekt()
    trasse = pd.DataFrame({"station": [0, 100], "rechtswert": [0, 100], "hochwert": [0, 0], "hoehe": [10, 10]})
    ringe = pd.DataFrame({"ring": [1, 2], "station_ring": [10.0, 20.0], "hoehe": [11.0, 12.0]})
    a = ac.achse_bauen(p, None, trasse, ringe, "Ringtabelle")
    assert a.quelle_hoehe.startswith("vermessene Ringe") and a.hoehe([15.0])[0] == pytest.approx(11.5)
    assert a.hoehe([0.0])[0] == 11.0                                            # aussen konstant, nicht extrapoliert
    a = ac.achse_bauen(p, None, trasse, None)
    assert a.quelle_hoehe.startswith("Trasse") and a.grundriss is not None
