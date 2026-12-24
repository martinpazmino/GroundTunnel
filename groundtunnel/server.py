"""Seite und API der Eingaben: eine Sektion je Thema (docs/02 §7).

Start: python -m groundtunnel server [--port 8600] [--arbeit <ordner>]. Ohne Netz nach aussen (GT10); mit
GROUNDTUNNEL_PASSWORT verlangt jede Anfrage ausser /gesund HTTP Basic (Benutzer GROUNDTUNNEL_BENUTZER, Standard
'groundtunnel').
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import re
import tempfile
import urllib.parse
import zipfile
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from . import __version__
from . import ablauf
from . import auswertung as aw
from . import beispiel as bsp
from . import einlesen as el
from . import karten
from . import laengsschnitt_pdf as lp
from . import projekt as pj
from . import projektdatei as pd_
from . import normalisieren as nz
from . import paket_ml
from . import zuordnung as zo
from .arbeitsplatz import Arbeitsplatz, ArbeitsplatzFehler, max_bytes, standard_wurzel
from .woerterbuch import Woerterbuch, standard

WEB = Path(__file__).resolve().parent / "web"
QUELLCODE = "https://github.com/martinpazmino/GroundTunnel"
GROUNDMODEL = "http://localhost:8500"      # Ground Model der Familie (Kopfzeile; der Ruecklink eines Pakets geht vor)
GROUNDML = "http://localhost:8700"         # GroundML (Seite im Stil von Orange): Weiter mit ?pkg= (GT25)
ARTEN = {"parquet": "application/vnd.apache.parquet", "csv": "text/csv; charset=utf-8",
         "bericht": "application/json"}


class ZuordnungEin(BaseModel):
    spalte: int = Field(ge=0)
    groesse: str
    einheit: str | None = None
    instanz: str | None = Field(default=None, max_length=60)
    fehlwerte: list[str] = Field(default_factory=list, max_length=10)


class ProjektEin(BaseModel):
    werte: dict = Field(default_factory=dict)
    auswertung: dict = Field(default_factory=dict)


class PdfUebernahme(BaseModel):
    seite: int = Field(default=0, ge=0)
    rollen: dict[str, dict]
    unterste: str | None = Field(default=None, max_length=120)
    kalibrierung: dict | None = None


class FlaechenUebernahme(BaseModel):
    seite: int = Field(default=0, ge=0)
    namen: dict[str, str] = Field(default_factory=dict)
    ignorieren: list[str] = Field(default_factory=list)


class BohrungenUebernahme(BaseModel):
    seite: int = Field(default=0, ge=0)
    auswahl: list[str] | None = None


class LageplanUebernahme(BaseModel):
    seite: int = Field(default=0, ge=0)
    reihe: str = Field(min_length=1, max_length=20)
    auswahl: list[str] | None = None


class Uebernahme(BaseModel):
    blatt: str | None = None
    kopfzeile: int | None = Field(default=None, ge=1)
    zuordnung: list[ZuordnungEin]
    profil_speichern: bool = True


def _fehler(e: Exception, code: int = 400) -> HTTPException:
    return HTTPException(code, detail=str(e))


def seite_mit_versionen(web: Path) -> str:
    """index.html mit ?v=<Hash des Inhalts> an jeder Datei aus /static/: nach einem Update holt der Browser genau die
    geaenderten Dateien neu, nie eine Mischung aus alten und neuen Skripten (sonst z. B. ein Widget ohne Funktion)."""
    def version(m: re.Match) -> str:
        datei = web / m.group(2)
        if not datei.is_file():
            return m.group(0)
        return f'{m.group(1)}/static/{m.group(2)}?v={hashlib.sha256(datei.read_bytes()).hexdigest()[:10]}"'
    html = (web / "index.html").read_text(encoding="utf-8")
    return re.sub(r'((?:src|href)=")/static/([^"?]+)"', version, html)


def app_bauen(arbeit: Path | str | None = None, w: Woerterbuch | None = None) -> FastAPI:
    w = w or standard()
    ap = Arbeitsplatz(arbeit or standard_wurzel(), w)
    app = FastAPI(title="GroundTunnel", version=__version__, docs_url=None, redoc_url=None)
    uebergaben = paket_ml.Uebergaben()
    groundml = (os.environ.get("GROUNDTUNNEL_GROUNDML") or GROUNDML).rstrip("/")
    passwort = os.environ.get("GROUNDTUNNEL_PASSWORT")
    benutzer = os.environ.get("GROUNDTUNNEL_BENUTZER", "groundtunnel")

    @app.middleware("http")
    async def anmeldung(request: Request, call_next):
        # /paket/<token>/…: die Uebergabe an GroundML; das Token ist der Zugang (wie in GroundModel), eine Stunde
        if passwort and request.url.path != "/gesund" and not request.url.path.startswith("/paket/"):
            kopf = request.headers.get("authorization", "")
            erwartet = "Basic " + base64.b64encode(f"{benutzer}:{passwort}".encode()).decode()
            if not hmac.compare_digest(kopf.encode(), erwartet.encode()):
                return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="GroundTunnel"'})
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            # Schreiben nur von der eigenen Seite: der Browser nennt die Herkunft der Anfrage (GT50); curl und Skripte
            # senden den Kopf nicht
            if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
                return JSONResponse({"detail": "Schreiben ist nur von der Seite von GroundTunnel erlaubt"}, status_code=403)
            laenge = request.headers.get("content-length", "")
            if laenge.isdigit() and int(laenge) > 4 * max_bytes() + 1024 * 1024:
                weg = "; ohne diese Grenze: python -m groundtunnel projekt-oeffnen" if request.url.path == "/api/projektdatei" else ""
                return JSONResponse({"detail": f"Anfrage zu groß (Datei bis {max_bytes() // (1024 * 1024)} MB, "
                                               f"GROUNDTUNNEL_MAX_MB){weg}"}, status_code=413)
        antwort = await call_next(request)
        # Seite und Skripte jedes Mal pruefen (ETag): nach einem Update zeigt der Browser sonst die alte Seite
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            antwort.headers.setdefault("Cache-Control", "no-cache")
        return antwort

    @app.exception_handler(pj.ProjektFehler)
    async def projekt_defekt(_request: Request, e: pj.ProjektFehler) -> JSONResponse:
        return JSONResponse({"detail": str(e), "befunde": e.befunde}, status_code=422)

    def tabelle(thema: str, id: str, blatt: str | None = None, kopfzeile: int | None = None) -> el.Rohtabelle:
        try:
            daten, meta = ap.eingabe(thema, id)
        except ArbeitsplatzFehler as e:
            raise _fehler(e) from e
        except FileNotFoundError as e:
            raise _fehler(f"keine Datei {id}", 404) from e
        try:
            return el.lesen(daten, meta["name"], w, blatt=blatt, kopfzeile=kopfzeile)
        except el.EinlesenFehler as e:
            raise _fehler(e, 422) from e

    def vorschau(thema: str, id: str, blatt: str | None = None, kopfzeile: int | None = None) -> dict:
        try:
            meta = ap.eingabe_meta(thema, id)
        except ArbeitsplatzFehler as e:
            raise _fehler(e) from e
        except FileNotFoundError as e:
            raise _fehler(f"keine Datei {id}", 404) from e
        if meta["endung"] == ".pdf":
            return {"thema": thema, "datei": {"id": id, "name": meta["name"]}, "pdf": True,
                    "bericht": ap.bericht(thema, id)}
        t = tabelle(thema, id, blatt, kopfzeile)
        profil = ap.profil_finden(thema, t)
        vorschlag = zo.vorschlagen(t, thema, w, profil)
        return {
            "thema": thema, "datei": {"id": id, "name": ap.eingabe_meta(thema, id)["name"]},
            "blaetter": t.blaetter, "blatt": t.blatt, "kopfzeile": t.kopfzeile, "einheitenzeile": t.einheitenzeile,
            "erste_datenzeile": t.erste_datenzeile, "zeilen": len(t.zeilen),
            "spalten": [{"index": s.index, "kopf": s.kopf, "name": s.name, "einheit": s.einheit,
                         "beispiele": s.beispiele} for s in t.spalten],
            "vorschlag": [v.als_dict() for v in vorschlag],
            "profil": profil is not None,
            "bericht": ap.bericht(thema, id),
        }

    @app.get("/gesund")
    def gesund() -> dict:
        return {"ok": True}

    @app.get("/", response_class=HTMLResponse)
    def seite() -> HTMLResponse:
        return HTMLResponse(seite_mit_versionen(WEB))

    app.mount("/static", StaticFiles(directory=WEB), name="static")

    @app.get("/api/info")
    def info() -> dict:
        return {"app": "ground-tunnel", "version": __version__, "woerterbuch": w.version, "kennung": w.kennung,
                "quellcode": os.environ.get("GROUNDTUNNEL_QUELLCODE", QUELLCODE),
                "groundmodel": (os.environ.get("GROUNDTUNNEL_GROUNDMODEL") or GROUNDMODEL).rstrip("/"),
                "groundml": groundml,
                "beispiel": {"kennung": bsp.KENNUNG, "name": bsp.NAME, "zustand": bsp.zustand(ap.wurzel)}}

    @app.post("/api/beispiel")
    def beispiel_anlegen() -> dict:
        """Den Beispielvortrieb der Ground Family (docs/08) in diesem Arbeitsplatz anlegen und rechnen, wenn er leer
        ist; haelt er das Beispiel schon, bleibt alles, wie es ist. Ueber ein anderes Projekt nie (409)."""
        z = bsp.zustand(ap.wurzel)
        if z == "anderes":
            raise _fehler("Dieser Arbeitsplatz hält ein anderes Projekt. Das Beispiel kommt in einen eigenen: "
                          "python -m groundtunnel server --beispiel", 409)
        if z == "leer":
            try:
                bsp.anlegen(ap.wurzel, w)
            except (FileNotFoundError, ValueError) as e:
                raise _fehler(str(e), 500) from e
        return {"beispiel": bsp.KENNUNG, "angelegt": z == "leer", "zustand": bsp.zustand(ap.wurzel)}

    @app.get("/api/woerterbuch")
    def woerterbuch() -> dict:
        return {
            "version": w.version, "kennung": w.kennung, "schluessel": list(w.schluessel),
            "themen": [{"id": t.id, "name": t.name, "name_en": t.name_en, "beschreibung": t.beschreibung,
                        "zeile": t.zeile, "formate": list(t.formate), "pflicht": [list(p) for p in t.pflicht],
                        "ist_tabelle": t.ist_tabelle, "ist_formular": t.ist_formular, "ist_ergebnis": t.ist_ergebnis,
                        "quelle": t.quelle, "zeitbasis": t.zeitbasis, "reihenfolge": t.reihenfolge} for t in w.themen],
            "groessen": [{"id": g.id, "name": g.name, "name_en": g.name_en, "themen": list(g.themen), "typ": g.typ,
                          "dimension": g.dimension, "einheit": g.einheit,
                          "einheiten": list(w.dimensionen[g.dimension]["einheiten"]) if g.dimension else [],
                          "bereich": list(g.bereich) if g.bereich else None, "mehrfach": g.mehrfach,
                          "werte": list(g.werte), "beschreibung": g.beschreibung, "klasse": g.klasse,
                          "klasse_thema": g.klasse_thema, "rolle": g.rolle, "soll_ist": g.soll_ist} for g in w.groessen()],
        }

    @app.get("/api/karten")
    def erklaerungen() -> dict:
        """Erklaerungen zu Werten und Schritten mit Quelle und Stand, dazu das Glossar (docs/03 §6)."""
        return karten.standard()

    @app.get("/api/stand")
    def stand() -> dict:
        s = ap.stand()
        p = pj.laden(ap.wurzel, w)
        s["projekt"] = {"fehlt": pj.vollstaendig(p, w), "gespeichert": p.geaendert}
        b = ablauf.bericht(ap)
        s["auswertung"] = {k: b.get(k) for k in ("erstellt", "ringe", "fenster", "ringe_im_fenster")} | {
            "veraltet": ablauf.veraltet(ap)} if b else None
        fl = aw.flaechen_laden(ap)
        s["flaechen"] = {"quelle": fl.quelle, "namen": fl.namen} if fl is not None else None
        return s

    @app.get("/api/woerterbuch/katalog.csv")
    def katalog() -> Response:
        import csv
        import io
        zeilen = w.katalog()
        puffer = io.StringIO()
        schreiber = csv.DictWriter(puffer, fieldnames=list(zeilen[0]))
        schreiber.writeheader()
        schreiber.writerows(zeilen)
        return Response(puffer.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"content-disposition": f'attachment; filename="{w.kennung.replace("@", "-")}-katalog.csv"'})

    # --- Projekt und TBM --------------------------------------------------------------------------------------
    def projekt_antwort() -> dict:
        p = pj.laden(ap.wurzel, w)
        return p.als_dict(w) | {"fehlt": pj.vollstaendig(p, w),
                                "gruppen": [{"id": g, "name": n, "felder": list(f)} for g, n, f in pj.GRUPPEN],
                                "parameter": {k: {"standard": v[0], "min": v[1], "max": v[2], "text": v[3]}
                                              for k, v in pj.AUSWERTUNG.items()}}

    @app.get("/api/projekt")
    def projekt_lesen() -> dict:
        return projekt_antwort()

    @app.put("/api/projekt")
    def projekt_schreiben(ein: ProjektEin) -> JSONResponse:
        try:
            p = pj.pruefen(ein.werte, ein.auswertung, w)
        except pj.ProjektFehler as e:
            return JSONResponse({"befunde": e.befunde}, status_code=422)
        pj.speichern(ap.wurzel, p, w)
        return JSONResponse(projekt_antwort())

    # --- Projektdatei (GT53) ----------------------------------------------------------------------------------
    @app.get("/api/projektdatei")
    def projektdatei_uebersicht() -> dict:
        return pd_.uebersicht(ap)

    @app.get("/api/projektdatei/zip")
    def projektdatei_sichern() -> FileResponse:
        """Das ganze Projekt als eine Datei; sie entsteht neben den Daten, nicht im Speicher, und wird danach entfernt."""
        griff, name = tempfile.mkstemp(prefix="groundtunnel-", suffix=".zip")
        os.close(griff)
        weg = BackgroundTask(Path(name).unlink, missing_ok=True)
        try:
            pd_.sichern(ap, Path(name))
        except pd_.ProjektdateiFehler as e:
            Path(name).unlink(missing_ok=True)
            raise _fehler(e, 409) from e
        except BaseException:
            Path(name).unlink(missing_ok=True)
            raise
        return FileResponse(name, media_type="application/zip", filename=pd_.dateiname(ap), background=weg)

    @app.post("/api/projektdatei")
    def projektdatei_oeffnen(datei: UploadFile = File(...)) -> JSONResponse:
        """Eine Projektdatei in diesen Arbeitsordner oeffnen, wenn er kein Projekt haelt (409); 422 mit den Befunden."""
        if not pd_.uebersicht(ap)["frei"]:
            raise _fehler("Dieser Arbeitsordner hält schon ein Projekt; es wird nicht überschrieben. In einen neuen Ordner öffnen: "
                          "python -m groundtunnel projekt-oeffnen <datei> --arbeit <neuer ordner>, dann "
                          "python -m groundtunnel server --arbeit <neuer ordner>", 409)
        try:
            return JSONResponse(pd_.oeffnen(datei.file, ap.wurzel, w))
        except pd_.ProjektdateiFehler as e:
            return JSONResponse({"befunde": e.befunde}, status_code=422)

    # --- Laengsschnitt aus PDF --------------------------------------------------------------------------------
    def pdf_pruefen(id: str, thema: str = "laengsschnitt") -> None:
        try:
            meta = ap.eingabe_meta(thema, id)
        except ArbeitsplatzFehler as e:
            raise _fehler(e) from e
        except FileNotFoundError as e:
            raise _fehler(f"keine Datei {id}", 404) from e
        if meta["endung"] != ".pdf":
            raise _fehler("keine PDF-Datei", 400)

    @app.get("/api/laengsschnitt/pdf/{id}")
    def pdf_analyse(id: str, seite: int = 0) -> dict:
        pdf_pruefen(id)
        try:
            return ablauf.pdf_ansicht(ap, id, seite) | {"bild": f"/api/laengsschnitt/pdf/{id}/bild?seite={seite}",
                                                       "datei": {"id": id, "name": ap.eingabe_meta("laengsschnitt", id)["name"]}}
        except lp.PdfFehler as e:
            raise _fehler(e, 422) from e

    @app.get("/api/laengsschnitt/pdf/{id}/bild")
    def pdf_bild(id: str, seite: int = 0) -> Response:
        pdf_pruefen(id)
        try:
            png, zoom = ablauf.pdf_bild(ap, id, seite)
        except (lp.PdfFehler, IndexError, ValueError) as e:
            raise _fehler(e, 422) from e
        return Response(png, media_type="image/png", headers={"x-zoom": str(zoom)})

    @app.post("/api/laengsschnitt/pdf/{id}/uebernehmen")
    def pdf_uebernehmen(id: str, ein: PdfUebernahme) -> JSONResponse:
        pdf_pruefen(id)
        try:
            b = ablauf.pdf_uebernehmen(ap, id, ein.seite, ein.rollen, ein.unterste, ein.kalibrierung)
        except (lp.PdfFehler, zo.ZuordnungFehler) as e:
            return JSONResponse({"befunde": getattr(e, "befunde", None) or [str(e)]}, status_code=422)
        basis = f"/api/thema/laengsschnitt/datei/{id}/ergebnis"
        return JSONResponse({"bericht": b, "downloads": {art: f"{basis}/{art}" for art in ARTEN}})

    @app.post("/api/laengsschnitt/pdf/{id}/flaechen")
    def pdf_flaechen(id: str, ein: FlaechenUebernahme) -> JSONResponse:
        pdf_pruefen(id)
        try:
            return JSONResponse(ablauf.flaechen_uebernehmen(ap, id, ein.seite, ein.namen, ein.ignorieren))
        except lp.PdfFehler as e:
            return JSONResponse({"befunde": [str(e)]}, status_code=422)

    @app.delete("/api/laengsschnitt/pdf/{id}/flaechen")
    def pdf_flaechen_verwerfen(id: str) -> dict:
        pdf_pruefen(id)
        ablauf.flaechen_verwerfen(ap, id)
        return {"entfernt": id}

    @app.post("/api/laengsschnitt/pdf/{id}/bohrungen")
    def pdf_bohrungen(id: str, ein: BohrungenUebernahme) -> JSONResponse:
        pdf_pruefen(id)
        try:
            b = ablauf.bohrungen_uebernehmen(ap, id, ein.seite, ein.auswahl)
        except (lp.PdfFehler, zo.ZuordnungFehler) as e:
            return JSONResponse({"befunde": getattr(e, "befunde", None) or [str(e)]}, status_code=422)
        basis = f"/api/thema/bohrungen/datei/{id}/ergebnis"
        return JSONResponse({"bericht": b, "downloads": {art: f"{basis}/{art}" for art in ARTEN}})

    # --- Lageplan aus PDF (Thema bohrungen) -------------------------------------------------------------------
    @app.get("/api/lageplan/pdf/{id}")
    def lageplan_analyse(id: str, seite: int = 0) -> dict:
        pdf_pruefen(id, "bohrungen")
        try:
            return ablauf.lageplan_ansicht(ap, id, seite) | {
                "bild": f"/api/lageplan/pdf/{id}/bild?seite={seite}",
                "datei": {"id": id, "name": ap.eingabe_meta("bohrungen", id)["name"]}}
        except lp.PdfFehler as e:
            raise _fehler(e, 422) from e

    @app.get("/api/lageplan/pdf/{id}/bild")
    def lageplan_bild(id: str, seite: int = 0) -> Response:
        pdf_pruefen(id, "bohrungen")
        try:
            png, zoom = ablauf.pdf_bild(ap, id, seite, "bohrungen")
        except (lp.PdfFehler, IndexError, ValueError) as e:
            raise _fehler(e, 422) from e
        return Response(png, media_type="image/png", headers={"x-zoom": str(zoom)})

    @app.get("/api/lageplan/pdf/{id}/ausschnitt")
    def lageplan_ausschnitt(id: str, x0: float, y0: float, x1: float, y1: float, seite: int = 0) -> Response:
        pdf_pruefen(id, "bohrungen")
        if not (x1 > x0 and y1 > y0) or max(x1 - x0, y1 - y0) > 2000:
            raise _fehler("Ausschnitt: x0 < x1, y0 < y1, hoechstens 2000 pt", 400)
        daten, _ = ap.eingabe("bohrungen", id)
        try:
            png = lp.ausschnitt_png(daten, seite, (x0, y0, x1, y1))
        except (lp.PdfFehler, IndexError, ValueError) as e:
            raise _fehler(e, 422) from e
        return Response(png, media_type="image/png")

    @app.post("/api/lageplan/pdf/{id}/uebernehmen")
    def lageplan_uebernehmen(id: str, ein: LageplanUebernahme) -> JSONResponse:
        pdf_pruefen(id, "bohrungen")
        try:
            b = ablauf.lageplan_uebernehmen(ap, id, ein.seite, ein.reihe, ein.auswahl)
        except (lp.PdfFehler, zo.ZuordnungFehler) as e:
            return JSONResponse({"befunde": getattr(e, "befunde", None) or [str(e)]}, status_code=422)
        basis = f"/api/thema/bohrungen/datei/{id}/ergebnis"
        return JSONResponse({"bericht": b, "downloads": {art: f"{basis}/{art}" for art in ARTEN}})

    # --- Auswertung und Modell --------------------------------------------------------------------------------
    @app.post("/api/auswertung")
    def auswertung_rechnen() -> JSONResponse:
        try:
            b = ablauf.auswerten(ap)
        except ValueError as e:
            return JSONResponse({"befunde": [str(e)]}, status_code=422)
        return JSONResponse({"bericht": b})

    @app.get("/api/auswertung")
    def auswertung_lesen() -> dict:
        return {"bericht": ablauf.bericht(ap), "veraltet": ablauf.veraltet(ap), "ansicht": ablauf.gespeicherte_ansicht(ap),
                "dateien": {n: f"/api/auswertung/datei/{n}" for n in ablauf.DATEIEN}}

    @app.get("/api/auswertung/datei/{name}")
    def auswertung_datei(name: str) -> FileResponse:
        try:
            p = ablauf.datei(ap, name)
        except FileNotFoundError as e:
            raise _fehler(f"{name} gibt es nicht (erst auswerten)", 404) from e
        code = pj.laden(ap.wurzel, w).wert("projekt_code", "projekt")
        return FileResponse(p, media_type=ablauf.DATEIEN[name], filename=f"{code}_{name}")

    @app.post("/api/paket/ground-ml/weitergeben")
    def paket_ground_ml_weitergeben(request: Request) -> dict:
        """Paket fuer GroundML eine Stunde unter einem Token bereitstellen und die Adresse, die GroundML damit oeffnet
        (?pkg=<Manifest>, docs/04 §4). Die Seite von GroundML holt die Dateien im Browser."""
        try:
            u = uebergaben.anlegen(ap)
        except paket_ml.PaketMlFehler as err:
            raise _fehler(str(err), 409) from err
        basis = str(request.base_url)
        if request.headers.get("x-forwarded-proto") == "https" and basis.startswith("http://"):
            basis = "https://" + basis[len("http://"):]
        pkg = f"{basis}paket/{u['token']}/ground-package.json"
        return {**u, "pkg": pkg, "groundml": groundml, "ziel": f"{groundml}/?pkg={urllib.parse.quote(pkg, safe='')}"}

    @app.get("/paket/{token}/{pfad:path}")
    def paket_uebergabe_datei(token: str, pfad: str) -> Response:
        """Eine Datei einer Uebergabe, fuer die Seite von GroundML (anderer Ursprung: CORS, ohne Anmeldung)."""
        kopf = {"Access-Control-Allow-Origin": "*", "Cache-Control": "no-store"}
        try:
            inhalt = uebergaben.datei(token, pfad)
        except KeyError as err:
            return JSONResponse({"detail": str(err.args[0] if err.args else err)}, status_code=404, headers=kopf)
        typ = {".json": "application/json", ".parquet": "application/vnd.apache.parquet", ".csv": "text/csv; charset=utf-8"}
        return Response(inhalt, media_type=typ.get(Path(pfad).suffix.lower(), "application/octet-stream"), headers=kopf)

    @app.get("/api/paket/ground-ml")
    def paket_ground_ml() -> Response:
        """Paket fuer GroundML als ZIP (docs/04 §5): in Orange mit Ground-Paket → ZIP … oder python -m groundml lernen."""
        try:
            daten, e = paket_ml.zip_erzeugen(ap)
        except paket_ml.PaketMlFehler as err:
            raise _fehler(str(err), 409) from err
        name = f"{e['manifest']['project']}_ground-ml.zip"
        return Response(daten, media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="{name}"', "x-hinweise": str(len(e["hinweise"]))})

    @app.post("/api/thema/{thema}/datei")
    async def hochladen(thema: str, datei: UploadFile = File(...)) -> dict:
        daten = await datei.read(max_bytes() + 1)
        try:
            id = ap.eingabe_speichern(thema, datei.filename or "", daten)
        except ArbeitsplatzFehler as e:
            raise _fehler(e) from e
        return vorschau(thema, id)

    @app.get("/api/thema/{thema}/datei/{id}/vorschau")
    def vorschau_route(thema: str, id: str, blatt: str | None = None, kopfzeile: int | None = None) -> dict:
        return vorschau(thema, id, blatt, kopfzeile)

    @app.post("/api/thema/{thema}/datei/{id}/uebernehmen")
    def uebernehmen(thema: str, id: str, ein: Uebernahme) -> JSONResponse:
        t = tabelle(thema, id, ein.blatt, ein.kopfzeile)
        zuordnungen = [zo.Zuordnung(z.spalte, z.groesse, z.einheit or None, (z.instanz or "").strip() or None,
                                    tuple(s.strip()[:20] for s in z.fehlwerte if s.strip()))
                       for z in ein.zuordnung]
        try:
            e = nz.anwenden(t, thema, zuordnungen, w)
        except zo.ZuordnungFehler as f:
            return JSONResponse({"befunde": f.befunde}, status_code=422)
        ap.ergebnis_speichern(thema, id, e)
        if ein.profil_speichern:
            ap.profil_speichern(thema, t, zuordnungen)
        basis = f"/api/thema/{thema}/datei/{id}/ergebnis"
        return JSONResponse({"bericht": e.bericht,
                             "downloads": {art: f"{basis}/{art}" for art in ARTEN}})

    @app.get("/api/thema/{thema}/datei/{id}/ergebnis/{art}")
    def ergebnis(thema: str, id: str, art: str) -> FileResponse:
        if art not in ARTEN:
            raise _fehler(f"unbekannte Art {art!r}", 404)
        try:
            p = ap.ergebnis_pfade(thema, id)[art]
            try:
                name = ap.eingabe_meta(thema, id)["name"]
            except FileNotFoundError:               # abgeleitet aus einer Datei eines anderen Themas
                b = ap.bericht(thema, id)
                if b is None:
                    raise
                name = b.get("datei") or id
        except ArbeitsplatzFehler as e:
            raise _fehler(e) from e
        except FileNotFoundError as e:
            raise _fehler(f"keine Datei {id}", 404) from e
        if not p.is_file():
            raise _fehler("noch nicht übernommen", 404)
        endung = {"parquet": ".parquet", "csv": ".csv", "bericht": ".bericht.json"}[art]
        return FileResponse(p, media_type=ARTEN[art], filename=f"{thema}_{Path(name).stem}{endung}")

    @app.delete("/api/thema/{thema}/datei/{id}")
    def entfernen(thema: str, id: str) -> dict:
        try:
            ap.entfernen(thema, id)
        except ArbeitsplatzFehler as e:
            raise _fehler(e) from e
        except FileNotFoundError as e:
            raise _fehler(f"keine Datei {id}", 404) from e
        return {"entfernt": id}

    def paket(name: str, daten: bytes, quelle: str = "") -> dict:
        """Paket pruefen; ist es gueltig, werden seine Tabellen Eingaben der Themen (docs/04 §4, GT23)."""
        try:
            pruefung = ap.paket_uebernehmen(name, daten, quelle)
            if pruefung["gueltig"]:
                pruefung["themen"] = ablauf.paket_themen_uebernehmen(ap, pruefung)
        except ArbeitsplatzFehler as e:
            raise _fehler(e) from e
        except (el.EinlesenFehler, zo.ZuordnungFehler) as e:
            raise _fehler(f"Tabelle im Paket nicht lesbar: {getattr(e, 'befunde', None) or e}", 422) from e
        return pruefung

    @app.post("/api/baugrundmodell")
    async def baugrundmodell(datei: UploadFile = File(...)) -> dict:
        return paket(datei.filename or "", await datei.read())

    @app.post("/api/baugrundmodell/dateien")
    async def baugrundmodell_dateien(pfade: str = Form(...), quelle: str = Form(""),
                                     dateien: list[UploadFile] = File(...)) -> dict:
        """Das Paket als einzelne Dateien: die Seite hat sie mit ?pkg=<Manifest> bei Ground Model abgeholt (der Server
        selbst holt nichts, GT10). pfade: JSON-Liste der Pfade im Paket, in der Reihenfolge der Dateien."""
        try:
            namen = json.loads(pfade)
        except json.JSONDecodeError as e:
            raise _fehler("pfade ist keine JSON-Liste") from e
        if not isinstance(namen, list) or len(namen) != len(dateien) or not all(isinstance(n, str) for n in namen):
            raise _fehler("pfade und dateien passen nicht zusammen")
        puffer = io.BytesIO()
        with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
            for n, f in zip(namen, dateien):
                z.writestr(n, await f.read())
        return paket("ground-package.zip", puffer.getvalue(), quelle[:500])

    @app.delete("/api/baugrundmodell/{id}")
    def baugrundmodell_entfernen(id: str) -> dict:
        try:
            weg = ablauf.paket_entfernen(ap, id)
        except ArbeitsplatzFehler as e:
            raise _fehler(e) from e
        except FileNotFoundError as e:
            raise _fehler(f"kein Paket {id}", 404) from e
        return {"entfernt": id, "eingaben": [{"thema": t, "id": i} for t, i in weg]}

    return app


def starten(port: int = 8600, host: str = "127.0.0.1", arbeit: str | None = None) -> None:
    import uvicorn
    if host not in ("127.0.0.1", "localhost", "::1") and not os.environ.get("GROUNDTUNNEL_PASSWORT"):
        print("Achtung: im Netz erreichbar, aber ohne GROUNDTUNNEL_PASSWORT - jeder kann die Daten sehen und aendern.")
    uvicorn.run(app_bauen(arbeit), host=host, port=port)
