"""Eine Eingabedatei lesen (docs/02 §3): Blatt, Kopfzeile, Einheiten, Trennzeichen, Kodierung."""
from __future__ import annotations

from io import BytesIO

import pytest
from openpyxl import Workbook

import synth
from groundtunnel import einlesen as el
from groundtunnel.woerterbuch import standard

W = standard()


def test_excel_blatt_und_kopf_unter_projektzeilen():
    t = el.lesen(synth.tbm_excel(), "export.xlsx", W)
    assert t.blaetter == ["Info", "Daten"] and t.blatt == "Daten"
    assert t.kopfzeile == 4 and t.erste_datenzeile == 5 and len(t.zeilen) == 30
    sp = {s.name: s for s in t.spalten}
    assert sp["Vorschubgeschwindigkeit"].einheit == "m/h" and sp["Total thrust"].einheit == "MN"
    assert sp["Datum/Uhrzeit"].einheit is None and sp["Datum/Uhrzeit"].beispiele[0] == "2026-11-05 06:00:00"


def test_blatt_und_kopfzeile_von_hand():
    t = el.lesen(synth.tbm_excel(), "export.xlsx", W, blatt="Daten", kopfzeile=4)
    assert t.kopfzeile == 4
    with pytest.raises(el.EinlesenFehler, match="Blatt"):
        el.lesen(synth.tbm_excel(), "export.xlsx", W, blatt="Fehlt")
    with pytest.raises(el.EinlesenFehler, match="Kopfzeile 999"):
        el.lesen(synth.tbm_excel(), "export.xlsx", W, kopfzeile=999)


def test_csv_semikolon_cp1252_und_kopf_unter_titel():
    t = el.lesen(synth.schicht_csv(), "schicht.csv", W)
    assert t.kopfzeile == 3 and len(t.zeilen) == 5
    assert [s.kopf for s in t.spalten][:3] == ["Datum", "Schicht", "von"]
    assert t.spalten[6].kopf == "Tätigkeit" and t.zeilen[1][6] == "Störung"


def test_einheitenzeile_unter_dem_kopf():
    t = el.lesen(synth.ringbau_csv(), "ringe.csv", W)
    assert t.einheitenzeile == 2 and t.erste_datenzeile == 3
    assert {s.name: s.einheit for s in t.spalten}["Verpressmenge"] == "m3"


@pytest.mark.parametrize("kopf,name,einheit", [
    ("Vorschubkraft [kN]", "Vorschubkraft", "kN"), ("Stützdruck (bar)", "Stützdruck", "bar"),
    ("Druck in bar", "Druck", "bar"), ("Ring in Arbeit", "Ring in Arbeit", None), ("Ring", "Ring", None),
    ("  Moment   [ kN·m ] ", "Moment", "kN·m"),
])
def test_kopf_teilen(kopf, name, einheit):
    assert el.kopf_teilen(kopf, W) == (name, einheit)


def test_tab_und_komma():
    t = el.lesen("a\tb\n1\t2\n3\t4\n".encode(), "x.txt", W)
    assert [s.kopf for s in t.spalten] == ["a", "b"] and t.zeilen == [["1", "2"], ["3", "4"]]
    t = el.lesen("Ring,Station\n1,0\n2,1.5\n".encode(), "x.csv", W)
    assert t.zeilen[1] == ["2", "1.5"]


def test_leere_spalte_ohne_kopf_faellt_weg_spalte_mit_werten_bleibt():
    t = el.lesen("Ring;;;Bemerkung\n1;;x;a\n2;;y;b\n".encode(), "x.csv", W)
    assert [s.kopf for s in t.spalten] == ["Ring", "Spalte 3", "Bemerkung"]


@pytest.mark.parametrize("name,daten,fehler", [
    ("x.xls", b"\xd0\xcf", "altes Excel"),
    ("x.pdf", b"%PDF", "wird nicht gelesen"),
    ("x.csv", b"nur ein wort\n", "Trennzeichen"),
    ("x.csv", b"1;2;3\n4;5;6\n", "keine Kopfzeile"),
    ("x.xlsx", b"kein zip", "nicht lesbar"),
])
def test_fehler(name, daten, fehler):
    with pytest.raises(el.EinlesenFehler, match=fehler):
        el.lesen(daten, name, W)


def test_mappe_ohne_kopf():
    mappe = Workbook()
    mappe.active.append([1, 2, 3])
    puffer = BytesIO()
    mappe.save(puffer)
    with pytest.raises(el.EinlesenFehler, match="kein Blatt mit einer Kopfzeile"):
        el.lesen(puffer.getvalue(), "x.xlsx", W)


def test_deutsches_csv_mit_dezimalkomma():
    """Mehr Kommas (Dezimalkomma) als Semikolons: das Trennzeichen ist trotzdem das Semikolon."""
    from groundtunnel.einlesen import trenner_waehlen
    text = "Station;Gelände [m NN];Achse [m NN]\n0+950,00;40,00;26,20\n1+000,00;40,51;26,00\n"
    assert trenner_waehlen(text) == ";"
    assert trenner_waehlen("a,b,c\n1.5,2.5,3\n4,5,6\n") == ","
    assert trenner_waehlen("a\tb\n1,5\t2,5\n") == "\t"
