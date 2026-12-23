"""Stillstaende je Ring aus Schichtberichten und Ereignissen (GT40)."""
from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd

from groundtunnel import ablauf, p00, projekt as pj, stillstaende as st
from groundtunnel.arbeitsplatz import Arbeitsplatz
from groundtunnel.ereignisse import profil_speichern, ring_intervalle_aus_ringtabelle, ringe_zuordnen
from groundtunnel.woerterbuch import standard


def test_schichtberichte_verteilt_und_deckung():
    ringe = pd.Series(range(1, 11))
    sb = pd.DataFrame({"ring_von": [1, 4, 6], "ring_bis": [5, 5, 6], "taetigkeit": ["vortrieb", "stillstand", "wartung"],
                       "dauer": [300.0, 40.0, np.nan],
                       "zeit_von": pd.to_datetime(["2026-01-05 07:00", "2026-01-05 10:00", "2026-01-05 12:00"]),
                       "zeit_bis": pd.to_datetime(["2026-01-05 12:00", "2026-01-05 10:40", "2026-01-05 12:30"])})
    out, hinweise = st.aus_schichtberichten(ringe, sb)
    assert out.loc[4, "taetigkeit_dauer[stillstand]"] == 20 and out.loc[5, "taetigkeit_dauer[stillstand]"] == 20
    assert out.loc[6, "taetigkeit_dauer[wartung]"] == 30                         # aus Zeit von / bis
    assert out.loc[3, "taetigkeit_dauer[stillstand]"] == 0
    assert out.loc[7:, "schichtbericht_deckung"].eq("nein").all() and out.loc[7:, "taetigkeit_dauer[wartung]"].isna().all()
    assert any("4 Ringe ohne Schichtbericht" in h for h in hinweise)


def test_ereignisse_nach_ueberlappung():
    iv = pd.DataFrame({"ring": [1, 2], "beginn": pd.to_datetime(["2026-01-05 07:00", "2026-01-05 08:30"]),
                       "ende": pd.to_datetime(["2026-01-05 08:30", "2026-01-05 10:00"])})
    ev = pd.DataFrame({"zeit_von": pd.to_datetime(["2026-01-05 08:20", "2026-01-05 09:00", "2026-01-05 07:10"]),
                       "zeit_bis": pd.to_datetime(["2026-01-05 08:40", "2026-01-05 09:05", pd.NaT]),
                       "ereignis_code": ["M1", "L1", "M2"],
                       "bericht_beginn": pd.Timestamp("2026-01-05 06:00"), "bericht_ende": pd.Timestamp("2026-01-05 12:00")})
    out, hinweise = st.aus_ereignissen(iv, ev, p00.EREIGNIS_PROFIL)
    assert out["ereignis_dauer[maschine]"].tolist() == [10, 10]                  # ueber die Ringgrenze geteilt
    assert out["ereignis_dauer[logistik]"].tolist() == [0, 5]
    assert out["ereignis_deckung"].tolist() == ["ja", "ja"]
    assert any("1 Ereignisse ohne Ende" in h for h in hinweise)


def test_gleichzeitige_ereignisse_zaehlen_einmal():
    """GT48: gleichzeitige Meldungen einer Klasse sind dieselbe Zeit. Vereinigt statt summiert, sonst hat ein Ring mehr
    Minuten als sein Intervall; verschiedene Klassen bleiben getrennt."""
    iv = pd.DataFrame({"ring": [1, 2], "beginn": pd.to_datetime(["2026-01-05 07:00", "2026-01-05 09:00"]),
                       "ende": pd.to_datetime(["2026-01-05 09:00", "2026-01-05 11:00"])})
    t = lambda s: pd.Timestamp(f"2026-01-05 {s}")                                   # noqa: E731
    ev = pd.DataFrame({"zeit_von": [t("07:10"), t("07:10"), t("07:40"), t("07:50"), t("08:50"), t("07:20")],
                       "zeit_bis": [t("08:10"), t("08:10"), t("08:30"), t("07:55"), t("09:10"), t("07:30")],
                       "ereignis_code": ["M1", "M2", "M3", "M4", "M5", "L1"],
                       "bericht_beginn": t("06:00"), "bericht_ende": t("12:00")})
    out, hinweise = st.aus_ereignissen(iv, ev, p00.EREIGNIS_PROFIL)
    assert out["ereignis_dauer[maschine]"].tolist() == [90, 10]                     # 07:10–08:30 und 08:50–09:00 | 09:00–09:10
    assert out["ereignis_dauer[logistik]"].tolist() == [10, 0]
    assert any("95 min gleichzeitiger Ereignisse derselben Klasse" in h for h in hinweise)
    assert not any("ohne Ring" in h for h in hinweise)                              # Gleichzeitiges ist nicht "ohne Ring"
    ohne, h = st.aus_ereignissen(iv, ev.iloc[[0, 4]], p00.EREIGNIS_PROFIL)
    assert ohne["ereignis_dauer[maschine]"].tolist() == [70, 10] and not any("gleichzeitig" in x for x in h)


def test_luecke_im_logger_geht_nicht_an_den_letzten_ring():
    """GT48: fehlen Ringe in den TBM-Daten, ist das Ende des Rings davor unbekannt. Er bekommt weder die Zeit der Luecke
    noch die Ereignisse der fehlenden Ringe; seine Dauer bleibt leer statt zu klein."""
    beginn = pd.date_range("2026-01-05 07:00", periods=10, freq="60min")
    ringe = pd.DataFrame({"ring": range(1, 11), "vortrieb_beginn": beginn, "vortrieb_ende": beginn + pd.Timedelta(minutes=40)})
    luecke = ringe.copy()
    luecke.loc[luecke["ring"].between(5, 7), ["vortrieb_beginn", "vortrieb_ende"]] = pd.NaT
    t = lambda s: pd.Timestamp(f"2026-01-05 {s}")                                   # noqa: E731
    ev = pd.DataFrame({"zeit_von": [t("10:10"), t("12:10"), t("14:10")], "zeit_bis": [t("10:15"), t("12:30"), t("14:20")],
                       "ereignis_code": ["M1", "M2", "M3"], "bericht_beginn": t("06:00"), "bericht_ende": t("20:00")})
    for tabelle in (luecke, luecke.dropna(subset=["vortrieb_beginn"])):              # Ring ohne Vortrieb oder ohne Zeile
        neu, hinweise, _z = st.je_ring(tabelle, None, ev, p00.EREIGNIS_PROFIL)
        neu = neu.set_index("ring")
        assert np.isnan(neu.loc[4, "ereignis_dauer[maschine]"]) and neu.loc[4, "ereignis_deckung"] == "nein"
        assert neu.loc[8, "ereignis_dauer[maschine]"] == 10 and neu.loc[8, "ereignis_deckung"] == "ja"
        assert (neu.loc[[1, 2, 3, 9], "ereignis_dauer[maschine]"] == 0).all()
        assert any("1 Ringe vor einer Lücke" in h and "Ring 4" in h for h in hinweise)
        assert not any("außerhalb der Berichtszeiträume" in h for h in hinweise)
        assert any("20 min Ereignisse außerhalb der Ringintervalle" in h for h in hinweise)
        z = ringe_zuordnen(ev, ring_intervalle_aus_ringtabelle(tabelle))
        assert z["ring_von"].tolist()[0] == 4 and pd.isna(z["ring_von"].tolist()[1]) and z["ring_von"].tolist()[2] == 8
    voll, hinweise, _z = st.je_ring(ringe, None, ev, p00.EREIGNIS_PROFIL)            # ohne Luecke wie bisher
    assert voll.set_index("ring")["ereignis_dauer[maschine]"].tolist() == [0, 0, 0, 5, 0, 20, 0, 10, 0, 0]
    assert (voll["ereignis_deckung"] == "ja").all() and not any("Lücke" in h for h in hinweise)


def _ringe_alle_90_min(n: int) -> pd.DataFrame:
    beginn = pd.date_range("2026-01-05 07:00", periods=n, freq="90min")
    return pd.DataFrame({"ring": range(1, n + 1), "beginn": beginn, "ende": beginn + pd.Timedelta(minutes=90)})


def test_ereignisse_nur_im_berichtszeitraum_gedeckt():
    """GT46: Berichte decken nur einen Teil der Ringe. Ausserhalb jedes Berichtszeitraums bleibt die Dauer leer
    (nicht berichtet), nie 0; innerhalb ist 0 ein berichteter Ring ohne Ereignis."""
    iv = _ringe_alle_90_min(10)
    t = lambda s: pd.Timestamp(f"2026-01-05 {s}")                                   # noqa: E731
    # zwei Protokolle als Dateien ohne Zeitraum (Spanne der Meldungen) und eines mit Zeitraum
    ev = pd.DataFrame({"zeit_von": [t("07:00"), t("10:00"), pd.Timestamp("2026-01-05 22:00"), t("13:30")],
                       "zeit_bis": [t("07:05"), t("11:59"), pd.Timestamp("2026-01-05 22:10"), t("13:40")],
                       "ereignis_code": ["M1", "M2", "L1", "M3"],
                       "_datei": ["a", "a", "b", "c"],
                       "bericht_beginn": [pd.NaT, pd.NaT, pd.NaT, t("13:00")],
                       "bericht_ende": [pd.NaT, pd.NaT, pd.NaT, t("16:00")]})
    assert st.berichtszeitraeume(ev) == [(t("07:00"), t("11:59")), (t("13:00"), t("16:00")),
                                         (pd.Timestamp("2026-01-05 22:00"), pd.Timestamp("2026-01-05 22:10"))]
    out, hinweise = st.aus_ereignissen(iv, ev, p00.EREIGNIS_PROFIL)
    # Ringe: 1 07:00–08:30, 2 –10:00, 3 –11:30, 4 –13:00, 5 –14:30, 6 –16:00, 7 –17:30 …
    assert out["ereignis_deckung"].tolist() == ["ja", "ja", "ja", "nein", "ja", "ja", "nein", "nein", "nein", "nein"]
    m = out["ereignis_dauer[maschine]"]
    assert m.loc[1] == 5 and m.loc[2] == 0 and m.loc[3] == 90 and m.loc[5] == 10 and m.loc[6] == 0
    assert m.loc[[4, 7, 8, 9, 10]].isna().all()                                    # nicht berichtet, nicht 0
    assert out.loc[[4, 7, 8, 9, 10], "ereignis_dauer[logistik]"].isna().all()
    assert any("5 von 10 Ringen außerhalb der Berichtszeiträume" in h for h in hinweise)
    ringe = pd.DataFrame({"ring": iv["ring"], "vortrieb_beginn": iv["beginn"],
                          "vortrieb_ende": iv["ende"] - pd.Timedelta(minutes=10)})
    neu, _h, zusammen = st.je_ring(ringe, None, ev, p00.EREIGNIS_PROFIL)
    assert zusammen["ringe_mit_ereignisbericht"] == 5 and zusammen["summe_min"]["ereignis_dauer[maschine]"] == 105
    assert "ereignis_deckung" not in zusammen["spalten"]


def test_ereignisse_ohne_berichtszeitraum_an_den_raendern_nicht_gedeckt():
    """GT46: ohne bericht_beginn/bericht_ende deckt eine Datei nur die Spanne ihrer Meldungen; ein Ring, den sie nur
    zum Teil deckt, ist nicht gedeckt (ein falsches 0 ist schlimmer als ein leeres Feld)."""
    iv = _ringe_alle_90_min(3)
    ev = pd.DataFrame({"zeit_von": pd.to_datetime(["2026-01-05 07:30", "2026-01-05 10:30"]),
                       "zeit_bis": pd.to_datetime(["2026-01-05 07:40", "2026-01-05 10:40"]), "ereignis_code": ["M1", "M1"]})
    out, _ = st.aus_ereignissen(iv, ev, p00.EREIGNIS_PROFIL)
    assert out["ereignis_deckung"].tolist() == ["nein", "ja", "nein"]
    assert out["ereignis_dauer[maschine]"].isna().tolist() == [True, False, True]


def test_p00_ringtabelle(tmp_path):
    from test_paket_ml import OHNE_BAUGRUND, vorschlag_uebernehmen
    w = standard()
    ap = Arbeitsplatz(tmp_path / "arbeit", w)
    pj.speichern(ap.wurzel, pj.pruefen(p00.PROJEKT, p00.AUSWERTUNG, w), w)
    for thema, (name, daten) in p00.dateien().items():
        if thema not in OHNE_BAUGRUND:
            vorschlag_uebernehmen(ap, thema, name, p00.tbm_csv(je_ring=4) if thema == "tbm_sensoren" else daten)
    profil_speichern(ap.wurzel, p00.EREIGNIS_PROFIL)
    bericht = ablauf.auswerten(ap)
    r = pd.read_parquet(ap.wurzel / "auswertung" / "ringtabelle.parquet").set_index("ring")
    assert r.loc[p00.STILLSTAND_RING, "taetigkeit_dauer[stillstand]"] == 25
    assert r.loc[p00.WERKZEUGWECHSEL_RING, "taetigkeit_dauer[werkzeugwechsel]"] == 25
    assert r.loc[p00.WARTUNG_RING, "taetigkeit_dauer[wartung]"] == 25
    assert r["taetigkeit_dauer[stillstand]"].sum() == 25 and (r["schichtbericht_deckung"] == "ja").all()
    assert abs(r.loc[p00.STILLSTAND_RING, "ereignis_dauer[logistik]"] - 25) < 0.01
    assert abs(r.loc[p00.WARTUNG_RING, "ereignis_dauer[maschine]"] - 20) < 0.01
    # GT46: das Alarmprotokoll endet mit Ring 460, danach leer statt 0
    gedeckt = r["ereignis_deckung"] == "ja"
    assert gedeckt.loc[:p00.EREIGNIS_BERICHT_BIS_RING].all() and not gedeckt.loc[p00.EREIGNIS_BERICHT_BIS_RING + 1:].any()
    assert r.loc[p00.EREIGNIS_BERICHT_BIS_RING + 1:, "ereignis_dauer[maschine]"].isna().all()
    assert (r.loc[:p00.EREIGNIS_BERICHT_BIS_RING, "ereignis_dauer[maschine]"].notna()).all()
    assert bericht["stillstaende"]["ringe_mit_ereignisbericht"] == p00.EREIGNIS_BERICHT_BIS_RING
    assert any("außerhalb der Berichtszeiträume der Ereignisse" in h for h in bericht["hinweise"])
    assert "ringtabelle" in w.groesse("ereignis_deckung").themen
    assert bericht["stillstaende"]["ringe_mit_schichtbericht"] == len(r)
    for c in r.columns:
        if c.startswith(("taetigkeit_dauer", "ereignis_dauer")):
            g = w.groesse(c.split("[")[0])                                      # jede Spalte steht im Woerterbuch
            assert g.mehrfach and "ringtabelle" in g.themen


def test_maschinenberichte_ohne_schichtberichte():
    """GT42: Stillstand je Ring aus den Vortriebsberichten; ohne Bericht leer und nicht gedeckt, nie 0."""
    rb = pd.DataFrame({"ring": [1, 2, 2, 3, 5], "dauer_stillstand": [3.0, 10.0, 5.0, np.nan, 0.0]})
    out, hinweise = st.aus_maschinenberichten(pd.Series(range(1, 7)), rb)
    assert out.loc[1, "maschinenbericht_stillstand"] == 3 and out.loc[2, "maschinenbericht_stillstand"] == 15
    assert out.loc[5, "maschinenbericht_stillstand"] == 0 and out.loc[5, "maschinenbericht_deckung"] == "ja"
    assert out.loc[[3, 4, 6], "maschinenbericht_stillstand"].isna().all()
    assert out.loc[[3, 4, 6], "maschinenbericht_deckung"].eq("nein").all()
    assert any("1 Ringe mit mehreren" in h for h in hinweise) and any("3 Ringe ohne Vortriebsbericht" in h for h in hinweise)
    leer, h = st.aus_maschinenberichten(pd.Series([1, 2]), pd.DataFrame({"ring": [1], "vortrieb_beginn": [None]}))
    assert leer.columns.empty and h == []                                   # Ringprotokoll ohne Stillstandszeit


def test_p00_berichte_ueber_ringbau_in_die_ringtabelle(tmp_path):
    """GT42 Ende zu Ende: P00-Berichte → berichte → Thema ringbau → je_ring; der Fehlwert −1 bleibt leer."""
    from groundtunnel import einlesen as el, maschinenberichte as mb, normalisieren as nz, zuordnung as zo
    w = standard()
    for name, daten in p00.maschinenberichte(20).items():
        (tmp_path / name).write_bytes(daten)
    berichte, _ = mb.ordner_lesen([tmp_path])
    ziel = tmp_path / "ringliste.csv"
    mb.ringliste(berichte, versatz=-p00.BERICHT_NUMMER_VERSATZ).to_csv(ziel, index=False)
    t = el.datei_lesen(ziel, w)
    zs = [zo.Zuordnung(v.spalte, v.groesse, v.einheit, v.instanz) for v in zo.vorschlagen(t, "ringbau", w) if v.groesse]
    assert "dauer_stillstand" in {z.groesse for z in zs}
    rb = nz.anwenden(t, "ringbau", zs, w).daten
    ringe = pd.DataFrame({"ring": range(1, 21)})
    neu, hinweise, zusammen = st.je_ring(ringe, None, None, None, rb)
    r = neu.set_index("ring")
    assert r.loc[12, "maschinenbericht_stillstand"] == 45 and r.loc[1, "maschinenbericht_stillstand"] == 3
    assert pd.isna(r.loc[13, "maschinenbericht_stillstand"]) and r.loc[13, "maschinenbericht_deckung"] == "nein"
    assert zusammen["ringe_mit_maschinenbericht"] == 19 and "maschinenbericht_stillstand" in zusammen["spalten"]
    for c in ("maschinenbericht_stillstand", "maschinenbericht_deckung"):
        assert "ringtabelle" in w.groesse(c).themen
