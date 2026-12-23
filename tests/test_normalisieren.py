"""Uebernahme (docs/02 §6): Einheiten des Woerterbuchs, Markierungen statt Loeschen, Regeln je Thema."""
from __future__ import annotations

import json
from datetime import datetime

import pandas as pd
import pytest

import synth
from groundtunnel import einlesen as el, normalisieren as nz, zuordnung as zo
from groundtunnel.woerterbuch import standard

W = standard()


def _uebernehmen(daten: bytes, name: str, thema: str, aendern=None) -> nz.Ergebnis:
    t = el.lesen(daten, name, W)
    zs = [zo.Zuordnung(v.spalte, v.groesse, v.einheit, v.instanz) for v in zo.vorschlagen(t, thema, W) if v.groesse]
    if aendern:
        zs = aendern(zs)
    return nz.anwenden(t, thema, zs, W, erstellt=datetime(2026, 12, 5, 15, 0))


def test_tbm_einheiten_und_markierungen():
    e = _uebernehmen(synth.tbm_excel(), "tbm.xlsx", "tbm_sensoren")
    d = e.daten
    assert list(d.columns) == ["_zeile", "zeit", "ring", "vortriebsgeschwindigkeit", "penetration",
                               "schneidraddrehzahl", "schneidraddrehmoment", "vorschubkraft", "stuetzdruck[oben]",
                               "stuetzdruck[mitte]", "stuetzdruck[unten]", "_pruefung"]
    erste = d.iloc[0]
    assert erste["_zeile"] == 5 and erste["zeit"] == pd.Timestamp("2026-11-05 06:00")
    assert erste["vortriebsgeschwindigkeit"] == pytest.approx(50.0)       # 3,0 m/h
    assert erste["schneidraddrehmoment"] == pytest.approx(4.5)            # 4500 kNm
    assert erste["vorschubkraft"] == pytest.approx(25000.0)              # 25 MN
    fehler = d[d["_zeile"] == 10].iloc[0]
    assert pd.isna(fehler["penetration"]) and fehler["_pruefung"] == "nicht_lesbar:penetration=Fehler"
    hoch = d[d["_zeile"] == 12].iloc[0]
    assert hoch["stuetzdruck[mitte]"] == 25.0 and hoch["_pruefung"] == "ausserhalb:stuetzdruck[mitte]"
    b = e.bericht
    assert b["zeilen"] == {"gelesen": 30, "uebernommen": 30, "leer": 0, "markiert": 2}
    assert b["markierungen"] == {"nicht_lesbar": {"penetration": 1}, "ausserhalb": {"stuetzdruck[mitte]": 1}}
    assert b["beispiele"]["nicht_lesbar"]["penetration"] == [{"zeile": 10, "wert": "Fehler"}]
    assert b["beispiele"]["ausserhalb"]["stuetzdruck[mitte]"] == [{"zeile": 12, "wert": "25"}]
    assert b["bereich"] == {"zeit": ["2026-11-05T06:00:00", "2026-11-05T06:29:00"], "ring": [101, 103]}
    assert [s["kopf"] for s in b["nicht_uebernommen"]] == ["Drehmoment Schneidrad Soll [kNm]", "X",
                                                          "Temperatur Hydrauliköl [°C]"]
    faktor = {z["ziel"]: z["faktor"] for z in b["zuordnung"]}
    assert faktor["vorschubkraft"] == 1000.0 and faktor["zeit"] is None
    assert b["woerterbuch"] == "ground-dict@0.11" and b["erstellt"] == "2026-12-05T15:00:00"


def test_schichtberichte_mitternacht_und_kategorien():
    e = _uebernehmen(synth.schicht_csv(), "schicht.csv", "schichtberichte")
    d = e.daten.set_index("_zeile")
    assert d.loc[6, "zeit_von"] == pd.Timestamp("2026-11-05 22:00")
    assert d.loc[6, "zeit_bis"] == pd.Timestamp("2026-11-06 06:00")     # ueber Mitternacht
    assert d.loc[6, "taetigkeit"] == "vortrieb" and d.loc[5, "taetigkeit"] == "stillstand"
    assert d.loc[7, "_pruefung"] == "nicht_lesbar:zeit_bis=xx"
    assert d.loc[8, "_pruefung"] == "kategorie_unbekannt:taetigkeit=Kaffeepause" and pd.isna(d.loc[8, "taetigkeit"])
    assert d.loc[4, "geologie_beobachtet"] == "Sand, kiesig"
    assert e.bericht["hinweise"] == {"ueber_mitternacht": 1}


def test_ende_vor_beginn_mit_ganzen_zeitpunkten():
    csv = "Datum;von;bis\n05.11.2026;05.11.2026 10:00;05.11.2026 09:00\n".encode()
    e = _uebernehmen(csv, "s.csv", "schichtberichte")
    assert e.daten.iloc[0]["_pruefung"] == "ende_vor_beginn"


def test_ringbau_station_und_doppelter_ring():
    e = _uebernehmen(synth.ringbau_csv(), "ringe.csv", "ringbau")
    d = e.daten
    assert list(d["station"]) == [1234.5, 1236.0, 1237.5, 1239.0]
    assert list(d["_pruefung"]) == ["", "doppelt:ring", "doppelt:ring", ""]
    assert e.bericht["bereich"] == {"ring": [101, 104], "station": [1234.5, 1239.0]}


def test_ruecklaeufig_und_ohne_schluessel():
    csv = "Ring;Ringbreite [m]\n5;1,5\n4;1,5\n;1,5\n6;1,5\n".encode()
    d = _uebernehmen(csv, "r.csv", "ringbau").daten
    assert list(d["_pruefung"]) == ["", "ruecklaeufig:ring", "ohne_schluessel", ""]


def test_leere_zeilen_werden_gezaehlt_nicht_markiert():
    csv = "Ring;Ringbreite [m]\n1;1,5\n;\n2;1,5\n".encode()
    e = _uebernehmen(csv, "r.csv", "ringbau")
    assert len(e.daten) == 2 and e.bericht["zeilen"]["leer"] == 1 and e.bericht["zeilen"]["markiert"] == 0


def test_einheit_von_hand_wird_umgerechnet():
    csv = "Zeit;Vorschubkraft\n2026-11-05 06:00;25\n".encode()

    def mn(zs):
        return [zo.Zuordnung(z.spalte, z.groesse, "MN" if z.groesse == "vorschubkraft" else z.einheit) for z in zs]
    assert _uebernehmen(csv, "x.csv", "tbm_sensoren", mn).daten.iloc[0]["vorschubkraft"] == 25000.0


def test_ohne_pflicht_keine_uebernahme():
    with pytest.raises(zo.ZuordnungFehler, match="Pflicht fehlt"):
        _uebernehmen(synth.trasse_csv(), "trasse.csv", "trasse")


def test_trasse_mit_gewaehlten_xy():
    def xy(zs):
        return zs + [zo.Zuordnung(1, "rechtswert"), zo.Zuordnung(2, "hochwert")]
    d = _uebernehmen(synth.trasse_csv(), "trasse.csv", "trasse", xy).daten
    assert list(d["station"]) == [0.0, 100.0] and d.iloc[1]["rechtswert"] == pytest.approx(385070.71)


def test_schreiben(tmp_path):
    e = _uebernehmen(synth.tbm_excel(), "tbm.xlsx", "tbm_sensoren")
    p = nz.schreiben(e, tmp_path, "abc")
    zurueck = pd.read_parquet(p["parquet"])
    assert list(zurueck.columns) == list(e.daten.columns) and len(zurueck) == 30
    assert zurueck["stuetzdruck[mitte]"].iloc[7] == 25.0
    assert json.loads(p["bericht"].read_text(encoding="utf-8"))["thema"] == "tbm_sensoren"
    assert p["csv"].read_text(encoding="utf-8").splitlines()[0].startswith("_zeile,zeit,ring,")


def test_datum_spalte_in_parquet(tmp_path):
    e = _uebernehmen(synth.schicht_csv(), "schicht.csv", "schichtberichte")
    p = nz.schreiben(e, tmp_path, "s")
    assert str(pd.read_parquet(p["parquet"])["datum"].iloc[0])[:10] == "2026-11-05"
    assert "2026-11-05" in p["csv"].read_text(encoding="utf-8")


def test_pflicht_mit_instanzen_je_zeile():
    """schichtbasis[Sand] erfuellt die Pflicht station + schichtbasis (keine Markierung ohne_schluessel)."""
    from groundtunnel import einlesen as el, normalisieren as nz, zuordnung as zo
    from groundtunnel.woerterbuch import standard
    w = standard()
    t = el.lesen(b"Station;Basis Sand;Basis Ton\n100;20;10\n200;21;11\n", "ls.csv", w)
    zuordnungen = [zo.Zuordnung(0, "station", "m"), zo.Zuordnung(1, "schichtbasis", "m", "Sand"),
                   zo.Zuordnung(2, "schichtbasis", "m", "Ton")]
    e = nz.anwenden(t, "laengsschnitt", zuordnungen, w)
    assert e.bericht["zeilen"]["markiert"] == 0 and list(e.daten.columns)[2:4] == ["schichtbasis[Sand]", "schichtbasis[Ton]"]


def test_station_mit_plus_ist_schon_in_metern():
    """GT50: in einer Spalte "Station [km]" steht 0+800,00 fuer 800 m, nicht fuer 800 km; 0,8 bleibt eine Zahl in km."""
    t = el.lesen("Ring;Station [km]\n1;0+800,00\n2;0,8015\n3;km 1+002,5\n".encode(), "ringe.csv", W)
    e = nz.anwenden(t, "ringbau", [zo.Zuordnung(0, "ring"), zo.Zuordnung(1, "station", "km")], W)
    assert e.daten["station"].tolist() == pytest.approx([800.0, 801.5, 1002.5])


def test_punkt_als_tausender_wird_genannt():
    """GT50: 1.234 neben 987,5 meint 1234; gelesen wird 1,234. Der Bericht nennt die Spalte."""
    zeilen = "Ring;Vorschubkraft [kN]\n1;987,5\n2;1.234\n3;1.310\n"
    zs = [zo.Zuordnung(0, "ring"), zo.Zuordnung(1, "vorschubkraft", "kN")]
    e = nz.anwenden(el.lesen(zeilen.encode(), "a.csv", W), "tbm_sensoren", zs, W)
    assert any(h.startswith("punkt_als_tausender") for h in e.bericht["hinweise"])
    gut = nz.anwenden(el.lesen(zeilen.replace("987,5", "987.5").encode(), "a.csv", W), "tbm_sensoren", zs, W)
    assert not any(h.startswith("punkt_als_tausender") for h in gut.bericht["hinweise"])


def test_csv_text_wird_keine_formel(tmp_path):
    """GT50: ein Text, den eine Tabellenkalkulation als Formel ausfuehren wuerde, steht in der CSV mit Hochkomma."""
    d = pd.DataFrame({"schicht": ["=HYPERLINK(\"http://x\")", "@x", "Sand", "-3,5", "+cmd"], "z": [-1.0, 2, 3, 4, 5]})
    c = nz.csv_sicher(d)
    assert c["schicht"].tolist() == ["'=HYPERLINK(\"http://x\")", "'@x", "Sand", "-3,5", "'+cmd"]
    assert c["z"].equals(d["z"]) and d["schicht"].iloc[1] == "@x"
