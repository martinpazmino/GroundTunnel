"""Kommandozeile: python -m groundtunnel <befehl> (README, docs/03, docs/04)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from . import paket as pk
from .woerterbuch import WoerterbuchFehler, laden


def _woerterbuch(args: argparse.Namespace) -> int:
    w = laden(args.datei)
    if args.format == "csv":
        import csv
        zeilen = [z for z in w.katalog() if not args.thema or z["thema"] == args.thema]
        schreiber = csv.DictWriter(sys.stdout, fieldnames=list(zeilen[0]), lineterminator="\n")
        schreiber.writeheader()
        schreiber.writerows(zeilen)
        return 0
    if args.format == "markdown":
        print(markdown_tabellen(w))
        return 0
    themen = [w.thema(args.thema)] if args.thema else w.themen
    print(f"ground-dict {w.version} ({w.kennung})")
    for t in themen:
        print(f"\n{t.reihenfolge}. {t.name} [{t.id}] – {t.beschreibung}")
        if not w.groessen(t.id):
            print("   Paket, keine Zuordnung")
            continue
        pflicht = " oder ".join(" + ".join(g) for g in t.pflicht)
        print(f"   Zeile: {t.zeile}; Quelle: {t.quelle}; Zeitbasis: {t.zeitbasis}; Pflicht: {pflicht}")
        for g in w.groessen(t.id):
            einheit = f" [{g.einheit}]" if g.einheit else ""
            mehr = " (mehrfach)" if g.mehrfach else ""
            print(f"   - {g.id}{einheit}: {g.name}, {g.typ}{mehr}; {g.klasse_in(t.id)}, {g.rolle}")
    return 0


def markdown_tabellen(w) -> str:
    """Die Tabellen von docs/03 §2 und §3, aus dem Woerterbuch erzeugt."""
    out = ["| # | Thema | One row is | Source | Time base | Required (one group) | Größen |", "|---|---|---|---|---|---|---|"]
    for t in w.themen:
        pflicht = " or ".join(" + ".join(f"`{g}`" for g in gr) for gr in t.pflicht) or "— (package)"
        out.append(f"| {t.reihenfolge} | **{t.name}** (`{t.id}`, {t.name_en}) | {t.zeile} | {t.quelle} | {t.zeitbasis} "
                   f"| {pflicht} | {len(w.groessen(t.id))} |")
    out += ["", "| Id | Name | English | Type | Unit | Range | Class | Role | Themen |",
            "|---|---|---|---|---|---|---|---|---|"]
    for g in w.groessen():
        typ = g.typ + (" (mehrfach)" if g.mehrfach else "")
        if g.werte:
            typ += ": " + ", ".join(f"`{k}`" for k in g.werte)
        bereich = f"{g.bereich[0]:g} … {g.bereich[1]:g}" if g.bereich else "—"
        klasse = g.klasse + "".join(f"; {t}: {k}" for t, k in g.klasse_thema.items())
        rolle = g.rolle + (f" ({g.soll_ist})" if g.soll_ist else "")
        out.append(f"| `{g.id}` | {g.name} | {g.name_en} | {typ} | {g.einheit or '—'} | {bereich} | {klasse} | {rolle} "
                   f"| {', '.join(g.themen)} |")
    return "\n".join(out)


def _paket_pruefen(args: argparse.Namespace) -> int:
    try:
        m = pk.lesen(args.manifest, pruefe=False)
    except (OSError, json.JSONDecodeError) as e:
        print(f"nicht lesbar: {e}", file=sys.stderr)
        return 2
    p = Path(args.manifest)
    befunde = pk.pruefen(m, p if p.is_dir() else p.parent)
    for b in befunde:
        print(f"✗ {b}")
    if not befunde:
        print(f"✓ {m['package']} von {m['from']} für {m['next']}: {len(m['files'])} Dateien, {len(m['inherits'])} geerbt")
    return 1 if befunde else 0


def _vorschlag(args: argparse.Namespace) -> int:
    from .einlesen import EinlesenFehler, datei_lesen
    from .zuordnung import vorschlagen
    w = laden()
    try:
        t = datei_lesen(args.datei, w, blatt=args.blatt, kopfzeile=args.kopfzeile)
    except EinlesenFehler as e:
        print(f"nicht lesbar: {e}", file=sys.stderr)
        return 2
    print(f"{t.datei}: Blatt {t.blatt or '-'}, Kopf in Zeile {t.kopfzeile}, {len(t.zeilen)} Datenzeilen")
    for v in vorschlagen(t, args.thema, w):
        ziel = f"{v.groesse}[{v.instanz}]" if v.instanz else (v.groesse or "—")
        einheit = f" aus {v.einheit}" if v.einheit else ""
        print(f"  {v.kopf[:40]:40} -> {ziel}{einheit} ({v.sicherheit}): {v.grund}")
        for h in v.hinweise:
            print(f"  {'':40}    ⚑ {h}")
    print("Ein Vorschlag, keine Übernahme: bestätigen in der Seite (python -m groundtunnel server).")
    return 0


def _stapel(args: argparse.Namespace) -> int:
    """Grosse Exporte (CSV oder ZIP) in Bloecken nach Parquet (GT33)."""
    from . import stapel
    b = stapel.einlesen(args.quellen, args.thema, args.ziel, laden(), profil=args.profil, block=args.block)
    z = b["zeilen"]
    print(f"{len(b['quellen'])} Dateien, {z['uebernommen']} Zeilen in {b['teile']} Teilen, {z['markiert']} markiert "
          f"→ {args.ziel}")
    if "zeit" in b:
        q = b["zeit"]
        print(f"  Zeit {q.get('von')} – {q.get('bis')}, Abstand {q.get('abstand_median_s')} s, "
              f"{q.get('luecken')} Lücken, {q.get('ruecklaeufig')} Rückschritte")
    return 0


def _berichte(args: argparse.Namespace) -> int:
    """Maschinenberichte (PDF) → Ringliste fuer das Thema ringbau (GT36)."""
    from . import maschinenberichte as mb
    berichte, uebergangen = mb.ordner_lesen(args.quellen)
    df = mb.ringliste(berichte, nummer_ist_ring=args.nummer_ist_ring, versatz=args.versatz)
    if df.empty:
        print("keine Maschinenberichte erkannt", file=sys.stderr)
        return 2
    ziel = Path(args.ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    aus = df.copy()
    for c in ("Vortrieb Beginn", "Vortrieb Ende", "Ringbau Beginn", "Ringbau Ende"):
        aus[c] = aus[c].map(lambda v: v.strftime("%d.%m.%Y %H:%M:%S") if hasattr(v, "strftime") else "")
    aus.to_csv(ziel, index=False, encoding="utf-8")
    zweifel = int((df["Zweifel"] != "").sum())
    ringe = df["Ring"].dropna()
    print(f"{len(df)} Berichte gelesen, {len(uebergangen)} PDF übergangen, "
          + (f"Ringe {int(ringe.min())}–{int(ringe.max())}" if len(ringe) else "ohne Ringnummer (--nummer-ist-ring "
             "oder --versatz)") + f", {zweifel} mit Zweifel → {ziel}")
    return 0


def _alarme(args: argparse.Namespace) -> int:
    """Alarmberichte (PDF) → CSV fuer das Thema ereignisse (GT39)."""
    import pandas as pd
    from . import maschinenberichte as mb
    dateien: list[Path] = []
    for q in map(Path, args.quellen):
        dateien += sorted(q.glob("*.pdf")) if q.is_dir() else [q]
    teile, unlesbar, uebergangen = [], [], []
    for d in dateien:
        df, u = mb.alarme_lesen(d.read_bytes(), d.name)
        if df.empty and not u:
            uebergangen.append(d.name)
        teile.append(df)
        unlesbar += u
    alle = pd.concat([x for x in teile if not x.empty], ignore_index=True) if any(not x.empty for x in teile) else None
    if alle is None:
        print("keine Meldungen erkannt", file=sys.stderr)
        return 2
    alle = alle.sort_values("Beginn", kind="stable").reset_index(drop=True)
    ziel = Path(args.ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_bytes(mb.alarme_csv(alle))
    print(f"{len(alle)} Meldungen aus {len(dateien) - len(uebergangen)} Berichten, {len(uebergangen)} PDF übergangen, "
          f"{len(unlesbar)} Zeilen nicht lesbar → {ziel}")
    for u in unlesbar[:20]:
        print(f"  nicht lesbar: {u}")
    return 0


def _zyklen(args: argparse.Namespace) -> int:
    """Ringliste (Thema ringbau) aus den Zyklen eines Datenloggers mit Zeit und Betriebsart oder Signalen (GT31)."""
    from datetime import datetime as dt
    import pandas as pd
    from . import normalisieren as nz, zyklen as zk
    from .einlesen import EinlesenFehler, datei_lesen
    from .zuordnung import Zuordnung, vorschlagen
    w = laden()
    try:
        t = datei_lesen(args.datei, w)
    except EinlesenFehler as e:
        print(f"nicht lesbar: {e}", file=sys.stderr)
        return 2
    zs = [Zuordnung(v.spalte, v.groesse, v.einheit, v.instanz) for v in vorschlagen(t, "tbm_sensoren", w) if v.groesse]
    tbm = nz.anwenden(t, "tbm_sensoren", zs, w).daten
    anker = []
    for a in args.anker:
        ring, _, zeit = a.partition("=")
        anker.append((int(ring), dt.fromisoformat(zeit.strip())))
    z, hinweise = zk.ringe_aus_zyklen(zk.zyklen(tbm, luecke_s=args.luecke_s), anker)
    fmt = "%d.%m.%Y %H:%M:%S"
    aus = {"Ring": z["ring"], "Zyklus": z["zyklus"]}
    for spalte, name in (("vortrieb_beginn", "Vortrieb Beginn"), ("vortrieb_ende", "Vortrieb Ende"),
                         ("ringbau_beginn", "Ringbau Beginn"), ("ringbau_ende", "Ringbau Ende")):
        aus[name] = pd.to_datetime(z[spalte]).dt.strftime(fmt)
    aus["Zweifel"] = z["zweifel"]
    ziel = Path(args.ziel)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(aus).to_csv(ziel, index=False, encoding="utf-8")
    zweifel = int((z["zweifel"] != "").sum())
    print(f"{len(z)} Zyklen, Ringe {int(z['ring'].min())}–{int(z['ring'].max())}, {int(z['verpasst'].sum())} in Lücken "
          f"geschätzt, {zweifel} mit Zweifel → {ziel} (als Thema ringbau übernehmen)")
    for h in hinweise:
        print(f"  ⚑ {h}")
    return 0


def _demo(args: argparse.Namespace) -> int:
    from . import ablauf, demo
    ap = demo.anlegen(args.arbeit, pdf=not args.ohne_pdf)
    print(f"P00 (synthetisch) in {ap.wurzel}: Projekt, Längsschnitt, Trasse, Bohrungen, Ringe, TBM-Daten übernommen")
    if args.rechnen:
        b = ablauf.auswerten(ap)
        haupt = f"±{b['parameter']['fenster_halbbreite']:g}"
        print(f"{b['ringe']} Ringe, Fenster {haupt} m: {b['fenster'][haupt]['referenz']} von {b['fenster'][haupt]['gesamt']} "
              f"als Referenz, Modell mit {b['modell']['koerper']} Körpern")
    print(f"Ansehen: python -m groundtunnel server --arbeit {ap.wurzel}")
    return 0


def _auswerten(args: argparse.Namespace) -> int:
    from . import ablauf
    from .arbeitsplatz import Arbeitsplatz, standard_wurzel
    ap = Arbeitsplatz(args.arbeit or standard_wurzel(), laden())
    b = ablauf.auswerten(ap)
    print(json.dumps({k: b[k] for k in ("ringe", "lage_der_ringe", "achshoehe", "boden", "fenster", "hinweise")},
                     ensure_ascii=False, indent=2))
    return 0


def _export(args: argparse.Namespace) -> int:
    from .arbeitsplatz import standard_wurzel
    from .export import ExportFehler, exportieren
    try:
        e = exportieren(args.arbeit or standard_wurzel(), args.ziel, frag=not args.ohne_frag, titel=args.titel)
    except ExportFehler as err:
        print(str(err), file=sys.stderr)
        return 2
    print(f"{e['ziel']}: " + ", ".join(e["dateien"]))
    for h in e["hinweise"]:
        print(f"  ⚑ {h}")
    return 0


def _paket_ml(args: argparse.Namespace) -> int:
    from .arbeitsplatz import Arbeitsplatz, standard_wurzel
    from .paket_ml import PaketMlFehler, schreiben
    ap = Arbeitsplatz(args.arbeit or standard_wurzel(), laden())
    try:
        e = schreiben(ap, args.ziel)
    except (PaketMlFehler, pk.PaketFehler) as err:
        print(str(err), file=sys.stderr)
        return 2
    m = e["manifest"]
    print(f"✓ {e['ziel']}: {m['package']} von {m['from']} für {m['next']}, {len(m['files'])} Dateien, "
          f"{len(m['inherits'])} geerbt")
    for h in e["hinweise"]:
        print(f"  ⚑ {h}")
    print(f"Weiter: python -m groundml lernen {e['ziel']}  (oder in Orange: Ground-Paket → Ordner …)")
    return 0


def _server(args: argparse.Namespace) -> int:
    from .server import starten
    arbeit = args.arbeit
    if args.beispiel:                          # eigener Arbeitsordner fuer das Beispiel, angelegt, wenn er leer ist
        from . import beispiel
        arbeit = arbeit or "arbeit_beispiel"
        if beispiel.zustand(arbeit) == "leer":
            print(f"{beispiel.NAME} wird in {arbeit} angelegt und gerechnet (etwa eine halbe Minute) …")
            try:
                beispiel.anlegen(arbeit)
            except (FileNotFoundError, ValueError) as e:
                print(f"Beispiel nicht angelegt: {e}", file=sys.stderr)
                return 2
        elif beispiel.zustand(arbeit) == "anderes":
            print(f"{arbeit} hält ein anderes Projekt: das Beispiel bleibt draußen", file=sys.stderr)
            return 2
        elif beispiel.veraltet(arbeit):            # mit einem anderen Woerterbuch gerechnet: neu, wie in GroundML (GT43)
            print(f"{beispiel.NAME} in {arbeit} ist mit einem älteren Data Dictionary gerechnet: wird neu angelegt …")
            try:
                beispiel.erneuern(arbeit)
            except (FileNotFoundError, ValueError) as e:
                print(f"Beispiel nicht erneuert: {e}", file=sys.stderr)
                return 2
    starten(port=args.port, host=args.host, arbeit=arbeit)
    return 0


def _beispiel(args: argparse.Namespace) -> int:
    from . import ablauf, beispiel
    if beispiel.zustand(args.arbeit) == "anderes":
        print(f"{args.arbeit} hält ein anderes Projekt: das Beispiel kommt nur in einen leeren Arbeitsordner",
              file=sys.stderr)
        return 2
    try:
        ap = beispiel.anlegen(args.arbeit) if beispiel.zustand(args.arbeit) == "leer" else None
    except (FileNotFoundError, ValueError) as e:
        print(f"Beispiel nicht angelegt: {e}", file=sys.stderr)
        return 2
    b = ablauf.bericht(ap) if ap else None
    if b:
        print(f"{beispiel.NAME} in {ap.wurzel}: {b['ringe']} Ringe, {b['bohrungen']} Bohrungen aus GroundModel, "
              f"Modell mit {b['modell']['koerper']} Körpern")
    print(f"Ansehen: python -m groundtunnel server --arbeit {args.arbeit}")
    return 0


def _projekt_sichern(args: argparse.Namespace) -> int:
    from . import projektdatei as pd_
    from .arbeitsplatz import Arbeitsplatz, standard_wurzel
    ap = Arbeitsplatz(args.arbeit or standard_wurzel(), laden())
    ziel = Path(args.ziel or pd_.dateiname(ap))
    if ziel.exists():
        print(f"{ziel} gibt es schon", file=sys.stderr)
        return 1
    try:
        liste = pd_.sichern(ap, ziel)
    except pd_.ProjektdateiFehler as e:
        ziel.unlink(missing_ok=True)
        print(f"✗ {e}", file=sys.stderr)
        return 1
    print(f"{ziel}: {len(liste['dateien'])} Dateien, {ziel.stat().st_size / 1e6:.1f} MB. Die Datei enthält alle Projektdaten.")
    fremd = pd_.uebersicht(ap)["nicht_dabei"]
    if fremd:
        print(f"nicht dabei (gehört nicht zum Projekt): {', '.join(fremd)}")
    return 0


def _projekt_oeffnen(args: argparse.Namespace) -> int:
    from . import projektdatei as pd_
    try:
        e = pd_.oeffnen(Path(args.datei), args.arbeit, laden())
    except pd_.ProjektdateiFehler as f:
        for b in f.befunde:
            print(f"✗ {b}", file=sys.stderr)
        return 1
    print(f"{e['projekt'] or 'Projekt'} in {args.arbeit}: {e['dateien']} Dateien geprüft, gesichert {e['gesichert']}")
    for h in e["hinweise"]:
        print(f"Hinweis: {h}")
    print(f"Ansehen: python -m groundtunnel server --arbeit {args.arbeit}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="groundtunnel", description=f"GroundTunnel {__version__}")
    sub = ap.add_subparsers(dest="befehl", required=True)
    a = sub.add_parser("woerterbuch", help="Themen und Groessen des Data Dictionary zeigen")
    a.add_argument("--format", choices=("text", "csv", "markdown"), default="text",
                   help="csv = Datenkatalog (eine Zeile je Thema und Groesse), markdown = Tabellen fuer docs/03")
    a.add_argument("--thema")
    a.add_argument("--datei", help="anderes Woerterbuch (Standard: dictionary/ground-dict.json)")
    a.set_defaults(f=_woerterbuch)
    a = sub.add_parser("paket-pruefen", help="ground-package.json gegen Schema, Woerterbuch und Dateien pruefen")
    a.add_argument("manifest", help="Manifest oder Ordner des Pakets")
    a.set_defaults(f=_paket_pruefen)
    a = sub.add_parser("vorschlag", help="Zuordnung einer Datei zu den Groessen eines Themas vorschlagen")
    a.add_argument("thema")
    a.add_argument("datei")
    a.add_argument("--blatt")
    a.add_argument("--kopfzeile", type=int)
    a.set_defaults(f=_vorschlag)
    a = sub.add_parser("stapel", help="grosse Exporte (CSV oder ZIP mit CSV) in Bloecken nach Parquet einlesen")
    a.add_argument("quellen", nargs="+", help="CSV/TXT-Dateien oder ZIP; gleiche Koepfe, Reihenfolge der Namen")
    a.add_argument("--thema", default="tbm_sensoren")
    a.add_argument("--ziel", required=True, help="leerer Ordner fuer teil-*.parquet und bericht.json")
    a.add_argument("--profil", help="Zuordnungsprofil (JSON aus zuordnung/<thema>/); sonst der Vorschlag")
    a.add_argument("--block", type=int, default=200_000, help="Zeilen je Block")
    a.set_defaults(f=_stapel)
    a = sub.add_parser("berichte", help="Maschinenberichte je Vortrieb (PDF) als Ringliste fuer das Thema ringbau")
    a.add_argument("quellen", nargs="+", help="PDF-Dateien oder Ordner mit PDF")
    a.add_argument("--ziel", required=True, help="CSV der Ringliste")
    a.add_argument("--nummer-ist-ring", action="store_true", help="die Nummer des Berichts ist der Ring")
    a.add_argument("--versatz", type=int, help="Ring = Nummer des Berichts + Versatz")
    a.set_defaults(f=_berichte)
    a = sub.add_parser("alarme", help="Alarmberichte (PDF) als CSV fuer das Thema ereignisse")
    a.add_argument("quellen", nargs="+", help="PDF-Dateien oder Ordner mit PDF")
    a.add_argument("--ziel", required=True, help="CSV der Meldungen")
    a.set_defaults(f=_alarme)
    a = sub.add_parser("zyklen", help="Ringliste (Thema ringbau) aus den Zyklen eines Datenloggers nur mit Zeit")
    a.add_argument("datei", help="Datenlogger (CSV/Excel) mit Zeit und Betriebsart oder Signalen Vortrieb/Ringbau aktiv")
    a.add_argument("--anker", action="append", required=True, metavar="RING=ZEIT",
                   help="Ring n zu einer Zeit, z. B. 1=2026-01-05T07:10 (mehrfach: die Anker pruefen einander)")
    a.add_argument("--ziel", required=True, help="CSV der Ringliste")
    a.add_argument("--luecke-s", type=float, default=3600.0, help="ab dieser Pause gilt der Logger als ausgefallen")
    a.set_defaults(f=_zyklen)
    a = sub.add_parser("demo", help="synthetischen Vortrieb P00 in einen Arbeitsordner legen (ohne Projektdaten)")
    a.add_argument("--arbeit", required=True, help="Arbeitsordner (wird angelegt)")
    a.add_argument("--ohne-pdf", action="store_true", help="den Längsschnitt nicht zusätzlich als PDF ablegen")
    a.add_argument("--rechnen", action="store_true", help="gleich Ringtabelle, Fenster und Modell rechnen")
    a.set_defaults(f=_demo)
    a = sub.add_parser("auswerten", help="Ringtabelle, Bohrungsfenster und Modell aus dem Arbeitsordner rechnen")
    a.add_argument("--arbeit", help="Arbeitsordner (Standard: GROUNDTUNNEL_ARBEIT oder ./arbeit)")
    a.set_defaults(f=_auswerten)
    a = sub.add_parser("export", help="letzten Lauf nach Art geordnet exportieren: ifc/, frag/, json/, csv/, parquet/")
    a.add_argument("--arbeit", help="Arbeitsordner (Standard: GROUNDTUNNEL_ARBEIT oder ./arbeit)")
    a.add_argument("--ziel", required=True, help="Zielordner (wird angelegt)")
    a.add_argument("--titel", default="GroundTunnel", help="Titel im LIESMICH.md")
    a.add_argument("--ohne-frag", action="store_true", help="kein .frag (sonst mit werkzeuge/frag, braucht Node)")
    a.set_defaults(f=_export)
    a = sub.add_parser("paket-ml", help="Paket fuer GroundML aus dem letzten Lauf: Ringtabelle, Bohrungsfenster, Erbe")
    a.add_argument("--arbeit", help="Arbeitsordner (Standard: GROUNDTUNNEL_ARBEIT oder ./arbeit)")
    a.add_argument("--ziel", required=True, help="Zielordner (neu oder leer)")
    a.set_defaults(f=_paket_ml)
    a = sub.add_parser("server", help="Seite der Eingaben starten (http://127.0.0.1:8600)")
    a.add_argument("--port", type=int, default=8600)
    a.add_argument("--host", default="127.0.0.1")
    a.add_argument("--arbeit", help="Arbeitsordner (Standard: GROUNDTUNNEL_ARBEIT oder ./arbeit)")
    a.add_argument("--beispiel", action="store_true",
                   help="mit dem Beispielvortrieb (Arbeitsordner ./arbeit_beispiel, angelegt, wenn leer)")
    a.set_defaults(f=_server)
    a = sub.add_parser("beispiel", help="den Beispielvortrieb der Ground Family in einem leeren Arbeitsordner anlegen")
    a.add_argument("--arbeit", required=True, help="Arbeitsordner (neu oder leer)")
    a.set_defaults(f=_beispiel)
    a = sub.add_parser("projekt-sichern", help="das ganze Projekt als eine Datei sichern (enthaelt alle Projektdaten)")
    a.add_argument("--arbeit", help="Arbeitsordner (Standard: GROUNDTUNNEL_ARBEIT oder ./arbeit)")
    a.add_argument("--ziel", help="Name der Datei (Standard: <projekt>_<datum>.groundtunnel.zip); wird nie ueberschrieben")
    a.set_defaults(f=_projekt_sichern)
    a = sub.add_parser("projekt-oeffnen", help="eine Projektdatei pruefen und in einen Arbeitsordner ohne Projekt legen")
    a.add_argument("datei")
    a.add_argument("--arbeit", required=True, help="Arbeitsordner (neu oder ohne Projekt)")
    a.set_defaults(f=_projekt_oeffnen)
    args = ap.parse_args(argv)
    try:
        return args.f(args)
    except WoerterbuchFehler as e:
        print(f"Woerterbuch: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
