"""Synthetische Eingaben fuer die Tests (GT7: keine Projektdaten im Repository; alles wird zur Laufzeit gebaut).

Die Dateien ahmen typische Exporte nach: Projektzeilen ueber dem Kopf, Einheiten in Klammern oder in einer eigenen
Zeile, deutsche Dezimalkommas, Windows-1252, Soll- und Grenzwerte neben den Messungen, X/Y ohne Bedeutung.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from io import BytesIO

from openpyxl import Workbook

TBM_KOPF = ["Datum/Uhrzeit", "Ring Nr", "Vorschubgeschwindigkeit [m/h]", "Penetration [mm/U]",
            "Drehzahl Schneidrad [U/min]", "Schneidrad-Drehmoment [kNm]", "Total thrust [MN]",
            "Stützdruck oben [bar]", "Stützdruck mitte [bar]", "Stützdruck unten [bar]",
            "Drehmoment Schneidrad Soll [kNm]", "X", "Temperatur Hydrauliköl [°C]"]


def tbm_excel(zeilen: int = 30) -> bytes:
    """Export der Datenerfassung: 3 Projektzeilen, Kopf in Zeile 4, ein Blatt 'Info' davor."""
    mappe = Workbook()
    info = mappe.active
    info.title = "Info"
    info.append(["Export der Datenerfassung (synthetisch)"])
    ws = mappe.create_sheet("Daten")
    ws.append(["Projekt: Demo-Tunnel (synthetisch)"])
    ws.append(["Maschine: EPB 1"])
    ws.append([])
    ws.append(TBM_KOPF)
    t0 = datetime(2026, 11, 5, 6, 0)
    for i in range(zeilen):
        ws.append([t0 + timedelta(minutes=i), 101 + i // 10, 3.0 + 0.01 * i, 20.0, 1.8, 4500.0 + i, 25.0,
                   1.8, 2.0, 2.2, 5000.0, 17.5 + i, 41.0])
    ws.cell(row=4 + 6, column=4, value="Fehler")          # Penetration nicht lesbar
    ws.cell(row=4 + 8, column=9, value=25.0)              # Stuetzdruck mitte ausserhalb 0 … 15 bar
    ws.cell(row=4 + 31, column=1, value=None)              # eine leere Zeile am Ende bleibt leer
    puffer = BytesIO()
    mappe.save(puffer)
    return puffer.getvalue()


SCHICHT_CSV = (
    "Schichtbericht Vortrieb (synthetisch)\n"
    "\n"
    "Datum;Schicht;von;bis;Ring von;Ring bis;Tätigkeit;Stillstandsgrund;Geologie;Bemerkung\n"
    "05.11.2026;Früh;06:00;10:30;101;102;Vortrieb;;Sand, kiesig;\n"
    "05.11.2026;Früh;10:30;11:15;;;Störung;Förderband;;Band gerissen\n"
    "05.11.2026;Nacht;22:00;06:00;103;104;Bohren;;Mergel;\n"
    "05.11.2026;Spät;14:00;xx;;;Wartung;;;\n"
    "06.11.2026;Früh;06:00;14:00;105;106;Kaffeepause;;;\n"
)


def schicht_csv() -> bytes:
    return SCHICHT_CSV.encode("cp1252")


RINGBAU_CSV = (
    "Ring,Station,Ringbreite,Verpressmenge,Abweichung horizontal,Abweichung vertikal\n"
    ",,m,m3,mm,mm\n"
    "101,1+234.50,1.5,6.1,12,-5\n"
    "102,1+236.00,1.5,6.3,15,-3\n"
    "102,1+237.50,1.5,6.2,14,-2\n"
    "104,1+239.00,1.5,6.0,10,0\n"
)


def ringbau_csv() -> bytes:
    return RINGBAU_CSV.encode("utf-8")


TRASSE_CSV = "Station;X;Y;Z\n0+000,000;385000,00;5820000,00;31,20\n0+100,000;385070,71;5820070,71;30,95\n"


def trasse_csv() -> bytes:
    return TRASSE_CSV.encode("utf-8")
