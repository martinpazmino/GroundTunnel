"""Zeitqualitaet von Datenloggern (docs/02 §3, GT30): Abstand der Datensaetze, Luecken, ruecklaeufige Zeit,
Zeitumstellung, Ortszeit nach UTC und ein festes Raster.

Datenlogger schreiben die Ortszeit ohne Zone. Bei der Umstellung auf Winterzeit wiederholt sich eine Stunde; sie wird
aus der Reihenfolge der Datensaetze aufgeloest, wo das eindeutig ist, sonst markiert. Nichts wird geloescht und nichts
ueber eine Luecke interpoliert (GT9).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

LUECKE_S = 60.0          # ab diesem Abstand zweier Datensaetze eine Luecke
SPRUNG_ZURUECK_S = 1800.0  # ein Ruecksprung um mehr als 30 min: vermutlich die Zeitumstellung


def qualitaet(zeit: pd.Series, *, luecke_s: float = LUECKE_S, hoechstens: int = 50) -> dict:
    """Kennzahlen der Zeitachse in der Reihenfolge der Datei (nicht sortiert)."""
    t = pd.to_datetime(zeit, errors="coerce")
    t = t.dt.tz_localize(None) if getattr(t.dt, "tz", None) is not None else t
    t = t.dropna()
    if len(t) < 2:
        return {"datensaetze": int(len(t))}
    d = t.diff().dt.total_seconds().iloc[1:].to_numpy()
    vor = d[d > 0]
    werte, anzahl = np.unique(np.round(vor, 1), return_counts=True) if len(vor) else (np.array([]), np.array([]))
    ordnung = np.argsort(-anzahl)[:5]
    luecke = np.flatnonzero(d > luecke_s)
    zeiten = t.to_numpy()
    luecken = [{"von": pd.Timestamp(zeiten[i]).isoformat(), "bis": pd.Timestamp(zeiten[i + 1]).isoformat(),
                "dauer_s": float(d[i])} for i in luecke[np.argsort(-d[luecke])][:hoechstens]]
    return {
        "datensaetze": int(len(t)),
        "von": t.min().isoformat(), "bis": t.max().isoformat(),
        "abstand_median_s": float(np.median(vor)) if len(vor) else None,
        "abstaende_s": {f"{w:g}": round(float(n) / len(vor), 4) for w, n in zip(werte[ordnung], anzahl[ordnung])},
        "gleiche_zeit": int((d == 0).sum()),
        "ruecklaeufig": int((d < 0).sum()),
        "ruecksprung_ueber_30min": int((d < -SPRUNG_ZURUECK_S).sum()),
        "luecke_ab_s": luecke_s,
        "luecken": int(len(luecke)),
        "luecken_dauer_s": float(d[luecke].sum()),
        "groesste_luecken": luecken,
    }


def nach_utc(zeit: pd.Series, zone: str) -> tuple[pd.Series, pd.Series]:
    """Ortszeit ohne Zone → UTC. Die doppelte Stunde der Umstellung auf Winterzeit wird je Umstellung aus der
    Reihenfolge aufgeloest: vor dem Ruecksprung (> 30 min) Sommerzeit, ab ihm Winterzeit. Ohne genau einen Ruecksprung
    in der doppelten Stunde, und fuer Zeiten, die es in der Zone nicht gibt (Umstellung auf Sommerzeit), bleibt die Zeit
    NaT und wird als mehrdeutig gemeldet. Gibt (UTC, mehrdeutig) zurueck."""
    t = pd.to_datetime(zeit, errors="coerce")
    if getattr(t.dt, "tz", None) is not None:
        return t.dt.tz_convert("UTC"), pd.Series(False, index=t.index)
    sommer = t.dt.tz_localize(zone, ambiguous=True, nonexistent="NaT").dt.tz_convert("UTC")
    winter = t.dt.tz_localize(zone, ambiguous=False, nonexistent="NaT").dt.tz_convert("UTC")
    doppelt = (sommer != winter) & sommer.notna()
    mehrdeutig = (t.notna() & sommer.isna()).to_numpy().copy()
    winterzeit = np.zeros(len(t), dtype=bool)
    lokal = t.to_numpy()
    pos = np.flatnonzero(doppelt.to_numpy())
    for tag in np.unique(lokal[pos].astype("datetime64[D]")):
        gruppe = pos[lokal[pos].astype("datetime64[D]") == tag]
        spruenge = [i for i in gruppe if i > 0 and not np.isnat(lokal[i - 1])
                    and (lokal[i - 1] - lokal[i]) / np.timedelta64(1, "s") > SPRUNG_ZURUECK_S]
        if len(spruenge) == 1:
            winterzeit[gruppe[gruppe >= spruenge[0]]] = True
        else:
            mehrdeutig[gruppe] = True
    utc = sommer.where(~pd.Series(winterzeit, index=t.index), winter)
    m = pd.Series(mehrdeutig, index=t.index)
    return utc.where(~m), m


def raster(df: pd.DataFrame, sekunden: float, *, zeit: str = "zeit") -> pd.DataFrame:
    """Auf ein festes Raster (Median der Zahlen je Zelle, Anzahl der Datensaetze in `_datensaetze`). Zellen ohne
    Datensatz bleiben weg: ueber Luecken wird nichts erzeugt."""
    t = pd.to_datetime(df[zeit], errors="coerce")
    zahlen = [c for c in df.columns if c != zeit and not c.startswith("_") and pd.api.types.is_numeric_dtype(df[c])]
    zelle = t.dt.floor(f"{int(sekunden * 1000)}ms")
    g = df.assign(**{zeit: zelle}).dropna(subset=[zeit]).groupby(zeit)
    out = g[zahlen].median()
    out["_datensaetze"] = g.size()
    return out.reset_index()
