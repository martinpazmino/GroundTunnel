"""Ereignisse der Maschine (Thema ereignisse, GT34): Klassen aus einem Klassifikationsprofil und Ringe ueber die Zeit.

Alarme und Meldungen der Steuerung sind der Beleg fuer "von der Maschine erklaert" in der Abweichungspruefung von
GroundML (RQ3). Die Klasse steht in der Datei oder kommt aus einem Profil, das Codes oder Texte auf Klassen abbildet
(`zuordnung/ereignisse/klassen.json`, im Arbeitsplatz bearbeitbar); ohne passende Regel bleibt ein Ereignis
*unklassifiziert*. Ins Paket fuer GroundML gehen nur Zeit, Ring, Klasse und Code, nie der Meldetext (wie GT26).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

PROFIL = "groundtunnel-ereignisklassen/0.1"
KLASSEN = ("maschine", "sicherheit", "logistik", "betrieb", "sonstiges", "unklassifiziert")
SPALTEN_PAKET = ("zeit_von", "zeit_bis", "dauer", "ring_von", "ring_bis", "ereignis_klasse", "ereignis_code")


def profil_pruefen(profil: dict) -> dict:
    """Ein Profil: {"profil": PROFIL, "regeln": [{"code": "<Muster>" | "text": "<Muster>", "klasse": "<Klasse>"}]}.
    Muster sind regulaere Ausdruecke, ohne Gross/klein; die erste passende Regel gilt."""
    if profil.get("profil") != PROFIL:
        raise ValueError(f"kein Klassifikationsprofil ({PROFIL})")
    for n, r in enumerate(profil.get("regeln", []), 1):
        if r.get("klasse") not in KLASSEN:
            raise ValueError(f"Regel {n}: unbekannte Klasse {r.get('klasse')!r} ({', '.join(KLASSEN)})")
        if not ({"code", "text"} & set(r)):
            raise ValueError(f"Regel {n}: braucht code oder text")
        for k in ("code", "text"):
            if k in r:
                re.compile(r[k])
    return profil


def profil_pfad(wurzel: Path) -> Path:
    return Path(wurzel) / "zuordnung" / "ereignisse" / "klassen.json"


def profil_laden(wurzel: Path) -> dict | None:
    p = profil_pfad(wurzel)
    return profil_pruefen(json.loads(p.read_text(encoding="utf-8"))) if p.is_file() else None


def profil_speichern(wurzel: Path, profil: dict) -> Path:
    p = profil_pfad(wurzel)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(profil_pruefen(profil), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return p


def klassifizieren(ereignisse: pd.DataFrame, profil: dict | None) -> pd.Series:
    """Klasse je Ereignis: die Klasse der Datei, sonst die erste passende Regel des Profils, sonst unklassifiziert."""
    n = len(ereignisse)
    klasse = (ereignisse["ereignis_klasse"].astype("object") if "ereignis_klasse" in ereignisse
              else pd.Series([None] * n, index=ereignisse.index, dtype="object"))
    offen = klasse.isna()
    for r in (profil or {}).get("regeln", []):
        if not offen.any():
            break
        treffer = pd.Series(False, index=ereignisse.index)
        for k, spalte in (("code", "ereignis_code"), ("text", "ereignis_text")):
            if k in r and spalte in ereignisse:
                treffer |= ereignisse[spalte].astype("string").str.contains(r[k], case=False, regex=True, na=False)
        neu = offen & treffer
        klasse[neu] = r["klasse"]
        offen &= ~neu
    return klasse.where(~offen, "unklassifiziert")


def ring_intervalle_aus_ringtabelle(ringe: pd.DataFrame) -> pd.DataFrame:
    """Intervalle je Ring aus der Ringtabelle: vom ersten Vortriebsdatensatz bis zum ersten des naechsten Rings
    (der Ringbau gehoert zum Ring); der letzte Ring endet mit seinem letzten Vortriebsdatensatz. Fehlen danach Ringe
    (Luecke des Loggers, GT48), endet auch der Ring davor dort, und `luecke` sagt, dass sein wahres Ende unbekannt ist:
    sonst bekaeme er die Zeit und die Ereignisse der fehlenden Ringe."""
    r = ringe.dropna(subset=["vortrieb_beginn"]).sort_values("ring")
    beginn = pd.to_datetime(r["vortrieb_beginn"])
    luecke = r["ring"].shift(-1) - r["ring"] > 1
    ende = beginn.shift(-1).mask(luecke).fillna(pd.to_datetime(r["vortrieb_ende"]))
    return pd.DataFrame({"ring": r["ring"].to_numpy(), "beginn": beginn.to_numpy(), "ende": ende.to_numpy(),
                         "luecke": luecke.to_numpy(dtype=bool)})


def ringe_zuordnen(ereignisse: pd.DataFrame, iv: pd.DataFrame) -> pd.DataFrame:
    """ring_von / ring_bis je Ereignis: die Ringe, in deren Intervall Beginn und Ende fallen (Ende fehlt: Beginn).
    Ausserhalb jedes Intervalls bleibt der Ring leer."""
    from .auswertung import _ring_nach_zeit
    von = pd.to_datetime(ereignisse["zeit_von"])
    bis = pd.to_datetime(ereignisse["zeit_bis"]) if "zeit_bis" in ereignisse else von
    bis = bis.fillna(von)
    out = ereignisse.copy()
    out["ring_von"] = _ring_nach_zeit(von, iv)[0].astype("Int64")
    out["ring_bis"] = _ring_nach_zeit(bis, iv)[0].astype("Int64")
    out["dauer"] = (bis - von).dt.total_seconds() / 60.0
    return out


def fuer_paket(ereignisse: pd.DataFrame, ringe: pd.DataFrame, profil: dict | None) -> pd.DataFrame:
    """Die Tabelle fuer GroundML: Zeit, Dauer [min], Ringe, Klasse, Code; Marken nur ihrer Art nach."""
    e = ereignisse.copy()
    e["ereignis_klasse"] = klassifizieren(e, profil)
    e = ringe_zuordnen(e, ring_intervalle_aus_ringtabelle(ringe))
    t = e[[c for c in SPALTEN_PAKET if c in e.columns]].copy()
    if "_pruefung" in e:
        t["_pruefung"] = [re.sub(r"=[^;]*", "", m) if isinstance(m, str) else None for m in e["_pruefung"]]
    return t.sort_values("zeit_von", kind="stable").reset_index(drop=True)


def zusammenfassung(e: pd.DataFrame) -> dict:
    """Ereignisse je Klasse und Anteil mit Ring (fuer den Bericht)."""
    if e is None or e.empty:
        return {"ereignisse": 0}
    return {"ereignisse": int(len(e)), "je_klasse": {k: int(v) for k, v in e["ereignis_klasse"].value_counts().items()},
            "mit_ring": int(e["ring_von"].notna().sum()) if "ring_von" in e else 0,
            "dauer_min": float(np.nansum(e["dauer"])) if "dauer" in e else None}
