"""Maschinenberichte (PDF) als Ringliste (GT36), an synthetischen Berichten, zur Laufzeit erzeugt."""
from __future__ import annotations

import pandas as pd
import pytest

from groundtunnel import auswertung as aw, einlesen as el, maschinenberichte as mb, p00, zuordnung as zo
from groundtunnel.__main__ import main
from groundtunnel.woerterbuch import standard


@pytest.fixture(scope="module")
def ordner(tmp_path_factory):
    o = tmp_path_factory.mktemp("berichte")
    for name, daten in p00.maschinenberichte(60).items():
        (o / name).write_bytes(daten)
    return o


def test_ein_bericht_mit_herkunft():
    b = mb.lesen(p00.maschinenbericht_pdf(5), "r.pdf")
    assert b.gestalt == "advance-report-en" and b.zweifel == []
    assert b.werte["nummer"] == 1005 and b.werte["dauer_vortrieb"] == 57 and b.werte["dauer_ringbau"] == 30
    assert b.werte["beginn"] == p00.T0 + pd.Timedelta(minutes=90 * 4)
    assert b.herkunft["dauer_ringbau"] == "Seite 2: Ring build time" and "ring" not in b.werte


def test_ordner_mit_test_fehlwert_und_fremdem_pdf(ordner):
    berichte, uebergangen = mb.ordner_lesen([ordner])
    assert uebergangen == ["lieferschein.pdf"] and len(berichte) == 61
    df = mb.ringliste(berichte, versatz=-p00.BERICHT_NUMMER_VERSATZ)
    assert df["Ring"].iloc[:60].tolist() == list(range(1, 61))
    assert df.loc[df["Ring"] == 7, "Zweifel"].iat[0] == "fehlwert:dauer_ringbau"
    assert pd.isna(df.loc[df["Ring"] == 7, "Dauer Ringbau [min]"].iat[0])
    assert df["Zweifel"].iat[-1] == "kurz"                              # Test der Steuerung: markiert, nicht entfernt
    assert df["Vortrieb Ende"].isna().all()                            # nie aus Dauern erfunden
    ohne = mb.ringliste(berichte)
    assert ohne["Ring"].isna().all() and ohne["Bericht Nr"].iat[0] == 1001


def test_befehl_und_ring_ueber_die_zeit(ordner, tmp_path, capsys):
    ziel = tmp_path / "ringliste.csv"
    assert main(["berichte", str(ordner), "--ziel", str(ziel), "--versatz", str(-p00.BERICHT_NUMMER_VERSATZ)]) == 0
    assert "61 Berichte gelesen, 1 PDF übergangen, Ringe 1–8999" in capsys.readouterr().out
    w = standard()
    t = el.datei_lesen(ziel, w)
    gewaehlt = {v.groesse for v in zo.vorschlagen(t, "ringbau", w) if v.groesse}
    assert {"ring", "vortrieb_beginn", "ringbau_ende"} <= gewaehlt
    # die Ringliste aus den Berichten ordnet den Logger nur mit Zeit den richtigen Ringen zu (GT29)
    rb = pd.read_csv(ziel)
    rb = pd.DataFrame({"ring": rb["Ring"], "vortrieb_beginn": pd.to_datetime(rb["Vortrieb Beginn"], format="%d.%m.%Y %H:%M:%S"),
                       "ringbau_ende": pd.to_datetime(rb["Ringbau Ende"], format="%d.%m.%Y %H:%M:%S")})
    iv, _ = aw.ring_intervalle(rb)
    wahr = p00.tbm_nur_zeit(je_ring=8, ringe=60)
    zeit = pd.to_datetime(wahr["Datum/Uhrzeit"], format="%d.%m.%Y %H:%M:%S")
    ring, _, _ = aw._ring_nach_zeit(zeit, iv)
    vortrieb = (wahr["_zustand"] == "vortrieb").to_numpy()
    assert (ring[vortrieb].to_numpy() == wahr.loc[vortrieb, "_ring"].to_numpy()).mean() > 0.99
