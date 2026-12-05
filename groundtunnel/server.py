"""Seite und API der Eingaben: eine Sektion je Thema (docs/02 §7).

Start: python -m groundtunnel server [--port 8600] [--arbeit <ordner>]. Ohne Netz nach aussen (GT10); mit
GROUNDTUNNEL_PASSWORT verlangt jede Anfrage ausser /gesund HTTP Basic (Benutzer GROUNDTUNNEL_BENUTZER, Standard
'groundtunnel').
"""
from __future__ import annotations

import base64
import hmac
import os
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from . import einlesen as el
from . import normalisieren as nz
from . import zuordnung as zo
from .arbeitsplatz import Arbeitsplatz, ArbeitsplatzFehler, standard_wurzel
from .woerterbuch import Woerterbuch, standard

WEB = Path(__file__).resolve().parent / "web"
QUELLCODE = "https://github.com/martinpazmino/GroundTunnel"
ARTEN = {"parquet": "application/vnd.apache.parquet", "csv": "text/csv; charset=utf-8",
         "bericht": "application/json"}


class ZuordnungEin(BaseModel):
    spalte: int = Field(ge=0)
    groesse: str
    einheit: str | None = None
    instanz: str | None = Field(default=None, max_length=60)


class Uebernahme(BaseModel):
    blatt: str | None = None
    kopfzeile: int | None = Field(default=None, ge=1)
    zuordnung: list[ZuordnungEin]
    profil_speichern: bool = True


def _fehler(e: Exception, code: int = 400) -> HTTPException:
    return HTTPException(code, detail=str(e))


def app_bauen(arbeit: Path | str | None = None, w: Woerterbuch | None = None) -> FastAPI:
    w = w or standard()
    ap = Arbeitsplatz(arbeit or standard_wurzel(), w)
    app = FastAPI(title="GroundTunnel", version=__version__, docs_url=None, redoc_url=None)
    passwort = os.environ.get("GROUNDTUNNEL_PASSWORT")
    benutzer = os.environ.get("GROUNDTUNNEL_BENUTZER", "groundtunnel")

    @app.middleware("http")
    async def anmeldung(request: Request, call_next):
        if passwort and request.url.path != "/gesund":
            kopf = request.headers.get("authorization", "")
            erwartet = "Basic " + base64.b64encode(f"{benutzer}:{passwort}".encode()).decode()
            if not hmac.compare_digest(kopf.encode(), erwartet.encode()):
                return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="GroundTunnel"'})
        return await call_next(request)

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

    @app.get("/")
    def seite() -> FileResponse:
        return FileResponse(WEB / "index.html", media_type="text/html; charset=utf-8")

    app.mount("/static", StaticFiles(directory=WEB), name="static")

    @app.get("/api/info")
    def info() -> dict:
        return {"app": "ground-tunnel", "version": __version__, "woerterbuch": w.version, "kennung": w.kennung,
                "quellcode": os.environ.get("GROUNDTUNNEL_QUELLCODE", QUELLCODE)}

    @app.get("/api/woerterbuch")
    def woerterbuch() -> dict:
        return {
            "version": w.version, "kennung": w.kennung, "schluessel": list(w.schluessel),
            "themen": [{"id": t.id, "name": t.name, "name_en": t.name_en, "beschreibung": t.beschreibung,
                        "zeile": t.zeile, "formate": list(t.formate), "pflicht": [list(p) for p in t.pflicht],
                        "ist_tabelle": t.ist_tabelle, "reihenfolge": t.reihenfolge} for t in w.themen],
            "groessen": [{"id": g.id, "name": g.name, "name_en": g.name_en, "themen": list(g.themen), "typ": g.typ,
                          "dimension": g.dimension, "einheit": g.einheit,
                          "einheiten": list(w.dimensionen[g.dimension]["einheiten"]) if g.dimension else [],
                          "bereich": list(g.bereich) if g.bereich else None, "mehrfach": g.mehrfach,
                          "werte": list(g.werte), "beschreibung": g.beschreibung} for g in w.groessen()],
        }

    @app.get("/api/stand")
    def stand() -> dict:
        return ap.stand()

    @app.post("/api/thema/{thema}/datei")
    async def hochladen(thema: str, datei: UploadFile = File(...)) -> dict:
        daten = await datei.read()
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
        zuordnungen = [zo.Zuordnung(z.spalte, z.groesse, z.einheit or None, (z.instanz or "").strip() or None)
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
            meta = ap.eingabe_meta(thema, id)
            p = ap.ergebnis_pfade(thema, id)[art]
        except ArbeitsplatzFehler as e:
            raise _fehler(e) from e
        except FileNotFoundError as e:
            raise _fehler(f"keine Datei {id}", 404) from e
        if not p.is_file():
            raise _fehler("noch nicht übernommen", 404)
        endung = {"parquet": ".parquet", "csv": ".csv", "bericht": ".bericht.json"}[art]
        return FileResponse(p, media_type=ARTEN[art], filename=f"{thema}_{Path(meta['name']).stem}{endung}")

    @app.delete("/api/thema/{thema}/datei/{id}")
    def entfernen(thema: str, id: str) -> dict:
        try:
            ap.entfernen(thema, id)
        except ArbeitsplatzFehler as e:
            raise _fehler(e) from e
        except FileNotFoundError as e:
            raise _fehler(f"keine Datei {id}", 404) from e
        return {"entfernt": id}

    @app.post("/api/baugrundmodell")
    async def baugrundmodell(datei: UploadFile = File(...)) -> dict:
        try:
            return ap.paket_uebernehmen(datei.filename or "", await datei.read())
        except ArbeitsplatzFehler as e:
            raise _fehler(e) from e

    @app.delete("/api/baugrundmodell/{id}")
    def baugrundmodell_entfernen(id: str) -> dict:
        try:
            ap.paket_entfernen(id)
        except ArbeitsplatzFehler as e:
            raise _fehler(e) from e
        except FileNotFoundError as e:
            raise _fehler(f"kein Paket {id}", 404) from e
        return {"entfernt": id}

    return app


def starten(port: int = 8600, host: str = "127.0.0.1", arbeit: str | None = None) -> None:
    import uvicorn
    uvicorn.run(app_bauen(arbeit), host=host, port=port)
