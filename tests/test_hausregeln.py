"""Hausregeln als Pruefungen (GT2, wie GroundModel docs/31): eine Regel ist eine Pruefung, keine Zeile Prosa.

Jede Regel prueft das Repository und zeigt an einem schlechten Beispiel, dass sie greift.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from groundtunnel import WURZEL

CODE = WURZEL / "groundtunnel"


def dateien_im_repo() -> list[str]:
    """Versionierte und neue, nicht ignorierte Dateien (relativ zur Wurzel)."""
    r = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=WURZEL,
                       capture_output=True, text=True, check=True)
    return [z for z in r.stdout.splitlines() if z and (WURZEL / z).exists()]


def python_dateien() -> list[Path]:
    return sorted(CODE.rglob("*.py"))


# GT7: Projektdaten (Exporte der TBM, Schichtberichte, Gutachten, Ergebnisse) nie im Repository.
DATENENDUNGEN = {".xlsx", ".xlsm", ".xls", ".csv", ".parquet", ".feather", ".pdf"}


# Einzige Ausnahme: die Dateien des erfundenen Beispielvortriebs (GT27) unter beispiel/, jede mit ihrer sha256 im
# Manifest des Beispiels (dem Manifest, das die App beim Lesen prueft). Eine andere Datei, auch unter beispiel/, oder
# eine geaenderte ist ein Fund.
def beispiel_dateien(wurzel: Path = WURZEL) -> dict[str, str]:
    out = {}
    for m in sorted((wurzel / "beispiel").rglob("ground-package.json")):
        d = json.loads(m.read_text(encoding="utf-8"))
        if d.get("project") != "beispielvortrieb":
            continue
        for f in d.get("files", []):
            out[(m.parent / f["path"]).relative_to(wurzel).as_posix()] = f["sha256"]
    return out


def _sha(d: str) -> str:
    return hashlib.sha256((WURZEL / d).read_bytes()).hexdigest()


def projektdaten(dateien: list[str], beispiel: dict[str, str] | None = None, sha=_sha) -> list[str]:
    beispiel = beispiel or {}
    return [d for d in dateien if Path(d).suffix.lower() in DATENENDUNGEN
            and not (d.startswith("beispiel/") and d in beispiel and sha(d) == beispiel[d])]


def test_keine_projektdaten_im_repository():
    assert projektdaten(dateien_im_repo(), beispiel_dateien()) == []


def umgewandelt(check_attr: str) -> list[str]:
    """Dateien, deren Zeilenenden Git umwandeln duerfte (Ausgabe von git check-attr text)."""
    return [z.rsplit(": text: ", 1)[0] for z in check_attr.splitlines() if not z.endswith(": text: unset")]


def test_beispiel_ohne_zeilenumwandlung():
    """Die Dateien des Beispiels stehen mit sha256 im Manifest; mit core.autocrlf (Windows) wandelte Git ihre
    Zeilenenden um, und das Paket war ungueltig. .gitattributes muss text fuer jede abschalten."""
    dateien = [d for d in dateien_im_repo() if d.startswith("beispiel/")]
    aus = subprocess.run(["git", "check-attr", "text", "--", *dateien], cwd=WURZEL, capture_output=True, text=True,
                         check=True).stdout
    assert dateien and umgewandelt(aus) == []


def test_zeilenumwandlung_pruefung_greift():
    assert umgewandelt("beispiel/a.json: text: unset\nbeispiel/b.csv: text: unspecified\nc.md: text: set\n") == [
        "beispiel/b.csv", "c.md"]


def test_projektdaten_pruefung_greift():
    assert projektdaten(["a/vortrieb.XLSX", "b/schicht.csv", "c/ringe.parquet", "docs/x.md"]) == [
        "a/vortrieb.XLSX", "b/schicht.csv", "c/ringe.parquet"]
    # unter beispiel/ nur, was das Manifest mit derselben sha256 nennt
    erlaubt = {"beispiel/p/a.csv": "aa", "beispiel/p/b.csv": "bb", "x/c.csv": "aa"}
    assert projektdaten(["beispiel/p/a.csv", "beispiel/p/b.csv", "beispiel/p/neu.csv", "x/c.csv"], erlaubt,
                        sha=lambda d: "aa") == ["beispiel/p/b.csv", "beispiel/p/neu.csv", "x/c.csv"]


# GT9: nichts still verschlucken. Ein except ohne Typ oder mit leerem Rumpf versteckt einen Fehler.
def verschluckt(quelltext: str) -> list[int]:
    zeilen = []
    for k in ast.walk(ast.parse(quelltext)):
        if not isinstance(k, ast.ExceptHandler):
            continue
        leer = all(isinstance(s, (ast.Pass, ast.Continue)) or
                   (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)) for s in k.body)
        if k.type is None or leer:
            zeilen.append(k.lineno)
    return zeilen


def test_nichts_still_verschluckt():
    befunde = {str(p.relative_to(WURZEL)): z for p in python_dateien() if (z := verschluckt(p.read_text("utf-8")))}
    assert befunde == {}


def test_verschluckt_pruefung_greift():
    assert verschluckt("try:\n    x()\nexcept ValueError:\n    pass\n") == [3]
    assert verschluckt("try:\n    x()\nexcept:\n    raise\n") == [3]
    assert verschluckt("for i in y:\n    try:\n        x()\n    except KeyError:\n        continue\n") == [4]
    assert verschluckt("try:\n    x()\nexcept ValueError as e:\n    melden(e)\n") == []


# Umgebungsvariablen tragen den Namen der App (wie GroundModel X27): GROUNDTUNNEL_* oder PORT.
UMGEBUNG = re.compile(r"""(?:os\.environ\.get|os\.getenv|os\.environ\.setdefault)\(\s*["']([^"']+)["']"""
                      r"""|os\.environ\[\s*["']([^"']+)["']\s*\]""")


def fremde_umgebungsvariablen(quelltext: str) -> list[str]:
    namen = [a or b for a, b in UMGEBUNG.findall(quelltext)]
    return [n for n in namen if not (n.startswith("GROUNDTUNNEL_") or n == "PORT")]


def test_umgebungsvariablen_tragen_den_app_namen():
    befunde = {str(p.relative_to(WURZEL)): n for p in python_dateien()
               if (n := fremde_umgebungsvariablen(p.read_text("utf-8")))}
    assert befunde == {}


def test_umgebung_pruefung_greift():
    text = 'a = os.environ.get("DATA_DIR")\nb = os.getenv("GROUNDTUNNEL_ARBEIT")\nc = os.environ["PORT"]\n' \
           'd = os.environ[\'SECRET\']\n'
    assert fremde_umgebungsvariablen(text) == ["DATA_DIR", "SECRET"]


# GT10: kein Netz in GroundTunnel 0.1; braucht es spaeter Netz, dann nur ueber ein Modul netz.py.
NETZ = ("requests", "httpx", "urllib.request", "urllib3", "http.client", "socket", "aiohttp", "ftplib", "smtplib")


def netzimporte(quelltext: str) -> list[str]:
    namen = []
    for k in ast.walk(ast.parse(quelltext)):
        if isinstance(k, ast.Import):
            namen += [a.name for a in k.names]
        elif isinstance(k, ast.ImportFrom) and k.module:
            namen += [k.module] + [f"{k.module}.{a.name}" for a in k.names]
    return sorted({n for n in namen if any(n == m or n.startswith(m + ".") for m in NETZ)})


def test_netz_nur_ueber_netz_py():
    befunde = {str(p.relative_to(WURZEL)): n for p in python_dateien()
               if p.name != "netz.py" and (n := netzimporte(p.read_text("utf-8")))}
    assert befunde == {}


def test_netz_pruefung_greift():
    assert netzimporte("import requests\nfrom urllib import request\nimport json\n") == [
        "requests", "urllib.request"]
    assert netzimporte("from http.client import HTTPSConnection\n") == ["http.client", "http.client.HTTPSConnection"]


# Keine Geheimnisse und keine Kennungen von Sprachmodellen in Dateien des Repositorys (wie GroundModel).
GEHEIM = [re.compile(p) for p in (r"sk-ant-[A-Za-z0-9_-]{16,}", r"\bsk-[A-Za-z0-9]{32,}", r"AKIA[0-9A-Z]{16}",
                                   r"\bghp_[A-Za-z0-9]{30,}", r"\bAIza[0-9A-Za-z_-]{30,}")]
MODELL = re.compile(r"\b(?:claude-(?:opus|sonnet|haiku|fable)|gemini-\d|gpt-\d)[\w.-]*", re.I)
TEXTENDUNGEN = {".py", ".md", ".json", ".toml", ".txt", ".yml", ".yaml", ".html", ".js", ".css", ""}


def geheimnisse(text: str) -> list[str]:
    return [m.group(0) for r in [*GEHEIM, MODELL] for m in r.finditer(text)]


def test_keine_geheimnisse_oder_modellkennungen():
    befunde = {}
    for d in dateien_im_repo():
        p = WURZEL / d
        if p.suffix.lower() in TEXTENDUNGEN and p.is_file() and (g := geheimnisse(p.read_text("utf-8", "replace"))):
            befunde[d] = g
    assert befunde == {}


def test_geheimnis_pruefung_greift():
    kennung = "claude" + "-opus-9-9"
    schluessel = "sk-" + "ant-" + "x" * 20
    assert geheimnisse(f"model = '{kennung}'\nkey = '{schluessel}'\n") == [schluessel, kennung]
    assert geheimnisse("Co-Authored-By: Claude (ein Modell)\n") == []


# Doku als verlinkte Notizen (wie GroundModel): Kopf mit title, eine Zeile 'Up:', keine toten relativen Links.
LINK = re.compile(r"\]\(([^)\s]+?)(?:#[^)\s]*)?\)")


def tote_links(pfad: Path, text: str) -> list[str]:
    tot = []
    for ziel in LINK.findall(text):
        if re.match(r"^[a-z]+:", ziel) or ziel.startswith("#"):
            continue
        if not (pfad.parent / ziel).exists():
            tot.append(ziel)
    return tot


def doku_kopf(text: str) -> list[str]:
    befunde = []
    kopf = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not kopf or not re.search(r"^title:", kopf.group(1), re.M):
        befunde.append("Kopf (frontmatter) mit title fehlt")
    if not re.search(r"^Up: ", text, re.M):
        befunde.append("Zeile 'Up:' fehlt")
    return befunde


def markdown_dateien() -> list[Path]:
    return [WURZEL / d for d in dateien_im_repo() if d.endswith(".md")]


def test_keine_toten_links():
    befunde = {str(p.relative_to(WURZEL)): t for p in markdown_dateien() if (t := tote_links(p, p.read_text("utf-8")))}
    assert befunde == {}


def test_doku_hat_kopf_und_up():
    befunde = {str(p.relative_to(WURZEL)): b for p in sorted((WURZEL / "docs").glob("*.md"))
               if (b := doku_kopf(p.read_text("utf-8")))}
    assert befunde == {}


def test_doku_pruefung_greift(tmp_path):
    (tmp_path / "da.md").write_text("x", encoding="utf-8")
    text = "[a](da.md) [b](fehlt.md#abschnitt) [c](https://example.org) [d](da.md#x) [e](#oben)"
    assert tote_links(tmp_path / "notiz.md", text) == ["fehlt.md"]
    assert doku_kopf("# Titel\n") == ["Kopf (frontmatter) mit title fehlt", "Zeile 'Up:' fehlt"]
    assert doku_kopf("---\ntitle: x\n---\n\nUp: [Index](README.md)\n") == []


@pytest.mark.parametrize("datei", ["README.md", "CLAUDE.md", "CONTRIBUTING.md", "LICENSE", "CHANGELOG.md"])
def test_grunddateien_vorhanden(datei):
    assert (WURZEL / datei).is_file()


def test_lizenz_ist_agpl():
    """GT1: AGPL-3.0-or-later wie GroundModel."""
    assert "GNU AFFERO GENERAL PUBLIC LICENSE" in (WURZEL / "LICENSE").read_text("utf-8")
    assert "AGPL-3.0-or-later" in (WURZEL / "README.md").read_text("utf-8")
