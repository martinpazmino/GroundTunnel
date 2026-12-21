"""Bohrungen (docs/07 §2): Lage aus Koordinaten, Schichten in Hoehen, Boden an der Ortsbrust der Bohrung."""
import numpy as np
import pandas as pd
import pytest

from groundtunnel import bohrungen as bh
from groundtunnel.achse import Achse, Grundriss
from groundtunnel.laengsschnitt import Linie


@pytest.fixture
def achse():
    return Achse(gradiente=Linie.aus([0, 100], [10, 10]),
                 grundriss=Grundriss(np.array([0.0, 100.0]), np.array([0.0, 100.0]), np.array([0.0, 0.0]), "Trasse"))


def test_lesen_station_aus_koordinaten_und_schichten(achse):
    kopf = pd.DataFrame({"bohrung_id": ["B1", "B2"], "rechtswert": [40.0, 80.0], "hochwert": [-6.0, 3.0],
                         "gok_hoehe": [20.0, 20.0], "station": [np.nan, 79.0]})
    profile = pd.DataFrame({"bohrung_id": ["B1", "B1", "B1", "B2"], "tiefe_von": [np.nan, 4.0, 8.0, 0.0],
                            "tiefe_bis": [4.0, 8.0, 20.0, 20.0], "homogenbereich": ["Sand", "Sand", "Ton", "Ton"],
                            "bodenklasse": ["sand", "sand", "bindig", "bindig"]})
    b1, b2 = bh.lesen(kopf, profile, achse)
    assert (b1.id, b1.station, b1.versatz) == ("B1", pytest.approx(40.0), pytest.approx(6.0))
    assert b1.quelle_station.startswith("aus Koordinaten")
    assert b1.schichten == [("Sand", 20.0, 12.0, "sand"), ("Ton", 12.0, 0.0, "bindig")]     # gleiche Namen vereinigt
    assert b2.station == 79.0 and b2.versatz == pytest.approx(-3.0)


def test_ortsbrust_der_bohrung_ist_beobachtung(achse):
    b = bh.Bohrung("B1", 50.0, 0.0, 20.0, [("Sand", 20.0, 10.0, "sand"), ("Ton", 10.0, 0.0, "bindig")])
    bh.ortsbrust([b], achse, 4.0, 0.75)
    assert b.anteile == {"Sand": pytest.approx(0.5), "Ton": pytest.approx(0.5)} and b.einheit == "gemischt"
    flach = bh.Bohrung("B2", 50.0, 0.0, 20.0, [("Sand", 20.0, 12.0, "sand")])
    bh.ortsbrust([flach], achse, 4.0, 0.75)
    assert "unter Endteufe" in flach.anteile and "über der Sohle" in flach.hinweise[0]


def test_ohne_ansatzhoehe_markiert(achse):
    profile = pd.DataFrame({"bohrung_id": ["B9"], "tiefe_bis": [3.0], "homogenbereich": ["Sand"]})
    (b,) = bh.lesen(None, profile, achse)
    assert not b.schichten and "ohne Ansatzhöhe" in b.hinweise[0]


def test_laengsschnitt_aus_bohrungen_ist_interpretation():
    b = [bh.Bohrung("B1", 10.0, 0.0, 20.0, [("Sand", 20.0, 12.0, ""), ("Ton", 12.0, 0.0, "")]),
         bh.Bohrung("B2", 90.0, 0.0, 22.0, [("Sand", 22.0, 16.0, ""), ("Ton", 16.0, 0.0, "")])]
    ls = bh.laengsschnitt_aus_bohrungen(b, (0.0, 100.0))
    assert ls.klasse == "interpretation" and ls.namen == ["Sand", "Ton"]
    assert ls.schichten[0].basis.bei([50.0])[0] == pytest.approx(14.0) and ls.schichten[1].basis is None
    assert ls.schichten[0].basis.bei([0.0])[0] == 12.0                       # vor der ersten Bohrung waagrecht


def test_angaben_aus_zwei_quellen_ergaenzen_sich():
    """Kopfdaten aus dem Gutachten (Ansatzhoehe, ohne Station) und die Station aus dem Laengsschnitt-PDF (markiert
    unsicher): beide zusammen ergeben eine Bohrung; ein Widerspruch wird vermerkt, nicht still uebergangen."""
    kopf = pd.DataFrame([
        {"bohrung_id": "B 1/20", "station": None, "gok_hoehe": 2.0, "_pruefung": ""},
        {"bohrung_id": "B 2/20", "station": 50.0, "gok_hoehe": 1.0, "_pruefung": ""},
        {"bohrung_id": "B 1/20", "station": 120.0, "gok_hoehe": None,
         "_pruefung": "unsicher:station=±12.5 m (Mitte der Beschriftung im Längsschnitt)"},
        {"bohrung_id": "B 2/20", "station": 90.0, "gok_hoehe": 1.0,
         "_pruefung": "unsicher:station=±12.5 m (Mitte der Beschriftung im Längsschnitt)"},
    ])
    b = {x.id: x for x in bh.lesen(kopf, None, Achse())}
    assert b["B 1/20"].station == 120.0 and b["B 1/20"].gok == 2.0 and b["B 1/20"].station_unsicher == 12.5
    assert b["B 1/20"].quelle_station.startswith("ungefähr (±12.5 m)")
    assert b["B 2/20"].station == 50.0 and b["B 2/20"].station_unsicher is None
    assert any("Station 90.0 m (ungefähr" in h and "nicht verwendet" in h for h in b["B 2/20"].hinweise)


def test_genauere_station_gilt():
    """Station aus der Beschriftung im Laengsschnitt (±26 m), dann aus dem Lageplan (±4 m): die genauere gilt, die
    andere wird vermerkt, wenn sie ausserhalb beider Unsicherheiten liegt; eine Station ohne Unsicherheit (Tabelle)
    bleibt vor beiden."""
    ls = "unsicher:station=±26.5 m (Mitte der Beschriftung im Längsschnitt)"
    plan = "unsicher:station=±4.4 m (Symbol im Lageplan)"
    kopf = pd.DataFrame([
        {"bohrung_id": "B 1/20", "station": 140.0, "_pruefung": ls},
        {"bohrung_id": "B 1/20", "station": 101.0, "versatz": 12.0, "_pruefung": plan},
        {"bohrung_id": "B 2/20", "station": 200.0, "_pruefung": ls},
        {"bohrung_id": "B 2/20", "station": 210.0, "_pruefung": plan},
        {"bohrung_id": "B 3/20", "station": 300.0, "_pruefung": ""},
        {"bohrung_id": "B 3/20", "station": 302.0, "_pruefung": plan},
    ])
    b = {x.id: x for x in bh.lesen(kopf, None, Achse())}
    assert b["B 1/20"].station == 101.0 and b["B 1/20"].station_unsicher == 4.4 and b["B 1/20"].versatz == 12.0
    assert b["B 1/20"].quelle_station.startswith("ungefähr (±4.4 m): Symbol im Lageplan")
    assert any("Station 140.0 m" in h for h in b["B 1/20"].hinweise)
    assert b["B 2/20"].station == 210.0 and not b["B 2/20"].hinweise          # innerhalb der Unsicherheiten
    assert b["B 3/20"].station == 300.0 and b["B 3/20"].station_unsicher is None


def test_kopftabelle_nur_mit_ansatzhoehe(tmp_path):
    """Schichtenverzeichnisse nennen oft Ansatzhoehe und Endteufe, aber keine Lage: die Tabelle wird uebernommen,
    die Station kommt aus einer weiteren Angabe (Woerterbuch 0.2.1)."""
    from groundtunnel import demo
    from groundtunnel.arbeitsplatz import Arbeitsplatz
    from groundtunnel.woerterbuch import standard
    ap = Arbeitsplatz(tmp_path, standard())
    e = demo.vorschlag_uebernehmen(ap, "bohrungen", "kopf.csv", "Bohrung;Ansatzhöhe [m NN];Endteufe [m]\nB 1/20;2,5;30\n".encode())
    assert e["zeilen"]["uebernommen"] == 1 and e["zeilen"]["markiert"] == 0


def test_interpolation_ohne_die_bohrung(achse):
    """GT47: der Boden an der Ortsbrust einer Bohrung, linear zwischen ihren Nachbarn interpoliert, ohne sie selbst
    (die Interpolation einer statischen Berechnung, Baseline fuer GroundML). Am Rand gilt der eine Nachbar waagrecht."""
    b1 = bh.Bohrung("B1", 0.0, 0.0, 20.0, [("Sand", 20.0, 5.0, "sand"), ("Ton", 5.0, 0.0, "bindig")])
    b2 = bh.Bohrung("B2", 50.0, 0.0, 20.0, [("Sand", 20.0, 10.0, "sand"), ("Ton", 10.0, 0.0, "bindig")])
    b3 = bh.Bohrung("B3", 100.0, 0.0, 20.0, [("Sand", 20.0, 15.0, "sand"), ("Ton", 15.0, 0.0, "bindig")])
    alle = [b1, b2, b3]
    bh.ortsbrust(alle, achse, 2.0, 0.75)
    assert (b1.einheit, b3.einheit) == ("Sand", "Ton")
    # in der Mitte liegt die Unterkante des Sands auf 10 m, die Ortsbrust (8–12 m) halb in Sand, halb in Ton
    assert bh.interpolation_ohne(b2, alle, 2.0, 0.75) == ("gemischt", ["B1", "B3"], 50.0)
    assert bh.interpolation_ohne(b1, alle, 2.0, 0.75) == ("gemischt", ["B2"], 50.0)     # Rand: nur B2, waagrecht
    assert bh.interpolation_ohne(b2, [b2], 2.0, 0.75) == ("", [], None)                # ohne Nachbarn nichts


def test_interpolation_ohne_deckt_die_ganze_ortsbrust(achse):
    """Liegt die Achse tief unter der letzten benannten Grenze, reicht die unterste Schicht bis unter die Ortsbrust
    (Fehler im Beispielvortrieb: der Schnitt aus zwei Bohrungen hatte seine Unterkante 2 R unter der Grenze)."""
    b1 = bh.Bohrung("B1", 0.0, 0.0, 30.0, [("Mergel", 30.0, 22.0, "bindig"), ("Sand", 22.0, -20.0, "sand")])
    b2 = bh.Bohrung("B2", 50.0, 0.0, 30.0, [("Mergel", 30.0, 22.0, "bindig"), ("Sand", 22.0, -20.0, "sand")])
    b3 = bh.Bohrung("B3", 100.0, 0.0, 30.0, [("Mergel", 30.0, 22.0, "bindig"), ("Sand", 22.0, -20.0, "sand")])
    alle = [b1, b2, b3]
    bh.ortsbrust(alle, achse, 4.0, 0.75)
    assert b2.einheit == "Sand"
    assert bh.interpolation_ohne(b2, alle, 4.0, 0.75) == ("Sand", ["B1", "B3"], 50.0)


def test_interpolation_nimmt_keine_flache_bohrung(achse):
    """Eine Bohrung, die ueber dem Tunnel endet, ist kein Nachbar: ihre unterste Schicht reichte sonst bis zur
    Ortsbrust, und die Baseline waere kuenstlich schwach."""
    b1 = bh.Bohrung("B1", 0.0, 0.0, 20.0, [("Sand", 20.0, 0.0, "sand")])
    flach = bh.Bohrung("F", 40.0, 0.0, 20.0, [("Klei", 20.0, 15.0, "bindig")])
    b2 = bh.Bohrung("B2", 50.0, 0.0, 20.0, [("Sand", 20.0, 0.0, "sand")])
    b3 = bh.Bohrung("B3", 100.0, 0.0, 20.0, [("Sand", 20.0, 0.0, "sand")])
    alle = [b1, flach, b2, b3]
    bh.ortsbrust(alle, achse, 2.0, 0.75)
    assert not bh.beschreibt_ortsbrust(flach, 0.75) and bh.beschreibt_ortsbrust(b1, 0.75)
    assert bh.interpolation_ohne(b2, alle, 2.0, 0.75) == ("Sand", ["B1", "B3"], 50.0)
    anteile, _, _ = bh.interpolation_anteile(b2, alle, 2.0, 0.75)
    assert anteile == {"Sand": pytest.approx(1.0)}
