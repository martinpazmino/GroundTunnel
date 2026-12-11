"""P00 als Datenlogger nur mit Zeit (docs/06 §6) und die Betriebsart aus den Signalen der Steuerung (docs/07 §1)."""
from __future__ import annotations

from datetime import datetime

import pandas as pd
import pytest

from groundtunnel import auswertung as aw, einlesen as el, normalisieren as nz, p00, zuordnung as zo
from groundtunnel.woerterbuch import standard

W = standard()
RINGE = 320                       # reicht ueber alle Stoerungen (die letzte ist die Luecke 300–302)


@pytest.fixture(scope="module")
def wahr() -> pd.DataFrame:
    return p00.tbm_nur_zeit(je_ring=8, ringe=RINGE)


@pytest.fixture(scope="module")
def ergebnis() -> nz.Ergebnis:
    daten = p00.tbm_csv_nur_zeit(je_ring=8, ringe=RINGE)
    t = el.lesen(daten, "P00_logger_nur_zeit.csv", W)
    zs = [zo.Zuordnung(v.spalte, v.groesse, v.einheit, v.instanz) for v in zo.vorschlagen(t, "tbm_sensoren", W)
          if v.groesse]
    return nz.anwenden(t, "tbm_sensoren", zs, W, erstellt=datetime(2026, 12, 11, 12, 0))


def test_nur_zeit_ohne_ring_station_betriebsart(ergebnis):
    spalten = set(ergebnis.daten.columns)
    assert {"zeit", "vortrieb_aktiv", "ringbau_aktiv", "vortriebsgeschwindigkeit", "schneidraddrehzahl",
            "schneidraddrehmoment", "vorschubkraft"} <= spalten
    assert not {"ring", "station", "betriebsart", "penetration"} & spalten
    assert set(ergebnis.daten["vortrieb_aktiv"].dropna()) == {"ja", "nein"}


def test_stoerungen_sind_im_datensatz(wahr):
    lokal = pd.to_datetime(wahr["Datum/Uhrzeit"], format="%d.%m.%Y %H:%M:%S")
    schritte = lokal.diff().dt.total_seconds().dropna()
    vortrieb = wahr["_zustand"] == "vortrieb"
    im_vortrieb = schritte[vortrieb.iloc[1:].to_numpy() & vortrieb.shift().iloc[1:].fillna(False).to_numpy()]
    assert im_vortrieb.round().nunique() >= 3                          # Abtastung wechselt
    assert (schritte > 3600).any()                                     # Luecke des Datenloggers
    assert (schritte < 0).any()                                        # vertauschte Datensaetze
    assert wahr.duplicated(subset=[c for c in wahr.columns if c != "_zeit_utc"]).sum() >= 5
    assert (wahr["Stützdruck Firste [bar]"] == -1).sum() == 3          # Fehlwert der Steuerung
    assert (wahr["_zustand"] == "widerspruch").sum() == 1
    assert {"vortrieb", "ringbau", "stillstand"} <= set(wahr["_zustand"])
    luecke = set(range(*p00.STOERUNGEN["luecke"]))
    assert not (set(wahr["_ring"]) & (luecke - {min(luecke)}))         # Ring 301 fehlt ganz


def test_vortrieb_bleibt_in_seinem_ring(wahr):
    """Der Vortrieb eines Rings endet vor seinem Ringbau: die Wahrheit ist in sich zeitlich geordnet."""
    w = wahr.sort_values("_zeit_utc")
    assert w["_ring"].is_monotonic_increasing


def test_zeitumstellung_wiederholt_eine_stunde():
    df = p00.tbm_nur_zeit(je_ring=8, ringe=40, beginn=datetime(2026, 10, 24, 22, 0))
    lokal = pd.to_datetime(df["Datum/Uhrzeit"], format="%d.%m.%Y %H:%M:%S")
    assert df["_zeit_utc"].is_monotonic_increasing                     # in UTC laeuft die Zeit vorwaerts
    zurueck = lokal.diff().dt.total_seconds()
    assert ((zurueck < -1800) & (zurueck > -3600)).sum() == 1          # die Ortszeit springt einmal zurueck


def test_ruecklaeufige_zeit_wird_markiert(ergebnis):
    assert ergebnis.daten["_pruefung"].str.contains("ruecklaeufig:zeit", na=False).sum() >= 1


def test_fehlwert_wird_markiert_nicht_geloescht(ergebnis):
    d = ergebnis.daten
    sp = [c for c in d.columns if c.startswith("stuetzdruck")][0]
    fehl = d[d[sp] == -1]
    assert len(fehl) == 3 and fehl["_pruefung"].str.contains(f"ausserhalb:{sp}").all()


def test_betriebsart_aus_signalen_wie_die_wahrheit(ergebnis, wahr):
    art = aw.betriebsart_aus_signalen(ergebnis.daten)
    assert art is not None
    assert list(art) == list(wahr["_zustand"])


def test_betriebsart_regeln():
    d = pd.DataFrame({"vortrieb_aktiv": ["ja", "nein", "nein", "ja", None, None],
                      "ringbau_aktiv": ["nein", "ja", "nein", "ja", "ja", None]}, dtype="string")
    assert list(aw.betriebsart_aus_signalen(d).fillna("–")) == ["vortrieb", "ringbau", "stillstand", "widerspruch",
                                                                  "ringbau", "–"]
    nur_vortrieb = pd.DataFrame({"vortrieb_aktiv": ["ja", "nein"]}, dtype="string")
    assert list(aw.betriebsart_aus_signalen(nur_vortrieb).fillna("–")) == ["vortrieb", "–"]   # nie Stillstand geraten
    assert aw.betriebsart_aus_signalen(pd.DataFrame({"zeit": [1]})) is None


def test_vortrieb_regel_reihenfolge(ergebnis):
    vt, regel = aw._vortrieb(ergebnis.daten)
    assert regel.startswith("Signal Vortrieb aktiv") and "1 Datensätze mit Vortrieb und Ringbau" in regel
    assert set(vt["vortrieb_aktiv"]) == {"ja"} and set(vt["ringbau_aktiv"]) == {"nein"}
    mit_art = ergebnis.daten.assign(betriebsart=pd.array(["vortrieb"] * len(ergebnis.daten), dtype="string"))
    assert aw._vortrieb(mit_art)[1] == "Betriebsart = vortrieb"                     # die Spalte geht vor
    nur_ringbau = pd.DataFrame({"ringbau_aktiv": pd.array(["ja", "nein"], dtype="string"),
                                "vortriebsgeschwindigkeit": [5.0, 5.0]})
    vt, regel = aw._vortrieb(nur_ringbau)
    assert len(vt) == 1 and regel == "Vortriebsgeschwindigkeit > 0 und Ringbau nicht aktiv"
