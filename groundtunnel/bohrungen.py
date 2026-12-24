"""Bohrungen: Lage zur Achse, Schichten in Hoehen und der Boden an der Ortsbrust jeder Bohrung (docs/07 §2).

Schritt 1 des Verfahrens der Bohrungsfenster: aus den Schichttiefen, der Ansatzhoehe und der Hoehe der Tunnelachse
an der Station der Bohrung folgt der Anteil jeder Schicht an der kreisfoermigen Ortsbrust (Flaechengewichtung). Das
ist eine Beobachtung (an der Bohrung), keine Prognose. Fehlt die Station, wird sie aus den Koordinaten auf die Trasse
projiziert, ohne Trasse auf die vermessenen Ringmitten; der Versatz ergibt sich dabei mit.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .achse import Achse
from .laengsschnitt import Laengsschnitt, Linie, Schicht, kreisanteil, vorherrschend


_UNSICHER = re.compile(r"unsicher:station=±\s*([0-9.,]+)\s*m\s*\(?([^);]*)\)?")


@dataclass
class Bohrung:
    id: str
    station: float | None
    versatz: float | None
    gok: float | None
    schichten: list[tuple[str, float, float, str]] = field(default_factory=list)   # (Name, Oberkante, Unterkante, Klasse)
    quelle_station: str = ""
    hinweise: list[str] = field(default_factory=list)
    anteile: dict[str, float] = field(default_factory=dict)
    einheit: str = ""
    achse_hoehe: float | None = None
    laengsschnitt_einheit: str = ""
    station_unsicher: float | None = None          # ± m, wenn die Station nur ungefaehr bekannt ist (Beschriftung)
    versatz_sollachse: float | None = None         # Versatz vor der Korrektur auf die gefahrene Achse (GT47)
    koordinaten: tuple[float, float] | None = None # Rechts-, Hochwert
    ueberlappung: bool = False                     # Schichten ueberlappen sich in der Tiefe (GT50)
    luecke: bool = False                           # eine Tiefe ohne Schicht
    versatz_gefahren: bool = False                 # Versatz schon zur gefahrenen Achse (vermessene Ringmitten, GT47c)

    def zeile(self) -> dict:
        return {"bohrung_id": self.id, "station": self.station, "station_unsicher": self.station_unsicher,
                "versatz": self.versatz, "versatz_sollachse": self.versatz_sollachse, "gok_hoehe": self.gok,
                "quelle_station": self.quelle_station, "achse_hoehe": self.achse_hoehe,
                "ortsbrust_einheit": self.einheit, "laengsschnitt_einheit": self.laengsschnitt_einheit,
                **{f"ortsbrust_anteil[{k}]": round(100 * v, 2) for k, v in self.anteile.items()},
                "hinweise": "; ".join(self.hinweise)}


def _zahl(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if np.isfinite(f) else None


def _koordinaten(z: pd.Series) -> tuple[float, float] | None:
    x, y = _zahl(z.get("rechtswert")), _zahl(z.get("hochwert"))
    return (x, y) if x is not None and y is not None else None


def _aus_koordinaten(b: Bohrung, achse: Achse) -> None:
    """Station und Versatz aus den Koordinaten. Sie gelten vor einer ungefaehren Station (Symbol im Lageplan,
    Beschriftung im Laengsschnitt); eine Station ohne Unsicherheit bleibt, ein Widerspruch wird vermerkt (GT47c)."""
    if b.koordinaten is None:
        return
    if achse.grundriss is None:
        if b.station is None:
            b.hinweise.append("ohne Station: Koordinaten brauchen eine Trasse oder vermessene Ringmitten")
        return
    lage = achse.grundriss.lage(*b.koordinaten)
    if lage is None:
        b.hinweise.append("Koordinaten neben einer Lücke oder dem Ende der vermessenen Ringe: Station daraus nicht bestimmt")
        return
    s, v = lage
    if b.station is None or b.station_unsicher is not None:
        if b.station is not None and abs(s - b.station) > max(0.5, b.station_unsicher):
            b.hinweise.append(f"Station {b.station:.1f} m ({b.quelle_station}) nicht verwendet: aus Koordinaten {s:.1f} m")
        b.station, b.station_unsicher, b.versatz = s, None, v
        b.quelle_station = f"aus Koordinaten auf die {achse.grundriss.quelle} projiziert"
        b.versatz_gefahren = achse.grundriss.gefahren
        return
    if abs(s - b.station) > 5.0:
        b.hinweise.append(f"Station der Tabelle {b.station:.1f} m, aus Koordinaten {s:.1f} m")
    if b.versatz is None:
        b.versatz, b.versatz_gefahren = v, achse.grundriss.gefahren


def _ergaenzen(b: Bohrung, z: pd.Series) -> None:
    """Eine weitere Angabe derselben Bohrung (z. B. Kopfdaten aus dem Gutachten, Station aus dem Laengsschnitt-PDF
    oder dem Lageplan): sie fuellt, was fehlt. Bei der Station gilt die genauere Angabe (eine Station ohne
    Unsicherheit vor einer ungefaehren, ±4 m aus dem Lageplan vor ±26 m aus einer Beschriftung im Laengsschnitt); die
    andere wird vermerkt, wenn sie ausserhalb der Unsicherheiten liegt. Sonst gilt die erste Angabe und ein
    Widerspruch wird vermerkt."""
    st, v, gok = _zahl(z.get("station")), _zahl(z.get("versatz")), _zahl(z.get("gok_hoehe"))
    b.koordinaten = b.koordinaten or _koordinaten(z)
    genauer = False
    if st is not None:
        m = _UNSICHER.search(str(z.get("_pruefung") or ""))
        u = float(m.group(1).replace(",", ".")) if m else None
        quelle = f"ungefähr (±{u:g} m): {m.group(2).strip()}" if m else "Tabelle"
        if b.station is None:
            b.station, b.station_unsicher, b.quelle_station = st, u, quelle
        else:
            genauer = (u or 0.0) < (b.station_unsicher or 0.0)
            if abs(st - b.station) > max(0.5, (b.station_unsicher or 0.0) + (u or 0.0)):
                verworfen = (b.station, b.quelle_station) if genauer else (st, quelle)
                b.hinweise.append(f"weitere Angabe mit Station {verworfen[0]:.1f} m ({verworfen[1]}) nicht verwendet")
            if genauer:
                b.station, b.station_unsicher, b.quelle_station = st, u, quelle
    if v is not None:
        if b.versatz is None or genauer:                    # Station und Versatz aus derselben Angabe
            b.versatz = v
        elif abs(v - b.versatz) > 0.5:
            b.hinweise.append(f"weitere Angabe mit Versatz {v:.1f} m nicht verwendet")
    if gok is not None:
        if b.gok is None:
            b.gok = gok
        elif abs(gok - b.gok) > 0.05:
            b.hinweise.append(f"weitere Angabe mit Ansatzhöhe {gok:.2f} m nicht verwendet")


def _eine_quelle(g: pd.DataFrame, b, was: str) -> pd.DataFrame:
    """Kommen die Zeilen einer Kennung aus mehreren Eingaben (eine Tabelle und das Paket aus Ground Model), gilt die
    zuerst uebernommene; die andere wird vermerkt (zwei Schichtfolgen uebereinander waeren falsch)."""
    if "_quelle" not in g.columns:
        return g
    quellen = list(dict.fromkeys(g["_quelle"].astype("string").fillna("")))
    if len(quellen) < 2:
        return g
    b.hinweise.append(f"{was} auch aus {', '.join(quellen[1:])}: nicht verwendet (es gilt {quellen[0]})")
    return g[g["_quelle"].astype("string").fillna("") == quellen[0]]


def lesen(kopf: pd.DataFrame | None, profile: pd.DataFrame | None, achse: Achse) -> list[Bohrung]:
    """Bohrungen aus den uebernommenen Tabellen der Themen bohrungen und bohrprofile."""
    bohrungen: dict[str, Bohrung] = {}
    if kopf is not None and "bohrung_id" in kopf.columns:
        for _, z in kopf.iterrows():
            bid = str(z["bohrung_id"]).strip() if pd.notna(z["bohrung_id"]) else ""
            if not bid:
                continue
            if bid in bohrungen:
                _ergaenzen(bohrungen[bid], z)
                continue
            b = Bohrung(bid, _zahl(z.get("station")), _zahl(z.get("versatz")), _zahl(z.get("gok_hoehe")))
            b.quelle_station = "Tabelle" if b.station is not None else ""
            m = _UNSICHER.search(str(z.get("_pruefung") or ""))
            if m and b.station is not None:
                b.station_unsicher = float(m.group(1).replace(",", "."))
                b.quelle_station = f"ungefähr (±{b.station_unsicher:g} m): {m.group(2).strip()}"
            b.koordinaten = _koordinaten(z)
            bohrungen[bid] = b
        for b in bohrungen.values():
            _aus_koordinaten(b, achse)
            if b.station is None and b.koordinaten is None:
                b.hinweise.append("ohne Station: Koordinaten brauchen eine Trasse")
    if profile is not None and "bohrung_id" in profile.columns:
        p = profile.copy()
        p["bohrung_id"] = p["bohrung_id"].astype("string").str.strip()
        for bid, g in p.groupby("bohrung_id", sort=False):
            b = bohrungen.setdefault(str(bid), Bohrung(str(bid), None, None, None))
            g = _eine_quelle(g, b, "Schichten")
            if b.gok is None:
                b.hinweise.append("ohne Ansatzhöhe: Schichten nicht in Höhen umrechenbar")
                continue
            oben_t = 0.0
            for _, z in g.iterrows():
                von = _zahl(z.get("tiefe_von"))
                bis = _zahl(z.get("tiefe_bis"))
                if bis is None:
                    continue
                von = oben_t if von is None else von
                if bis <= von:
                    b.hinweise.append(f"Schicht {von:g}–{bis:g} m: bis nicht unter von")
                    continue
                if b.schichten and von < oben_t - 0.005:
                    b.ueberlappung = True
                    b.hinweise.append(f"Schichten überlappen sich zwischen {von:g} und {min(oben_t, bis):g} m")
                elif b.schichten and von > oben_t + 0.005:
                    b.luecke = True
                    b.hinweise.append(f"Lücke in den Schichten zwischen {oben_t:g} und {von:g} m")
                name = next((str(z[c]).strip() for c in ("homogenbereich", "schicht_bezeichnung", "bodenklasse")
                             if c in g.columns and pd.notna(z.get(c)) and str(z[c]).strip()), "unbenannt")
                klasse = str(z["bodenklasse"]) if "bodenklasse" in g.columns and pd.notna(z.get("bodenklasse")) else ""
                if b.schichten and b.schichten[-1][0] == name and abs(b.schichten[-1][2] - (b.gok - von)) < 1e-6:
                    alt = b.schichten[-1]
                    b.schichten[-1] = (name, alt[1], b.gok - bis, alt[3] or klasse)
                else:
                    b.schichten.append((name, b.gok - von, b.gok - bis, klasse))
                oben_t = max(oben_t, bis)
    return sorted(bohrungen.values(), key=lambda b: (b.station is None, b.station or 0.0, b.id))


def ortsbrust(bohrungen: list[Bohrung], achse: Achse, radius: float | None, schwelle: float,
              laengsschnitt: Laengsschnitt | None = None, unterkante: float | None = None) -> None:
    """Boden an der Ortsbrust jeder Bohrung (Beobachtung) und zum Vergleich der Laengsschnitt dort (Prognose)."""
    for b in bohrungen:
        if b.station is None or not radius:
            continue
        z = float(achse.hoehe([b.station])[0])
        if not np.isfinite(z):
            b.hinweise.append("keine Achshöhe an der Station der Bohrung")
            continue
        b.achse_hoehe = round(z, 3)
        if not b.schichten:
            continue
        anteile: dict[str, float] = {}
        for name, oben, unten, _ in b.schichten:
            a = kreisanteil(unten - z, oben - z, radius)
            if a > 1e-9:
                anteile[name] = anteile.get(name, 0.0) + a
        tiefste = min(u for _, _, u, _ in b.schichten)
        if tiefste > z - radius + 1e-6:
            anteile["unter Endteufe"] = kreisanteil(z - radius - z, tiefste - z, radius)
            b.hinweise.append("Bohrung endet über der Sohle")
        b.anteile = anteile
        b.einheit = vorherrschend(anteile, schwelle)
        if laengsschnitt is not None and unterkante is not None:
            b.laengsschnitt_einheit = vorherrschend(laengsschnitt.ortsbrust(b.station, z, radius, unterkante), schwelle)


def tabelle(bohrungen: list[Bohrung]) -> pd.DataFrame:
    return pd.DataFrame([b.zeile() for b in bohrungen])


def laengsschnitt_aus_bohrungen(bohrungen: list[Bohrung], bereich: tuple[float, float]) -> Laengsschnitt | None:
    """Schichtenkuchen linear zwischen den Bohrungen (eine Interpretation, wenn kein Laengsschnitt da ist).

    Reihenfolge der Schichten nach ihrer mittleren Hoehe; fehlt eine Schicht in einer Bohrung, liegt ihre Unterkante
    dort auf der Unterkante der Schicht darueber. Vor der ersten und nach der letzten Bohrung bleibt alles waagrecht.
    """
    mit = [b for b in bohrungen if b.station is not None and b.schichten and b.gok is not None]
    if not mit:
        return None
    mitte: dict[str, list[float]] = {}
    for b in mit:
        for name, oben, unten, _ in b.schichten:
            mitte.setdefault(name, []).append((oben + unten) / 2)
    namen = sorted(mitte, key=lambda n: -float(np.median(mitte[n])))
    stationen = np.array([b.station for b in mit])
    reihenfolge = np.argsort(stationen)
    s = np.concatenate([[bereich[0]], stationen[reihenfolge], [bereich[1]]])
    gok = np.array([b.gok for b in mit])[reihenfolge]
    ls = Laengsschnitt(klasse="interpretation", quelle={"art": "bohrungen", "bohrungen": [b.id for b in mit]})
    ls.linien["gelaende"] = Linie.aus(s, np.concatenate([[gok[0]], gok, [gok[-1]]]))
    vorige = gok.copy()
    for name in namen[:-1]:
        z = []
        for i, b in enumerate(np.array(mit)[reihenfolge]):
            eig = [u for n, _, u, _ in b.schichten if n == name]
            z.append(min(min(eig), vorige[i]) if eig else vorige[i])
        z = np.array(z)
        ls.schichten.append(Schicht(name, Linie.aus(s, np.concatenate([[z[0]], z, [z[-1]]]))))
        vorige = z
    ls.schichten.append(Schicht(namen[-1], None))
    mehrfach = sorted({n for b in mit for n in {x[0] for x in b.schichten} if sum(x[0] == n for x in b.schichten) > 1})
    if mehrfach:
        ls.hinweise.append(f"Schichtnamen mehrfach in einer Bohrung ({', '.join(mehrfach)}): im Schnitt zu einer Schicht "
                           "bis zur tiefsten Unterkante zusammengelegt, Schichten dazwischen fehlen; eindeutige Namen "
                           "(Homogenbereich) verwenden")
    ls.hinweise.append(f"Schichten zwischen {len(mit)} Bohrungen linear interpoliert (Interpretation, kein Längsschnitt)")
    return ls


def endteufenlinie(bohrungen: list[Bohrung]) -> Linie | None:
    """Bis wohin gebohrt ist: die Endteufen, linear zwischen den Bohrungen, davor und danach waagrecht (GT51). Darunter
    hat keine Bohrung den Boden gesehen. An derselben Station gilt die tiefere."""
    enden = sorted((b.station, min(u for _, _, u, _ in b.schichten)) for b in bohrungen if b.station is not None and b.schichten)
    return Linie.aus([s for s, _ in enden], [z for _, z in enden]) if enden else None


def beschreibt_ortsbrust(b: Bohrung, schwelle: float) -> bool:
    """Ob die Bohrung genug von der Ortsbrust an ihrer Station beobachtet: endet sie darueber, bleibt weniger als der
    Anteil der Vorherrschaft, und ihre unterste Schicht sagt nichts ueber den Boden am Tunnel."""
    return bool(b.anteile) and b.anteile.get("unter Endteufe", 0.0) <= 1.0 - schwelle + 1e-9


def schichten_zuordnen(links: list, rechts: list) -> list[tuple[int | None, int | None]]:
    """Schichtfolgen zweier Bohrungen einander zuordnen, von oben nach unten und ohne Kreuzung: gleiche Namen gehoeren
    zusammen, je naeher in der Hoehe, desto lieber; eine Schicht ohne Gegenstueck keilt zur anderen Bohrung hin aus.

    Noetig, weil derselbe Name in einer Bohrung mehrfach vorkommen kann (Sand, Ton, Sand): nach dem Namen allein
    zusammengelegt verschwaende die Schicht dazwischen."""
    n, m = len(links), len(rechts)
    hoehen = [h for s in (*links, *rechts) for h in s[1:3]]
    spanne = max(max(hoehen) - min(hoehen), 1e-6)

    def passt(i: int, j: int) -> float:
        a, b = links[i], rechts[j]
        if a[0] != b[0]:
            return -np.inf
        return 2.0 - (abs(a[1] - b[1]) + abs(a[2] - b[2])) / spanne       # 0 … 2: gleiche Lage zaehlt doppelt

    wert = np.zeros((n + 1, m + 1))
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            wert[i, j] = max(wert[i - 1, j], wert[i, j - 1], wert[i - 1, j - 1] + passt(i - 1, j - 1))
    paare: list[tuple[int | None, int | None]] = []
    i, j = n, m
    while i or j:
        if i and j and wert[i, j] == wert[i - 1, j - 1] + passt(i - 1, j - 1):
            paare.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif j and (not i or wert[i, j] == wert[i, j - 1]):
            paare.append((None, j - 1))
            j -= 1
        else:
            paare.append((i - 1, None))
            i -= 1
    return paare[::-1]


def _zwischen(links: Bohrung, rechts: Bohrung, station: float) -> list[tuple[str, float, float]]:
    """Schichten (Name, Oberkante, Unterkante) an der Station, linear zwischen den zugeordneten Schichten beider
    Bohrungen; eine auskeilende Schicht hat an der anderen Bohrung die Dicke null an der Grenze, in der sie endet."""
    spanne = rechts.station - links.station
    t = 0.0 if spanne <= 0 else min(1.0, max(0.0, (station - links.station) / spanne))
    ls, rs = links.schichten, rechts.schichten
    unten_l, unten_r = ls[0][1], rs[0][1]                       # Unterkante der vorigen Schicht je Bohrung (zuerst GOK)
    oben = (1 - t) * unten_l + t * unten_r
    out = []
    for i, j in schichten_zuordnen(ls, rs):
        name = ls[i][0] if i is not None else rs[j][0]
        unten_l = ls[i][2] if i is not None else unten_l
        unten_r = rs[j][2] if j is not None else unten_r
        unten = (1 - t) * unten_l + t * unten_r
        out.append((name, oben, unten))
        oben = unten
    return out


def interpolation_anteile(b: Bohrung, bohrungen: list[Bohrung], radius: float | None,
                          schwelle: float) -> tuple[dict[str, float], list[str], float | None]:
    """Boden an der Ortsbrust der Bohrung b, linear zwischen ihren beiden Nachbarn interpoliert, ohne b selbst (GT47).

    So interpoliert eine statische Berechnung zwischen zwei Bohrungen (Hinweis der Zwischenpraesentation vom
    16.12.2026); als Baseline unabhaengig von b. Nachbarn: die naechste Bohrung mit Schichten vor und nach der Station
    in ``bohrungen`` (dem Korridor), die die Ortsbrust beschreibt: die unterste Schicht einer flachen Bohrung wuerde sonst
    bis unter den Tunnel verlaengert, was niemand so zeichnet, und die Baseline waere kuenstlich schwach. Am Rand gibt es nur einen Nachbarn: seine Schichten gelten waagrecht weiter. Gibt
    (Flaechenanteile, Nachbarn, Stationsabstand zum naeheren Nachbarn); ohne Nachbarn ({}, [], None)."""
    andere = [x for x in bohrungen if x.id != b.id and x.station is not None and x.schichten and x.gok is not None
              and beschreibt_ortsbrust(x, schwelle)]
    if b.station is None or b.achse_hoehe is None or not radius or not andere:
        return {}, [], None
    links = max((x for x in andere if x.station <= b.station), key=lambda x: x.station, default=None)
    rechts = min((x for x in andere if x.station > b.station), key=lambda x: x.station, default=None)
    nachbarn = [x for x in (links, rechts) if x is not None]
    schichten = _zwischen(nachbarn[0], nachbarn[-1], b.station)
    anteile: dict[str, float] = {}
    for k, (name, oben, unten) in enumerate(schichten):
        if k == len(schichten) - 1:               # die unterste Schicht reicht wie im Laengsschnitt unter die Ortsbrust
            unten = min(unten, b.achse_hoehe - radius)
        a = kreisanteil(unten - b.achse_hoehe, oben - b.achse_hoehe, radius) if oben > unten else 0.0
        if a > 1e-9:
            anteile[name] = anteile.get(name, 0.0) + a
    abstand = round(min(abs(x.station - b.station) for x in nachbarn), 2)
    return anteile, [x.id for x in nachbarn], abstand


def interpolation_ohne(b: Bohrung, bohrungen: list[Bohrung], radius: float | None,
                       schwelle: float) -> tuple[str, list[str], float | None]:
    """Vorherrschende Schicht der Interpolation ohne die Bohrung, die Nachbarn und der Abstand zum naeheren."""
    anteile, nachbarn, abstand = interpolation_anteile(b, bohrungen, radius, schwelle)
    return (vorherrschend(anteile, schwelle) if anteile else ""), nachbarn, abstand
