"""Zuordnung: welche Spalte einer Datei welche Groesse ihres Themas ist (docs/02 §5).

Der Vorschlag liest Namen (Id, Name, englischer Name, Aliase), die Einheit im Kopf und eine Probe der Werte. Er wird
nie still uebernommen: die Nutzerin bestaetigt oder aendert ihn, ein Klick uebernimmt (GT4, GT11). Lieber kein
Vorschlag als ein falscher: mehrdeutige Spalten bleiben offen, Soll- und Grenzwerte werden gesenkt.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher

from .einlesen import Rohtabelle
from .werte import (datum_lesen, ganzzahl_lesen, ist_leer, kategorie_lesen, station_lesen, zahl_lesen, zeit_lesen)
from .woerterbuch import Groesse, Woerterbuch, normalisieren

STUFEN = (("hoch", 0.9), ("mittel", 0.75), ("niedrig", 0.6))
KURZ = 3                 # Namen bis 3 Zeichen (FIR, cf, RW) zaehlen nur, wenn der Kopf genau so heisst
PROBE = 500              # so viele Werte je Spalte prueft der Vorschlag
ABSTAND = 0.03           # zwei Groessen naeher als das: mehrdeutig, kein Vorschlag
STATIONEN = {"station", "station_von", "station_bis"}
_KM = re.compile(r"^(?:km\s*)?[+-]?\d+\s*\+\s*\d{1,3}(?:[.,]\d*)?$", re.I)
# Woerter, die einen Soll-, Grenz- oder Rechenwert statt der Messung anzeigen: der Vorschlag wird gesenkt.
NICHT_MESSUNG = {"soll", "sollwert", "setpoint", "max", "min", "maximum", "minimum", "grenzwert", "grenze",
                 "limit", "alarm", "mittel", "mittelwert", "avg", "mean", "summe", "sum", "total"}


class ZuordnungFehler(ValueError):
    """Die bestaetigte Zuordnung ist nicht uebernehmbar; die Befunde stehen in .befunde."""

    def __init__(self, befunde: list[str]):
        super().__init__("; ".join(befunde))
        self.befunde = befunde


@dataclass
class Vorschlag:
    spalte: int
    kopf: str
    groesse: str | None
    einheit: str | None          # Einheit der Datei in der Schreibweise des Woerterbuchs (daraus wird umgerechnet)
    instanz: str | None
    sicherheit: str              # hoch | mittel | niedrig | profil | keine
    punkte: float
    grund: str
    hinweise: list[str] = field(default_factory=list)
    alternativen: list[str] = field(default_factory=list)
    fehlwerte: list[str] = field(default_factory=list)       # aus dem Zuordnungsprofil (GT37)

    def als_dict(self) -> dict:
        d = asdict(self)
        d["punkte"] = round(self.punkte, 3)
        return d


@dataclass(frozen=True)
class Zuordnung:
    """Eine bestaetigte Zuordnung: Spalte -> Groesse, mit der Einheit der Datei (None = Einheit des Woerterbuchs) und
    den Fehlwerten dieses Exports (z. B. ("-1",): die Steuerung schreibt −1, wenn der Sensor nichts liefert; GT37)."""
    spalte: int
    groesse: str
    einheit: str | None = None
    instanz: str | None = None
    fehlwerte: tuple[str, ...] = ()

    @property
    def ziel(self) -> str:
        """Name der Spalte im Ergebnis: die Id, bei mehreren Sensoren 'stuetzdruck[oben]'."""
        return f"{self.groesse}[{self.instanz}]" if self.instanz else self.groesse


def stufe(punkte: float) -> str:
    return next((s for s, grenze in STUFEN if punkte >= grenze), "keine")


def namenspunkte(name: str, g: Groesse) -> tuple[float, str]:
    """Wie gut passt ein Spaltenname zu den Namen einer Groesse (0 … 1) und warum."""
    h = normalisieren(name)
    hk, ht = h.replace(" ", ""), set(h.split())
    if not h:
        return 0.0, ""
    beste = (0.0, "")
    for n in g.namen:
        a = normalisieren(n)
        ak = a.replace(" ", "")
        if not a:
            continue
        if a == h:
            return 1.0, f"Name „{n}“"
        if len(ak) <= KURZ:
            continue
        if ak == hk:
            beste = max(beste, (0.95, f"Name „{n}“"))
        elif set(a.split()) <= ht:
            beste = max(beste, (0.8 + 0.1 * len(a.split()) / len(ht), f"enthält „{n}“"))
        elif len(hk) > KURZ + 2:
            r = SequenceMatcher(None, ak, hk).ratio()
            if r >= 0.85:
                beste = max(beste, (0.75 * r, f"ähnlich „{n}“"))
    return beste


def _probe(tabelle: Rohtabelle, index: int) -> list[object]:
    werte = []
    for v in tabelle.werte(index):
        if not ist_leer(v):
            werte.append(v)
            if len(werte) == PROBE:
                break
    return werte


def _lesbar(g: Groesse, werte: list[object]) -> tuple[float, list[float]]:
    """Anteil lesbarer Werte und (bei Zahlen) die gelesenen Zahlen."""
    zahlen: list[float] = []
    ok = 0
    for v in werte:
        if g.typ == "zahl":
            z, _ = (station_lesen if g.id in STATIONEN else zahl_lesen)(v)
            if z is not None:
                zahlen.append(z)
                ok += 1
        elif g.typ == "ganzzahl":
            ok += ganzzahl_lesen(v)[0] is not None
        elif g.typ == "zeit":
            d, b = zeit_lesen(v)
            ok += d is not None or b == "uhrzeit_ohne_datum"
        elif g.typ == "datum":
            ok += datum_lesen(v)[0] is not None
        elif g.typ == "kategorie":
            ok += kategorie_lesen(v, g)[0] is not None
        else:
            ok += 1
    return (ok / len(werte) if werte else 0.0), zahlen


def _im_bereich(zahlen: list[float], faktor: float, bereich: tuple[float, float]) -> float:
    return sum(bereich[0] <= z * faktor <= bereich[1] for z in zahlen) / len(zahlen) if zahlen else 1.0


def bewerten(tabelle: Rohtabelle, index: int, g: Groesse, w: Woerterbuch) -> dict | None:
    """Kandidat Spalte -> Groesse mit Punkten, Einheit, Grund und Hinweisen; None, wenn sie nicht passen kann."""
    sp = tabelle.spalten[index]
    punkte, grund = namenspunkte(sp.name, g)
    if punkte == 0:
        return None
    hinweise: list[str] = []
    einheit = None
    werte = _probe(tabelle, index)
    if g.dimension:
        if sp.einheit:
            e = w.einheit_erkennen(sp.einheit, g.dimension)
            if e is not None:
                einheit = e[1]
                punkte = min(1.0, punkte + 0.05)
                grund += f" + Einheit {sp.einheit}"
            elif w.einheit_erkennen(sp.einheit) is not None:
                return None  # Einheit einer anderen Dimension: 'Druck [kN]' ist kein Stuetzdruck
            else:
                punkte -= 0.1
                hinweise.append(f"Einheit „{sp.einheit}“ unbekannt: bitte wählen")
        elif g.id in STATIONEN and werte and sum(bool(_KM.match(str(v).strip())) for v in werte) >= 0.8 * len(werte):
            einheit = "m"
            grund += " + Schreibweise km+m"
        else:
            einheit = g.einheit
            punkte = min(punkte, 0.89)
            hinweise.append(f"keine Einheit in der Datei: {g.einheit} angenommen – prüfen")
    elif sp.einheit and g.typ in ("zeit", "datum") and w.einheit_erkennen(sp.einheit, "dauer"):
        return None  # 'Zeit [s]' ist eine Dauer seit Beginn, kein Zeitpunkt
    if not werte:
        punkte -= 0.3
        hinweise.append("Spalte ohne Werte")
    else:
        anteil, zahlen = _lesbar(g, werte)
        if g.typ in ("zahl", "ganzzahl", "zeit", "datum") and anteil < 0.8:
            return None  # eine Textspalte ist kein Sensor und keine Zeit
        if g.typ == "kategorie" and anteil < 0.5:
            punkte -= 0.2
            hinweise.append(f"nur {anteil:.0%} der Werte bekannt ({', '.join(g.werte)})")
        if g.typ == "zahl" and g.bereich and zahlen:
            faktor = w.faktor(g, einheit) if einheit else None
            if faktor is not None:
                drin = _im_bereich(zahlen, faktor, g.bereich)
                if drin < 0.5:
                    punkte -= 0.2
                    hinweise.append(f"{1 - drin:.0%} der Werte außerhalb {g.bereich[0]:g} … {g.bereich[1]:g} "
                                    f"{g.einheit}")
                    if not sp.einheit:
                        passend = [e for e in w.dimensionen[g.dimension]["einheiten"]
                                   if _im_bereich(zahlen, w.faktor(g, e), g.bereich) >= 0.9]
                        if passend:
                            hinweise.append(f"Werte passen zu: {', '.join(passend)}")
    woerter = set(normalisieren(sp.name).split())
    if woerter & NICHT_MESSUNG and not set(normalisieren(grund).split()) & NICHT_MESSUNG:
        punkte -= 0.2
        hinweise.append("Soll-, Grenz- oder Rechenwert? Nur die Messung zuordnen")
    return {"punkte": punkte, "groesse": g.id, "einheit": einheit, "grund": grund, "hinweise": hinweise}


def vorschlagen(tabelle: Rohtabelle, thema: str, w: Woerterbuch, profil: dict | None = None) -> list[Vorschlag]:
    """Ein Vorschlag je Spalte; mit einem passenden Zuordnungsprofil dessen Zuordnung (Stufe 'profil')."""
    if profil is not None:
        return _aus_profil(tabelle, profil)
    groessen = w.groessen(thema)
    kandidaten: dict[int, list[dict]] = {}
    for sp in tabelle.spalten:
        liste = [k for g in groessen if (k := bewerten(tabelle, sp.index, g, w)) and k["punkte"] >= STUFEN[-1][1]]
        kandidaten[sp.index] = sorted(liste, key=lambda k: -k["punkte"])
    vorschlaege = {sp.index: Vorschlag(sp.index, sp.kopf, None, None, None, "keine", 0.0, "kein passender Name")
                   for sp in tabelle.spalten}
    mehrdeutig = set()
    for i, liste in kandidaten.items():
        if len(liste) > 1 and liste[0]["punkte"] - liste[1]["punkte"] < ABSTAND:
            mehrdeutig.add(i)
            v = vorschlaege[i]
            v.alternativen = [k["groesse"] for k in liste[:3]]
            v.grund = "mehrdeutig: " + " oder ".join(v.alternativen) + " – bitte wählen"
    belegt: dict[str, int] = {}
    alle = sorted(((k["punkte"], i, k) for i, liste in kandidaten.items() if i not in mehrdeutig for k in liste),
                  key=lambda t: (-t[0], t[1]))
    vergeben: set[int] = set()
    for punkte, i, k in alle:
        if i in vergeben:
            continue
        g = w.groesse(k["groesse"])
        if k["groesse"] in belegt and not g.mehrfach:
            v = vorschlaege[i]
            if k["groesse"] not in v.alternativen:
                v.alternativen.append(k["groesse"])
                v.grund = f"{g.name} schon bei „{tabelle.spalten[_pos(tabelle, belegt[k['groesse']])].kopf}“"
            continue
        vergeben.add(i)
        belegt.setdefault(k["groesse"], i)
        v = vorschlaege[i]
        v.groesse, v.einheit, v.punkte, v.sicherheit = k["groesse"], k["einheit"], punkte, stufe(punkte)
        v.grund, v.hinweise = k["grund"], k["hinweise"]
    _instanzen(tabelle, list(vorschlaege.values()), w)
    return [vorschlaege[sp.index] for sp in tabelle.spalten]


def _pos(tabelle: Rohtabelle, index: int) -> int:
    return next(n for n, sp in enumerate(tabelle.spalten) if sp.index == index)


def _instanzen(tabelle: Rohtabelle, vorschlaege: list[Vorschlag], w: Woerterbuch) -> None:
    """Mehrere Spalten derselben Groesse (Stuetzdruck oben/mitte/unten) bekommen ihren Spaltennamen als Instanz."""
    gruppen: dict[str, list[Vorschlag]] = {}
    for v in vorschlaege:
        if v.groesse and w.groesse(v.groesse).mehrfach:
            gruppen.setdefault(v.groesse, []).append(v)
    for liste in gruppen.values():
        if len(liste) < 2:
            continue
        namen = [tabelle.spalten[_pos(tabelle, v.spalte)].name.split() for v in liste]
        gemeinsam = 0
        while all(len(n) > gemeinsam + 1 and n[gemeinsam] == namen[0][gemeinsam] for n in namen):
            gemeinsam += 1
        gesehen: set[str] = set()
        for n, (v, name) in enumerate(zip(liste, namen), 1):
            kurz = " ".join(name[gemeinsam:]) or str(n)   # 'Stützdruck oben' -> 'oben'
            v.instanz = kurz if kurz not in gesehen else f"{kurz} {n}"
            gesehen.add(v.instanz)


def signatur(tabelle: Rohtabelle) -> str:
    """Kopfsignatur einer Datei: dieselben Spalten in derselben Reihenfolge = dasselbe Exportformat."""
    text = "\n".join(f"{sp.index}:{normalisieren(sp.kopf)}" for sp in tabelle.spalten)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _aus_profil(tabelle: Rohtabelle, profil: dict) -> list[Vorschlag]:
    nach_spalte = {z["spalte"]: z for z in profil["zuordnung"]}
    datum = profil.get("erstellt", "")[:10]
    aus = []
    for sp in tabelle.spalten:
        z = nach_spalte.get(sp.index)
        if z:
            aus.append(Vorschlag(sp.index, sp.kopf, z["groesse"], z.get("einheit"), z.get("instanz"), "profil", 1.0,
                                 f"Zuordnungsprofil vom {datum}", fehlwerte=list(z.get("fehlwerte") or [])))
        else:
            aus.append(Vorschlag(sp.index, sp.kopf, None, None, None, "profil", 1.0,
                                 f"im Zuordnungsprofil vom {datum} nicht übernommen"))
    return aus


def pflicht_erfuellt(thema: str, zuordnungen: list[Zuordnung], w: Woerterbuch) -> bool:
    t = w.thema(thema)
    ids = {z.groesse for z in zuordnungen}
    return any(set(gruppe) <= ids for gruppe in t.pflicht)


def pruefen(tabelle: Rohtabelle, thema: str, zuordnungen: list[Zuordnung], w: Woerterbuch) -> list[str]:
    """Befunde, die eine Uebernahme verhindern (leer = uebernehmbar)."""
    t = w.thema(thema)
    if not t.ist_tabelle:
        return [f"{t.name} wird nicht zugeordnet"]
    befunde = []
    eigene = {g.id for g in w.groessen(thema)}
    spalten = {sp.index: sp for sp in tabelle.spalten}
    ziele: dict[str, int] = {}
    benutzt: dict[str, int] = {}
    for z in zuordnungen:
        if z.spalte not in spalten:
            befunde.append(f"Spalte {z.spalte + 1} gibt es nicht")
            continue
        if z.groesse not in eigene:
            befunde.append(f"{z.groesse!r} gehört nicht zum Thema {t.name}")
            continue
        g = w.groesse(z.groesse)
        benutzt[z.groesse] = benutzt.get(z.groesse, 0) + 1
        if benutzt[z.groesse] > 1 and not g.mehrfach:
            befunde.append(f"{g.name} ist zweimal zugeordnet")
        if z.ziel in ziele:
            befunde.append(f"{z.ziel} ist zweimal zugeordnet (Instanz angeben)")
        ziele[z.ziel] = z.spalte
        if g.typ == "zahl" and z.einheit is not None and w.faktor(g, z.einheit) is None:
            befunde.append(f"Einheit „{z.einheit}“ passt nicht zu {g.name} ({g.einheit}): "
                           f"{', '.join(w.dimensionen[g.dimension]['einheiten'])}")
    for g_id, n in benutzt.items():
        g = w.groesse(g_id)
        if g.mehrfach and n > 1 and any(z.groesse == g_id and not z.instanz for z in zuordnungen):
            befunde.append(f"{g.name}: mehrere Spalten brauchen je eine Instanz (z. B. oben, mitte, unten)")
    if not pflicht_erfuellt(thema, zuordnungen, w):
        gruppen = " oder ".join(" + ".join(w.groesse(x).name for x in gr) for gr in t.pflicht)
        befunde.append(f"Pflicht fehlt: {gruppen}")
    return befunde
