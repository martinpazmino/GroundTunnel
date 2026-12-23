"""Achse und Lage der Ringe: Station ↔ Hoehe der Tunnelachse und die Station jedes Rings (docs/06 §3).

Quellen der Achshoehe, in dieser Reihenfolge: die vermessenen Ringkoordinaten (Ringbau mit Rechts-, Hochwert und
Hoehe), der Laengsschnitt (Achse, Firste/Sohle), die Trasse (Station mit Hoehe). Quellen der Lage der Ringe: die
Station der Ringtabelle, sonst die Ringkoordinaten (auf die Trasse projiziert oder entlang der Ringmitten
abgewickelt), sonst die TBM-Daten mit Ring und Station, sonst Startstation + Ringnummer × Ringbreite aus dem Projekt.
Jede Ableitung nennt ihre Quelle; geraten wird nichts.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .laengsschnitt import Laengsschnitt, Linie
from .projekt import Projekt


class AchseFehler(ValueError):
    pass


@dataclass
class Grundriss:
    """Achse im Grundriss (Station mit Rechts- und Hochwert), zum Projizieren von Bohrungen und Ringen."""
    station: np.ndarray
    x: np.ndarray
    y: np.ndarray
    quelle: str
    gefahren: bool = False                  # aus vermessenen Ringmitten: der Versatz gilt schon zur gefahrenen Achse
    luecke: float = np.inf                  # laengere Abschnitte sind Luecken zwischen Ringen, dort ist keine Lage bekannt

    def lage(self, x: float, y: float) -> tuple[float, float] | None:
        """Wie projizieren; None, wenn der Punkt neben einer Luecke oder neben dem Ende vermessener Ringe liegt."""
        abstand, s, v, laengs = self._naechster(x, y)
        return None if self.gefahren and laengs > max(2.0, 0.1 * abstand) else (s, v)

    def projizieren(self, x: float, y: float) -> tuple[float, float]:
        """(Station, Versatz) eines Punkts; Versatz rechts in Richtung steigender Station positiv."""
        return self._naechster(x, y)[1:3]

    def _naechster(self, x: float, y: float) -> tuple[float, float, float, float]:
        """(Abstand, Station, Versatz, Rest laengs der Achse) zum naechsten Punkt; der Rest ist > 0 neben einem Ende."""
        p = np.array([x, y], dtype=float)
        besten = (np.inf, 0.0, 0.0, 0.0)
        for i in range(len(self.station) - 1):
            a = np.array([self.x[i], self.y[i]])
            b = np.array([self.x[i + 1], self.y[i + 1]])
            d = b - a
            laenge2 = float(d @ d)
            if laenge2 == 0 or laenge2 > self.luecke ** 2:
                continue
            t = min(1.0, max(0.0, float((p - a) @ d) / laenge2))
            q = a + t * d
            abstand = float(np.hypot(*(p - q)))
            if abstand < besten[0]:
                links = d[0] * (p - a)[1] - d[1] * (p - a)[0]           # > 0: links der Richtung
                s = self.station[i] + t * (self.station[i + 1] - self.station[i])
                besten = (abstand, float(s), -abstand if links > 0 else abstand,
                          abs(float((p - q) @ d)) / float(np.sqrt(laenge2)))
        if not np.isfinite(besten[0]):
            raise AchseFehler("Achse im Grundriss ohne Länge")
        return besten


@dataclass
class Achse:
    gradiente: Linie | None = None          # Hoehe der Tunnelachse ueber der Station
    grundriss: Grundriss | None = None
    quelle_hoehe: str = ""
    vermessen: bool = False                 # Hoehe aus vermessenen Ringen: schon die gefahrene Lage (GT47)
    hinweise: list[str] = field(default_factory=list)

    def hoehe(self, s) -> np.ndarray:
        if self.gradiente is None:
            return np.full(np.shape(s), np.nan)
        z = self.gradiente.bei(s)
        # ausserhalb der Gradiente konstant fortsetzen (Anfahr- und Zielbereich), nicht extrapolieren
        s = np.asarray(s, dtype=float)
        z = np.where(s < self.gradiente.station[0], self.gradiente.hoehe[0], z)
        return np.where(s > self.gradiente.station[-1], self.gradiente.hoehe[-1], z)


def grundriss_aus_trasse(trasse: pd.DataFrame | None) -> Grundriss | None:
    if trasse is None or not {"station", "rechtswert", "hochwert"} <= set(trasse.columns):
        return None
    t = trasse[["station", "rechtswert", "hochwert"]].apply(pd.to_numeric, errors="coerce").dropna()
    t = t.sort_values("station").drop_duplicates("station")
    if len(t) < 2:
        return None
    return Grundriss(t["station"].to_numpy(), t["rechtswert"].to_numpy(), t["hochwert"].to_numpy(), "Trasse")


def grundriss_aus_ringen(ringbau: pd.DataFrame | None, ringe: pd.DataFrame) -> tuple[Grundriss | None, list[str]]:
    """Die gefahrene Achse im Grundriss: vermessene Ringmitten an der Station ihres Rings (GT47c). Fuer Bohrungen mit
    Koordinaten, wenn es keine Trasse gibt. Einzelne Ringe weit neben ihren Nachbarn (Messfehler) zaehlen nicht."""
    if ringbau is None or not {"ring", "rechtswert", "hochwert"} <= set(ringbau.columns):
        return None, []
    r = _zahlen(ringbau, ["ring", "rechtswert", "hochwert"]).dropna().drop_duplicates("ring")
    t = r.merge(_zahlen(ringe, ["ring", "station_ring"]).dropna(), on="ring").sort_values("station_ring")
    t = t.drop_duplicates("station_ring")
    if len(t) < 2:
        return None, []
    hinweise = []
    m = t[["rechtswert", "hochwert"]].rolling(11, center=True, min_periods=3).median()
    ab = np.hypot(t["rechtswert"] - m["rechtswert"], t["hochwert"] - m["hochwert"])
    schritt = float(np.median(np.diff(t["station_ring"])))
    falsch = (ab > 20 * schritt).fillna(False)
    if falsch.any():
        hinweise.append(f"{int(falsch.sum())} Ringe mit Koordinaten weit neben ihren Nachbarn nicht verwendet: "
                        f"{[int(x) for x in t.loc[falsch, 'ring'].head(5)]}")
        t = t[~falsch]
    return Grundriss(t["station_ring"].to_numpy(), t["rechtswert"].to_numpy(), t["hochwert"].to_numpy(),
                     "vermessene Ringmitten", gefahren=True, luecke=5 * schritt), hinweise


def _zahlen(df: pd.DataFrame, spalten: list[str]) -> pd.DataFrame:
    return df[spalten].apply(pd.to_numeric, errors="coerce")


def ringe_aus_koordinaten(ringbau: pd.DataFrame, projekt: Projekt, grundriss: Grundriss | None
                          ) -> tuple[pd.DataFrame, str] | None:
    """Station der Ringe aus vermessenen Ringmitten: auf die Trasse projiziert oder entlang der Ringe abgewickelt."""
    if not {"ring", "rechtswert", "hochwert"} <= set(ringbau.columns):
        return None
    spalten = ["ring", "rechtswert", "hochwert"] + (["hoehe"] if "hoehe" in ringbau.columns else [])
    r = _zahlen(ringbau, spalten).dropna(subset=["ring", "rechtswert", "hochwert"]).sort_values("ring")
    r = r.drop_duplicates("ring")
    if len(r) < 2:
        return None
    if grundriss is not None:
        st = [grundriss.projizieren(x, y) for x, y in zip(r["rechtswert"], r["hochwert"])]
        r["station"] = [s for s, _ in st]
        r["versatz"] = [v for _, v in st]
        return r, "Ringkoordinaten auf die Trasse projiziert"
    schritte = np.hypot(np.diff(r["rechtswert"].to_numpy()), np.diff(r["hochwert"].to_numpy()))
    start = projekt.wert("vortrieb_station_start")
    hinweis = "Ringkoordinaten entlang der Ringmitten abgewickelt"
    if start is None:
        start = 0.0
        hinweis += " (ohne Startstation im Projekt: der erste Ring liegt bei Station 0)"
    r["station"] = float(start) + projekt.richtung * np.concatenate([[0.0], np.cumsum(schritte)])
    return r, hinweis


def _laufender_median(x: np.ndarray, halb: int = 20, rand: int = 5) -> np.ndarray:
    """Median ueber ±halb Nachbarn; zum Rand hin ein symmetrisch kleineres Fenster (mindestens rand auf einer Seite),
    damit ein Wechsel kurz vor dem Ende den Rand nicht verzieht."""
    n = len(x)
    out = np.empty(n)
    for i in range(n):
        w = min(halb, max(rand, min(i, n - 1 - i)))
        out[i] = np.median(x[max(0, i - w):i + w + 1])
    return out


def folge(ring, wert) -> np.ndarray:
    """Die Folge, die die Werte (Station oder Beginn je Ring) von Ring zu Ring bilden, ohne Ausreisser. Der Abstand der
    Ringe kommt aus den Daten: laufender Median der Schritte je Ring, damit ein Wechsel der Ringbreite kein Ausreisser
    ist (GT49)."""
    ring, wert = np.asarray(ring, dtype=float), np.asarray(wert, dtype=float)
    dr = np.diff(ring)
    schritt = _laufender_median(np.diff(wert) / dr)
    bahn = np.r_[0.0, np.cumsum(schritt * dr)]
    return bahn + _laufender_median(wert - bahn)


def station_aus_folge(ring, station, richtung: int, breite: float | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Station der Ringe, gegen die Folge der Ringe geprueft (GT47c): (Station, ersetzt ja/nein).

    Der Logger haelt im Stillstand oft einen alten Tunnelmeter fest; einzelne Ringe liegen dann viele Meter neben
    ihren Nachbarn. Die Folge der Nachbarn (`folge`) gibt die Lage, an die ein Ring gehoert. Mehr als zwei Ringbreiten
    daneben gilt diese Lage."""
    ring, station = np.asarray(ring, dtype=float), np.asarray(station, dtype=float)
    ersetzt = np.zeros(len(ring), dtype=bool)
    if len(ring) < 15:                                       # zu kurz fuer eine Folge
        return station, ersetzt
    if not breite:
        breite = float(np.median(np.abs(np.diff(station)) / np.maximum(np.diff(ring), 1)))
    soll = folge(ring, station)
    ersetzt = np.abs(station - soll) > 2 * breite
    return np.where(ersetzt, soll, station), ersetzt


def ringlage(projekt: Projekt, ringbau: pd.DataFrame | None, tbm: pd.DataFrame | None,
             grundriss: Grundriss | None) -> tuple[pd.DataFrame, str, list[str]]:
    """Je Ring die Station seiner Mitte (`station_ring`) und, wenn vermessen, seine Hoehe; mit der Quelle."""
    hinweise: list[str] = []
    if ringbau is not None and {"ring", "station"} <= set(ringbau.columns):
        r = _zahlen(ringbau, ["ring", "station"] + (["hoehe"] if "hoehe" in ringbau.columns else []))
        r = r.dropna(subset=["ring", "station"]).drop_duplicates("ring").sort_values("ring")
        if len(r):
            return r.rename(columns={"station": "station_ring"}), "Ringtabelle (Station je Ring)", hinweise
    if ringbau is not None:
        aus = ringe_aus_koordinaten(ringbau, projekt, grundriss)
        if aus is not None:
            r, quelle = aus
            return r.rename(columns={"station": "station_ring"}), quelle, hinweise
    if tbm is not None and {"ring", "station"} <= set(tbm.columns):
        t = _zahlen(tbm, ["ring", "station"]).dropna()
        if len(t):
            g = t.groupby("ring")["station"]
            r = pd.DataFrame({"ring": g.median().index, "station_logger": g.median().to_numpy()})
            versatz = float(projekt.wert("abstand_schneidrad_station", 0.0))
            ab = float(projekt.wert("abstand_schneidrad_ringbau", 0.0))
            # Logger-Station → Schneidrad → Ring (der Ring liegt um den Abstand Schneidrad–Ringbau zurueck)
            r["station_ring"] = r["station_logger"] + projekt.richtung * (versatz - ab)
            alt = r["station_ring"].to_numpy()
            r["station_ring"], ersetzt = station_aus_folge(r["ring"], alt, projekt.richtung, projekt.wert("ringbreite"))
            if ersetzt.any():
                weit = float(np.max(np.abs(alt - r["station_ring"].to_numpy())))
                hinweise.append(f"{int(ersetzt.sum())} Ringe mit einer Station der TBM-Daten neben der Folge der Ringe (bis "
                                f"{weit:.0f} m): Station aus den Nachbarringen, z. B. Ring "
                                f"{', '.join(str(int(x)) for x in r.loc[ersetzt, 'ring'].head(5))}")
            if not versatz and not ab:
                hinweise.append("Bezug der Station unbekannt: Station der TBM-Daten als Lage des Rings genommen")
            return r[["ring", "station_ring"]], "TBM-Daten (Station je Ring)", hinweise
    n, b = projekt.wert("ring_anzahl"), projekt.wert("ringbreite")
    s0 = projekt.wert("vortrieb_station_start")
    if n and b and s0 is not None:
        erster = int(projekt.wert("ring_erster", 1))
        ringe = np.arange(erster, erster + int(n))
        ab = float(projekt.wert("abstand_schneidrad_ringbau", 0.0))
        # Beim Anfahren steht das Schneidrad an der Startstation; der erste Ring liegt um den Abstand dahinter.
        mitte = float(s0) + projekt.richtung * ((ringe - erster + 0.5) * float(b) - ab)
        return pd.DataFrame({"ring": ringe, "station_ring": mitte}), "Projekt (Startstation + Ringnummer × Ringbreite)", hinweise
    raise AchseFehler("Lage der Ringe unbekannt: Ringtabelle mit Station oder Koordinaten, TBM-Daten mit Ring und "
                      "Station, oder im Projekt Startstation, Ringbreite und Ringanzahl angeben")


def achse_bauen(projekt: Projekt, laengsschnitt: Laengsschnitt | None, trasse: pd.DataFrame | None,
                ringe: pd.DataFrame | None, ringquelle: str = "") -> Achse:
    """Gradiente aus den vermessenen Ringen, sonst dem Laengsschnitt, sonst der Trasse."""
    a = Achse(grundriss=grundriss_aus_trasse(trasse))
    if ringe is not None and "hoehe" in ringe.columns and ringe["hoehe"].notna().sum() >= 2:
        r = ringe.dropna(subset=["hoehe"])
        a.gradiente = Linie.aus(r["station_ring"], r["hoehe"])
        a.quelle_hoehe = f"vermessene Ringe ({ringquelle})"
        a.vermessen = True
        return a
    if laengsschnitt is not None:
        a_, b_ = laengsschnitt.bereich
        s = np.linspace(a_, b_, 801)
        z = laengsschnitt.tunnel_mitte(s, projekt.radius)
        if np.isfinite(z).sum() >= 2:
            a.gradiente = Linie.aus(s, z)
            a.quelle_hoehe = "Längsschnitt"
            return a
    if trasse is not None and {"station", "hoehe"} <= set(trasse.columns):
        t = _zahlen(trasse, ["station", "hoehe"]).dropna()
        if len(t) >= 2:
            a.gradiente = Linie.aus(t["station"], t["hoehe"])
            a.quelle_hoehe = "Trasse (Höhe der Gradiente)"
            return a
    a.hinweise.append("keine Höhe der Tunnelachse: Längsschnitt mit Tunnel, Trasse mit Höhe oder vermessene Ringe")
    return a
