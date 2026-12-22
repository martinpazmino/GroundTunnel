"""Gefahrene Lage des Tunnels (GT47): Lageabweichung je Ring auf Achshoehe und Versatz der Bohrungen."""
import numpy as np
import pandas as pd
import pytest

from groundtunnel import auswertung as aw
from groundtunnel import navigation as nv
from groundtunnel import projekt as pj
from groundtunnel.achse import Achse, grundriss_aus_ringen, station_aus_folge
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


def _ringmitten(n=50, fehlt=(), falsch=()):
    """Ringe im 2-m-Abstand nach Osten, 0,5 m noerdlich der Linie y = 0."""
    k = np.array([i for i in range(1, n + 1) if i not in fehlt])
    return pd.DataFrame({"ring": k, "station": 2.0 * k - 1, "rechtswert": 1000.0 + 2.0 * k - 1,
                         "hochwert": [900.0 if i in falsch else 0.5 for i in k], "hoehe": -20.0})


def test_grundriss_aus_vermessenen_ringen():
    rb = _ringmitten(fehlt=range(20, 31), falsch=[40])
    g, h = grundriss_aus_ringen(rb, rb.rename(columns={"station": "station_ring"}))
    assert g.gefahren and any("[40]" in x for x in h)
    assert g.lage(1010.0, -7.5) == (pytest.approx(10.0), pytest.approx(8.0))          # rechts der steigenden Station
    assert g.lage(1079.0, 10.5) == (pytest.approx(79.0), pytest.approx(-10.0))        # ueber den Messfehler hinweg
    assert g.lage(1048.0, 3.0) is None and g.lage(1150.0, 3.0) is None                # Luecke, hinter dem Ende
    assert grundriss_aus_ringen(rb.drop(columns="hochwert"), rb) == (None, [])


def test_bohrungen_auf_vermessene_ringe_ohne_trasse():
    """Ohne Trasse geben die Ringmitten Station und Versatz der Bohrungen; die Lageabweichung zaehlt nicht doppelt."""
    d = _daten(_ringmitten().assign(**{H: 500.0}))
    d.trasse = None
    d.bohrungen = pd.DataFrame({"bohrung_id": ["B1", "B2"], "rechtswert": [1030.0, 1070.0], "hochwert": [-2.5, 3.5],
                                "gok_hoehe": 0.0})
    b = aw.auswerten(_projekt(), d).bohrungen.set_index("bohrung_id")
    assert b.loc["B1", "station"] == pytest.approx(30.0) and b.loc["B1", "versatz"] == pytest.approx(3.0)
    assert b.loc["B2", "versatz"] == pytest.approx(-3.0) and "Ringmitten" in b.loc["B1", "quelle_station"]


def test_anderes_bezugssystem_wird_gemeldet():
    d = _daten(_ringmitten())
    d.trasse = None
    d.bohrungen = pd.DataFrame({"bohrung_id": ["B1", "B2", "B3"], "rechtswert": [1030.0, 1050.0, 1070.0], "hochwert": 445.0,
                                "gok_hoehe": 0.0})
    a = aw.auswerten(_projekt(), d)
    assert any("Bezugssystem der Koordinaten prüfen" in h for h in a.bericht["hinweise"])


@pytest.mark.parametrize("richtung", [1, -1])
def test_station_neben_der_folge_der_ringe(richtung):
    """Der Logger haelt im Stillstand einen alten Tunnelmeter fest: die Station kommt dann aus den Nachbarringen."""
    ring = np.arange(1, 81)
    soll = 500 + richtung * 1.5 * ring + 0.2 * np.sin(ring)
    st = soll.copy()
    st[[30, 31, 60]] = [soll[10], soll[10], soll[75]]
    aus, ersetzt = station_aus_folge(ring, st, richtung, 1.5)
    assert list(ring[ersetzt]) == [31, 32, 61] and np.abs(aus - soll).max() < 0.6
    ohne_breite, e = station_aus_folge(ring, st, richtung)
    assert list(ring[e]) == [31, 32, 61] and np.abs(ohne_breite - soll).max() < 0.6
    assert not station_aus_folge(ring[:10], st[:10], richtung, 1.5)[1].any()


def test_ringlage_aus_tbm_daten_meldet_ersetzte_stationen():
    from groundtunnel.achse import ringlage
    ring = np.repeat(np.arange(1, 51), 3)
    tbm = pd.DataFrame({"ring": ring, "station": np.where(ring == 25, 10.0, 2.0 * ring)})
    r, quelle, h = ringlage(_projekt(), None, tbm, None)
    assert r.set_index("ring").loc[25, "station_ring"] == pytest.approx(50.0) and quelle.startswith("TBM-Daten")
    assert any("1 Ringe mit einer Station" in x and "Ring 25" in x for x in h)
