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
    assert w.version == "0.1.0" and w.kennung == "ground-dict@0.1"
    assert [t.id for t in w.themen] == ["trasse", "tbm_sensoren", "ringbau", "schichtberichte", "ortsbrust",
                                        "baugrundmodell"]
    assert set(w.schluessel) == {"zeit", "ring", "station"}


def test_jedes_tabellenthema_hat_seine_schluessel(w):
    for t in w.themen:
        if not t.ist_tabelle:
            assert not w.groessen(t.id) and t.pflicht == ()
            continue
        eigene = {g.id for g in w.groessen(t.id)}
        assert t.pflicht and all(set(gr) <= eigene for gr in t.pflicht), t.id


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
