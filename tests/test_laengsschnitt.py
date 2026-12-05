"""Laengsschnitt (docs/06 §2): Schichtenkuchen, Auskeilen, Flaechengewichtung an der Ortsbrust."""
import math

import numpy as np
import pandas as pd
import pytest

from groundtunnel import laengsschnitt as lsm


def test_kreisanteil():
    assert lsm.kreisanteil(-1, 1, 1) == pytest.approx(1.0)
    assert lsm.kreisanteil(-5, 0, 1) == pytest.approx(0.5)
    assert lsm.kreisanteil(0.5, 3, 1) == pytest.approx(lsm.kreisanteil(-3, -0.5, 1))
    # Segment oberhalb h = 0,5 r: (acos(0,5) − 0,5·√0,75) / π
    assert lsm.kreisanteil(0.5, 1, 1) == pytest.approx((math.acos(0.5) - 0.5 * math.sqrt(0.75)) / math.pi)
    assert lsm.kreisanteil(1, 0, 1) == 0.0


def _ls():
    df = pd.DataFrame({"station": [0, 50, 100], "gelaende_hoehe": [20, 20, 20], "achse_hoehe": [10, 10, 10],
                       "schichtbasis[Sand]": [12, 10, np.nan], "schichtbasis[Ton]": [0, 0, 0],
                       "schichtbasis[Kies]": [15, 15, 15]})
    return lsm.aus_tabelle(df)


def test_reihenfolge_nach_hoehe_und_auskeilen():
    ls = _ls()
    assert ls.namen == ["Kies", "Sand", "Ton"]
    kuchen = ls.kuchen(np.array([0.0, 100.0]), unterkante=-5.0)
    namen = [k[0] for k in kuchen]
    assert namen == ["Kies", "Sand", "Ton", lsm.UNTERHALB]
    sand = kuchen[1]
    assert list(sand[1]) == [15, 15] and list(sand[2]) == [12, 15]          # bei 100 keilt Sand aus
    for _, oben, unten in kuchen:
        assert np.all(oben >= unten)


def test_ortsbrust_anteile_summieren_sich_zu_eins():
    ls = _ls()
    a = ls.ortsbrust(50.0, 10.0, 4.0, unterkante=-5.0)
    assert sum(a.values()) == pytest.approx(1.0)
    assert a["Sand"] == pytest.approx(0.5) and a["Ton"] == pytest.approx(0.5)
    assert lsm.vorherrschend(a, 0.75) == "gemischt" and lsm.vorherrschend({"Ton": 0.8, "Sand": 0.2}, 0.75) == "Ton"


def test_tunnel_aus_firste_und_sohle_oder_einer_mit_radius():
    df = pd.DataFrame({"station": [0, 10], "firste_hoehe": [14, 15], "sohle_hoehe": [6, 7]})
    ls = lsm.aus_tabelle(df)
    assert list(ls.tunnel_mitte([0, 10], 4)) == [10, 11]
    nur_firste = lsm.aus_tabelle(pd.DataFrame({"station": [0, 10], "firste_hoehe": [14, 15]}))
    assert list(nur_firste.tunnel_mitte([0, 10], 4)) == [10, 11]


def test_ohne_schichten_und_tunnel_fehler():
    with pytest.raises(lsm.LaengsschnittFehler):
        lsm.aus_tabelle(pd.DataFrame({"station": [0, 1], "gelaende_hoehe": [1, 2]}))


def test_tabelle_hin_und_zurueck():
    ls = _ls()
    df = lsm.als_tabelle(ls)
    zurueck = lsm.aus_tabelle(df)
    assert zurueck.namen == ls.namen
    assert np.allclose(zurueck.schichten[1].basis.bei([0, 50]), [12, 10])
