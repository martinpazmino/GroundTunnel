// IFC → Fragments (.frag) von That Open, ohne Browser: node ifc_zu_frag.mjs <modell.ifc> [<ziel.frag>]
// Mehrere Dateien: node ifc_zu_frag.mjs a.ifc b.ifc --ordner <ziel>   (einmal vorher: npm ci in werkzeuge/frag)
// Wie in GroundModel (apps/web/scripts/ifc_zu_frag.mjs): @thatopen/fragments 3.6.0 und web-ifc 0.0.77, die
// Geotechnik-Klassen angemeldet, die Eigenschaften behalten (docs/06 §4.1).
import { readFile, writeFile, mkdir } from "node:fs/promises";
import { basename, dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import * as FRAGS from "@thatopen/fragments";
import * as WEBIFC from "web-ifc";

const HIER = dirname(fileURLToPath(import.meta.url));
const WASM = resolve(HIER, "node_modules", "web-ifc") + "/";

// Geotechnik-Klassen und Gelaende: der IfcImporter verwirft sie sonst (wie im Viewer von GroundModel)
export const GEOTECHNIK = [WEBIFC.IFCBOREHOLE, WEBIFC.IFCGEOMODEL, WEBIFC.IFCGEOSLICE, WEBIFC.IFCGEOTECHNICALSTRATUM,
                           WEBIFC.IFCGEOGRAPHICELEMENT];

export async function umwandeln(ifc) {
  const importer = new FRAGS.IfcImporter();
  importer.wasm = { absolute: true, path: WASM };
  for (const c of GEOTECHNIK) importer.classes.elements.add(c);
  // wie im Viewer: das IFC ist schon lokal zum Projektursprung, nicht noch einmal verschieben
  importer.webIfcSettings = { ...importer.webIfcSettings, COORDINATE_TO_ORIGIN: false };
  // Eigenschaften (CPset_…) behalten: der Viewer zeigt sie, und ein .frag ohne sie waere nicht nachpruefbar
  return importer.process({ bytes: new Uint8Array(ifc), raw: false });
}

/** Inhalt eines .frag zum Pruefen: Kategorien mit Anzahl der Elemente. */
export async function inhalt(frag) {
  const m = new FRAGS.SingleThreadedFragmentsModel("pruefen", new Uint8Array(frag));
  await m.ready;
  const kat = m.getItemsOfCategories([/.*/]);
  const out = Object.fromEntries(Object.entries(kat).map(([k, v]) => [k, v.length]));
  m.dispose();
  return out;
}

async function main(argv) {
  const ordnerIndex = argv.indexOf("--ordner");
  const ordner = ordnerIndex >= 0 ? argv[ordnerIndex + 1] : null;
  const dateien = argv.filter((a, i) => !(ordnerIndex >= 0 && (i === ordnerIndex || i === ordnerIndex + 1)));
  if (!dateien.length) {
    console.error("Aufruf: node ifc_zu_frag.mjs <modell.ifc> [<ziel.frag>] | <a.ifc> <b.ifc> … --ordner <ziel>");
    return 2;
  }
  const paare = ordner || dateien.length !== 2 || !dateien[1].endsWith(".frag")
    ? dateien.map((d) => [d, join(ordner || dirname(d), basename(d).replace(/\.ifc$/i, "") + ".frag")])
    : [[dateien[0], dateien[1]]];
  if (ordner) await mkdir(ordner, { recursive: true });
  for (const [quelle, ziel] of paare) {
    const t = Date.now();
    const frag = await umwandeln(await readFile(quelle));
    await writeFile(ziel, frag);
    const kat = await inhalt(frag);
    console.log(`${ziel}: ${(frag.byteLength / 1024).toFixed(0)} KiB aus ${basename(quelle)} in ${((Date.now() - t) / 1000).toFixed(1)} s; `
      + Object.entries(kat).map(([k, v]) => `${k} ${v}`).join(", "));
  }
  return 0;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main(process.argv.slice(2)).then((c) => process.exit(c), (e) => { console.error(e); process.exit(1); });
}
