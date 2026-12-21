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

    def projizieren(self, x: float, y: float) -> tuple[float, float]:
        """(Station, Versatz) eines Punkts; Versatz rechts in Richtung steigender Station positiv."""
        p = np.array([x, y], dtype=float)
        besten = (np.inf, 0.0, 0.0)
        for i in range(len(self.station) - 1):
            a = np.array([self.x[i], self.y[i]])
            b = np.array([self.x[i + 1], self.y[i + 1]])
            d = b - a
            laenge2 = float(d @ d)
            if laenge2 == 0:
                continue
            t = min(1.0, max(0.0, float((p - a) @ d) / laenge2))
            q = a + t * d
            abstand = float(np.hypot(*(p - q)))
            if abstand < besten[0]:
                links = d[0] * (p - a)[1] - d[1] * (p - a)[0]           # > 0: links der Richtung
                s = self.station[i] + t * (self.station[i + 1] - self.station[i])
                besten = (abstand, float(s), -abstand if links > 0 else abstand)
        if not np.isfinite(besten[0]):
            raise AchseFehler("Achse im Grundriss ohne Länge")
        return besten[1], besten[2]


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
