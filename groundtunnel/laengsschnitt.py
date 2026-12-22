"""Laengsschnitt: Gelaende, Tunnel, Grundwasser und Schichten entlang der Station (docs/06 §2).

Die Schichten sind ein Schichtenkuchen: von oben nach unten je Schicht ihre Unterkante als Linie ueber der Station.
Wo eine Unterkante fehlt (die Schicht keilt aus), liegt sie auf der Unterkante der Schicht darueber; keine Unterkante
liegt ueber der vorigen. Daraus folgen an jeder Station die Schichten mit Ober- und Unterkante und die Anteile jeder
Schicht an der kreisfoermigen Ortsbrust (Flaechengewichtung, F06 der Bachelorarbeit).

Klasse: der Laengsschnitt ist eine Prognose (vor dem Vortrieb ausgesagt); aus Bohrungen interpoliert ist er eine
Interpretation (docs/03 §1).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

LINIEN = ("gelaende", "achse", "firste", "sohle", "grundwasser")
SPALTE = {"gelaende": "gelaende_hoehe", "achse": "achse_hoehe", "firste": "firste_hoehe", "sohle": "sohle_hoehe",
          "grundwasser": "grundwasser_hoehe"}
UNTERHALB = "unterhalb der Erkundung"


class LaengsschnittFehler(ValueError):
    pass


@dataclass
class Linie:
    """Hoehe ueber der Station; ausserhalb ihres Bereichs nicht definiert (NaN)."""
    station: np.ndarray
    hoehe: np.ndarray

    @classmethod
    def aus(cls, station, hoehe) -> "Linie | None":
        s = np.asarray(station, dtype=float)
        z = np.asarray(hoehe, dtype=float)
        ok = np.isfinite(s) & np.isfinite(z)
        s, z = s[ok], z[ok]
        if len(s) == 0:
            return None
        reihenfolge = np.argsort(s, kind="stable")
        s, z = s[reihenfolge], z[reihenfolge]
        s, idx = np.unique(s, return_index=True)          # doppelte Stationen: der erste Wert gilt
        return cls(s, z[idx])

    def bei(self, s) -> np.ndarray:
        s = np.asarray(s, dtype=float)
        if len(self.station) == 1:
            return np.where(np.isclose(s, self.station[0]), self.hoehe[0], np.nan)
        z = np.interp(s, self.station, self.hoehe)
        return np.where((s < self.station[0] - 1e-9) | (s > self.station[-1] + 1e-9), np.nan, z)

    @property
    def bereich(self) -> tuple[float, float]:
        return float(self.station[0]), float(self.station[-1])

    def als_liste(self) -> list[list[float]]:
        return [[round(float(a), 3), round(float(b), 3)] for a, b in zip(self.station, self.hoehe)]


@dataclass
class Schicht:
    name: str
    basis: Linie | None          # None: die unterste Schicht ohne Unterkante (bis zur Modellunterkante)


@dataclass
class Laengsschnitt:
    linien: dict[str, Linie] = field(default_factory=dict)
    schichten: list[Schicht] = field(default_factory=list)
    klasse: str = "prognose"
    quelle: dict = field(default_factory=dict)
    hinweise: list[str] = field(default_factory=list)

    @property
    def bereich(self) -> tuple[float, float]:
        alle = [l.bereich for l in self.linien.values()] + [s.basis.bereich for s in self.schichten if s.basis]
        if not alle:
            raise LaengsschnittFehler("Längsschnitt ohne Linien")
        return min(a for a, _ in alle), max(b for _, b in alle)

    @property
    def namen(self) -> list[str]:
        return [s.name for s in self.schichten]

    def tunnel_mitte(self, s, radius: float | None) -> np.ndarray:
        """Hoehe der Tunnelachse: Achse, sonst Mitte aus Firste und Sohle, sonst Firste − r oder Sohle + r."""
        s = np.asarray(s, dtype=float)
        z = np.full(s.shape, np.nan)
        if "achse" in self.linien:
            z = self.linien["achse"].bei(s)
        if "firste" in self.linien and "sohle" in self.linien:
            z = np.where(np.isfinite(z), z, (self.linien["firste"].bei(s) + self.linien["sohle"].bei(s)) / 2)
        if radius:
            if "firste" in self.linien:
                z = np.where(np.isfinite(z), z, self.linien["firste"].bei(s) - radius)
            if "sohle" in self.linien:
                z = np.where(np.isfinite(z), z, self.linien["sohle"].bei(s) + radius)
        return z

    def oberkante(self, s) -> np.ndarray:
        """Oberkante des Modells: das Gelaende; ohne Gelaende 5 m ueber der hoechsten Unterkante (markiert)."""
        s = np.asarray(s, dtype=float)
        if "gelaende" in self.linien:
            z = self.linien["gelaende"].bei(s)
            if np.all(np.isfinite(z)):
                return z
        basen = [sch.basis.bei(s) for sch in self.schichten if sch.basis]
        hoch = np.nanmax(np.vstack(basen), axis=0) + 5.0 if basen else np.full(s.shape, np.nan)
        if "gelaende" in self.linien:
            z = self.linien["gelaende"].bei(s)
            return np.where(np.isfinite(z), z, hoch)
        return hoch

    def kuchen(self, s, unterkante: float) -> list[tuple[str, np.ndarray, np.ndarray]]:
        """Je Schicht (Name, Oberkante, Unterkante) an den Stationen s; Dicke ≥ 0, oben nach unten."""
        s = np.asarray(s, dtype=float)
        oben = self.oberkante(s)
        out = []
        for sch in self.schichten:
            if sch.basis is None:
                unten = np.full(s.shape, unterkante)
            else:
                unten = sch.basis.bei(s)
                unten = np.where(np.isfinite(unten), unten, oben)          # auskeilen: Unterkante = Oberkante
            unten = np.minimum(np.maximum(unten, unterkante), oben)
            out.append((sch.name, oben.copy(), unten))
            oben = unten
        if self.schichten and self.schichten[-1].basis is not None and np.any(oben > unterkante + 1e-6):
            out.append((UNTERHALB, oben.copy(), np.full(s.shape, unterkante)))
        return out

    def unterkante_vorschlag(self, radius: float | None, achse_hoehe: float | None = None) -> float:
        """Modellunterkante: eine Tunnelhoehe (oder 5 m) unter der tiefsten Sohle und der tiefsten Unterkante.
        achse_hoehe: tiefste Achshoehe, wenn der Schnitt den Tunnel nicht selbst kennt (aus Bohrungen gebaut; bei nur
        einer Schicht gibt es auch keine Unterkante)."""
        a, b = self.bereich
        s = np.linspace(a, b, 400)
        werte = [sch.basis.hoehe for sch in self.schichten if sch.basis]
        mitte = self.tunnel_mitte(s, radius)
        if radius and np.any(np.isfinite(mitte)):
            werte.append(mitte[np.isfinite(mitte)] - radius)
        if achse_hoehe is not None and np.isfinite(achse_hoehe):
            werte.append(np.array([achse_hoehe - (radius or 0.0)]))
        if not werte:
            raise LaengsschnittFehler("weder Schichten noch Tunnel im Längsschnitt")
        return float(np.nanmin(np.concatenate([np.ravel(w) for w in werte]))) - max(2 * radius if radius else 0, 5.0)

    def ortsbrust(self, s: float, mitte: float, radius: float, unterkante: float) -> dict[str, float]:
        """Flaechenanteile der Schichten an der Ortsbrust (Kreis mit Radius r um die Achshoehe) an der Station s."""
        anteile = {}
        for name, oben, unten in self.kuchen([s], unterkante):
            a = kreisanteil(float(unten[0]) - mitte, float(oben[0]) - mitte, radius)
            if a > 1e-9:
                anteile[name] = anteile.get(name, 0.0) + a
        ober = float(self.oberkante([s])[0])
        if np.isfinite(ober) and ober < mitte + radius:
            anteile["über Gelände"] = kreisanteil(ober - mitte, radius, radius)
        return anteile


def _unten(h: float, r: float) -> float:
    """Flaeche des Kreises (Radius r, Mitte 0) unterhalb der Hoehe h."""
    h = max(-r, min(r, h))
    return r * r * math.acos(-h / r) + h * math.sqrt(max(r * r - h * h, 0.0))


def kreisanteil(von: float, bis: float, r: float) -> float:
    """Anteil der Kreisflaeche zwischen den Hoehen von und bis (relativ zur Mitte)."""
    if bis <= von:
        return 0.0
    return (_unten(bis, r) - _unten(von, r)) / (math.pi * r * r)


def vorherrschend(anteile: dict[str, float], schwelle: float) -> str:
    """Die Schicht mit mindestens `schwelle` (0–1) der Ortsbrust, sonst 'gemischt'."""
    if not anteile:
        return ""
    name, a = max(anteile.items(), key=lambda kv: kv[1])
    return name if a >= schwelle - 1e-9 else "gemischt"


def _instanz(spalte: str) -> str | None:
    return spalte[spalte.index("[") + 1:-1] if "[" in spalte and spalte.endswith("]") else None


def aus_tabelle(df: pd.DataFrame, quelle: dict | None = None) -> Laengsschnitt:
    """Aus der uebernommenen Tabelle des Themas laengsschnitt (Spalten wie in normalisieren.py)."""
    if "station" not in df.columns:
        raise LaengsschnittFehler("Längsschnitt ohne Station")
    ls = Laengsschnitt(quelle=dict(quelle or {}))
    s = pd.to_numeric(df["station"], errors="coerce").to_numpy(dtype=float)
    for rolle, spalte in SPALTE.items():
        if spalte in df.columns:
            linie = Linie.aus(s, pd.to_numeric(df[spalte], errors="coerce").to_numpy(dtype=float))
            if linie is not None:
                ls.linien[rolle] = linie
    basen = []
    for n, spalte in enumerate(c for c in df.columns if c == "schichtbasis" or c.startswith("schichtbasis[")):
        linie = Linie.aus(s, pd.to_numeric(df[spalte], errors="coerce").to_numpy(dtype=float))
        if linie is not None:
            basen.append((_instanz(spalte) or f"Schicht {n + 1}", linie))
    ls.schichten = ordnen(basen)
    if not ls.schichten and not any(r in ls.linien for r in ("achse", "firste", "sohle")):
        raise LaengsschnittFehler("Längsschnitt ohne Schichten und ohne Tunnel")
    return ls


def ordnen(basen: list[tuple[str, Linie]]) -> list[Schicht]:
    """Schichten von oben nach unten nach der mittleren Hoehe ihrer Unterkante; gleiche Namen werden vereinigt."""
    nach_name: dict[str, list[Linie]] = {}
    for name, linie in basen:
        nach_name.setdefault(name, []).append(linie)
    schichten = []
    for name, linien in nach_name.items():
        s = np.concatenate([l.station for l in linien])
        z = np.concatenate([l.hoehe for l in linien])
        schichten.append(Schicht(name, Linie.aus(s, z)))
    return sorted(schichten, key=lambda sch: -float(np.mean(sch.basis.hoehe)))


def als_tabelle(ls: Laengsschnitt, stationen: np.ndarray | None = None) -> pd.DataFrame:
    """Gegenstueck zu aus_tabelle: eine Zeile je Station (fuer das PDF und die Anzeige)."""
    if stationen is None:
        teile = [l.station for l in ls.linien.values()] + [s.basis.station for s in ls.schichten if s.basis]
        stationen = np.unique(np.round(np.concatenate(teile), 3))
    daten = {"station": stationen}
    for rolle, linie in ls.linien.items():
        daten[SPALTE[rolle]] = linie.bei(stationen)
    for sch in ls.schichten:
        if sch.basis is not None:
            daten[f"schichtbasis[{sch.name}]"] = sch.basis.bei(stationen)
    return pd.DataFrame(daten)
