"""Stillstaende je Ring aus Schichtberichten und Ereignissen (GT40)."""
from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd

from groundtunnel import ablauf, p00, projekt as pj, stillstaende as st
from groundtunnel.arbeitsplatz import Arbeitsplatz
from groundtunnel.ereignisse import profil_speichern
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
                       "ereignis_code": ["M1", "L1", "M2"]})
    out, hinweise = st.aus_ereignissen(iv, ev, p00.EREIGNIS_PROFIL)
    assert out["ereignis_dauer[maschine]"].tolist() == [10, 10]                  # ueber die Ringgrenze geteilt
    assert out["ereignis_dauer[logistik]"].tolist() == [0, 5]
    assert any("1 Ereignisse ohne Ende" in h for h in hinweise)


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
