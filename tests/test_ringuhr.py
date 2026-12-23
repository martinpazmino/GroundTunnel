"""Ringuhr (GT47d): festgehaltene Ringnummer und festgehaltener Tunnelmeter im Logger (P00, synthetisch)."""
import numpy as np
import pandas as pd
import pytest

from groundtunnel import auswertung as aw
from groundtunnel import projekt as pj
from groundtunnel import ringuhr as ru
from groundtunnel.woerterbuch import standard

RB, TAKT = 1.5, 30


def logger(richtung=1, ringe=90):
    """Vortrieb mit 30-s-Takt: je Ring 1,5 m mit 40 mm/min, danach 20 min Stillstand; Penetration = Nummer des Rings."""
    v = 40.0
    je = int(RB * 1000 / v * 60 / TAKT)
    ring = np.repeat(np.arange(1, ringe + 1), je + 40)
    faehrt = np.tile(np.r_[np.ones(je, bool), np.zeros(40, bool)], ringe)
    weg = np.cumsum(np.where(faehrt, v * TAKT / 60000, 0.0))
    return pd.DataFrame({"zeit": pd.Timestamp("2020-01-01") + pd.to_timedelta(np.arange(len(ring)) * TAKT, unit="s"),
                         "ring": ring, "station": 1000 + richtung * (weg + 0.005 * np.sin(weg * 7)),
                         "vortriebsgeschwindigkeit": np.where(faehrt, v, 0.0), "penetration": ring.astype(float)})


def gestoert(d):
    """Ringe 41–60 laufen unter Nummer 40; in den Ringen 45–47 und 70 steht auch der Tunnelmeter."""
    s = d.copy()
    s.loc[d["ring"].between(41, 60), "ring"] = 40
    s.loc[d["ring"].between(45, 47), "station"] = d.loc[d["ring"] == 30, "station"].iloc[0]
    s.loc[d["ring"] == 70, "station"] = d.loc[d["ring"] == 62, "station"].iloc[0]
    return s


@pytest.mark.parametrize("richtung", [1, -1])
def test_festgehaltene_ringnummer_wird_ueber_den_weg_verteilt(richtung):
    wahr = logger(richtung)
    neu, b, h = ru.pruefen(gestoert(wahr), RB, richtung)
    f = wahr["vortriebsgeschwindigkeit"] > 0
    assert (neu.loc[f, "ring"] == wahr.loc[f, "ring"]).mean() > 0.98
    assert (neu.loc[f, "ring"] - wahr.loc[f, "ring"]).abs().max() <= 1
    fern = (neu.loc[f, "station"] - wahr.loc[f, "station"]).abs()
    assert fern.max() < 0.2
    assert b["ringe_festgehalten"] == 1 and b["ringe_neu_belegt"] in (19, 20)
    assert any("Ringnummer" in x and "40" in x for x in h) and any("Tunnelmeter" in x for x in h)


def test_gute_daten_bleiben_unveraendert():
    d = logger()
    neu, b, h = ru.pruefen(d, RB)
    assert neu is d and h == [] and b["ring_berichtigt"] == 0


def test_ohne_passenden_weg_wird_nichts_geaendert():
    d = gestoert(logger())
    falsch = d.assign(vortriebsgeschwindigkeit=d["vortriebsgeschwindigkeit"] * 5)      # andere Einheit: keine Anker
    assert ru.pruefen(falsch, RB)[0] is falsch and ru.pruefen(falsch, RB)[1] is None
    assert ru.pruefen(d.drop(columns="zeit"), RB)[1] is None and ru.pruefen(d, None)[1] is None


def _auswerten(tbm, **p):
    projekt = pj.pruefen({"ausbruchdurchmesser": 5.0, "ringbreite": RB, "ring_anzahl": 90, "vortrieb_station_start": 1000.0},
                         p, standard())
    return aw.auswerten(projekt, aw.Daten(tbm=tbm))


def test_auswertung_belegt_die_leeren_ringe():
    d = gestoert(logger())
    mit, ohne = _auswerten(d), _auswerten(d, ringnummer_pruefen="nein")
    a, b = mit.ringe.set_index("ring"), ohne.ringe.set_index("ring")
    assert b.loc[40, "datensaetze_vortrieb"] > 20 * b.loc[39, "datensaetze_vortrieb"] and 50 not in b.index
    assert a.loc[40, "datensaetze_vortrieb"] < 1.2 * a.loc[39, "datensaetze_vortrieb"]
    assert (a.loc[41:60, "penetration_median"] == np.arange(41, 61)).all()
    assert mit.bericht["ringuhr"]["ringe_festgehalten"] == 1 and ohne.bericht["ringuhr"] is None
    assert any("Ringnummer der TBM-Daten zeitweise festgehalten" in x for x in mit.bericht["hinweise"])


def _vortrieb(breiten, richtung=1, sprung=None):
    """Logger mit richtigen Nummern und Tunnelmetern: Ringe beliebiger Breite, 1-min-Takt, 20 min Stillstand je Ring;
    sprung: {Ring: Meter}, um die das Bezugssystem der Station ab diesem Ring springt."""
    t, s, z = pd.Timestamp("2026-01-01"), 1000.0, []
    for ring, breite in enumerate(breiten, 1):
        s += (sprung or {}).get(ring, 0.0)
        n = int(round(breite * 1000 / 40))
        for _ in range(n):
            t += pd.Timedelta(minutes=1)
            s += breite / n
            z.append((t, ring, 1000 + richtung * (s - 1000), breite * 1000 / n))
        for _ in range(20):
            t += pd.Timedelta(minutes=1)
            z.append((t, ring, 1000 + richtung * (s - 1000), 0.0))
    return pd.DataFrame(z, columns=["zeit", "ring", "station", "vortriebsgeschwindigkeit"])


@pytest.mark.parametrize("richtung", [1, -1])
@pytest.mark.parametrize("breiten, projekt, sprung", [
    ([2.0] * 150 + [1.2] * 60, 2.0, None), ([2.0] * 150 + [1.5] * 60, 2.0, None), ([1.2] * 60 + [2.0] * 60, 1.2, None),
    ([1.2] * 120, 1.5, None), ([1.7] * 120, 1.5, None), ([2.0] * 50 + [1.2] * 30 + [2.0] * 50, 2.0, None),
    ([1.5] * 100, 1.5, {92: 6.0})])
def test_richtige_nummern_bleiben_bei_anderer_ringbreite(breiten, projekt, sprung, richtung):
    """GT49: die Ringbreite kommt aus den Daten, nicht aus dem Projekt; ein Wechsel der Breite oder ein Sprung der
    Station ist kein festgehaltener Wert. Vorher wurden bis zu 18 % der Datensaetze umgeschrieben."""
    d = _vortrieb(breiten, richtung, sprung)
    neu, b, h = ru.pruefen(d, projekt, richtung)
    assert b is not None and b["ring_berichtigt"] == 0 and b["ringe"] == []
    assert not any("Ringnummer" in x for x in h)
    assert neu is d or (neu["ring"] == d["ring"]).all()


def test_uebersprungene_nummern_sind_nicht_festgehalten():
    d = _vortrieb([1.5] * 90)
    d.loc[d["ring"] > 80, "ring"] += 10
    assert ru.pruefen(d, 1.5)[1]["ring_berichtigt"] == 0


def test_festgehalten_auch_bei_wechselnder_ringbreite():
    wahr = _vortrieb([2.0] * 60 + [1.2] * 60)
    d = wahr.copy()
    d.loc[d["ring"].between(81, 95), "ring"] = 80
    neu, b, h = ru.pruefen(d, 2.0)
    f = wahr["vortriebsgeschwindigkeit"] > 0
    assert (neu.loc[f, "ring"] - wahr.loc[f, "ring"]).abs().max() <= 1
    assert (neu.loc[f, "ring"] == wahr.loc[f, "ring"]).mean() > 0.98 and b["ringe_festgehalten"] == 1


def test_jede_berichtigung_steht_im_bericht():
    """GT49: welche Ringe berichtigt sind, steht vollstaendig im Bericht, nicht nur fuenf Beispiele."""
    wahr = logger()
    _neu, b, _h = ru.pruefen(gestoert(wahr), RB)
    assert {z["ring_logger"] for z in b["ringe"]} == {40}
    assert sum(z["datensaetze"] for z in b["ringe"]) == b["ring_berichtigt"]
    assert set(range(42, 60)) <= {z["ring"] for z in b["ringe"]}
