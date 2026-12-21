"""Gefahrene Lage des Tunnels (GT47): Lageabweichung je Ring auf Achshoehe und Versatz der Bohrungen."""
import numpy as np
import pandas as pd
import pytest

from groundtunnel import auswertung as aw
from groundtunnel import navigation as nv
from groundtunnel import projekt as pj
from groundtunnel.achse import Achse
from groundtunnel.bohrungen import Bohrung
from groundtunnel.laengsschnitt import Linie
from groundtunnel.woerterbuch import standard

H, V = nv.H, nv.V


def ringe(richtung=1, n=10):
    s = 100.0 + richtung * 2.0 * np.arange(n)
    return pd.DataFrame({"ring": np.arange(1, n + 1), "station_ring": s, "station_schneidrad": s + richtung * 5.0})


def test_ringbau_vor_tbm_und_bezug_der_station():
    r = ringe()
    r[f"{H}_median"] = 80.0
    rb = pd.DataFrame({"ring": r["ring"], H: 50.0, V: -20.0})
    n = nv.bestimmen(r, rb, 1)
    assert n.quelle.startswith("Ringbau") and n.station[0] == 100.0
    assert n.seitlich_bei(105.0) == pytest.approx(0.05) and n.vertikal_bei(105.0) == pytest.approx(-0.02)
    t = nv.bestimmen(r, None, 1)                                    # TBM-Daten gelten am Schneidrad
    assert t.quelle.startswith("TBM-Daten") and t.station[0] == 105.0 and t.seitlich_bei(110.0) == pytest.approx(0.08)
    assert nv.bestimmen(ringe(), None, 1) is None


def test_fallende_station_kehrt_die_seite_um_und_wird_sortiert():
    r = ringe(-1)
    n = nv.bestimmen(r, pd.DataFrame({"ring": r["ring"], H: 10.0 * r["ring"]}), -1)
    assert (np.diff(n.station) > 0).all()
    assert n.seitlich_bei(100.0) == pytest.approx(-0.01) and n.seitlich_bei(82.0) == pytest.approx(-0.10)
    assert np.isnan(n.seitlich_bei(101.0)) and np.isnan(n.vertikal_bei(90.0))


def test_versatz_an_der_gefahrenen_achse():
    r = ringe()
    n = nv.bestimmen(r, pd.DataFrame({"ring": r["ring"], H: 100.0}), 1)
    rechts, links = Bohrung("R", 105.0, 10.0, 0.0), Bohrung("L", 105.0, -10.0, 0.0)
    fern, ohne = Bohrung("F", 500.0, 10.0, 0.0), Bohrung("O", 105.0, None, 0.0)
    assert nv.auf_objekte(n, [rechts, links, fern, ohne]) == 2
    assert rechts.versatz == pytest.approx(9.9) and links.versatz == pytest.approx(-10.1)
    assert rechts.versatz_sollachse == 10.0 and fern.versatz == 10.0 and fern.versatz_sollachse is None
    assert nv.auf_objekte(n, [rechts]) == 0 and rechts.versatz == pytest.approx(9.9)        # nie zweimal


def test_hoehe_nur_wo_gefahren_und_nicht_bei_vermessenen_ringen():
    r = ringe()
    n = nv.bestimmen(r, pd.DataFrame({"ring": r["ring"], V: 200.0}), 1, vorzeichen_v=-1)
    a = Achse(gradiente=Linie.aus([0.0, 200.0], [-10.0, -20.0]), quelle_hoehe="Längsschnitt")
    assert nv.auf_achse(n, a)
    assert a.hoehe(110.0) == pytest.approx(-15.5 - 0.2) and a.hoehe(50.0) == pytest.approx(-12.5)
    assert a.hoehe(150.0) == pytest.approx(-17.5) and "Lageabweichung" in a.quelle_hoehe
    v = Achse(gradiente=Linie.aus([0.0, 200.0], [-10.0, -20.0]), vermessen=True)
    assert not nv.auf_achse(n, v) and v.hoehe(110.0) == pytest.approx(-15.5)


def test_einheit_wird_geprueft():
    r = ringe()
    n = nv.bestimmen(r, pd.DataFrame({"ring": r["ring"], H: 5000.0}), 1)
    assert any("Einheit prüfen" in h for h in n.hinweise)


def _projekt(**auswertung):
    return pj.pruefen({"ausbruchdurchmesser": 8.0, "ringbreite": 2.0, "ring_anzahl": 50, "vortrieb_station_start": 0.0},
                      auswertung, standard())


def _daten(ringbau=None):
    """Sand ueber Ton, Grenze 1 m unter der geplanten Achse; zwei Bohrungen; Trasse mit Hoehe der Achse."""
    kopf = pd.DataFrame({"bohrung_id": ["B1", "B2"], "station": [30.0, 70.0], "versatz": [3.0, -3.0], "gok_hoehe": 0.0})
    profil = pd.DataFrame([{"bohrung_id": b, "tiefe_von": o, "tiefe_bis": u, "homogenbereich": n}
                           for b in ("B1", "B2") for n, o, u in (("Sand", 0.0, 21.0), ("Ton", 21.0, 40.0))])
    trasse = pd.DataFrame({"station": [0.0, 100.0], "hoehe": [-20.0, -20.0]})
    return aw.Daten(trasse=trasse, bohrungen=kopf, bohrprofile=profil, ringbau=ringbau)


def test_auswertung_rechnet_die_ortsbrust_an_der_gefahrenen_achse():
    nav = pd.DataFrame({"ring": np.arange(1, 51), H: 500.0, V: 1000.0})
    soll, ist = aw.auswerten(_projekt(), _daten()), aw.auswerten(_projekt(), _daten(nav))
    aus = aw.auswerten(_projekt(navigation="nein"), _daten(nav))
    b = {x: a.bohrungen.set_index("bohrung_id").loc["B1"] for x, a in (("soll", soll), ("ist", ist), ("aus", aus))}
    assert b["ist"]["achse_hoehe"] == pytest.approx(-19.0) and b["soll"]["achse_hoehe"] == pytest.approx(-20.0)
    assert b["ist"]["ortsbrust_anteil[Sand]"] > b["soll"]["ortsbrust_anteil[Sand]"] + 5
    assert b["ist"]["versatz"] == pytest.approx(2.5) and b["ist"]["versatz_sollachse"] == pytest.approx(3.0)
    assert b["aus"]["achse_hoehe"] == pytest.approx(-20.0) and aus.bericht["navigation"] is None
    n = ist.bericht["navigation"]
    assert n["hoehe_korrigiert"] and n["versatz_korrigiert"] == 2 and n["vertikal"]["median_m"] == 1.0
    assert soll.bericht["navigation"] is None and ist.bericht["parameter"]["navigation"] == "ja"


@pytest.mark.parametrize("a", [{"navigation": "vielleicht"}, {"navigation_vorzeichen_h": 0}, {"navigation_vorzeichen_v": 0.5}])
def test_parameter_werden_geprueft(a):
    with pytest.raises(pj.ProjektFehler):
        _projekt(**a)
