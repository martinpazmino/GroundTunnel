"""Data Dictionary (docs/03): Schema, Regeln, Einheiten."""
from __future__ import annotations

import copy
import json

import pytest

from groundtunnel import woerterbuch as wb


@pytest.fixture(scope="module")
def w() -> wb.Woerterbuch:
    return wb.laden()


@pytest.fixture
def daten() -> dict:
    return json.loads(wb.STANDARD.read_text(encoding="utf-8"))


def test_standard_ist_gueltig(w):
    assert w.version == "0.5.0" and w.kennung == "ground-dict@0.5"
    assert [t.id for t in w.themen] == ["projekt", "trasse", "laengsschnitt", "bohrungen", "bohrprofile",
                                        "sondierungen", "tbm_sensoren", "ringbau", "schichtberichte", "ortsbrust",
                                        "baugrundmodell", "ringtabelle", "bohrungsfenster"]
    assert set(w.schluessel) == {"zeit", "ring", "station"}


def test_jedes_tabellenthema_hat_seine_schluessel(w):
    for t in w.themen:
        if "ground-package" in t.formate:
            assert not w.groessen(t.id) and t.pflicht == ()
            continue
        eigene = {g.id for g in w.groessen(t.id)}
        assert t.pflicht and all(set(gr) <= eigene for gr in t.pflicht), t.id


def test_jede_groesse_hat_klasse_und_rolle_jedes_thema_quelle_und_zeitbasis(w):
    """Data Dictionary der BA: jede Spalte mit Klasse (O/I/P) und Rolle; jedes Thema mit Quelle und Zeitbasis."""
    assert all(g.klasse in wb.KLASSEN and g.rolle in wb.ROLLEN for g in w.groessen())
    assert all(t.quelle and t.zeitbasis in ("datensatz", "ring", "ereignis", "statisch") for t in w.themen)
    assert w.groesse("hoehe").klasse_in("trasse") == "vorgabe" and w.groesse("hoehe").klasse_in("ringbau") == "beobachtung"
    assert w.groesse("schichtbasis").klasse == "prognose" and w.groesse("tpi").klasse == "interpretation"
    assert w.groesse("ortsbrust_anteil").klasse_in("bohrungsfenster") == "beobachtung"
    assert w.groesse("schneidraddrehzahl").rolle == "sollwert" and w.groesse("schneidraddrehmoment").rolle == "antwort"


ERGEBNISTHEMEN = ("ringtabelle", "bohrungsfenster")


def ohne_ergebnisthema(w: wb.Woerterbuch) -> list[str]:
    """Zahlen der TBM-Daten, die nicht zu beiden Ergebnisthemen gehoeren. Die Auswertung schreibt fuer jede Zahl der
    TBM-Daten ausser den Schluesseln Median und IQR je Ring in Ringtabelle und Bohrungsfenster (docs/07 §1)."""
    return [g.id for g in w.groessen("tbm_sensoren")
            if g.typ in ("zahl", "ganzzahl") and g.id not in w.schluessel and not set(ERGEBNISTHEMEN) <= set(g.themen)]


def test_jede_zahl_der_tbm_daten_steht_in_den_ergebnisthemen(w, daten):
    """Woerterbuch 0.5.0: sonst laesst GroundML die Spalte nur als Meta zu ("nicht im Thema"); die Rolle entscheidet
    dort, ob sie Merkmal sein darf (antwort, sollwert) oder Meta bleibt (kontext)."""
    assert ohne_ergebnisthema(w) == []
    zahlen = [g for g in w.groessen("tbm_sensoren") if g.typ == "zahl" and g.id not in w.schluessel]
    assert len(zahlen) == 22 and {g.rolle for g in zahlen} == {"antwort", "sollwert", "kontext"}
    assert {"penetration_abgeleitet", "drehzahl_abgeleitet", "fpi", "tpi", "se_rot"} <= {
        g.id for g in w.groessen("bohrungsfenster")}                       # Kennzahlen aus auswertung.kennzahlen
    _g(daten, "pressenweg")["themen"].remove("bohrungsfenster")           # die Pruefung greift
    assert ohne_ergebnisthema(wb.Woerterbuch(daten)) == ["pressenweg"]


def test_katalog_eine_zeile_je_thema_und_groesse(w):
    k = w.katalog()
    assert len(k) == sum(len(w.groessen(t.id)) for t in w.themen)
    z = next(z for z in k if z["thema"] == "laengsschnitt" and z["feld"] == "schichtbasis")
    assert z["klasse"] == "prognose" and z["zeitbasis"] == "statisch" and z["einheit"] == "m" and z["mehrfach"] == "ja"
    assert {"feld", "einheit", "quelle", "zeitbasis", "klasse", "rolle", "soll_ist"} <= set(z)


def test_ergebnis_und_formular_werden_nicht_hochgeladen(w):
    assert w.thema("ringtabelle").ist_ergebnis and not w.thema("ringtabelle").ist_tabelle
    assert w.thema("projekt").ist_formular and not w.thema("projekt").ist_tabelle
    assert w.thema("laengsschnitt").ist_tabelle and "pdf" in w.thema("laengsschnitt").formate


@pytest.mark.parametrize("groesse,einheit,faktor", [
    ("vortriebsgeschwindigkeit", "mm/min", 1.0),
    ("vortriebsgeschwindigkeit", "m/h", 1000 / 60),
    ("vortriebsgeschwindigkeit", "mm/s", 60.0),
    ("schneidraddrehmoment", "kNm", 0.001),
    ("schneidraddrehmoment", "kN·m", 0.001),
    ("schneidraddrehmoment", "MN m", 1.0),
    ("vorschubkraft", "MN", 1000.0),
    ("stuetzdruck", "kPa", 0.01),
    ("stuetzdruck", "MPa", 10.0),
    ("suspension_durchfluss_zulauf", "m3/h", 1.0),
    ("suspension_durchfluss_zulauf", "m³/min", 60.0),
    ("ringspalt_verpressmenge", "M3", 1.0),
    ("station", "km", 1000.0),
    ("lageabweichung_vertikal", "cm", 10.0),
    ("dauer", "h", 60.0),
])
def test_faktor(w, groesse, einheit, faktor):
    assert w.faktor(groesse, einheit) == pytest.approx(faktor)


@pytest.mark.parametrize("groesse,einheit", [
    ("stuetzdruck", "kN"),          # Kraft ist kein Druck
    ("vortriebsgeschwindigkeit", "furlong/fortnight"),
    ("ring", "m"),                  # Ganzzahl ohne Einheit
    ("geologie_beobachtet", "%"),
])
def test_kein_faktor(w, groesse, einheit):
    assert w.faktor(groesse, einheit) is None


def test_einheit_ohne_dimension_nur_wenn_eindeutig(w):
    assert w.einheit_erkennen("kN") == ("kraft", "kN")
    assert w.einheit_erkennen("") is None
    assert w.einheit_erkennen("1/min") == ("drehzahl", "1/min")


def test_normalisieren():
    assert wb.normalisieren("Schneidrad-Drehmoment [MNm]") == "schneidrad drehmoment mnm"
    assert wb.normalisieren("Stützdruck") == wb.normalisieren("Stuetzdruck") == "stuetzdruck"
    assert wb.normalisieren("  Ring-Nr. ") == "ring nr"


@pytest.mark.parametrize("aendern,befund", [
    (lambda d: d["groessen"].append(copy.deepcopy(d["groessen"][0])), "Groesse doppelt"),
    (lambda d: d["groessen"][0]["themen"].append("gibt_es_nicht"), "unbekanntes Thema"),
    (lambda d: d["schluessel"].append("gibt_es_nicht"), "ist keine Groesse"),
    (lambda d: _g(d, "stuetzdruck").update(einheit="kN"), "fehlt in der Dimension"),
    (lambda d: _g(d, "stuetzdruck").update(bereich=[5, 5]), "ist leer"),
    (lambda d: _g(d, "stuetzdruck")["aliase"].append("Vorschubkraft"), "fuehrt zu"),
    (lambda d: _g(d, "taetigkeit")["werte"]["sonstiges"].append("Bohren"), "fuehrt zu"),
    (lambda d: d["dimensionen"]["druck"]["einheiten"].update({"BAR": 99}), "anderem Faktor"),
    (lambda d: d["themen"][0]["pflicht"].append(["vorschubkraft"]), "gehoert nicht zum Thema"),
    (lambda d: _g(d, "ring").update(einheit="m"), "Schema"),
    (lambda d: _g(d, "stuetzdruck").pop("bereich"), "Schema"),
    (lambda d: d.update(version="0.1"), "Schema"),
])
def test_regel_greift(daten, aendern, befund):
    aendern(daten)
    befunde = wb.pruefen(daten)
    assert any(befund in b for b in befunde), befunde
    with pytest.raises(wb.WoerterbuchFehler):
        wb.Woerterbuch(daten)


def test_namen_im_ergebnis_thema_frei(daten):
    """Ein Ergebnis-Thema wird nie aus einer Datei gelesen: dort darf ein Name zu zwei Groessen fuehren (Hoehe des Rings
    und der Achse in der Ringtabelle); in einem Eingabe-Thema bleibt es ein Befund."""
    assert wb.pruefen(daten) == []
    assert {"ringtabelle"} <= set(_g(daten, "hoehe")["themen"]) & set(_g(daten, "achse_hoehe")["themen"])
    _g(daten, "achse_hoehe")["themen"].append("trasse")
    assert any("Thema trasse: Name" in b and "hoehe und achse_hoehe" in b for b in wb.pruefen(daten))


def _g(d: dict, gid: str) -> dict:
    return next(g for g in d["groessen"] if g["id"] == gid)


def test_unbekannte_ids(w):
    with pytest.raises(wb.WoerterbuchFehler):
        w.thema("gibt_es_nicht")
    with pytest.raises(wb.WoerterbuchFehler):
        w.groesse("gibt_es_nicht")


def test_doku_nennt_jede_groesse_und_jedes_thema(w):
    """docs/03 bleibt beim Woerterbuch: jede Groesse und jedes Thema steht in den Tabellen."""
    from groundtunnel import WURZEL
    text = (WURZEL / "docs" / "03_data_dictionary.md").read_text(encoding="utf-8")
    fehlen = [g.id for g in w.groessen() if f"| `{g.id}` |" not in text]
    fehlen += [t.id for t in w.themen if f"(`{t.id}`," not in text]
    assert fehlen == []
