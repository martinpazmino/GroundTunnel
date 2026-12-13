"""Stapel: grosse Exporte in Bloecken (GT33), am P00-Logger nur mit Zeit, zur Laufzeit erzeugt."""
from __future__ import annotations

import zipfile
from datetime import datetime

import pandas as pd
import pytest

from groundtunnel import einlesen as el, normalisieren as nz, p00, stapel, zuordnung as zo
from groundtunnel.__main__ import main
from groundtunnel.woerterbuch import standard

W = standard()
T = datetime(2026, 12, 12, 12, 0)


@pytest.fixture(scope="module")
def export(tmp_path_factory):
    """Ein Export wie vom Logger: drei CSV-Dateien in einem ZIP (Windows-1252), dazu die Seite als Vergleich."""
    o = tmp_path_factory.mktemp("export")
    daten = p00.tbm_csv_nur_zeit(je_ring=8, ringe=120)
    zeilen = daten.decode("utf-8-sig").splitlines(keepends=True)
    kopf, rest = zeilen[0], zeilen[1:]
    drittel = len(rest) // 3
    with zipfile.ZipFile(o / "export.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for i, teil in enumerate((rest[:drittel], rest[drittel:2 * drittel], rest[2 * drittel:])):
            z.writestr(f"logger/teil_{i + 1:02d}.csv", (kopf + "".join(teil)).encode("cp1252"))
    (o / "ganz.csv").write_bytes(daten)
    t = el.lesen(daten, "ganz.csv", W)
    zs = [zo.Zuordnung(v.spalte, v.groesse, v.einheit, v.instanz) for v in zo.vorschlagen(t, "tbm_sensoren", W)
          if v.groesse]
    seite = nz.anwenden(t, "tbm_sensoren", zs, W, erstellt=T)
    return o, seite


def test_stapel_gleich_wie_die_seite(export):
    o, seite = export
    b = stapel.einlesen([o / "ganz.csv"], "tbm_sensoren", o / "eine", W, block=10**6, erstellt=T)
    d = stapel.lesen_teile(o / "eine").drop(columns="_quelle")
    pd.testing.assert_frame_equal(d, seite.daten)
    assert b["zeilen"] == seite.bericht["zeilen"] and b["markierungen"] == seite.bericht["markierungen"]
    assert b["quellen"][0]["sha256"] == seite.bericht["sha256"]
    assert b["zeit"] == seite.bericht["zeit"]


def test_zip_in_kleinen_bloecken(export):
    o, seite = export
    b = stapel.einlesen([o / "export.zip"], "tbm_sensoren", o / "zip", W, block=100, erstellt=T)
    assert [q["datei"] for q in b["quellen"]] == [f"export.zip/logger/teil_{i:02d}.csv" for i in (1, 2, 3)]
    assert b["teile"] > 6 and b["zeilen"]["uebernommen"] == seite.bericht["zeilen"]["uebernommen"]
    d = stapel.lesen_teile(o / "zip")
    spalten = [c for c in seite.daten.columns if c not in ("_zeile", "_pruefung")]
    pd.testing.assert_frame_equal(d[spalten].reset_index(drop=True), seite.daten[spalten].reset_index(drop=True))
    assert d["_quelle"].nunique() == 3 and d["_zeile"].iat[0] == 2               # Zeile in der eigenen Datei
    assert b["zeit"]["luecken"] == seite.bericht["zeit"]["luecken"]
    with pytest.raises(ValueError, match="schon Teile"):
        stapel.einlesen([o / "export.zip"], "tbm_sensoren", o / "zip", W)


def test_anderer_kopf_wird_abgelehnt(tmp_path):
    (tmp_path / "a.csv").write_text("Datum/Uhrzeit;Vortrieb aktiv\n05.01.2026 07:00:00;1\n", encoding="utf-8")
    (tmp_path / "b.csv").write_text("Datum/Uhrzeit;Ringbau aktiv\n05.01.2026 07:01:00;0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="anderer Kopf"):
        stapel.einlesen([tmp_path / "a.csv", tmp_path / "b.csv"], "tbm_sensoren", tmp_path / "z", W)


def test_befehl(export, capsys):
    o, _ = export
    assert main(["stapel", str(o / "export.zip"), "--ziel", str(o / "befehl"), "--block", "2000"]) == 0
    aus = capsys.readouterr().out
    assert "3 Dateien" in aus and "Lücken" in aus and (o / "befehl" / "bericht.json").is_file()


def test_fehlwerte_aus_dem_profil(tmp_path):
    """GT37: die Fehlwerte einer Spalte stehen im Zuordnungsprofil und gelten beim Stapel."""
    import json
    from groundtunnel import einlesen as el, p00, stapel
    from groundtunnel.woerterbuch import standard
    w = standard()
    t = el.lesen(p00.tbm_csv_nur_zeit(je_ring=8, ringe=40), "logger.csv", w)
    zs = stapel.zuordnung_aus_profil(None, t, "tbm_sensoren", w)
    profil = {"thema": "tbm_sensoren", "koepfe": [s.kopf for s in t.spalten],
              "zuordnung": [{"spalte": z.spalte, "groesse": z.groesse, "einheit": z.einheit, "instanz": z.instanz,
                             **({"fehlwerte": ["-1"]} if z.groesse == "stuetzdruck" else {})} for z in zs]}
    p = tmp_path / "profil.json"
    p.write_text(json.dumps(profil), encoding="utf-8")
    gelesen = stapel.zuordnung_aus_profil(p, t, "tbm_sensoren", w)
    assert {z.groesse: z.fehlwerte for z in gelesen}["stuetzdruck"] == ("-1",)
