"""Einzelne Werte lesen (docs/02 §4): Zahlen in deutscher und englischer Schreibweise, Station, Zeit, Kategorie."""
from __future__ import annotations

from datetime import date, datetime, time, timezone

import pytest

from groundtunnel import werte as wt
from groundtunnel.woerterbuch import standard


@pytest.mark.parametrize("roh,zahl", [
    ("1,5", 1.5), ("1.5", 1.5), ("1.234,5", 1234.5), ("1,234.5", 1234.5), ("1 234,5", 1234.5),
    ("1.234.567", 1234567.0), ("-0,25", -0.25), ("2e3", 2000.0), (" 12 ", 12.0), (7, 7.0), (2.5, 2.5),
])
def test_zahl(roh, zahl):
    assert wt.zahl_lesen(roh) == (zahl, None)


@pytest.mark.parametrize("roh", [None, "", " - ", "n/a", "#NV", float("nan")])
def test_leer_ist_kein_befund(roh):
    assert wt.zahl_lesen(roh) == (None, None)


@pytest.mark.parametrize("roh", ["Fehler", "1,2,3", "12 kN", True, "1.2.3,4.5"])
def test_zahl_nicht_lesbar(roh):
    assert wt.zahl_lesen(roh) == (None, "nicht_lesbar")


@pytest.mark.parametrize("roh,m", [("1+234,50", 1234.5), ("km 1+234.5", 1234.5), ("0+000", 0.0), ("12+005", 12005.0),
                                    ("1234,5", 1234.5)])
def test_station(roh, m):
    assert wt.station_lesen(roh) == (m, None)


def test_station_meter_ueber_999_ist_nicht_lesbar():
    assert wt.station_lesen("1+1000,0") == (None, "nicht_lesbar")


def test_ganzzahl():
    assert wt.ganzzahl_lesen("101") == (101, None)
    assert wt.ganzzahl_lesen(101.0) == (101, None)
    assert wt.ganzzahl_lesen("101,5") == (None, "keine_ganzzahl")


@pytest.mark.parametrize("roh,zeit", [
    ("2026-11-05 06:30:00", datetime(2026, 11, 5, 6, 30)),
    ("2026-11-05T06:30", datetime(2026, 11, 5, 6, 30)),
    ("05.11.2026 06:30", datetime(2026, 11, 5, 6, 30)),
    ("05.11.26 06:30:15", datetime(2026, 11, 5, 6, 30, 15)),
    (datetime(2026, 11, 5, 6, 30), datetime(2026, 11, 5, 6, 30)),
    (date(2026, 11, 5), datetime(2026, 11, 5)),
])
def test_zeit(roh, zeit):
    assert wt.zeit_lesen(roh) == (zeit, None)


def test_zeit_mit_zone_wird_utc_und_markiert():
    assert wt.zeit_lesen("2026-11-05T07:30:00+01:00") == (datetime(2026, 11, 5, 6, 30), "zeitzone")
    assert wt.zeit_lesen(datetime(2026, 11, 5, 6, 30, tzinfo=timezone.utc))[1] == "zeitzone"


def test_uhrzeit_braucht_ein_datum():
    assert wt.zeit_lesen("06:30") == (None, "uhrzeit_ohne_datum")
    assert wt.zeit_lesen("06:30", date(2026, 11, 5)) == (datetime(2026, 11, 5, 6, 30), None)
    assert wt.zeit_lesen(time(22, 0), date(2026, 11, 5)) == (datetime(2026, 11, 5, 22, 0), None)
    assert wt.zeit_lesen("24:00", date(2026, 11, 5)) == (datetime(2026, 11, 6, 0, 0), None)


@pytest.mark.parametrize("roh", ["05/04/2026 06:00", "gestern", "25:61"])
def test_zeit_mehrdeutig_oder_falsch_wird_markiert(roh):
    assert wt.zeit_lesen(roh, date(2026, 1, 1)) == (None, "nicht_lesbar")


def test_datum():
    assert wt.datum_lesen("05.11.2026") == (date(2026, 11, 5), None)
    assert wt.datum_lesen("2026-11-05") == (date(2026, 11, 5), None)
    assert wt.datum_lesen(datetime(2026, 11, 5, 0, 0)) == (date(2026, 11, 5), None)
    assert wt.datum_lesen("05.11.2026 06:30") == (None, "nicht_lesbar")


def test_kategorie():
    g = standard().groesse("taetigkeit")
    assert wt.kategorie_lesen("Bohren", g) == ("vortrieb", None)
    assert wt.kategorie_lesen("STÖRUNG", g) == ("stillstand", None)
    assert wt.kategorie_lesen("werkzeugwechsel", g) == ("werkzeugwechsel", None)
    assert wt.kategorie_lesen("Kaffeepause", g) == (None, "kategorie_unbekannt")


def test_text():
    assert wt.text_lesen("  Sand, kiesig ") == ("Sand, kiesig", None)
    assert wt.text_lesen(12.0) == ("12", None)
    assert wt.text_lesen("-") == (None, None)


def test_station_vor_dem_nullpunkt():
    """GT50: das Vorzeichen gilt fuer den ganzen Wert, auch bei -0+050."""
    assert wt.station_lesen("-0+050") == (-50.0, None) and wt.station_lesen("-1+050,5") == (-1050.5, None)
