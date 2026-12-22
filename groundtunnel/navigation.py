"""Lage des gefahrenen Tunnels: Abweichung von der Sollachse je Ring (Navigation oder Vermessung, docs/06 §3.4).

Die Ortsbrust einer Bohrung und ihr Versatz werden sonst an der Sollachse gemessen (Laengsschnitt, Trasse). Wo die
Maschine anders lag, liegt auch die Ortsbrust anders. Der Parameter ``navigation`` (ja/nein) schaltet die Korrektur.

Quellen, in dieser Reihenfolge (die erste mit Werten gilt):
1. Ringbau mit ``lageabweichung_horizontal`` / ``lageabweichung_vertikal`` (mm, je Ring, Vermessung oder Navigation);
2. TBM-Daten mit denselben Groessen (mm je Datensatz), als Median je Ring im Vortrieb;
3. vermessene Ringmitten (Rechts-, Hochwert), auf die Trasse projiziert: nur die seitliche Abweichung.

Vorzeichen: horizontal positiv rechts in Vortriebsrichtung, vertikal positiv nach oben; ein anderes Vorzeichen der
Quelle geben die Parameter ``navigation_vorzeichen_h`` / ``navigation_vorzeichen_v`` (−1) an. Die Abweichung gilt an
der Station des Schneidrads, wenn sie aus den TBM-Daten kommt, sonst an der Station des Rings.

Angewandt wird sie so:
- Hoehe der Achse = Sollhoehe + vertikale Abweichung, ausser die Hoehe ist schon vermessen (Ringhoehen);
- Versatz einer Bohrung oder Sondierung = Versatz zur Sollachse − seitliche Abweichung an ihrer Station (der Versatz
  ist rechts in Richtung steigender Station positiv, die Abweichung rechts in Vortriebsrichtung: bei fallender
  Station kehrt sich das Vorzeichen um). Der Versatz zur Sollachse bleibt als ``versatz_sollachse`` erhalten;
- ausserhalb der gefahrenen Strecke ist keine Abweichung bekannt, dort gilt die Sollachse.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

H, V = "lageabweichung_horizontal", "lageabweichung_vertikal"


@dataclass
class Navigation:
    station: np.ndarray                      # Station, an der die Abweichung gilt
    seitlich: np.ndarray                     # m, im Bezug des Versatzes (rechts in Richtung steigender Station)
    vertikal: np.ndarray                     # m, nach oben (NaN, wenn die Quelle keine hat)
    quelle: str
    je_ring: pd.DataFrame                    # ring, lageabweichung_horizontal, lageabweichung_vertikal (mm, Quelle)
    hinweise: list[str] = field(default_factory=list)

    def __post_init__(self):
        i = np.argsort(self.station, kind="stable")      # np.interp braucht steigende Stationen (Vortrieb fallend)
        self.station, self.seitlich, self.vertikal = self.station[i], self.seitlich[i], self.vertikal[i]

    def _bei(self, werte: np.ndarray, s) -> np.ndarray:
        s = np.asarray(s, dtype=float)
        ok = np.isfinite(werte)
        if ok.sum() == 0:
            return np.full(np.shape(s), np.nan)
        st, w = self.station[ok], werte[ok]
        z = np.interp(s, st, w)
        # ausserhalb der gefahrenen Strecke keine Abweichung bekannt
        return np.where((s < st[0] - 1e-9) | (s > st[-1] + 1e-9), np.nan, z)

    def seitlich_bei(self, s) -> np.ndarray:
        return self._bei(self.seitlich, s)

    def vertikal_bei(self, s) -> np.ndarray:
        return self._bei(self.vertikal, s)


def _mm(df: pd.DataFrame, spalte: str) -> np.ndarray:
    if spalte not in df.columns:
        return np.full(len(df), np.nan)
    return pd.to_numeric(df[spalte], errors="coerce").to_numpy(float)


def bestimmen(ringe: pd.DataFrame, ringbau: pd.DataFrame | None, richtung: int, *, vorzeichen_h: float = 1.0,
              vorzeichen_v: float = 1.0) -> Navigation | None:
    """Abweichung je Ring aus der ersten Quelle mit Werten; None, wenn keine Quelle eine hat.

    ringe: die Lage der Ringe (ring, station_ring, station_schneidrad; nach den TBM-Daten auch
    lageabweichung_*_median; aus Ringkoordinaten auch versatz)."""
    hinweise: list[str] = []
    r = ringe[["ring", "station_ring", "station_schneidrad"]].copy()
    if ringbau is not None and ({H, V} & set(ringbau.columns)) and "ring" in ringbau.columns:
        rb = ringbau[["ring"] + [c for c in (H, V) if c in ringbau.columns]].copy()
        rb["ring"] = pd.to_numeric(rb["ring"], errors="coerce")
        rb = rb.dropna(subset=["ring"]).groupby("ring", as_index=False).median(numeric_only=True)
        rb["ring"] = rb["ring"].astype(int)
        t = r.merge(rb, on="ring", how="inner")
        if np.isfinite(_mm(t, H)).any() or np.isfinite(_mm(t, V)).any():
            return _bauen(t, "station_ring", _mm(t, H), _mm(t, V), richtung, vorzeichen_h, vorzeichen_v,
                          "Ringbau (Lageabweichung je Ring)", hinweise)
    hm, vm = f"{H}_median", f"{V}_median"
    if {hm, vm} & set(ringe.columns):
        t = ringe[["ring", "station_ring", "station_schneidrad"] + [c for c in (hm, vm) if c in ringe.columns]]
        if np.isfinite(_mm(t, hm)).any() or np.isfinite(_mm(t, vm)).any():
            return _bauen(t, "station_schneidrad", _mm(t, hm), _mm(t, vm), richtung, vorzeichen_h, vorzeichen_v,
                          "TBM-Daten (Median der Lageabweichung je Ring im Vortrieb)", hinweise)
    if "versatz" in ringe.columns and pd.to_numeric(ringe["versatz"], errors="coerce").notna().sum() >= 2:
        t = ringe[["ring", "station_ring", "station_schneidrad", "versatz"]].copy()
        seitlich = pd.to_numeric(t["versatz"], errors="coerce").to_numpy(float)
        # schon im Bezug des Versatzes; fuer die Tabelle in mm rechts in Vortriebsrichtung
        je = pd.DataFrame({"ring": t["ring"].astype(int), H: np.round(1000 * seitlich * richtung, 1),
                           V: np.nan})
        return Navigation(t["station_ring"].to_numpy(float), seitlich, np.full(len(t), np.nan),
                          "vermessene Ringmitten (auf die Trasse projiziert, nur seitlich)", je, hinweise)
    return None


def _bauen(t, bezug, h_mm, v_mm, richtung, vh, vv, quelle, hinweise) -> Navigation:
    h = vh * h_mm / 1000.0                          # m, rechts in Vortriebsrichtung
    v = vv * v_mm / 1000.0
    seitlich = richtung * h                         # Bezug des Versatzes: rechts in Richtung steigender Station
    gross = np.nanmax(np.abs(np.concatenate([h, v]))) if np.isfinite(np.concatenate([h, v])).any() else 0.0
    if gross > 2.0:
        hinweise.append(f"Lageabweichung bis {gross:.2f} m: Einheit prüfen (erwartet mm)")
    je = pd.DataFrame({"ring": t["ring"].astype(int).to_numpy(), H: np.round(1000 * h, 1), V: np.round(1000 * v, 1)})
    return Navigation(t[bezug].to_numpy(float), seitlich, v, quelle, je, hinweise)


def auf_objekte(nav: Navigation, objekte) -> int:
    """Versatz der Bohrungen oder Sondierungen an der gefahrenen Achse; der Versatz zur Sollachse bleibt in
    ``versatz_sollachse``. Gibt die Zahl der korrigierten Objekte zurueck."""
    n = 0
    for x in objekte:
        if x.versatz_sollachse is not None or getattr(x, "versatz_gefahren", False):     # schon an der gefahrenen Achse
            continue
        if x.station is None or x.versatz is None:
            continue
        d = float(nav.seitlich_bei(x.station))
        if not np.isfinite(d):
            continue
        x.versatz_sollachse = x.versatz
        x.versatz = round(x.versatz - d, 3)
        n += 1
    return n


def auf_achse(nav: Navigation, achse) -> bool:
    """Hoehe der Achse = Sollhoehe + vertikale Abweichung, wo gefahren; nicht bei vermessenen Ringhoehen (die Hoehe
    ist dann schon die gefahrene). Gibt zurueck, ob die Hoehe korrigiert wurde."""
    from .laengsschnitt import Linie
    if achse.gradiente is None or achse.vermessen or not np.isfinite(nav.vertikal).any():
        return False
    ok = np.isfinite(nav.vertikal)
    # Stuetzstellen: die der Gradiente und die der Ringe; an den Enden der gefahrenen Strecke springt die Achse auf
    # die Sollachse zurueck (nicht ausgeglichen: dort ist keine Lage bekannt)
    st = nav.station[ok]
    rand = np.array([st[0] - 1e-3, st[-1] + 1e-3])
    s = np.unique(np.concatenate([achse.gradiente.station, st, rand]))
    v = np.nan_to_num(nav.vertikal_bei(s), nan=0.0)
    achse.gradiente = Linie.aus(s, achse.hoehe(s) + v)
    achse.quelle_hoehe += f" + vertikale Lageabweichung ({nav.quelle})"
    return True


def bericht(nav: Navigation | None, korrigiert: int, hoehe_korrigiert: bool) -> dict | None:
    if nav is None:
        return None

    def kenn(w):
        w = np.abs(w[np.isfinite(w)])
        return {"median_m": round(float(np.median(w)), 3), "max_m": round(float(w.max()), 3)} if len(w) else None

    return {"quelle": nav.quelle, "ringe": int(len(nav.je_ring)), "seitlich": kenn(nav.seitlich),
            "vertikal": kenn(nav.vertikal), "hoehe_korrigiert": hoehe_korrigiert, "versatz_korrigiert": korrigiert,
            "vorzeichen": "horizontal rechts in Vortriebsrichtung, vertikal nach oben positiv"}
