"""Ringe aus den Zyklen der Maschine (GT31) und der Vergleich mit einer Referenz (GT32) am P00-Logger nur mit Zeit."""
from __future__ import annotations

import pandas as pd
import pytest

from groundtunnel import einlesen as el, p00, zyklen as zk
from groundtunnel.__main__ import main
from groundtunnel.woerterbuch import standard

RINGE = 320


@pytest.fixture(scope="module")
def wahr() -> pd.DataFrame:
    return p00.tbm_nur_zeit(je_ring=8, ringe=RINGE)


def _logger(w: pd.DataFrame) -> pd.DataFrame:
    janein = {1: "ja", 0: "nein"}
    return pd.DataFrame({"zeit": pd.to_datetime(w["Datum/Uhrzeit"], format="%d.%m.%Y %H:%M:%S"),
                         "vortrieb_aktiv": w["Vortrieb aktiv"].map(janein),
                         "ringbau_aktiv": w["Ringbau aktiv"].map(janein)})


@pytest.fixture(scope="module")
def ringe(wahr):
    tbm = _logger(wahr)
    return zk.ringe_aus_zyklen(zk.zyklen(tbm), [(1, tbm["zeit"].min())])


def test_halt_im_vortrieb_beginnt_keinen_ring_und_luecke_wird_geschaetzt(ringe):
    z, hinweise = ringe
    assert hinweise == []
    assert len(z) == RINGE - 2 and z["ring"].max() == RINGE                  # Ring 301 fehlt ganz, 300/302 verschmolzen
    luecke = z[z["zweifel"].str.contains("luecke")]
    assert luecke["ring"].tolist() == [300]
    assert z.loc[z["ring"] == 303, "verpasst"].iat[0] == 2
    assert z.loc[z["ring"] == p00.STOERUNGEN["widerspruch"], "zweifel"].iat[0] == "widerspruch:1"
    halt = z.loc[z["ring"] == p00.STOERUNGEN["vortrieb_unterbrochen"]]
    assert halt["zweifel"].iat[0] == "" and halt["datensaetze_vortrieb"].iat[0] == 8


def test_vergleich_mit_der_wahrheit(wahr, ringe):
    from groundtunnel import auswertung as aw
    z, _ = ringe
    iv, _ = aw.ring_intervalle(z)
    tbm = _logger(wahr)
    abgeleitet, _, _ = aw._ring_nach_zeit(tbm["zeit"], iv)
    im_vortrieb = wahr["_zustand"] == "vortrieb"
    v = zk.vergleich(abgeleitet[im_vortrieb], wahr.loc[im_vortrieb, "_ring"])
    assert v["versatz_haeufigster"] == 0 and v["drift"] == 0
    assert v["gleich"] > 0.99
    # nur der verschmolzene Zyklus der Luecke (Rest von Ring 302 als 300 gelesen) weicht ab
    assert [(a["von_ref"], a["versatz"]) for a in v["abschnitte_mit_versatz"]] == [(302, -2)]


def test_anker_pruefen_einander(ringe, wahr):
    z, _ = ringe
    t = z.set_index("ring")["vortrieb_beginn"]
    _, h = zk.ringe_aus_zyklen(z[["zyklus", "vortrieb_beginn", "vortrieb_ende", "ringbau_beginn", "ringbau_ende"]],
                               [(1, t[1]), (250, t[250])])
    assert h == []
    neu, h = zk.ringe_aus_zyklen(z, [(1, t[1]), (252, t[250])])
    assert any("+2 Ringe" in x for x in h) and neu.loc[neu["zyklus"] == 250, "ring"].iat[0] == 252


def test_vergleich_versatz_und_drift():
    ref = pd.Series(range(1, 101))
    v = zk.vergleich(ref + 3, ref)
    assert v["gleich"] == 0 and v["versatz_haeufigster"] == 3 and v["drift"] == 0
    drift = pd.Series([r + (1 if r > 50 else 0) for r in ref])
    v = zk.vergleich(drift, ref)
    assert v["drift"] == 1 and v["abschnitte_mit_versatz"] == [{"von_ref": 51, "bis_ref": 100, "versatz": 1,
                                                               "anzahl": 50}]


def test_befehl_schreibt_ringliste_fuer_thema_ringbau(tmp_path, wahr, capsys):
    datei = tmp_path / "logger.csv"
    datei.write_bytes(p00.tbm_csv_nur_zeit(je_ring=8, ringe=60))
    start = pd.to_datetime(wahr["Datum/Uhrzeit"].iat[0], format="%d.%m.%Y %H:%M:%S")
    ziel = tmp_path / "ringliste.csv"
    assert main(["zyklen", str(datei), "--anker", f"1={start.isoformat()}", "--ziel", str(ziel)]) == 0
    assert "60 Zyklen, Ringe 1–60" in capsys.readouterr().out
    from groundtunnel import zuordnung as zo
    w = standard()
    t = el.datei_lesen(ziel, w)
    gewaehlt = {v.groesse for v in zo.vorschlagen(t, "ringbau", w) if v.groesse}
    assert {"ring", "vortrieb_beginn", "vortrieb_ende", "ringbau_beginn", "ringbau_ende"} <= gewaehlt
