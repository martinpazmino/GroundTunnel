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


def test_fehlwert_der_zuordnung_wird_leer_mit_rohwert():
    """GT37: mit dem Fehlwert des Exports in der Zuordnung wird −1 leer (kein Median mit −1), der Rohwert steht in
    der Markierung; ohne bleibt es wie bisher (ausserhalb)."""
    t = el.lesen(p00.tbm_csv_nur_zeit(je_ring=8, ringe=RINGE), "P00_logger_nur_zeit.csv", W)
    zs = [zo.Zuordnung(v.spalte, v.groesse, v.einheit, v.instanz,
                       ("-1",) if v.groesse == "stuetzdruck" else ()) for v in zo.vorschlagen(t, "tbm_sensoren", W)
          if v.groesse]
    d = nz.anwenden(t, "tbm_sensoren", zs, W).daten
    sp = [c for c in d.columns if c.startswith("stuetzdruck")][0]
    marke = d["_pruefung"].str.contains(f"fehlwert:{sp}=-1", regex=False)
    assert marke.sum() == 3 and d.loc[marke, sp].isna().all()
    assert not (d[sp] == -1).any() and not d["_pruefung"].str.contains(f"ausserhalb:{sp}").any()


@pytest.mark.parametrize("roh,ja", [("-1", True), ("-1,0", True), ("-1.00", True), (-1, True), ("---", True),
                                    ("-10", False), ("", False), (None, False)])
def test_ist_fehlwert(roh, ja):
    assert nz.ist_fehlwert(roh, ("-1", "---")) is ja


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


# --- Ring ueber die Zeit (GT29) ---------------------------------------------------------------------------------------

def test_ring_intervalle_und_zuordnung():
    t = pd.to_datetime
    rb = pd.DataFrame({"ring": [1, 2, 3, 4, 5],
                       "vortrieb_beginn": t(["2026-01-01 08:00", "2026-01-01 09:00", "2026-01-01 10:00",
                                             "2026-01-01 12:00", "2026-01-01 14:00"]),
                       "ringbau_ende": t(["2026-01-01 09:00", "2026-01-01 10:30", None,
                                          "2026-01-01 11:00", "2026-01-01 15:00"])})
    iv, h = aw.ring_intervalle(rb)
    assert list(iv["ring"]) == [1, 2, 3, 5]                                    # Ring 4: Ende vor Beginn
    assert iv.loc[iv["ring"] == 3, "ende"].iloc[0] == t("2026-01-01 12:00")    # ohne Ende: bis zum naechsten Ring
    assert any("Ende vor Beginn" in x for x in h) and any("ohne Ende" in x for x in h)
    zeit = pd.Series(t(["2026-01-01 07:59", "2026-01-01 08:30", "2026-01-01 09:00", "2026-01-01 10:15",
                        "2026-01-01 11:00", "2026-01-01 14:30", "2026-01-01 16:00"]))
    ring, ausserhalb, doppelt = aw._ring_nach_zeit(zeit, iv)
    # 09:00 ist Ende von 1 und Beginn von 2 -> der neue Ring; 10:15 liegt in 2 (bis 10:30) und 3 -> ohne Ring
    assert ring.tolist()[:4] == [pytest.approx(float("nan"), nan_ok=True), 1.0, 2.0,
                                 pytest.approx(float("nan"), nan_ok=True)]
    assert ring.tolist()[4:6] == [3.0, 5.0] and pd.isna(ring.iloc[6])
    assert (ausserhalb, doppelt) == (2, 1)


def test_ringtabelle_aus_logger_nur_zeit_gleich_wie_mit_ring(p00, tmp_path):
    """P00 mit Ringliste und Logger nur mit Zeit gibt dieselbe Ringtabelle wie P00 mit Ring im Logger
    (bis auf die Ringe, die die Luecke des Loggers trifft)."""
    from groundtunnel import projekt as pj
    projekt = pj.laden(p00.wurzel, p00.w)
    d = aw.daten_laden(p00)
    mit_ring = aw.auswerten(projekt, d).ringe.set_index("ring")
    daten = p00_nur_zeit_normalisiert(len(mit_ring))
    d.tbm = daten
    a = aw.auswerten(projekt, d)
    assert a.bericht["ring_regel"].startswith("Zeit im Intervall")
    assert a.bericht["vortrieb_regel"].startswith("Signal Vortrieb aktiv")
    nur_zeit = a.ringe.set_index("ring")
    luecke = set(range(300, 303))
    ok = [r for r in nur_zeit.index if r not in luecke]
    assert (nur_zeit.loc[ok, "datensaetze_vortrieb"] > 0).all()
    # die Ringe liegen gleich und tragen Werte aus ihrem eigenen Vortrieb (Drehmoment folgt dem Boden)
    assert (nur_zeit.loc[ok, "station_ring"] == mit_ring.loc[ok, "station_ring"]).all()
    korr = nur_zeit.loc[ok, "tpi_median"].corr(mit_ring.loc[ok, "tpi_median"])
    assert korr > 0.9


def p00_nur_zeit_normalisiert(ringe: int) -> pd.DataFrame:
    daten = p00.tbm_csv_nur_zeit(je_ring=8, ringe=ringe)
    t = el.lesen(daten, "P00_logger_nur_zeit.csv", W)
    zs = [zo.Zuordnung(v.spalte, v.groesse, v.einheit, v.instanz) for v in zo.vorschlagen(t, "tbm_sensoren", W)
          if v.groesse]
    return nz.anwenden(t, "tbm_sensoren", zs, W, erstellt=datetime(2026, 12, 12, 12, 0)).daten


# --- Zeitqualitaet (GT30) ---------------------------------------------------------------------------------------------

def test_doppelte_datensaetze_markiert(ergebnis):
    doppelt = ergebnis.daten["_pruefung"].str.contains("doppelt:datensatz", na=False)
    assert doppelt.sum() == 10                                                 # 5 Datensaetze, je zweimal


def test_bericht_nennt_luecke_abstaende_und_ruecklauf(ergebnis):
    z = ergebnis.bericht["zeit"]
    assert z["luecken"] >= 1 and z["groesste_luecken"][0]["dauer_s"] > 2 * 3600       # Logger aus, Ring 300–302
    assert z["ruecklaeufig"] >= 1 and z["gleiche_zeit"] == 5
    assert len(z["abstaende_s"]) >= 3                                            # wechselnder Abstand


def test_zeitumstellung_nach_utc():
    from groundtunnel import zeit
    df = p00.tbm_nur_zeit(je_ring=8, ringe=40, beginn=datetime(2026, 10, 24, 22, 0))
    lokal = pd.to_datetime(df["Datum/Uhrzeit"], format="%d.%m.%Y %H:%M:%S")
    assert zeit.qualitaet(lokal)["ruecksprung_ueber_30min"] == 1
    utc, mehrdeutig = zeit.nach_utc(lokal, p00.ZONE)
    assert not mehrdeutig.any()
    abweichung = (utc - pd.to_datetime(df["_zeit_utc"])).dt.total_seconds().abs()
    assert (abweichung < 1).all()                                              # die Datei schreibt ganze Sekunden


def test_zeitumstellung_ohne_ruecksprung_bleibt_mehrdeutig():
    from groundtunnel import zeit
    t = pd.Series(pd.to_datetime(["2026-10-25 01:30", "2026-10-25 02:30", "2026-10-25 03:30", "2026-03-29 02:30"]))
    utc, m = zeit.nach_utc(t, "Europe/Berlin")
    assert m.tolist() == [False, True, False, True] and utc.isna().tolist() == [False, True, False, True]


def test_raster_ohne_werte_ueber_luecken():
    from groundtunnel import zeit
    df = pd.DataFrame({"zeit": pd.to_datetime(["2026-01-01 08:00:01", "2026-01-01 08:00:04", "2026-01-01 08:00:12",
                                               "2026-01-01 09:00:00"]), "v": [1.0, 3.0, 5.0, 7.0]})
    r = zeit.raster(df, 10)
    assert r["v"].tolist() == [2.0, 5.0, 7.0] and r["_datensaetze"].tolist() == [2, 1, 1]
