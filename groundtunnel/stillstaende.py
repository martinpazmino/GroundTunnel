"""Stillstaende je Ring nach Art (GT40, GT42): aus den Schichtberichten, den Vortriebsberichten und den klassifizierten
Ereignissen der Maschine.

RQ3 fragt nach den ungeplanten Stillstaenden je Ring. Drei Quellen, getrennt gezaehlt (sie ueberschneiden sich, eine
Summe waere doppelt):

- **Schichtberichte**: je Bericht mit Taetigkeit stillstand, wartung oder werkzeugwechsel die Dauer (ohne Dauer: Zeit
  bis − Zeit von), gleichmaessig auf
  die Ringe ring_von … ring_bis verteilt (ein Bericht nennt nur den Ringbereich, nicht die Zeit je Ring) →
  ``taetigkeit_dauer[<taetigkeit>]``. ``schichtbericht_deckung`` sagt, ob ein Ring ueberhaupt in einem Bericht steht:
  0 min ohne Deckung heisst "nicht berichtet", nicht "kein Stillstand".
- **Vortriebsberichte der Maschine** (GT42, Thema ringbau aus ``berichte``): je Ring die Stillstandszeit seines
  Berichts → ``maschinenbericht_stillstand``; ``maschinenbericht_deckung`` sagt, ob der Ring einen Bericht mit Wert
  hat. Ersetzt die Schichtberichte, wo es keine gibt; ohne Bericht heisst leer "nicht berichtet", nicht 0.
- **Ereignisse**: je Ereignis mit Beginn und Ende die Zeit im Intervall jedes Rings (Ueberlappung, aus der
  Ringtabelle: Vortrieb bis zum Vortrieb des naechsten Rings) → ``ereignis_dauer[<klasse>]``; ohne Ende zaehlt es nicht
  zur Dauer. Gleichzeitige Ereignisse einer Klasse zaehlen einmal; fehlen nach einem Ring die naechsten (Luecke des
  Loggers), ist sein Ende unbekannt und die Dauer leer (GT48). Klassen aus dem Klassifikationsprofil (GT34).
  ``ereignis_deckung`` (GT46) sagt, ob das Intervall des Rings ganz in einem Berichtszeitraum liegt: aus ``bericht_beginn``/``bericht_ende`` der Meldungen, sonst je Datei
  (Spalte ``_datei``) von der ersten bis zur letzten Meldung. Ohne Deckung bleibt ``ereignis_dauer`` leer ("nicht
  berichtet"), nie 0: Alarmprotokolle decken oft nur einen Teil des Vortriebs.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TAETIGKEITEN = ("stillstand", "wartung", "werkzeugwechsel")


def aus_schichtberichten(ringe: pd.Series, sb: pd.DataFrame | None) -> tuple[pd.DataFrame, list[str]]:
    """Minuten je Ring und Taetigkeit und die Deckung; Index = Ring."""
    nummern = pd.Index(sorted(int(r) for r in ringe.dropna()), name="ring")
    out = pd.DataFrame(index=nummern)
    if sb is None or sb.empty or not {"ring_von", "taetigkeit"} <= set(sb.columns):
        return out, []
    hinweise = []
    von = pd.to_numeric(sb["ring_von"], errors="coerce")
    bis = pd.to_numeric(sb.get("ring_bis", sb["ring_von"]), errors="coerce").fillna(von)
    gedeckt = np.zeros(len(nummern), dtype=bool)
    arr = nummern.to_numpy()
    for a, b in zip(von, bis):
        if np.isfinite(a):
            gedeckt |= (arr >= min(a, b)) & (arr <= max(a, b))
    out["schichtbericht_deckung"] = np.where(gedeckt, "ja", "nein")
    dauer = pd.to_numeric(sb["dauer"], errors="coerce") if "dauer" in sb else pd.Series(np.nan, index=sb.index)
    if {"zeit_von", "zeit_bis"} <= set(sb.columns):         # ohne Dauer: Zeit bis − Zeit von
        aus_zeit = (pd.to_datetime(sb["zeit_bis"]) - pd.to_datetime(sb["zeit_von"])).dt.total_seconds() / 60.0
        dauer = dauer.fillna(aus_zeit.where(aus_zeit >= 0))
    art = sb["taetigkeit"].astype("string").str.strip().str.lower()
    ohne_dauer = 0
    for t in TAETIGKEITEN:
        spalte = f"taetigkeit_dauer[{t}]"
        werte = pd.Series(0.0, index=nummern)
        for a, b, d in zip(von[art == t], bis[art == t], dauer[art == t]):
            if not np.isfinite(a):
                continue
            if not np.isfinite(d):
                ohne_dauer += 1
                continue
            lo, hi = int(min(a, b)), int(max(a, b))
            treffer = werte.index[(werte.index >= lo) & (werte.index <= hi)]
            if len(treffer):
                werte[treffer] += d / (hi - lo + 1)          # gleichmaessig ueber den Ringbereich des Berichts
        werte[~gedeckt] = np.nan                            # nicht berichtet ist nicht 0
        out[spalte] = werte.round(2)
    if ohne_dauer:
        hinweise.append(f"{ohne_dauer} Schichtberichte mit Stillstand, Wartung oder Werkzeugwechsel ohne Dauer: "
                        "nicht gezählt")
    if (~gedeckt).any():
        hinweise.append(f"{int((~gedeckt).sum())} Ringe ohne Schichtbericht: Stillstand dort nicht berichtet (leer)")
    return out, hinweise


def aus_maschinenberichten(ringe: pd.Series, ringbau: pd.DataFrame | None) -> tuple[pd.DataFrame, list[str]]:
    """Minuten Stillstand je Ring aus den Vortriebsberichten (Thema ringbau, dauer_stillstand) und die Deckung; Index =
    Ring. Mehrere Berichte fuer einen Ring (markiert als doppelt:ring) werden addiert und gemeldet."""
    nummern = pd.Index(sorted(int(r) for r in ringe.dropna()), name="ring")
    out = pd.DataFrame(index=nummern)
    if ringbau is None or ringbau.empty or not {"ring", "dauer_stillstand"} <= set(ringbau.columns):
        return out, []
    rb = pd.DataFrame({"ring": pd.to_numeric(ringbau["ring"], errors="coerce"),
                       "dauer": pd.to_numeric(ringbau["dauer_stillstand"], errors="coerce")}).dropna()
    rb = rb[rb["dauer"] >= 0]
    rb["ring"] = rb["ring"].astype(int)
    je = rb.groupby("ring")["dauer"].agg(["sum", "size"])
    werte = je["sum"].reindex(nummern)
    out["maschinenbericht_stillstand"] = werte.round(2)
    out["maschinenbericht_deckung"] = np.where(werte.notna(), "ja", "nein")
    hinweise = []
    if (je["size"] > 1).any():
        hinweise.append(f"{int((je['size'] > 1).sum())} Ringe mit mehreren Vortriebsberichten: Stillstand addiert")
    ohne = int(werte.isna().sum())
    if ohne:
        hinweise.append(f"{ohne} Ringe ohne Vortriebsbericht mit Stillstandszeit: dort nicht berichtet (leer)")
    return out, hinweise


def berichtszeitraeume(ereignisse: pd.DataFrame) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """Die Zeitraeume, die die Berichte der Ereignisse abdecken, vereinigt und sortiert. Eine Meldung mit
    bericht_beginn und bericht_ende bringt diesen Zeitraum; die uebrigen je Datei (``_datei``, ohne die Spalte: alle
    zusammen) die Spanne von der ersten Meldung bis zum spaetesten Beginn oder Ende."""
    e = ereignisse
    a = pd.to_datetime(e["zeit_von"], errors="coerce")
    b = pd.to_datetime(e["zeit_bis"], errors="coerce") if "zeit_bis" in e else pd.Series(pd.NaT, index=e.index)
    ende = pd.concat([a, b], axis=1).max(axis=1)
    rb = pd.to_datetime(e["bericht_beginn"], errors="coerce") if "bericht_beginn" in e else pd.Series(pd.NaT, index=e.index)
    re_ = pd.to_datetime(e["bericht_ende"], errors="coerce") if "bericht_ende" in e else pd.Series(pd.NaT, index=e.index)
    explizit = rb.notna() & re_.notna() & (re_ >= rb)
    roh = list(zip(rb[explizit], re_[explizit]))
    rest = ~explizit & a.notna()
    gruppe = e["_datei"].astype("string").fillna("") if "_datei" in e else pd.Series("", index=e.index)
    for _g, idx in gruppe[rest].groupby(gruppe[rest]).groups.items():
        roh.append((a[idx].min(), ende[idx].max()))
    out: list[list] = []
    for von, bis in sorted(set(roh)):
        if out and von <= out[-1][1]:
            out[-1][1] = max(out[-1][1], bis)
        else:
            out.append([von, bis])
    return [(von, bis) for von, bis in out]


def deckung(iv: pd.DataFrame, zeitraeume: list[tuple[pd.Timestamp, pd.Timestamp]]) -> np.ndarray:
    """Je Ringintervall: liegt es ganz in einem (vereinigten) Berichtszeitraum?"""
    beginn = pd.to_datetime(iv["beginn"]).to_numpy()
    ende = pd.to_datetime(iv["ende"]).to_numpy()
    ok = np.zeros(len(iv), dtype=bool)
    for von, bis in zeitraeume:
        ok |= (beginn >= np.datetime64(von)) & (ende <= np.datetime64(bis))
    return ok


def _vereinigt(von: pd.Series, bis: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    """Zeitraeume ohne Ueberlappung: gleichzeitige Meldungen sind dieselbe Zeit (GT48)."""
    out: list[list] = []
    for a, b in sorted(zip(von.to_numpy("datetime64[ns]"), bis.to_numpy("datetime64[ns]"))):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return np.array([x[0] for x in out], "datetime64[ns]"), np.array([x[1] for x in out], "datetime64[ns]")


def aus_ereignissen(iv: pd.DataFrame, ereignisse: pd.DataFrame | None, profil: dict | None
                    ) -> tuple[pd.DataFrame, list[str]]:
    """Minuten je Ring und Klasse, in denen mindestens ein Ereignis der Klasse ansteht (gleichzeitige zaehlen einmal,
    GT48), und die Deckung durch die Berichtszeitraeume; Index = Ring. Ohne Deckung und bei unbekanntem Ende des Rings
    (`luecke` in iv: danach fehlen Ringe) bleibt die Dauer leer."""
    from .ereignisse import klassifizieren
    out = pd.DataFrame(index=pd.Index(iv["ring"].astype(int).to_numpy(), name="ring"))
    if ereignisse is None or ereignisse.empty or "zeit_von" not in ereignisse or iv.empty:
        return out, []
    e = ereignisse.copy()
    e["_klasse"] = klassifizieren(e, profil)
    a = pd.to_datetime(e["zeit_von"])
    b = pd.to_datetime(e["zeit_bis"]) if "zeit_bis" in e else pd.Series(pd.NaT, index=e.index)
    beginn = pd.to_datetime(iv["beginn"]).to_numpy()[:, None]
    ende = pd.to_datetime(iv["ende"]).to_numpy()[:, None]
    ohne_ende = int(b.isna().sum())
    gezaehlt = b.notna() & (b >= a)
    klassen = e["_klasse"][gezaehlt]
    im_bericht = deckung(iv, berichtszeitraeume(e))
    luecke = iv["luecke"].to_numpy(dtype=bool) if "luecke" in iv else np.zeros(len(iv), dtype=bool)
    gedeckt = im_bericht & ~luecke
    minute = np.timedelta64(60, "s")
    gesamt = zugeordnet = 0.0
    for k in sorted(set(klassen)):
        idx = klassen.index[klassen == k]
        von, bis = _vereinigt(a[idx], b[idx])
        ueber = np.clip((np.minimum(ende, bis[None, :]) - np.maximum(beginn, von[None, :])) / minute, 0, None)
        je_ring_min = ueber.sum(axis=1)                                             # Ringe × Zeitraeume → Ringe [min]
        gesamt += float(((bis - von) / minute).sum())
        zugeordnet += float(je_ring_min.sum())
        out[f"ereignis_dauer[{k}]"] = np.where(gedeckt, np.round(je_ring_min, 2), np.nan)
    out["ereignis_deckung"] = np.where(gedeckt, "ja", "nein")
    hinweise = []
    if (~im_bericht).any():
        hinweise.append(f"{int((~im_bericht).sum())} von {len(im_bericht)} Ringen außerhalb der Berichtszeiträume der "
                        "Ereignisse: Dauer dort nicht berichtet (leer)")
    if ohne_ende:
        hinweise.append(f"{ohne_ende} Ereignisse ohne Ende: nicht in der Dauer je Ring")
    if luecke.any():
        hinweise.append(f"{int(luecke.sum())} Ringe vor einer Lücke in den Ringen der TBM-Daten: Ende unbekannt, Dauer der "
                        f"Ereignisse leer (Ring {', '.join(str(int(x)) for x in iv.loc[luecke, 'ring'].head(5))})")
    gleichzeitig = float((b - a)[gezaehlt].dt.total_seconds().sum() / 60.0) - gesamt
    if gleichzeitig > 0.5:
        hinweise.append(f"{gleichzeitig:.0f} min gleichzeitiger Ereignisse derselben Klasse nur einmal gezählt")
    if gesamt - zugeordnet > 0.5:
        hinweise.append(f"{gesamt - zugeordnet:.0f} min Ereignisse außerhalb der Ringintervalle: ohne Ring")
    return out, hinweise


def je_ring(ringe: pd.DataFrame, schichtberichte: pd.DataFrame | None, ereignisse: pd.DataFrame | None,
            profil: dict | None, ringbau: pd.DataFrame | None = None) -> tuple[pd.DataFrame, list[str], dict]:
    """Die Ringtabelle mit den Spalten der Stillstaende, die Hinweise und eine Zusammenfassung fuer den Bericht."""
    from .ereignisse import ring_intervalle_aus_ringtabelle
    sb, h1 = aus_schichtberichten(ringe["ring"], schichtberichte)
    mb, h3 = aus_maschinenberichten(ringe["ring"], ringbau)
    iv = ring_intervalle_aus_ringtabelle(ringe) if "vortrieb_beginn" in ringe else pd.DataFrame(
        columns=["ring", "beginn", "ende"])
    ev, h2 = aus_ereignissen(iv, ereignisse, profil)
    neu = ringe.drop(columns=[c for c in ringe.columns if c.startswith(("taetigkeit_dauer[", "ereignis_dauer["))
                              or c in ("schichtbericht_deckung", "maschinenbericht_stillstand",
                                       "maschinenbericht_deckung", "ereignis_deckung")])
    for teil in (sb, mb, ev):
        if len(teil.columns):
            neu = neu.merge(teil, left_on="ring", right_index=True, how="left")
    spalten = [c for c in neu.columns if c.startswith(("taetigkeit_dauer[", "ereignis_dauer["))
               or c == "maschinenbericht_stillstand"]
    zusammen = {"spalten": spalten,
                "summe_min": {c: float(np.nansum(neu[c])) for c in spalten},
                "ringe_mit_schichtbericht": int((neu.get("schichtbericht_deckung") == "ja").sum())
                if "schichtbericht_deckung" in neu else 0,
                "ringe_mit_maschinenbericht": int((neu.get("maschinenbericht_deckung") == "ja").sum())
                if "maschinenbericht_deckung" in neu else 0,
                "ringe_mit_ereignisbericht": int((neu.get("ereignis_deckung") == "ja").sum())
                if "ereignis_deckung" in neu else 0}
    return neu, h1 + h3 + h2, zusammen
