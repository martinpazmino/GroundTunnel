"""Stuetzdruck an der Firste und Band smin–smax (GT41) am synthetischen P00."""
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
