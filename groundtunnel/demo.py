"""Vorfuehrung mit P00: ein Arbeitsplatz mit allen Eingaben, so uebernommen, wie die Seite es vorschlaegt (docs/06 §6).

python -m groundtunnel demo --arbeit <ordner>   legt Projekt, Laengsschnitt (Tabelle und PDF), Trasse, Bohrungen,
Ringe und TBM-Daten an, uebernimmt jeden Vorschlag, rechnet Ringtabelle und Fenster und schreibt das IFC.
Danach zeigt python -m groundtunnel server --arbeit <ordner> alles auf der Seite.
"""
from __future__ import annotations

from pathlib import Path

from . import einlesen as el
from . import normalisieren as nz
from . import p00
from . import projekt as pj
from . import zuordnung as zo
from .arbeitsplatz import Arbeitsplatz
from .woerterbuch import Woerterbuch, standard


def vorschlag_uebernehmen(ap: Arbeitsplatz, thema: str, name: str, daten: bytes) -> dict:
    """Wie ein Klick auf Übernehmen: die vorgeschlagene Zuordnung, gespeichert mit Profil."""
    w = ap.w
    id = ap.eingabe_speichern(thema, name, daten)
    t = el.lesen(daten, name, w)
    zuordnungen = [zo.Zuordnung(v.spalte, v.groesse, v.einheit, v.instanz)
                   for v in zo.vorschlagen(t, thema, w) if v.groesse]
    e = nz.anwenden(t, thema, zuordnungen, w)
    ap.ergebnis_speichern(thema, id, e)
    ap.profil_speichern(thema, t, zuordnungen)
    return e.bericht


def anlegen(arbeit: Path | str, w: Woerterbuch | None = None, *, pdf: bool = True, tbm_je_ring: int = 20) -> Arbeitsplatz:
    w = w or standard()
    ap = Arbeitsplatz(arbeit, w)
    pj.speichern(ap.wurzel, pj.pruefen(p00.PROJEKT, p00.AUSWERTUNG, w), w)
    for thema, (name, daten) in p00.dateien().items():
        if thema == "tbm_sensoren":
            daten = p00.tbm_csv(je_ring=tbm_je_ring)
        vorschlag_uebernehmen(ap, thema, name, daten)
    from .ereignisse import profil_speichern
    profil_speichern(ap.wurzel, p00.EREIGNIS_PROFIL)
    from .stuetzdruck import speichern as stuetzdruck_speichern
    stuetzdruck_speichern(ap.wurzel, p00.STUETZDRUCK)
    if pdf:
        ap.eingabe_speichern("laengsschnitt", "P00_laengsschnitt.pdf", p00.laengsschnitt_pdf())
        ap.eingabe_speichern("laengsschnitt", "P00_laengsschnitt_farbflaechen.pdf", p00.laengsschnitt_flaechen_pdf())
        ap.eingabe_speichern("bohrungen", "P00_lageplan.pdf", p00.lageplan_pdf())
    return ap
