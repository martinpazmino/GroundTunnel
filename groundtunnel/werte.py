"""Einzelne Werte lesen: Zahl, Station, Zeit, Datum, Ganzzahl, Kategorie, Text (docs/02 §4).

Jede Funktion gibt (Wert, Befund) zurueck: Befund None = gelesen oder leer; sonst ein kurzes Wort, das die
Normalisierung als Markierung an die Zeile schreibt (GT9). Geraten wird nichts: was nicht eindeutig lesbar ist, wird
markiert.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, time, timedelta, timezone

from .woerterbuch import Groesse, normalisieren

LEER = {"", "-", "--", "—", "n/a", "na", "nan", "null", "none", "#n/a", "#nv", "k.a.", "ka"}


def ist_leer(v: object) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    return isinstance(v, str) and v.strip().lower() in LEER


_ZAHL = re.compile(r"^[+-]?(\d+([.,]\d*)?|[.,]\d+)([eE][+-]?\d+)?$")


def zahl_lesen(v: object) -> tuple[float | None, str | None]:
    """'1.234,5' und '1,234.5' = 1234,5; '1,5' = 1,5 (Komma allein ist Dezimalkomma); 1e3; Leerzeichen als Tausender."""
    if ist_leer(v):
        return None, None
    if isinstance(v, bool):
        return None, "nicht_lesbar"
    if isinstance(v, (int, float)):
        return float(v), None
    if not isinstance(v, str):
        return None, "nicht_lesbar"
    t = v.strip().replace(" ", "").replace(" ", "").replace("'", "")
    if "," in t and "." in t:
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")
        else:
            t = t.replace(",", "")
    elif t.count(",") == 1:
        t = t.replace(",", ".")
    elif t.count(".") > 1 and re.fullmatch(r"[+-]?\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    if not _ZAHL.match(t):
        return None, "nicht_lesbar"
    return float(t), None


_STATION = re.compile(r"^(?:km\s*)?([+-]?)(\d+)\s*\+\s*(\d{1,3}(?:[.,]\d*)?)$", re.I)


def ist_kilometrierung(v: object) -> bool:
    """'1+234,50': der gelesene Wert ist schon in Metern, unabhaengig von der Einheit im Spaltenkopf (GT50)."""
    return isinstance(v, str) and bool(_STATION.match(v.strip()))


_TAUSENDER = re.compile(r"^[+-]?[1-9]\d{0,2}\.\d{3}$")


def punkt_als_tausender(werte: list[object]) -> int:
    """Werte wie '1.234' in einer Spalte, die sonst ein Dezimalkomma hat: gelesen als 1,234, gemeint wohl 1234."""
    texte = [v.strip() for v in werte if isinstance(v, str)]
    if not any("," in t for t in texte):
        return 0
    return sum(bool(_TAUSENDER.match(t)) for t in texte)


def station_lesen(v: object) -> tuple[float | None, str | None]:
    """Station '1+234,50' oder 'km 1+234.5' = 1234,5 m; sonst eine Zahl in der Einheit der Spalte."""
    if isinstance(v, str):
        m = _STATION.match(v.strip())
        if m:
            km, rest = int(m.group(2)), float(m.group(3).replace(",", "."))
            if rest >= 1000:
                return None, "nicht_lesbar"
            return (-1 if m.group(1) == "-" else 1) * (km * 1000 + rest), None
    return zahl_lesen(v)


def ganzzahl_lesen(v: object) -> tuple[int | None, str | None]:
    z, b = zahl_lesen(v)
    if z is None:
        return None, b
    if not float(z).is_integer():
        return None, "keine_ganzzahl"
    return int(z), None


_ZEITFORMATE = ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%d.%m.%y %H:%M:%S", "%d.%m.%y %H:%M",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M")
_DATUMSFORMATE = ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d", "%Y/%m/%d")
_UHRZEIT = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")


def _ohne_zone(d: datetime) -> tuple[datetime, str | None]:
    """Zeiten mit Zone werden in UTC ohne Zone gefuehrt und markiert (eine Spalte soll eine Zeitbasis haben)."""
    if d.tzinfo is None:
        return d, None
    return d.astimezone(timezone.utc).replace(tzinfo=None), "zeitzone"


def _format(text: str, f: str | None) -> datetime | None:
    """Ein Format versuchen (None = ISO 8601); passt es nicht, ist das Ergebnis None und das naechste ist dran."""
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")) if f is None else datetime.strptime(text, f)
    except ValueError:
        return None


def uhrzeit_lesen(v: object) -> time | None:
    if isinstance(v, time):
        return v
    if isinstance(v, str):
        m = _UHRZEIT.match(v.strip())
        if m:
            h, mi, s = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
            if h == 24 and mi == 0 and s == 0:
                return None  # 24:00 ist Mitternacht des Folgetags; behandelt zeit_lesen
            if h < 24 and mi < 60 and s < 60:
                return time(h, mi, s)
    return None


def zeit_lesen(v: object, tag: date | None = None) -> tuple[datetime | None, str | None]:
    """Zeitpunkt aus datetime, ISO 8601, deutscher Schreibweise oder einer Uhrzeit allein (mit dem Datum der Zeile).

    Schreibweisen mit '/' und Tag zuerst (05/04/2026) sind mehrdeutig und werden nicht gelesen, sondern markiert.
    """
    if ist_leer(v):
        return None, None
    if isinstance(v, datetime):
        return _ohne_zone(v)
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day), None
    if isinstance(v, time) or (isinstance(v, str) and _UHRZEIT.match(v.strip())):
        if isinstance(v, str) and v.strip().startswith("24:00") and tag is not None:
            return datetime(tag.year, tag.month, tag.day) + timedelta(days=1), None
        u = uhrzeit_lesen(v)
        if u is None:
            return None, "nicht_lesbar"
        if tag is None:
            return None, "uhrzeit_ohne_datum"
        return datetime.combine(tag, u), None
    if not isinstance(v, str):
        return None, "nicht_lesbar"
    t = v.strip()
    for f in (None, *_ZEITFORMATE, *_DATUMSFORMATE):
        d = _format(t, f)
        if d is not None:
            return _ohne_zone(d)
    return None, "nicht_lesbar"


def datum_lesen(v: object) -> tuple[date | None, str | None]:
    if ist_leer(v):
        return None, None
    if isinstance(v, datetime):
        return v.date(), None
    if isinstance(v, date):
        return v, None
    if isinstance(v, str):
        for f in _DATUMSFORMATE:
            d = _format(v.strip(), f)
            if d is not None:
                return d.date(), None
        d, _ = zeit_lesen(v)
        if d is not None and d.time() == time(0):
            return d.date(), None
    return None, "nicht_lesbar"


def kategorie_lesen(v: object, g: Groesse) -> tuple[str | None, str | None]:
    """Wert einer Kategorie ueber seinen Schluessel oder einen seiner Namen ('Bohren' -> vortrieb)."""
    if ist_leer(v):
        return None, None
    n = normalisieren(v)
    tafel = _KATEGORIEN.get(id(g))
    if tafel is None or tafel[0] is not g:
        namen = {}
        for schluessel, liste in reversed(list(g.werte.items())):       # bei gleichem Namen gewinnt der erste
            for x in (schluessel, *liste):
                namen[normalisieren(x)] = schluessel
        tafel = _KATEGORIEN[id(g)] = (g, namen)
    schluessel = tafel[1].get(n)
    return (schluessel, None) if schluessel is not None else (None, "kategorie_unbekannt")


_KATEGORIEN: dict[int, tuple[object, dict[str, str]]] = {}      # je Groesse: normalisierter Name → Schluessel


def text_lesen(v: object) -> tuple[str | None, str | None]:
    if ist_leer(v):
        return None, None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, datetime):
        return v.isoformat(sep=" "), None
    return str(v).strip(), None
