"""Ereignisse der Maschine (GT34): Klassifikationsprofil, Ringe ueber die Zeit, Paket fuer GroundML."""
from __future__ import annotations

import pandas as pd
import pytest

from groundtunnel import ereignisse as er, p00, paket_ml


def test_profil_wird_geprueft():
    with pytest.raises(ValueError, match="unbekannte Klasse"):
        er.profil_pruefen({"profil": er.PROFIL, "regeln": [{"code": "^M", "klasse": "geologie"}]})
    with pytest.raises(ValueError, match="code oder text"):
        er.profil_pruefen({"profil": er.PROFIL, "regeln": [{"klasse": "maschine"}]})


def test_klasse_aus_datei_vor_profil_sonst_unklassifiziert():
    e = pd.DataFrame({"ereignis_code": ["M1", "S2", "Q7", "M3"], "ereignis_text": ["a", "b", "Gas hoch", "d"],
                      "ereignis_klasse": [None, None, None, "betrieb"]})
    profil = {"profil": er.PROFIL, "regeln": [{"code": "^M", "klasse": "maschine"}, {"text": "gas", "klasse": "sicherheit"}]}
    assert er.klassifizieren(e, profil).tolist() == ["maschine", "unklassifiziert", "sicherheit", "betrieb"]
    assert er.klassifizieren(e.drop(columns="ereignis_klasse"), None).tolist() == ["unklassifiziert"] * 4


def test_paket_traegt_ereignisse_ohne_text(p00, tmp_path):
    e = paket_ml.schreiben(p00, tmp_path / "ml")
    t = pd.read_parquet(tmp_path / "ml" / paket_ml.EREIGNISSE)
    assert len(t) == len(p00_ereignisse()) and "ereignis_text" not in t.columns
    assert set(t["ereignis_klasse"]) == {"maschine", "sicherheit", "logistik", "unklassifiziert"}
    ring = dict(zip(t["ereignis_code"] + "@" + t["ring_von"].astype(str), t["ring_bis"]))
    assert ring[f"L301@{p00_ring('L301')}"] == p00_ring("L301")              # im Ringbau des Rings: derselbe Ring
    assert t.loc[t["ereignis_code"] == "S201", "ring_von"].iat[0] == 250
    assert (t["dauer"] > 0).all()
    assert any("unklassifiziert" in h for h in e["hinweise"])
    assert any(f["path"] == paket_ml.EREIGNISSE and f.get("thema") == "ereignisse" for f in e["manifest"]["files"])


def p00_ereignisse():
    from groundtunnel import p00 as modul
    return modul.EREIGNISSE


def p00_ring(code: str) -> int:
    return next(r for r, _, _, c, _ in p00_ereignisse() if c == code)
