"""Stuetzdruck an der Firste und Band smin–smax (GT41) am synthetischen P00."""
import numpy as np
import pandas as pd
import pytest

from groundtunnel import p00
from groundtunnel import stuetzdruck as stz


def angaben(**aenderung):
    return {"profil": stz.PROFIL, "dichte": 1.15, "dichte_fehler": 0.05, "sensoren": dict(p00.SENSOR_HOEHEN),
            **aenderung}


def test_zwei_sensoren_geben_dieselbe_firste_im_fehler_der_dichte():
    """Fertig, wenn: auf P00 mit zwei Sensoren in bekannter Hoehe stimmt der Druck an der Firste zwischen ihnen im
    Fehler der Dichte ueberein (#24)."""
    tbm = p00.tbm_zwei_sensoren()
    out, hinweise, bericht = stz.firste(tbm, angaben(), p00.DURCHMESSER / 2)
    oben, unten = out["stuetzdruck_firste[oben]"], out["stuetzdruck_firste[unten]"]
    toleranz = 0.05 * stz.G_BAR * 6.0                     # Fehler der Dichte ueber 6 m Hoehenunterschied
    assert (oben - unten).abs().median() <= toleranz
    assert bericht["toleranz_dichte"] == pytest.approx(toleranz, abs=1e-4) and hinweise == []
    # das Mittel trifft die Wahrheit bis auf die Abweichung der Dichte (1.17 statt 1.15) in Sensorhoehe
    assert (out["stuetzdruck_firste"] - tbm["_firste"]).abs().max() < 0.02 * stz.G_BAR * 7.75 + 0.03


def test_falsche_sensorhoehe_wird_genannt():
    tbm = p00.tbm_zwei_sensoren()
    _out, hinweise, bericht = stz.firste(tbm, angaben(sensoren={"oben": 3.0, "unten": -0.5}), p00.DURCHMESSER / 2)
    assert bericht["streuung_median"] > bericht["toleranz_dichte"]
    assert any("Dichte oder Sensorhöhen prüfen" in h for h in hinweise)


def test_fehlender_sensor_und_ein_sensor():
    tbm = p00.tbm_zwei_sensoren(ringe=3)
    out, hinweise, _ = stz.firste(tbm, angaben(sensoren={"oben": 3.0, "seite": 0.0}), p00.DURCHMESSER / 2)
    assert any("stuetzdruck[seite]" in h for h in hinweise)
    assert "stuetzdruck_firste[oben]" not in out                     # ein Sensor: keine Kopie, nur die Firste
    assert out["stuetzdruck_firste"].iloc[0] == pytest.approx(
        tbm["stuetzdruck[oben]"].iloc[0] - 1.15 * stz.G_BAR * (p00.DURCHMESSER / 2 - 3.0))


@pytest.mark.parametrize("fehler", [{"dichte": 0.5}, {"sensoren": {}}, {"profil": "x"},
                                    {"band": [{"station_von": 2, "station_bis": 1, "smin": 1, "smax": 2}]},
                                    {"band": [{"station_von": 1, "station_bis": 2, "smin": 1}]}])
def test_angaben_werden_geprueft(fehler):
    with pytest.raises(ValueError):
        stz.pruefen(angaben(**fehler))


def test_band_je_ring_im_vortrieb(p00):
    """P00: Band aus den Projektangaben, Anteil ausserhalb je Ring, in der Ringtabelle und im Bericht."""
    from groundtunnel import ablauf
    ringe = pd.read_parquet(p00.wurzel / "auswertung" / "ringtabelle.parquet").set_index("ring")
    b = ablauf.bericht(p00)
    assert b["stuetzdruck"]["band_bereiche"] == 2 and "stuetzdruck_firste_median" in ringe
    erster = ringe[ringe["station_schneidrad"] < 1500]
    zweiter = ringe[ringe["station_schneidrad"] > 1500]
    assert (erster["stuetzdruck_band[smin]"] == 1.0).all() and (zweiter["stuetzdruck_band[smin]"] == 2.6).all()
    assert (erster["stuetzdruck_band_ausserhalb"] == 0).all()
    assert (zweiter["stuetzdruck_band_ausserhalb"] > 0).any()
    # Sensor an der Firste (h = R): der Druck an der Firste ist der gemessene
    assert (ringe["stuetzdruck_firste_median"] - ringe["stuetzdruck_median"]).abs().max() < 1e-9


def _haltung_daten():
    vt = pd.DataFrame({"_ring": [1] * 4 + [2] * 4 + [3] * 4,
                       "stuetzdruck_firste": [2.0, 2.05, 1.95, 2.0, 2.0, 2.4, 1.6, 2.0, 2.3, 2.3, 2.3, 2.3]})
    ringe = pd.DataFrame({"ring": [1, 2, 3], "station_schneidrad": [10.0, 20.0, 30.0]})
    return vt, ringe


def test_haltung_vom_geplanten_soll_und_vom_median():
    """GT47: gehalten ist ein Datensatz bis zur Toleranz (0,1 bar). Ring 2 schwankt (je die Haelfte daneben), Ring 3
    liegt ruhig, aber 0,3 bar ueber dem Soll: vom Soll nie gehalten, vom Median immer."""
    vt, ringe = _haltung_daten()
    a = angaben(band=[{"station_von": 0, "station_bis": 40, "smin": 1.5, "smax": 3.0, "soll": 2.0}])
    vt, hinweise, bericht = stz.abweichung(vt, ringe, a, 3.0)
    assert bericht["bezug"] == "plan" and hinweise == []
    assert vt["stuetzdruck_abweichung"].tolist() == pytest.approx([0, 0.05, -0.05, 0, 0, 0.4, -0.4, 0, .3, .3, .3, .3])
    h = stz.haltung_je_ring(vt, ringe, a)
    assert h["stuetzdruck_haltung[soll]"].tolist() == [0.0, 50.0, 100.0]
    assert h["stuetzdruck_haltung[median]"].tolist() == [0.0, 50.0, 0.0]
    band = stz.band_je_ring(vt, ringe, a)
    assert (band["stuetzdruck_band[soll]"] == 2.0).all()


def test_haltung_mit_soll_der_maschine_und_ohne_soll():
    """Das Soll der Maschine zaehlt nur mit seiner Bezugshoehe (hier die Firste, h = R); ohne Soll bleibt nur die
    Schwankung im Ring, und der Bericht sagt es."""
    vt, ringe = _haltung_daten()
    vt["stuetzdruck_soll"] = 2.3
    mit, _, bericht = stz.abweichung(vt, ringe, angaben(soll_hoehe=3.0), 3.0)
    assert bericht["bezug"] == "maschine" and mit["stuetzdruck_abweichung"].iloc[-1] == pytest.approx(0.0)
    ohne, hinweise, bericht = stz.abweichung(vt, ringe, angaben(), 3.0)
    assert "stuetzdruck_abweichung" not in ohne and bericht["bezug"] is None
    assert any("ohne Bezugshöhe" in h for h in hinweise) and any("nur die Schwankung" in h for h in hinweise)
    assert list(stz.haltung_je_ring(ohne, ringe, angaben()).columns) == ["stuetzdruck_haltung[median]"]


@pytest.mark.parametrize("fehler", [{"toleranz": 0}, {"toleranz": 3}, {"soll_hoehe": 20},
                                    {"band": [{"station_von": 1, "station_bis": 2, "smin": 1, "smax": 2, "soll": "x"}]}])
def test_haltung_angaben_werden_geprueft(fehler):
    with pytest.raises(ValueError):
        stz.pruefen(angaben(**fehler))


def test_ausgefallener_sensor_wird_genannt():
    """GT50: faellt ein Sensor zeitweise aus, zieht er den Mittelwert an der Firste; der Median der Streuung merkt es nicht."""
    n = 100
    d = pd.DataFrame({f"stuetzdruck[{p}]": np.full(n, 2.0) for p in ("a", "b", "c")})
    d.loc[:9, "stuetzdruck[b]"] = 0.0
    an = {"dichte": 1.1, "sensoren": {"a": 0.0, "b": 0.0, "c": 0.0}, "dichte_fehler": 0.05}
    _, h, b = stz.firste(d, an, 5.0)
    assert any("10 Datensätzen" in x and "[b]" in x for x in h) and b["ausreisser"] == 10
    _, h, b = stz.firste(d.iloc[10:], an, 5.0)
    assert b["ausreisser"] == 0 and not h
