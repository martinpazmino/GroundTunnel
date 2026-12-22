"""Ringuhr: welcher Ring wird wann gefahren? Prueft die Ringnummer des Loggers gegen den gefahrenen Weg (docs/06 §3.2).

Ein Logger, dem ein Wert fehlt, schreibt oft einen alten weiter. Steht die Ringnummer still, sammelt ein Ring die Daten
vieler anderer und diese bleiben leer; steht der Tunnelmeter still, liegt der Ring an der falschen Stelle. Beides faellt
an einer physikalischen Bedingung auf: im Vortrieb bewegt sich der Tunnelmeter mit dem Weg (Summe der
Vortriebsgeschwindigkeit). Regel (GT47d):

1. Anker = Datensaetze im Vortrieb, deren Tunnelmeter dem Weg folgt und mit der Zeit nicht zurueckspringt.
2. Zwischen Ankern folgt der Tunnelmeter aus dem Weg.
3. Die Ringgrenzen im Tunnelmeter kommen aus den Ringen, bei denen Ringnummer und Anker zusammenpassen.
4. Liegt ein Datensatz mehr als einen Ring neben seinem Tunnelmeter, haelt der Logger diese Ringnummer fest: alle
   Datensaetze der Nummer bekommen den Ring ihres Tunnelmeters. Alle anderen Ringnummern bleiben.

Ohne genug Anker (Tunnelmeter und Vortriebsgeschwindigkeit passen nicht zusammen) wird nichts geaendert.
"""
from __future__ import annotations

from bisect import bisect_right

import numpy as np
import pandas as pd

SPALTEN = ("zeit", "ring", "station", "vortriebsgeschwindigkeit")
HALB = 0.1                      # m Weg vor und nach dem Datensatz fuer die Steigung Tunnelmeter gegen Weg
STEIGUNG = 0.4                  # zulaessige Abweichung der Steigung von 1
MIN_ANKER = 0.5                 # Anteil der Datensaetze im Vortrieb, ab dem die Pruefung gilt
MIN_RINGE = 20                  # Ringe, bei denen Ringnummer und Tunnelmeter zusammenpassen


def _steigende_folge(c: np.ndarray) -> np.ndarray:
    """Index der laengsten nicht fallenden Teilfolge."""
    enden: list[float] = []
    idx: list[int] = []
    vor = np.full(len(c), -1)
    for i, x in enumerate(c.tolist()):
        j = bisect_right(enden, x)
        if j == len(enden):
            enden.append(x)
            idx.append(i)
        else:
            enden[j], idx[j] = x, i
        vor[i] = idx[j - 1] if j else -1
    aus, i = [], idx[-1]
    while i >= 0:
        aus.append(i)
        i = vor[i]
    return np.array(aus[::-1])


def rekonstruieren(tbm: pd.DataFrame, ringbreite: float, richtung: int = 1) -> pd.DataFrame | None:
    """Datensaetze im Vortrieb (Index wie tbm) mit `station_neu`, `ring_neu` und `anker`; None ohne genug Anker."""
    if not set(SPALTEN) <= set(tbm.columns) or not ringbreite:
        return None
    d = pd.DataFrame({"zeit": pd.to_datetime(tbm["zeit"], errors="coerce"),
                      **{c: pd.to_numeric(tbm[c], errors="coerce").astype(float) for c in SPALTEN[1:]}})
    d = d.dropna(subset=["zeit"]).sort_values("zeit", kind="stable")
    v = d["vortriebsgeschwindigkeit"].fillna(0).clip(lower=0)
    dt = d["zeit"].diff().dt.total_seconds().fillna(0)
    takt = float(dt[dt > 0].median()) if (dt > 0).any() else 0.0
    d["weg"] = (v * dt.clip(upper=3 * takt) / 60000).cumsum()                       # mm/min → m, Luecken zaehlen nicht
    d = d[(v > 0) & d["ring"].notna()]
    if len(d) < 10 * MIN_RINGE:
        return None
    w, c = d["weg"].to_numpy(), richtung * d["station"].to_numpy()
    wu, erste = np.unique(w, return_index=True)
    vor, nach = np.interp(w - HALB, wu, c[erste]), np.interp(w + HALB, wu, c[erste])
    with np.errstate(invalid="ignore"):                                              # am Rand eines Hubs: eine Seite genuegt
        folgt = (np.abs((nach - vor) / (2 * HALB) - 1) < STEIGUNG) | (np.abs((nach - c) / HALB - 1) < STEIGUNG) \
            | (np.abs((c - vor) / HALB - 1) < STEIGUNG)
    i = np.flatnonzero(folgt & np.isfinite(c))
    if len(i) < MIN_ANKER * len(d):
        return None
    i = i[_steigende_folge(np.round(c[i], 2))]
    d["anker"] = False
    d.iloc[i, d.columns.get_loc("anker")] = True
    if len(i) < MIN_ANKER * len(d):
        return None
    d["_c"] = np.interp(w, w[i], c[i])
    # Ringgrenzen: Beginn der Ringe, deren Anker ueber etwa eine Ringbreite laufen
    q = d[d["anker"]].groupby("ring")["_c"].agg(["min", "max"])
    q = q[(q["max"] - q["min"]).between(0.6 * ringbreite, 1.3 * ringbreite)]
    if len(q) < MIN_RINGE:
        return None
    k = np.arange(int(d["ring"].min()), int(d["ring"].max()) + 1)
    beginn = pd.Series(np.nan, index=k)
    beginn[q.index.astype(int)] = (q["min"] - ringbreite * q.index).to_numpy()
    rest = beginn.rolling(41, center=True, min_periods=6).median().interpolate(limit_direction="both")
    grenzen = ringbreite * k + rest.to_numpy()
    ring_c = k[np.clip(np.searchsorted(grenzen, d["_c"].to_numpy(), side="right") - 1, 0, len(k) - 1)]
    passt = np.abs(d["ring"].to_numpy() - ring_c) <= 1
    haelt = d["ring"].isin(d.loc[~passt, "ring"].unique()).to_numpy()                # auch der Nachbar des gehaltenen Rings
    d["ring_neu"] = np.where(passt & ~haelt, d["ring"], ring_c).astype(int)
    d["station_neu"] = richtung * d["_c"]
    return d[["zeit", "ring", "station", "ring_neu", "station_neu", "anker"]]


def pruefen(tbm: pd.DataFrame, ringbreite: float | None, richtung: int = 1) -> tuple[pd.DataFrame, dict | None, list[str]]:
    """(TBM-Daten mit berichtigtem Ring und Tunnelmeter, Bericht, Hinweise). Ohne Befund kommen die Daten unveraendert
    zurueck."""
    d = rekonstruieren(tbm, float(ringbreite or 0), richtung)
    if d is None:
        return tbm, None, []
    um = d["ring_neu"] != d["ring"]
    steht = (d["station_neu"] - d["station"]).abs() > 2 * float(ringbreite)
    bericht = {"datensaetze_vortrieb": int(len(d)), "anker_anteil": round(float(d["anker"].mean()), 3),
               "ring_berichtigt": int(um.sum()), "station_berichtigt": int((steht | um).sum()),
               "ringe_festgehalten": int(d.loc[um, "ring"].nunique()), "ringe_neu_belegt": int(d.loc[um, "ring_neu"].nunique())}
    if not (um | steht).any():
        return tbm, bericht, []
    neu = tbm.copy()
    ziel = d.index[um | steht]
    neu["ring"] = pd.to_numeric(neu["ring"], errors="coerce").astype(float)
    neu["station"] = pd.to_numeric(neu["station"], errors="coerce").astype(float)
    neu.loc[ziel, "ring"] = d.loc[ziel, "ring_neu"].astype(float)
    neu.loc[ziel, "station"] = d.loc[ziel, "station_neu"]
    beispiele = ", ".join(str(int(x)) for x in d.loc[um, "ring"].value_counts().index[:5])
    text = []
    if um.any():
        text.append(f"Ringnummer der TBM-Daten zeitweise festgehalten: {100 * um.mean():.1f} % der Datensätze im Vortrieb aus "
                    f"{bericht['ringe_festgehalten']} Ringen (z. B. {beispiele}) über den gefahrenen Weg auf "
                    f"{bericht['ringe_neu_belegt']} Ringe verteilt")
    if (steht & ~um).any():
        text.append(f"Tunnelmeter der TBM-Daten zeitweise festgehalten: {int((steht & ~um).sum())} Datensätze im Vortrieb aus "
                    "dem gefahrenen Weg berichtigt")
    return neu, bericht, text
