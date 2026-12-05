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
    themen = [w.thema(args.thema)] if args.thema else w.themen
    print(f"ground-dict {w.version} ({w.kennung})")
    for t in themen:
        print(f"\n{t.reihenfolge}. {t.name} [{t.id}] – {t.beschreibung}")
        if not t.ist_tabelle:
            print("   Paket, keine Zuordnung")
            continue
        pflicht = " oder ".join(" + ".join(g) for g in t.pflicht)
        print(f"   Zeile: {t.zeile}; Pflicht: {pflicht}")
        for g in w.groessen(t.id):
            einheit = f" [{g.einheit}]" if g.einheit else ""
            mehr = " (mehrfach)" if g.mehrfach else ""
            print(f"   - {g.id}{einheit}: {g.name}, {g.typ}{mehr}")
    return 0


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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="groundtunnel", description=f"GroundTunnel {__version__}")
    sub = ap.add_subparsers(dest="befehl", required=True)
    a = sub.add_parser("woerterbuch", help="Themen und Groessen des Data Dictionary zeigen")
    a.add_argument("--thema")
    a.add_argument("--datei", help="anderes Woerterbuch (Standard: dictionary/ground-dict.json)")
    a.set_defaults(f=_woerterbuch)
    a = sub.add_parser("paket-pruefen", help="ground-package.json gegen Schema, Woerterbuch und Dateien pruefen")
    a.add_argument("manifest", help="Manifest oder Ordner des Pakets")
    a.set_defaults(f=_paket_pruefen)
    args = ap.parse_args(argv)
    try:
        return args.f(args)
    except WoerterbuchFehler as e:
        print(f"Woerterbuch: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
