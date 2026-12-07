"""Sondierungen (docs/07 §5, GT22): Druck- und Rammsondierungen als Messwerte an der Ortsbrust.

Eine Sondierung hat keine Schichten: sie gibt keine Bezugseinheit und kein Bohrungsfenster. Ihre Lage (Station,
Versatz) und Ansatzhoehe kommen aus dem Thema Bohrungen unter derselben Kennung (Tabelle oder Lageplan), ihre Werte je
Tiefe aus dem Thema Sondierungen. Ausgewertet wird der Abschnitt der Ortsbrust: die Tiefen zwischen
GOK − (Achse + r) und GOK − (Achse − r). Je Groesse Median, IQR und Anzahl der Werte darin, die Abdeckung (Anteil der
Hoehe der Ortsbrust, den die Sondierung erreicht) und was fehlt. Im Ring und im Bohrungsfenster stehen sie als
Kontext, nie als Referenz: ein Messwert wird nicht zu einer Schicht umgedeutet.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

GROESSEN = ("spitzenwiderstand", "mantelreibung", "reibungsverhaeltnis", "schlagzahl_n10")
KURZ = {"spitzenwiderstand": "q_c", "mantelreibung": "f_s", "reibungsverhaeltnis": "R_f", "schlagzahl_n10": "N10"}
EINHEIT = {"spitzenwiderstand": "MPa", "mantelreibung": "MPa", "reibungsverhaeltnis": "%", "schlagzahl_n10": "1/10 cm"}
ART_TEXT = {"drucksondierung": "CPT", "rammsondierung": "DPH"}


@dataclass
class Sondierung:
    id: str
    art: str | None                                   # aufschlussart (drucksondierung, rammsondierung) oder None
    tiefe: np.ndarray
    werte: dict[str, np.ndarray]                      # Groesse -> Werte je Tiefe (nan, wo keiner)
    station: float | None = None
    station_unsicher: float | None = None
    versatz: float | None = None
    gok: float | None = None
    quelle_station: str = ""
    achse_hoehe: float | None = None
    ortsbrust_von: float | None = None                # Tiefe der Firste (m unter GOK)
    ortsbrust_bis: float | None = None                # Tiefe der Sohle
    abdeckung: float | None = None                    # Anteil der Hoehe der Ortsbrust mit Werten (0–1)
    ortsbrust: dict[str, tuple[float, float, int]] = field(default_factory=dict)   # Groesse -> (Median, IQR, n)
    hinweise: list[str] = field(default_factory=list)

    @property
    def endteufe(self) -> float:
        return float(self.tiefe.max()) if len(self.tiefe) else 0.0

    @property
    def art_text(self) -> str:
        if self.art in ART_TEXT:
            return ART_TEXT[self.art]
        return "CPT" if np.isfinite(self.werte["spitzenwiderstand"]).any() else "DPH" if np.isfinite(
            self.werte["schlagzahl_n10"]).any() else "Sondierung"

    def kurven(self) -> list[tuple[str, list[float], list[float], str]]:
        """(Kurzname, Tiefen, Werte, Einheit) je gemessener Groesse."""
        out = []
        for g in GROESSEN:
            m = np.isfinite(self.werte[g])
            if m.any():
                out.append((KURZ[g], self.tiefe[m].tolist(), self.werte[g][m].tolist(), EINHEIT[g]))
        return out

    def zeile(self) -> dict:
        def r3(v):
            return None if v is None else round(float(v), 3)
        z = {"bohrung_id": self.id, "art": self.art_text, "station": r3(self.station),
             "station_unsicher": self.station_unsicher, "versatz": r3(self.versatz), "gok_hoehe": self.gok,
             "endteufe": round(self.endteufe, 2), "werte_n": int(len(self.tiefe)), "achse_hoehe": self.achse_hoehe,
             "ortsbrust_von": self.ortsbrust_von, "ortsbrust_bis": self.ortsbrust_bis,
             "abdeckung_prozent": None if self.abdeckung is None else round(100 * self.abdeckung, 1)}
        for g in GROESSEN:
            med, iqr, n = self.ortsbrust.get(g, (math.nan, math.nan, 0))
            z[f"{KURZ[g]}_median"], z[f"{KURZ[g]}_iqr"], z[f"{KURZ[g]}_n"] = med, iqr, n
        z["hinweise"] = "; ".join(self.hinweise)
        return z


def _zahl(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def lesen(df: pd.DataFrame | None, bohrungen: list) -> list[Sondierung]:
    """Sondierungen aus dem Thema sondierungen, mit Lage und Ansatzhoehe der Bohrung gleicher Kennung."""
    if df is None or not len(df) or "bohrung_id" not in df.columns or "tiefe" not in df.columns:
        return []
    nach_id = {b.id: b for b in bohrungen}
    out = []
    df = df[df["bohrung_id"].notna()].copy()
    df["bohrung_id"] = df["bohrung_id"].astype(str).str.strip()
    for sid, g in df.groupby("bohrung_id", sort=True):
        hinweise = []
        if "_quelle" in g.columns:                        # eine Sondierung aus zwei Eingaben: die erste gilt
            quellen = list(dict.fromkeys(g["_quelle"].astype("string").fillna("")))
            if len(quellen) > 1:
                hinweise.append(f"Werte auch aus {', '.join(quellen[1:])}: nicht verwendet (es gilt {quellen[0]})")
                g = g[g["_quelle"].astype("string").fillna("") == quellen[0]]
        g = g[pd.to_numeric(g["tiefe"], errors="coerce").notna()].copy()
        g["tiefe"] = pd.to_numeric(g["tiefe"])
        g = g.sort_values("tiefe")
        werte = {k: pd.to_numeric(g[k], errors="coerce").to_numpy(dtype=float) if k in g.columns
                 else np.full(len(g), np.nan) for k in GROESSEN}
        art = None
        if "aufschlussart" in g.columns and g["aufschlussart"].notna().any():
            art = str(g["aufschlussart"].dropna().iloc[0])
        s = Sondierung(sid, art, g["tiefe"].to_numpy(dtype=float), werte)
        s.hinweise.extend(hinweise)
        b = nach_id.get(sid)
        if b is None:
            s.hinweise.append("nicht im Thema Bohrungen: ohne Lage und Ansatzhöhe")
        else:
            s.station, s.station_unsicher, s.versatz, s.gok = b.station, b.station_unsicher, b.versatz, b.gok
            s.quelle_station = b.quelle_station
            if b.schichten:
                s.hinweise.append("hat auch Schichten (Bohrung mit Sondierung)")
        if not any(np.isfinite(v).any() for v in werte.values()):
            s.hinweise.append("keine Messwerte")
        out.append(s)
    return out


def ortsbrust(sond: list[Sondierung], achse, radius: float) -> None:
    """Werte im Abschnitt der Ortsbrust je Sondierung (siehe Modulbeschreibung)."""
    for s in sond:
        if s.station is None:
            s.hinweise.append("ohne Station (Lageplan oder Tabelle der Bohrungen fehlt)")
            continue
        z = float(achse.hoehe([s.station])[0])
        if not math.isfinite(z):
            s.hinweise.append("keine Achshöhe an der Station der Sondierung")
            continue
        s.achse_hoehe = round(z, 3)
        if s.gok is None:
            s.hinweise.append("ohne Ansatzhöhe: Tiefe der Ortsbrust unbekannt")
            continue
        oben, unten = s.gok - (z + radius), s.gok - (z - radius)
        s.ortsbrust_von, s.ortsbrust_bis = round(max(oben, 0.0), 2), round(unten, 2)
        erreicht = min(s.endteufe, unten) - max(oben, 0.0)
        s.abdeckung = max(0.0, min(1.0, erreicht / max(unten - max(oben, 0.0), 1e-9)))
        if s.endteufe < oben:
            s.hinweise.append(f"endet über der Firste (Endteufe {s.endteufe:.1f} m, Firste in {oben:.1f} m)")
        elif s.endteufe < unten:
            s.hinweise.append(f"endet in der Ortsbrust: {100 * s.abdeckung:.0f} % ihrer Höhe erfasst")
        m = (s.tiefe >= oben) & (s.tiefe <= unten)
        for g in GROESSEN:
            v = s.werte[g][m]
            v = v[np.isfinite(v)]
            if len(v):
                q1, q3 = np.percentile(v, [25, 75])
                s.ortsbrust[g] = (round(float(np.median(v)), 3), round(float(q3 - q1), 3), int(len(v)))


def im_bereich(sond: list[Sondierung], station: float, halbbreite: float, max_versatz: float) -> list[Sondierung]:
    """Sondierungen, deren Station hoechstens `halbbreite` entfernt ist und deren Versatz die Grenze nicht
    ueberschreitet (ein unbekannter Versatz zaehlt mit, wie bei den Bohrungen)."""
    return [s for s in sond if s.station is not None and abs(s.station - station) <= halbbreite + 1e-9
            and (s.versatz is None or abs(s.versatz) <= max_versatz)]


def tabelle(sond: list[Sondierung]) -> pd.DataFrame:
    spalten = list(Sondierung("", None, np.array([]), {g: np.array([]) for g in GROESSEN}).zeile())
    return pd.DataFrame([s.zeile() for s in sond], columns=spalten)
