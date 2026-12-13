"""Data Dictionary der Ground Family (ground-dict): laden, pruefen, Einheiten erkennen und umrechnen.

Das Woerterbuch ist der gemeinsame Vertrag aller Apps (docs/03_data_dictionary.md): Groessen mit Typ und Einheit,
die Schluessel Zeit, Ring und Station, die Koordinatenregel und die Themen der Eingaben. Es liegt in dictionary/ und
zieht in ein eigenes Repository um, sobald eine zweite App es liest (GT3); die Ids bleiben dabei gleich.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import jsonschema

from . import WURZEL

STANDARD = WURZEL / "dictionary" / "ground-dict.json"
SCHEMA = WURZEL / "dictionary" / "ground-dict.schema.json"


class WoerterbuchFehler(ValueError):
    """Das Woerterbuch verletzt sein Schema oder eine seiner Regeln."""


def normalisieren(text: object) -> str:
    """Name zum Vergleichen: klein, Umlaute ausgeschrieben, nur Buchstaben und Ziffern, ein Leerzeichen dazwischen."""
    return _normalisieren(str(text))


@lru_cache(maxsize=1 << 16)          # Logger wiederholen dieselben Werte millionenfach (GT33)
def _normalisieren(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).strip().lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def einheit_schluessel(text: object) -> str:
    """Einheit zum Vergleichen: m³ = m3 = M3, kN·m = kN*m = kNm (Gross/klein ist bei den Einheiten hier eindeutig)."""
    t = unicodedata.normalize("NFKC", str(text)).strip()
    return re.sub(r"[\s·*^⋅]", "", t).lower()


TABELLEN = frozenset({"xlsx", "xlsm", "csv", "txt"})
KLASSEN = ("beobachtung", "interpretation", "prognose", "vorgabe")
ROLLEN = ("schluessel", "sollwert", "antwort", "kontext", "label", "qualitaet")


@dataclass(frozen=True)
class Thema:
    id: str
    name: str
    name_en: str
    beschreibung: str
    zeile: str
    formate: tuple[str, ...]
    pflicht: tuple[tuple[str, ...], ...]
    reihenfolge: int
    quelle: str = ""
    zeitbasis: str = "statisch"

    @property
    def ist_tabelle(self) -> bool:
        """Ein Thema mit Tabellen wird hochgeladen und zugeordnet (Paket, Formular und Ergebnis nicht)."""
        return bool(TABELLEN & set(self.formate))

    @property
    def ist_ergebnis(self) -> bool:
        """Eine Tabelle, die GroundTunnel berechnet (Ringtabelle, Bohrungsfenster); ihre Spalten stehen im Woerterbuch."""
        return "ergebnis" in self.formate

    @property
    def ist_formular(self) -> bool:
        return "formular" in self.formate


@dataclass(frozen=True)
class Groesse:
    id: str
    name: str
    name_en: str
    themen: tuple[str, ...]
    typ: str
    aliase: tuple[str, ...]
    beschreibung: str
    dimension: str | None = None
    einheit: str | None = None
    bereich: tuple[float, float] | None = None
    mehrfach: bool = False
    werte: dict[str, tuple[str, ...]] = field(default_factory=dict)
    klasse: str = "beobachtung"
    rolle: str = "kontext"
    klasse_thema: dict[str, str] = field(default_factory=dict)
    soll_ist: str | None = None

    def klasse_in(self, thema: str) -> str:
        """Erkenntnisklasse in einem Thema (die Lage ist in der Trasse Vorgabe, in der Ringtabelle Beobachtung)."""
        return self.klasse_thema.get(thema, self.klasse)

    @property
    def namen(self) -> tuple[str, ...]:
        """Alle Namen, unter denen eine Spalte diese Groesse meinen kann (fuer den Vorschlag der Zuordnung)."""
        return (self.name, self.name_en, *self.aliase, self.id)


class Woerterbuch:
    """Eine geladene und gepruefte Version des Woerterbuchs."""

    def __init__(self, daten: dict, quelle: Path | None = None):
        fehler = pruefen(daten)
        if fehler:
            raise WoerterbuchFehler("; ".join(fehler))
        self.daten = daten
        self.quelle = quelle
        self.version: str = daten["version"]
        self.schluessel: tuple[str, ...] = tuple(daten["schluessel"])
        self.koordinaten: dict[str, str] = dict(daten["koordinaten"])
        self.dimensionen: dict[str, dict] = daten["dimensionen"]
        self._themen = {t["id"]: _thema(t) for t in daten["themen"]}
        self._groessen = {g["id"]: _groesse(g) for g in daten["groessen"]}

    @property
    def kennung(self) -> str:
        """Kennung fuer Pakete: ground-dict@<major>.<minor> (docs/04)."""
        major, minor, _ = self.version.split(".")
        return f"ground-dict@{major}.{minor}"

    @property
    def themen(self) -> list[Thema]:
        return sorted(self._themen.values(), key=lambda t: t.reihenfolge)

    def thema(self, id: str) -> Thema:
        try:
            return self._themen[id]
        except KeyError:
            raise WoerterbuchFehler(f"unbekanntes Thema {id!r}") from None

    def groessen(self, thema: str | None = None) -> list[Groesse]:
        if thema is None:
            return list(self._groessen.values())
        self.thema(thema)
        return [g for g in self._groessen.values() if thema in g.themen]

    def groesse(self, id: str) -> Groesse:
        try:
            return self._groessen[id]
        except KeyError:
            raise WoerterbuchFehler(f"unbekannte Groesse {id!r}") from None

    def einheit_erkennen(self, text: object, dimension: str | None = None) -> tuple[str, str] | None:
        """(Dimension, Schreibweise im Woerterbuch) fuer eine Einheit wie 'kN·m' oder 'm3/h'; None, wenn unbekannt.

        Ohne Dimension nur, wenn die Einheit genau einer Dimension gehoert.
        """
        s = einheit_schluessel(text)
        if not s:
            return None
        treffer = []
        for dim, d in self.dimensionen.items():
            if dimension is not None and dim != dimension:
                continue
            for e in d["einheiten"]:
                if einheit_schluessel(e) == s:
                    treffer.append((dim, e))
                    break
        return treffer[0] if len(treffer) == 1 else None

    def faktor(self, groesse: str | Groesse, einheit: object) -> float | None:
        """Faktor von einer Einheit in die Einheit der Groesse im Woerterbuch; None, wenn nicht umrechenbar."""
        g = groesse if isinstance(groesse, Groesse) else self.groesse(groesse)
        cache = self.__dict__.setdefault("_faktoren", {})
        schluessel = (g.id, str(einheit))
        if schluessel not in cache:
            cache[schluessel] = self._faktor(g, einheit)
        return cache[schluessel]

    def _faktor(self, g: Groesse, einheit: object) -> float | None:
        if g.dimension is None or g.einheit is None:
            return None
        e = self.einheit_erkennen(einheit, g.dimension)
        if e is None:
            return None
        tabelle = self.dimensionen[g.dimension]["einheiten"]
        return tabelle[e[1]] / tabelle[g.einheit]

    def katalog(self) -> list[dict]:
        """Datenkatalog: eine Zeile je Thema und Groesse mit Einheit, Quelle, Zeitbasis, Klasse und Rolle.

        Die Felder folgen dem Data Dictionary der Datenanforderung (field_canonical, unit, source_system,
        epistemic_class …), damit eine Lieferung eines weiteren Vortriebs in derselben Form angefragt werden kann.
        """
        zeilen = []
        for t in self.themen:
            for g in self.groessen(t.id):
                zeilen.append({
                    "thema": t.id, "feld": g.id, "name": g.name, "name_en": g.name_en, "typ": g.typ,
                    "einheit": g.einheit or "", "bereich": f"{g.bereich[0]:g} … {g.bereich[1]:g}" if g.bereich else "",
                    "werte": ", ".join(g.werte), "mehrfach": "ja" if g.mehrfach else "",
                    "quelle": t.quelle, "zeitbasis": t.zeitbasis, "klasse": g.klasse_in(t.id), "rolle": g.rolle,
                    "soll_ist": g.soll_ist or "", "beschreibung": g.beschreibung,
                })
        return zeilen


def _thema(t: dict) -> Thema:
    return Thema(t["id"], t["name"], t["name_en"], t["beschreibung"], t["zeile"], tuple(t["formate"]),
                 tuple(tuple(p) for p in t["pflicht"]), t["reihenfolge"], t["quelle"], t["zeitbasis"])


def _groesse(g: dict) -> Groesse:
    return Groesse(
        id=g["id"], name=g["name"], name_en=g["name_en"], themen=tuple(g["themen"]), typ=g["typ"],
        aliase=tuple(g["aliase"]), beschreibung=g["beschreibung"], dimension=g.get("dimension"),
        einheit=g.get("einheit"), bereich=tuple(g["bereich"]) if "bereich" in g else None,
        mehrfach=bool(g.get("mehrfach", False)),
        werte={k: tuple(v) for k, v in g.get("werte", {}).items()},
        klasse=g["klasse"], rolle=g["rolle"], klasse_thema=dict(g.get("klasse_thema", {})), soll_ist=g.get("soll_ist"),
    )


@lru_cache(maxsize=1)
def _schema() -> dict:
    return json.loads(SCHEMA.read_text(encoding="utf-8"))


def pruefen(daten: dict) -> list[str]:
    """Befunde zum Woerterbuch (leer = gueltig): das Schema und die Regeln, die ein Schema nicht ausdruecken kann."""
    validator = jsonschema.Draft202012Validator(_schema())
    befunde = [f"Schema: {'/'.join(map(str, e.absolute_path)) or '(Wurzel)'}: {e.message}"
               for e in sorted(validator.iter_errors(daten), key=lambda e: list(map(str, e.absolute_path)))]
    if befunde:
        return befunde
    themen = [t["id"] for t in daten["themen"]]
    groessen = {g["id"]: g for g in daten["groessen"]}
    for name, ids in (("Thema", themen), ("Groesse", [g["id"] for g in daten["groessen"]])):
        doppelt = sorted({i for i in ids if ids.count(i) > 1})
        if doppelt:
            befunde.append(f"{name} doppelt: {', '.join(doppelt)}")
    for s in daten["schluessel"]:
        if s not in groessen:
            befunde.append(f"Schluessel {s!r} ist keine Groesse")
    for dim, d in daten["dimensionen"].items():
        if d["si"] not in d["einheiten"] or d["einheiten"][d["si"]] != 1:
            befunde.append(f"Dimension {dim}: SI-Einheit {d['si']!r} fehlt oder hat nicht den Faktor 1")
        gesehen: dict[str, float] = {}
        for e, f in d["einheiten"].items():
            k = einheit_schluessel(e)
            if k in gesehen and gesehen[k] != f:
                befunde.append(f"Dimension {dim}: {e!r} doppelt mit anderem Faktor")
            gesehen[k] = f
    for g in daten["groessen"]:
        for t in g["themen"]:
            if t not in themen:
                befunde.append(f"Groesse {g['id']}: unbekanntes Thema {t!r}")
        if "dimension" in g:
            d = daten["dimensionen"].get(g["dimension"])
            if d is None:
                befunde.append(f"Groesse {g['id']}: unbekannte Dimension {g['dimension']!r}")
            elif g["einheit"] not in d["einheiten"]:
                befunde.append(f"Groesse {g['id']}: Einheit {g['einheit']!r} fehlt in der Dimension {g['dimension']}")
        for t in g.get("klasse_thema", {}):
            if t not in g["themen"]:
                befunde.append(f"Groesse {g['id']}: klasse_thema nennt {t!r}, das nicht zu ihren Themen gehoert")
        if "soll_ist" in g and g["typ"] != "zahl":
            befunde.append(f"Groesse {g['id']}: soll_ist nur fuer Zahlen")
        if "bereich" in g and not g["bereich"][0] < g["bereich"][1]:
            befunde.append(f"Groesse {g['id']}: Bereich {g['bereich']} ist leer")
        # Ein Name eines Werts (Schluessel oder Alias) fuehrt zu genau einem Wert.
        wert_von: dict[str, str] = {}
        for k, v in g.get("werte", {}).items():
            for n in {normalisieren(a) for a in (k, *v)}:
                if n in wert_von and wert_von[n] != k:
                    befunde.append(f"Groesse {g['id']}: Wert {n!r} fuehrt zu {wert_von[n]} und {k}")
                wert_von[n] = k
    for t in daten["themen"]:
        eigene = {g["id"] for g in daten["groessen"] if t["id"] in g["themen"]}
        for gruppe in t["pflicht"]:
            for gid in gruppe:
                if gid not in eigene:
                    befunde.append(f"Thema {t['id']}: Pflichtgroesse {gid!r} gehoert nicht zum Thema")
        if set(t["formate"]) - {"ground-package"} and not eigene:
            befunde.append(f"Thema {t['id']}: keine Groessen")
        # Ein Name fuehrt innerhalb eines Themas zu genau einer Groesse, sonst waere der Vorschlag geraten. Ein
        # Ergebnis-Thema (Ringtabelle, Bohrungsfenster) wird nie aus einer Datei gelesen, es gibt dort keinen
        # Vorschlag: seine Spalten heissen wie die Kennung (Gradiente als Hoehe des Rings und der Achse, 0.4.0).
        if set(t["formate"]) <= {"ergebnis"}:
            continue
        namen: dict[str, str] = {}
        for g in daten["groessen"]:
            if t["id"] not in g["themen"]:
                continue
            for n in {normalisieren(x) for x in (g["id"], g["name"], g["name_en"], *g["aliase"])}:
                if n in namen and namen[n] != g["id"]:
                    befunde.append(f"Thema {t['id']}: Name {n!r} fuehrt zu {namen[n]} und {g['id']}")
                namen[n] = g["id"]
    return befunde


def laden(pfad: Path | str | None = None) -> Woerterbuch:
    """Laedt das Woerterbuch (Standard: dictionary/ground-dict.json) und prueft es."""
    p = Path(pfad) if pfad else STANDARD
    return Woerterbuch(json.loads(p.read_text(encoding="utf-8")), p)


@lru_cache(maxsize=1)
def standard() -> Woerterbuch:
    """Das Woerterbuch dieses Repositorys (einmal geladen)."""
    return laden()
