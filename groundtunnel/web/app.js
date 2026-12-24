// GroundTunnel · Eingaben nach Thema (docs/02 §7), Projekt, Auswertung, Modell in ansichten.js (docs/06, 07).
// Ohne Bibliotheken (das 3D-Modell laedt three.js aus /static/vendor); Texte immer ueber textContent.
"use strict";

const zustand = { wb: null, stand: null, thema: null, vorschau: null, ergebnis: null, pdf: null, lageplan: null, info: null };
const MODELL = { id: "modell", name: "3D-Modell", name_en: "3D model" };

// Fuenf Schritte wie in GroundModel; jedes Thema des Woerterbuchs steht in genau einem (ein neues, hier nicht genanntes
// Thema kommt in "Vortrieb", ein neues Ergebnis in "Auswertung").
const SCHRITTE = [
  { id: "projekt", titel: "Projekt", text: "Projekt, TBM und Trasse: die Achse, an der alles hängt.", themen: ["projekt", "trasse"] },
  { id: "baugrund", titel: "Baugrund", text: "Baugrundmodell aus GroundModel, Längsschnitt, Bohrungen und Sondierungen.",
    themen: ["baugrundmodell", "laengsschnitt", "bohrungen", "bohrprofile", "sondierungen"] },
  { id: "vortrieb", titel: "Vortrieb", text: "Maschinendaten, Ringbau, Schichtberichte und Ortsbrust.",
    themen: ["tbm_sensoren", "ringbau", "schichtberichte", "ortsbrust"] },
  { id: "auswertung", titel: "Auswertung", text: "Ringtabelle und Bohrungsfenster: gerechnet, nicht hochgeladen.", themen: ["ringtabelle", "bohrungsfenster"] },
  { id: "modell", titel: "Modell", text: "Das gestreckte 3D-Modell entlang der Achse und das IFC 4.3.", themen: ["modell"] },
];

function schrittVon(themaId) {
  const s = SCHRITTE.find((x) => x.themen.includes(themaId));
  if (s) return s;
  const t = themaVon(themaId);
  return SCHRITTE.find((x) => x.id === (t && t.ist_ergebnis ? "auswertung" : "vortrieb"));
}

function themenDes(schritt) {
  const alle = [...zustand.wb.themen, MODELL].filter((t) => schrittVon(t.id) === schritt);
  const rang = (t) => { const i = schritt.themen.indexOf(t.id); return i < 0 ? 999 : i; };
  return alle.sort((a, b) => rang(a) - rang(b));          // Reihenfolge des Schritts (das Paket zuerst), Neue hinten
}

/** Zustand eines Themas fuer die Marke: [Klasse, Text, Titel]. */
function themaZustand(t) {
  const liste = zustand.stand[t.id] || [];
  if (t.id === "modell" || t.ist_ergebnis) {
    const a = zustand.stand.auswertung;
    if (a && a.veraltet) return ["warn", "veraltet", "Eingaben oder Projekt sind seit dem Lauf geändert: neu rechnen"];
    return [a ? "ok" : "", a ? "✓" : "offen", a ? "gerechnet" : "noch nicht gerechnet"];
  }
  if (t.ist_formular) {
    const p = zustand.stand.projekt || { fehlt: [] };
    return [!p.fehlt.length ? "ok" : p.gespeichert ? "warn" : "", !p.fehlt.length ? "✓" : p.gespeichert ? `${p.fehlt.length} fehlen` : "leer", ""];
  }
  if (t.ist_tabelle) {
    const fertig = liste.filter((d) => d.uebernommen).length;
    return [fertig ? (fertig < liste.length ? "warn" : "ok") : liste.length ? "warn" : "",
      fertig ? `✓ ${fertig}` : liste.length ? `${liste.length} offen` : "leer", ""];
  }
  const gut = liste.filter((p) => p.gueltig).length;
  return [gut ? "ok" : liste.length ? "warn" : "", gut ? `✓ ${gut}` : liste.length ? "geprüft ✗" : "leer", ""];
}

/** Schritt: ok, wenn etwas da ist und nichts offen; warn, wenn etwas offen ist. */
function schrittZustand(s) {
  const z = themenDes(s).map(themaZustand);
  if (z.some(([k]) => k === "warn")) return "warn";
  return z.some(([k]) => k === "ok") ? "ok" : "";
}
const $ = (id) => document.getElementById(id);

function el(tag, attr = {}, ...kinder) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attr)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "text") e.textContent = v;
    else if (k === "klasse") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kinder.flat()) if (k !== null && k !== undefined && k !== false) e.append(k);
  return e;
}

async function api(pfad, optionen = {}) {
  const r = await fetch(pfad, optionen);
  const typ = r.headers.get("content-type") || "";
  const daten = typ.includes("json") ? await r.json() : await r.text();
  if (!r.ok) {
    const text = daten && daten.befunde ? daten.befunde.join("; ") : (daten && daten.detail) || r.statusText;
    const f = new Error(typeof text === "string" ? text : JSON.stringify(text));
    f.befunde = daten && daten.befunde;
    throw f;
  }
  return daten;
}

const groesse = (id) => zustand.wb.groessen.find((g) => g.id === id);
const themaVon = (id) => zustand.wb.themen.find((t) => t.id === id);
const groessenDes = (thema) => zustand.wb.groessen.filter((g) => g.themen.includes(thema));
const zahlFmt = (n) => (n === null || n === undefined ? "–" : Number(n).toLocaleString("de-DE"));

function pflichtText(t) {
  return t.pflicht.map((gr) => gr.map((id) => groesse(id).name).join(" + ")).join(" oder ");
}

// ---- Navigation: Kopf (Schritte, Familie) und Seitenleiste (Themen des Schritts) -------------------------------
function navigation() {
  const aktiv = schrittVon(zustand.thema || "projekt");
  const kopf = $("schritte");
  kopf.textContent = "";
  SCHRITTE.forEach((s, i) => {
    const zst = schrittZustand(s);
    const ist = s === aktiv;
    kopf.append(el("button", { klasse: `schritt-knopf ${ist ? "aktiv" : ""} ${zst}`, type: "button", title: s.text,
      "aria-current": ist ? "step" : "false", onclick: () => { location.hash = zuletzt[s.id] || s.themen[0]; } },
      el("span", { klasse: "nr", text: zst === "ok" && !ist ? "✓" : zst === "warn" ? "!" : String(i + 1) }),
      el("span", { klasse: "titel", text: s.titel })));
  });
  const sk = $("schritt-kopf");
  sk.textContent = "";
  sk.append(el("h2", {}, el("span", { klasse: "marke", text: String(SCHRITTE.indexOf(aktiv) + 1) }), aktiv.titel),
    el("p", { text: aktiv.text }));
  const nav = $("themen");
  nav.textContent = "";
  for (const t of themenDes(aktiv)) {
    const [k, text, titel] = themaZustand(t);
    nav.append(el("button", { klasse: "thema-knopf", type: "button", "aria-current": t.id === zustand.thema ? "true" : "false",
      onclick: () => { location.hash = t.id; } },
      el("span", {}, el("span", { klasse: "nr", text: t.reihenfolge ? String(t.reihenfolge) : "◆" }), t.name),
      el("span", { klasse: "marke" + (k ? " " + k : ""), text, title: titel || null })));
  }
  familie();
}
const zuletzt = {};   // je Schritt das zuletzt gezeigte Thema

/** Wechsel zwischen den Apps der Familie; GroundModel ueber den Ruecklink des neuesten gueltigen Pakets. GroundML
    bekommt nach einer Auswertung das Paket dieses Laufs direkt (GT43): der Knopf gibt es weiter wie »Weiter in
    GroundML« in der Auswertung; ohne Auswertung oeffnet er GroundML (mit dem Beispielvortrieb dasselbe Beispiel). */
function familie() {
  const f = $("familie");
  f.textContent = "";
  const info = zustand.info || {};
  const pakete = (zustand.stand.baugrundmodell || []).filter((p) => p.gueltig && p.ruecklink);
  // Mit dem Beispielvortrieb oeffnet der Schalter dasselbe Beispiel in der anderen App (?beispiel=, docs/08)
  const bsp = info.beispiel && info.beispiel.zustand === "beispiel" ? `/?beispiel=${encodeURIComponent(info.beispiel.kennung)}` : "";
  const gm = info.groundmodel || "http://localhost:8500", gml = info.groundml || "http://localhost:8700";
  const ziel = bsp ? gm + bsp : pakete.length ? pakete[pakete.length - 1].ruecklink : gm;
  const ausgewertet = !!zustand.stand.auswertung;
  f.append(el("a", { klasse: "familie-app", href: ziel, target: "_blank", rel: "noopener",
      title: bsp ? `${info.beispiel.name} in GroundModel: die Bohrungen und das Baugrundmodell` : pakete.length ? `Zurück zum Projekt ${pakete[pakete.length - 1].projekt} in GroundModel` : "GroundModel: Baugrundmodell aus dem Gutachten" },
      "⛰ ", el("span", { klasse: "familie-name", text: "GroundModel" }), " ↗"),
    el("span", { klasse: "familie-app aktiv", title: "Vortrieb entlang der Achse (diese App)" }, "⛏ ", el("span", { klasse: "familie-name", text: "GroundTunnel" })),
    el("a", { klasse: "familie-app" + (ausgewertet ? " weiter" : ""), id: "familie-groundml", href: gml + bsp, target: "_blank", rel: "noopener",
      title: ausgewertet ? "Weiter in GroundML: das Paket dieser Auswertung direkt in GroundML öffnen"
        : bsp ? `${info.beispiel.name} in GroundML: gelernt und geprüft an den Bohrungen` : "GroundML: Baugrund aus Maschinendaten (das Paket gibt es nach der Auswertung)",
      onclick: ausgewertet ? (ev) => { ev.preventDefault(); weiterInGroundML(ev.currentTarget); } : null },
      "◆ ", el("span", { klasse: "familie-name", text: ausgewertet ? "Weiter in GroundML" : "GroundML" }), " ↗"));
}

/** Paket der Auswertung an GroundML weitergeben (Token, eine Stunde) und GroundML damit oeffnen (?pkg=, docs/04 §4).
    Das Fenster oeffnet sofort, sonst blockt es der Browser; ein Fehler (z. B. ungueltiges Paket) steht im Band. */
async function weiterInGroundML(knopf) {
  const fenster = window.open("about:blank", "_blank");
  if (knopf) knopf.setAttribute("aria-busy", "true");
  try {
    const u = await api("/api/paket/ground-ml/weitergeben", { method: "POST" });
    if (fenster) { fenster.opener = null; fenster.location.href = u.ziel; } else location.href = u.ziel;
  } catch (e) {
    if (fenster) fenster.close();
    band([el("strong", { text: "✗ Nicht an GroundML weitergegeben: " }), el("span", { text: (e.befunde || [e.message]).join("; ") }),
      el("span", { klasse: "fueller" }),
      el("button", { klasse: "knopf zweit klein", type: "button", text: "✕", "aria-label": "Schließen", onclick: () => { $("uebergabe").hidden = true; } })], true);
  }
  if (knopf) knopf.removeAttribute("aria-busy");
}

// ---- Beispielvortrieb der Ground Family (docs/08): ?beispiel=<kennung> oder der Knopf im leeren Arbeitsplatz ------
async function beispielLaden() {
  band([el("span", { klasse: "kreisel" }), el("span", { text: "Beispielvortrieb wird angelegt und gerechnet (etwa eine halbe Minute) …" })]);
  try {
    const r = await api("/api/beispiel", { method: "POST" });
    zustand.info = await api("/api/info");
    history.replaceState(null, "", location.pathname + "#ringtabelle");
    await standLaden();
    route();
    band([el("strong", { klasse: "ok-text", text: `✓ ${zustand.info.beispiel.name}` }),
      el("span", { text: r.angelegt ? "angelegt: Projekt, Längsschnitt, Trasse, Ringe, Datenlogger und Schichtberichte, Bohrungen aus GroundModel; Ringtabelle, Fenster und Modell gerechnet"
        : "ist in diesem Arbeitsplatz" }),
      el("span", { klasse: "fueller" }),
      el("button", { klasse: "knopf zweit klein", type: "button", text: "✕", "aria-label": "Schließen", onclick: () => { $("uebergabe").hidden = true; } })]);
  } catch (e) {
    history.replaceState(null, "", location.pathname + location.hash);
    band([el("strong", { text: "✗ Beispiel nicht angelegt: " }), el("span", { text: e.message })], true);
  }
}

function beispielAngebot() {
  const b = zustand.info && zustand.info.beispiel;
  if (!b || b.zustand !== "leer" || !$("uebergabe").hidden) return;
  band([el("strong", { text: "Arbeitsplatz leer." }),
    el("span", { text: `Den ${b.name} der Ground Family ansehen: dieselben Bohrungen in GroundModel, der Vortrieb hier, gelernt in GroundML (synthetisch).` }),
    el("span", { klasse: "fueller" }),
    el("button", { klasse: "knopf klein", type: "button", text: "Beispielvortrieb laden", onclick: beispielLaden }),
    projektOeffnenKnopf("knopf zweit klein"),
    el("button", { klasse: "knopf zweit klein", type: "button", text: "✕", "aria-label": "Schließen", onclick: () => { $("uebergabe").hidden = true; } })]);
}

// ---- Projektdatei (GT53, docs/02 §8a): das ganze Projekt als eine Datei sichern und oeffnen ---------------------
function projektOeffnenKnopf(klasse) {
  const eingabe = el("input", { type: "file", accept: ".zip", hidden: true, onchange: () => eingabe.files[0] && projektOeffnen(eingabe.files[0]) });
  return el("span", {}, el("button", { klasse, type: "button", text: "Projekt öffnen …", onclick: () => eingabe.click() }), eingabe);
}

function projektdateiBlock() {
  const block = el("div", { klasse: "block", id: "projektdatei" }, el("h3", { text: "Projektdatei" }));
  api("/api/projektdatei").then((u) => {
    const mb = (n) => (n < 1e5 ? "unter 0,1" : (n / 1e6).toLocaleString("de-DE", { maximumFractionDigits: 1 }));
    block.append(el("p", { text: "Das ganze Projekt in einer Datei: zum Sichern oder um es auf einem anderen Rechner genau so zu öffnen. Beim Öffnen wird jede Datei mit ihrer Prüfsumme verglichen." }));
    if (u.frei) block.append(el("div", { klasse: "leiste" }, projektOeffnenKnopf("knopf")), el("p", { klasse: "leise", text: "Dieser Arbeitsordner hat noch kein Projekt." }));
    else {
      block.append(el("div", { klasse: "leiste" }, el("a", { klasse: "knopf", href: "/api/projektdatei/zip", download: "", text: "Projekt sichern" }),
        el("span", { klasse: "leise", text: `${zahlFmt(u.dateien)} Dateien, ${mb(u.bytes)} MB vor dem Packen` })),
        el("p", { klasse: "hinweis", text: "⚑ Die Datei enthält alle Projektdaten, auch die hochgeladenen Originale. Nur dorthin geben, wo diese Daten sein dürfen." }));
      if (u.nicht_dabei.length) block.append(el("p", { klasse: "leise", text: `Nicht dabei, weil es nicht zum Projekt gehört: ${u.nicht_dabei.join(", ")}` }));
      block.append(el("details", {}, el("summary", { text: "Ein anderes Projekt öffnen" }),
        el("p", { klasse: "leise", text: "Hier liegt schon ein Projekt, und es wird nie überschrieben. Eine Projektdatei kommt deshalb in einen neuen Ordner:" }),
        el("pre", { klasse: "befehl", text: "python -m groundtunnel projekt-oeffnen <datei> --arbeit <neuer ordner>\npython -m groundtunnel server --arbeit <neuer ordner>" })));
    }
  }).catch((e) => block.append(el("p", { klasse: "fehler-text", text: e.message })));
  return block;
}

async function projektOeffnen(datei) {
  band([el("span", { klasse: "kreisel" }), el("span", { text: `${datei.name} wird geprüft …` })]);
  const zu = el("button", { klasse: "knopf zweit klein", type: "button", text: "✕", "aria-label": "Schließen", onclick: () => { $("uebergabe").hidden = true; } });
  try {
    const fd = new FormData();
    fd.append("datei", datei);
    const r = await api("/api/projektdatei", { method: "POST", body: fd });
    zustand.info = await api("/api/info");
    await standLaden();
    route();
    band([el("strong", { klasse: "ok-text", text: `✓ ${r.projekt || "Projekt"} geöffnet` }),
      el("span", { text: `${zahlFmt(r.dateien)} Dateien unverändert, gesichert am ${new Date(r.gesichert).toLocaleString("de-DE", { dateStyle: "short", timeStyle: "short" })}` }),
      ...r.hinweise.map((h) => el("span", { klasse: "hinweis", text: "⚑ " + h })), el("span", { klasse: "fueller" }), zu]);
  } catch (e) {
    const b = e.befunde || [e.message];
    band([el("strong", { text: "✗ Nicht geöffnet, der Arbeitsordner ist unverändert: " }),
      el("span", { text: b.slice(0, 3).join("; ") + (b.length > 3 ? ` und ${b.length - 3} weitere Befunde` : "") }), el("span", { klasse: "fueller" }), zu], true);
  }
}

// ---- Thema -------------------------------------------------------------------------------------------------
function themaZeigen() {
  if (zustand.thema === "modell") return modellZeigen();
  const t = themaVon(zustand.thema);
  const main = $("inhalt");
  main.textContent = "";
  const kopf = el("section", { klasse: "thema" },
    el("h2", {}, t.name, el("span", { klasse: "en", text: t.name_en })),
    el("p", { text: t.beschreibung }),
    el("div", { klasse: "chips" },
      el("span", { klasse: "chip" }, el("b", { text: "Eine Zeile: " }), t.zeile),
      t.ist_tabelle ? el("span", { klasse: "chip" }, el("b", { text: "Pflicht: " }), pflichtText(t)) : null,
      t.ist_tabelle ? el("span", { klasse: "chip" }, el("b", { text: "Formate: " }), t.formate.join(", ")) : null,
      el("span", { klasse: "chip" }, el("b", { text: "Quelle: " }), t.quelle),
      el("span", { klasse: "chip" }, el("b", { text: "Zeitbasis: " }), t.zeitbasis),
      t.ist_tabelle ? el("span", { klasse: "chip" }, el("b", { text: "Größen: " }), String(groessenDes(t.id).length)) : null));
  main.append(kopf);
  if (t.ist_formular) {
    kopf.append(projektBlock(), projektdateiBlock(), groessenBlock(t));
  } else if (t.ist_ergebnis) {
    kopf.append(t.id === "ringtabelle" ? auswertungBlock() : fensterBlock(), groessenBlock(t));
  } else if (t.ist_tabelle) {
    kopf.append(dateiListe(t), ablage(t));
    if (zustand.pdf && t.id === "laengsschnitt") kopf.append(pdfBlock());
    if (zustand.lageplan && t.id === "bohrungen") kopf.append(lageplanBlock());
    if (zustand.vorschau && zustand.vorschau.thema === t.id && !zustand.vorschau.pdf) kopf.append(zuordnungsBlock(t));
    if (zustand.ergebnis && zustand.ergebnis.thema === t.id) kopf.append(ergebnisBlock(zustand.ergebnis.bericht, zustand.ergebnis.downloads));
    kopf.append(groessenBlock(t));
  } else {
    kopf.append(paketBlock());
  }
}

function dateiListe(t) {
  const liste = zustand.stand[t.id] || [];
  const block = el("div", { klasse: "block" }, el("h3", { text: "Dateien in diesem Thema" }));
  if (!liste.length) { block.append(el("p", { klasse: "leise", text: "Noch keine Datei." })); return block; }
  const dateien = el("div", { klasse: "dateien" });
  for (const d of liste) {
    const basis = `/api/thema/${t.id}/datei/${d.id}`;
    const info = (d.abgeleitet ? `aus dem Längsschnitt-PDF (Seite ${d.abgeleitet.seite || 1}): ` : "") + (d.uebernommen
      ? `${zahlFmt(d.zeilen.uebernommen)} Zeilen übernommen, ${zahlFmt(d.zeilen.markiert)} markiert` + bereichText(d.bereich)
      : "noch nicht übernommen");
    dateien.append(el("div", { klasse: "datei" },
      el("div", {}, el("div", { klasse: "name" }, d.name, d.paket
          ? el("span", { klasse: "chip familie-chip", title: "aus dem Paket von GroundModel, ohne Zuordnung von Hand", text: "⛰ aus GroundModel" }) : null),
        el("div", { klasse: "leise", text: info })),
      el("div", { klasse: "aktionen" },
        d.abgeleitet ? null : d.name.toLowerCase().endsWith(".pdf")
          ? el("button", { klasse: "knopf zweit klein", type: "button", text: d.uebernommen ? "PDF erneut auswerten" : "PDF auswerten",
            onclick: () => (t.id === "bohrungen" ? lageplanLaden(d.id) : pdfLaden(d.id)) })
          : el("button", { klasse: "knopf zweit klein", type: "button", text: d.uebernommen ? "Zuordnung ansehen" : "Zuordnen",
            onclick: () => vorschauLaden(t.id, d.id) }),
        d.uebernommen ? el("a", { klasse: "knopf zweit klein", href: `${basis}/ergebnis/parquet`, text: "Parquet" }) : null,
        d.uebernommen ? el("a", { klasse: "knopf zweit klein", href: `${basis}/ergebnis/csv`, text: "CSV" }) : null,
        d.uebernommen ? el("a", { klasse: "knopf zweit klein", href: `${basis}/ergebnis/bericht`, text: "Bericht" }) : null,
        el("button", { klasse: "knopf gefahr klein", type: "button", text: "Entfernen", onclick: () => entfernen(t.id, d.id, d.name) }))));
  }
  block.append(dateien);
  return block;
}

function bereichText(b) {
  if (!b) return "";
  const teile = [];
  if (b.ring) teile.push(`Ring ${b.ring[0]}–${b.ring[1]}`);
  if (b.station) teile.push(`Station ${zahlFmt(b.station[0])}–${zahlFmt(b.station[1])} m`);
  if (b.zeit) teile.push(`${b.zeit[0].replace("T", " ")} – ${b.zeit[1].replace("T", " ")}`);
  return teile.length ? " · " + teile.join(" · ") : "";
}

function ablage(t) {
  const eingabe = el("input", { type: "file", accept: t.formate.map((f) => "." + f).join(","), hidden: true,
    onchange: () => eingabe.files[0] && hochladen(t.id, eingabe.files[0]) });
  const zone = el("div", { klasse: "ablage" },
    el("strong", { text: "Datei hierher ziehen" }),
    el("span", { klasse: "leise", text: `${t.formate.join(", ")} · die Datei bleibt auf diesem Rechner (Arbeitsordner)` }),
    el("button", { klasse: "knopf", type: "button", text: "Datei wählen", onclick: () => eingabe.click() }), eingabe);
  zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("ueber"); });
  zone.addEventListener("dragleave", () => zone.classList.remove("ueber"));
  zone.addEventListener("drop", (e) => { e.preventDefault(); zone.classList.remove("ueber"); if (e.dataTransfer.files[0]) hochladen(t.id, e.dataTransfer.files[0]); });
  return el("div", { klasse: "block" }, el("h3", { text: "Neue Datei" }), zone, el("div", { id: "meldung" }));
}

function meldung(text, fehler = false) {
  const m = $("meldung");
  if (m) { m.textContent = ""; m.append(el("p", { klasse: fehler ? "fehler-text" : "leise", text })); }
}

// ---- Zuordnung ---------------------------------------------------------------------------------------------
function zuordnungsBlock(t) {
  const v = zustand.vorschau;
  const block = el("div", { klasse: "block", id: "zuordnung" }, el("h3", { text: `Zuordnung: ${v.datei.name}` }));
  const leiste = el("div", { klasse: "leiste" });
  if (v.blaetter.length > 1) {
    const sel = el("select", { onchange: () => vorschauLaden(t.id, v.datei.id, sel.value) },
      v.blaetter.map((b) => el("option", { value: b, text: b, selected: b === v.blatt })));
    leiste.append(el("label", {}, "Blatt", sel));
  }
  const kz = el("input", { type: "number", min: "1", value: String(v.kopfzeile) });
  leiste.append(...[el("label", {}, "Kopfzeile", kz),
    el("button", { klasse: "knopf zweit klein", type: "button", text: "neu lesen", onclick: () => vorschauLaden(t.id, v.datei.id, v.blatt, kz.value) }),
    el("span", { klasse: "leise", text: `${zahlFmt(v.zeilen)} Datenzeilen ab Zeile ${v.erste_datenzeile}` + (v.einheitenzeile ? `, Einheiten in Zeile ${v.einheitenzeile}` : "") }),
    v.profil ? el("span", { klasse: "stufe profil", text: "Zuordnungsprofil angewandt" }) : null].filter(Boolean));
  block.append(leiste);

  const eigene = groessenDes(t.id);
  const schluessel = eigene.filter((g) => zustand.wb.schluessel.includes(g.id) || t.pflicht.flat().includes(g.id));
  const uebrige = eigene.filter((g) => !schluessel.includes(g));
  const zeilen = [];
  const tbody = el("tbody");
  const pflicht = el("p", { klasse: "pflicht", id: "pflicht" });
  const knopf = el("button", { klasse: "knopf", type: "button", id: "uebernehmen", text: "Zuordnung übernehmen" });
  for (const sp of v.spalten) {
    const vs = v.vorschlag.find((x) => x.spalte === sp.index);
    const sel = el("select", { "aria-label": `Größe für ${sp.kopf}` },
      el("option", { value: "", text: "— nicht übernehmen —" }),
      el("optgroup", { label: "Schlüssel und Pflicht" }, schluessel.map((g) => option(g, vs))),
      el("optgroup", { label: "Größen" }, uebrige.map((g) => option(g, vs))));
    const einheit = el("select", { "aria-label": `Einheit von ${sp.kopf}` });
    const instanz = el("input", { type: "text", placeholder: "z. B. oben", value: (vs && vs.instanz) || "", "aria-label": `Instanz von ${sp.kopf}`, size: "10" });
    const fehlwerte = el("input", { type: "text", placeholder: "Fehlwerte, z. B. -1", value: ((vs && vs.fehlwerte) || []).join(", "), "aria-label": `Fehlwerte von ${sp.kopf}`, title: "Werte, die dieser Export schreibt, wenn der Sensor nichts liefert (z. B. -1, ---): werden leer und markiert", size: "12" });
    const stufe = el("span");
    const zeile = { sp, sel, einheit, instanz, fehlwerte, vs, stufe };
    const aktualisieren = (vonHand) => { einheitenSetzen(zeile); stufeSetzen(zeile, vonHand); pflichtZeigen(t, zeilen, pflicht, knopf); };
    sel.addEventListener("change", () => aktualisieren(true));
    einheit.addEventListener("change", () => stufeSetzen(zeile, true));
    zeilen.push(zeile);
    const ausEinheitenzeile = sp.einheit && !sp.kopf.includes(sp.einheit);
    const tr = el("tr", {},
      el("td", { klasse: "kopfzelle" }, sp.kopf, ausEinheitenzeile ? el("div", { klasse: "grund", text: `Einheit: ${sp.einheit}` }) : null),
      el("td", { klasse: "beispiele", text: sp.beispiele.slice(0, 3).join(" · ") || "(leer)" }),
      el("td", {}, el("div", { klasse: "wahl" }, sel, stufe), gruendeVon(vs)),
      el("td", {}, el("div", { klasse: "wahl" }, einheit, instanz, fehlwerte)));
    zeile.tr = tr;
    tbody.append(tr);
    einheitenSetzen(zeile);
    stufeSetzen(zeile, false);
  }
  block.append(el("div", { klasse: "tabelle-rahmen" }, el("table", {},
    el("thead", {}, el("tr", {}, ["Spalte der Datei", "Beispielwerte", "Größe und Vorschlag", "Einheit der Datei / Instanz / Fehlwerte"].map((h) => el("th", { text: h })))),
    tbody)));
  const profil = el("input", { type: "checkbox", checked: true });
  knopf.addEventListener("click", () => uebernehmen(t, zeilen, profil.checked));
  block.append(pflicht, el("div", { klasse: "leiste" },
    knopf, el("label", {}, profil, "als Zuordnungsprofil speichern (nächster Export derselben Maschine)"),
    el("button", { klasse: "knopf zweit", type: "button", text: "Schließen", onclick: () => { zustand.vorschau = null; themaZeigen(); } })),
    el("div", { id: "befunde" }));
  pflichtZeigen(t, zeilen, pflicht, knopf);
  return block;
}

function option(g, vs) {
  const e = g.einheit ? ` [${g.einheit}]` : "";
  return el("option", { value: g.id, text: `${g.name}${e}${g.mehrfach ? " ·mehrfach" : ""}`, selected: !!(vs && vs.groesse === g.id) });
}

function gruendeVon(vs) {
  if (!vs) return null;
  const teile = [];
  if (vs.grund) teile.push(el("div", { klasse: "grund", text: vs.grund }));
  for (const h of vs.hinweise || []) teile.push(el("div", { klasse: "hinweis", text: "⚑ " + h }));
  if (vs.alternativen && vs.alternativen.length && !vs.groesse)
    teile.push(el("div", { klasse: "grund", text: "Möglich: " + vs.alternativen.map((a) => groesse(a).name).join(", ") }));
  return el("div", {}, teile);
}

function einheitenSetzen(z) {
  const g = groesse(z.sel.value);
  z.einheit.textContent = "";
  z.einheit.hidden = !g || !g.einheit;
  z.instanz.hidden = !g || !g.mehrfach;
  z.fehlwerte.hidden = !g || !["zahl", "ganzzahl"].includes(g.typ);
  if (!g || !g.einheit) return;
  const vorschlag = z.vs && z.vs.groesse === g.id ? z.vs.einheit : null;
  const erkannt = g.einheiten.find((e) => e === vorschlag) || g.einheiten.find((e) => e.toLowerCase() === (z.sp.einheit || "").toLowerCase());
  for (const e of g.einheiten) z.einheit.append(el("option", { value: e, text: e === g.einheit ? `${e} (Wörterbuch)` : e, selected: e === (erkannt || g.einheit) }));
}

function stufeSetzen(z, vonHand) {
  z.stufe.textContent = "";
  const vs = z.vs;
  let s, text;
  if (!z.sel.value) { s = "keine"; text = "nicht übernommen"; }
  else if (vonHand && !(vs && vs.groesse === z.sel.value)) { s = "hand"; text = "von Hand"; }
  else { s = vs.sicherheit; text = { hoch: "sicher", mittel: "prüfen", niedrig: "unsicher", profil: "Profil" }[s] || s; }
  z.stufe.append(el("span", { klasse: `stufe ${s}`, text }));
  z.tr && z.tr.classList.toggle("offen", !z.sel.value);
}

function gewaehlt(zeilen) {
  return zeilen.filter((z) => z.sel.value).map((z) => {
    const g = groesse(z.sel.value);
    const fehlwerte = z.fehlwerte.hidden ? [] : z.fehlwerte.value.split(/[;,]\s*|\s+/).map((s) => s.trim()).filter(Boolean);
    return { spalte: z.sp.index, groesse: g.id, einheit: g.einheit ? z.einheit.value : null, instanz: g.mehrfach ? z.instanz.value.trim() || null : null, fehlwerte };
  });
}

function pflichtZeigen(t, zeilen, p, knopf) {
  const ids = new Set(gewaehlt(zeilen).map((z) => z.groesse));
  const ok = t.pflicht.some((gr) => gr.every((id) => ids.has(id)));
  p.className = "pflicht " + (ok ? "ok" : "fehlt");
  p.textContent = ok ? `✓ Pflicht erfüllt (${pflichtText(t)})` : `✗ Pflicht fehlt: ${pflichtText(t)}`;
  knopf.disabled = !ok;
}

// ---- Ergebnis ----------------------------------------------------------------------------------------------
function ergebnisBlock(b, downloads) {
  const block = el("div", { klasse: "block", id: "ergebnis" }, el("h3", { text: `Übernommen: ${b.datei}` }));
  block.append(el("div", { klasse: "zahlen" },
    kachel(b.zeilen.uebernommen, "Zeilen übernommen"), kachel(b.zeilen.markiert, "Zeilen markiert"),
    kachel(b.zuordnung.length, "Spalten zugeordnet"), kachel(b.nicht_uebernommen.length, "Spalten nicht übernommen"),
    b.zeilen.leer ? kachel(b.zeilen.leer, "leere Zeilen übersprungen") : null));
  const bereich = bereichText(b.bereich);
  if (bereich) block.append(el("p", { klasse: "leise", text: "Abgedeckt" + bereich.replace(" · ", ": ") }));
  const marken = Object.entries(b.markierungen);
  if (marken.length) {
    const art = { ausserhalb: "außerhalb des Bereichs (Wert bleibt)", nicht_lesbar: "nicht lesbar (Wert leer)", kategorie_unbekannt: "unbekannte Kategorie",
      ohne_schluessel: "ohne Schlüssel", doppelt: "doppelt", ruecklaeufig: "rückläufig", zeitzone: "Zeitzone entfernt (UTC)",
      uhrzeit_ohne_datum: "Uhrzeit ohne Datum", ende_vor_beginn: "Ende vor Beginn", keine_ganzzahl: "keine Ganzzahl" };
    const tbody = el("tbody");
    for (const [a, ziele] of marken) for (const [ziel, n] of Object.entries(ziele)) {
      const bsp = ((b.beispiele || {})[a] || {})[ziel] || [];
      tbody.append(el("tr", {}, el("td", { text: art[a] || a }), el("td", { text: zielName(ziel) }), el("td", { text: zahlFmt(n) }),
        el("td", { klasse: "beispiele", text: bsp.map((x) => `Zeile ${x.zeile}` + (x.wert ? `: „${x.wert}“` : "")).join(" · ") })));
    }
    block.append(el("h3", { text: "Markierungen (in der Spalte _pruefung jeder Zeile)" }),
      el("div", { klasse: "tabelle-rahmen" }, el("table", {}, el("thead", {}, el("tr", {}, ["Art", "Größe", "Zeilen", "Beispiele (Zeile der Datei)"].map((h) => el("th", { text: h })))), tbody)));
  } else {
    block.append(el("p", { klasse: "ok-text", text: "Keine Markierungen." }));
  }
  const mn = b.hinweise && b.hinweise.ueber_mitternacht;
  if (mn) block.append(el("p", { klasse: "leise", text: `${mn} ${mn === 1 ? "Tätigkeit" : "Tätigkeiten"} über Mitternacht (Ende am Folgetag).` }));
  for (const [k, n] of Object.entries(b.hinweise || {})) {
    if (k.startsWith("punkt_als_tausender:")) block.append(el("p", { klasse: "hinweis", text: `⚑ ${k.split(":")[1]}: ${n} Werte wie 1.234 neben Werten mit Dezimalkomma. Gelesen als 1,234; ist 1234 gemeint, in der Datei berichtigen.` }));
  }
  if (b.nicht_uebernommen.length) block.append(el("p", { klasse: "leise", text: "Nicht übernommen: " + b.nicht_uebernommen.map((s) => s.kopf).join(", ") }));
  if (downloads) block.append(el("div", { klasse: "leiste" },
    el("a", { klasse: "knopf", href: downloads.parquet, text: "Parquet" }), el("a", { klasse: "knopf zweit", href: downloads.csv, text: "CSV" }),
    el("a", { klasse: "knopf zweit", href: downloads.bericht, text: "Bericht (JSON)" })));
  return block;
}

function zielName(ziel) {
  const m = /^([a-z0-9_]+)(?:\[(.*)\])?$/.exec(ziel);
  const g = m && groesse(m[1]);
  return g ? g.name + (m[2] ? ` (${m[2]})` : "") : ziel;
}

const kachel = (n, text) => el("div", { klasse: "zahl" }, el("b", { text: typeof n === "string" ? n : zahlFmt(n) }), el("span", { text }));

function groessenBlock(t) {
  const tbody = el("tbody");
  for (const g of groessenDes(t.id)) tbody.append(el("tr", {},
    el("td", { text: g.name }), el("td", { klasse: "beispiele", text: g.id }), el("td", { text: g.einheit || g.typ }),
    el("td", { text: g.bereich ? `${g.bereich[0]} … ${g.bereich[1]}` : (g.werte.length ? g.werte.join(", ") : "–") }),
    el("td", { text: (g.klasse_thema && g.klasse_thema[t.id]) || g.klasse }), el("td", { text: g.rolle + (g.soll_ist ? ` (${g.soll_ist})` : "") })));
  const d = el("details", { klasse: "block" }, el("summary", { text: `Größen dieses Themas im Wörterbuch (${groessenDes(t.id).length})` }),
    el("div", { klasse: "tabelle-rahmen" }, el("table", {}, el("thead", {}, el("tr", {}, ["Größe", "Id", "Einheit / Typ", "Bereich / Werte", "Klasse", "Rolle"].map((h) => el("th", { text: h })))), tbody)));
  return d;
}

// ---- Baugrundmodell ----------------------------------------------------------------------------------------
function paketBlock() {
  const pakete = zustand.stand.baugrundmodell || [];
  const block = el("div", {});
  const ziel = (zustand.info && zustand.info.groundmodel) || "http://localhost:8500";
  const liste = el("div", { klasse: "block familie-block" }, el("h3", { text: "Pakete aus GroundModel" }));
  if (!pakete.length) liste.append(el("p", { klasse: "leise" },
    "Noch kein Paket. In GroundModel im Schritt ", el("b", { text: "Modell" }), " auf ", el("b", { text: "In GroundTunnel öffnen →" }),
    " klicken: das Paket kommt mit Bohrungen, Schichten (mit der Einheit des Modells) und Sondierungen hierher. ",
    el("a", { href: ziel, target: "_blank", rel: "noopener", text: "GroundModel öffnen ↗" })));
  const namen = { bohrungen: "Bohrungen", bohrprofile: "Schichten", sondierungen: "Sondierwerte" };
  for (const p of pakete) {
    const th = p.themen || {};
    const teile = Object.entries(th).map(([id, x]) => `${zahlFmt(x.zeilen.uebernommen)} ${namen[id] || id}`);
    const ungeprueft = Object.values(th).reduce((n, x) => n + (((x.markierungen || {}).ungeprueft || {}).bohrung_id || 0), 0);
    liste.append(el("div", { klasse: "datei" },
      el("div", {},
        el("div", { klasse: "name", text: p.projekt ? `${p.projekt} · von ${p.von}` : p.name }),
        el("div", { klasse: p.gueltig ? "ok-text" : "fehler-text", text: p.gueltig
          ? `✓ gültig · ${p.dateien} Dateien · ${p.crs || "ohne Koordinaten (lokal)"} · übernommen ${p.uebernommen.slice(0, 16).replace("T", " ")}`
          : "✗ " + p.befunde.join("; ") }),
        teile.length ? el("div", { klasse: "leise", text: "Als Eingaben: " + teile.join(", ") + (ungeprueft ? ` · ${ungeprueft} Zeilen ungeprüft markiert` : "") }) : null,
        (p.hinweise || []).length ? el("ul", { klasse: "hinweisliste" }, p.hinweise.map((h) => el("li", { text: h }))) : null),
      el("div", { klasse: "aktionen" },
        p.ruecklink ? el("a", { klasse: "knopf zweit klein", href: p.ruecklink, target: "_blank", rel: "noopener", text: "⛰ In GroundModel öffnen ↗" }) : null,
        el("button", { klasse: "knopf gefahr klein", type: "button", text: "Entfernen", onclick: async () => {
          if (!confirm(`Paket „${p.projekt || p.name}“ und die Eingaben aus ihm entfernen?`)) return;
          await api(`/api/baugrundmodell/${p.id}`, { method: "DELETE" }); await standLaden(); themaZeigen(); } }))));
  }
  const eingabe = el("input", { type: "file", accept: ".zip", hidden: true, onchange: async () => {
    const fd = new FormData(); fd.append("datei", eingabe.files[0]);
    try { await api("/api/baugrundmodell", { method: "POST", body: fd }); } catch (e) { alert(e.message); }
    await standLaden(); themaZeigen(); } });
  block.append(liste, el("div", { klasse: "block" }, el("h3", { text: "Paket als ZIP übernehmen" }),
    el("div", { klasse: "ablage" }, el("strong", { text: "ZIP mit ground-package.json" }),
      el("span", { klasse: "leise", text: "Geprüft werden Schema, Version des Data Dictionary und sha256 jeder Datei (docs/04); "
        + "die Tabellen werden Eingaben der Themen Bohrungen, Bohrprofile und Sondierungen. Ein neues Paket desselben Projekts ersetzt das alte." }),
      el("button", { klasse: "knopf", type: "button", text: "ZIP wählen", onclick: () => eingabe.click() }), eingabe)));
  return block;
}

// ---- Aktionen ----------------------------------------------------------------------------------------------
async function hochladen(thema, datei) {
  meldung(`Lese ${datei.name} …`);
  const fd = new FormData();
  fd.append("datei", datei);
  try {
    zustand.vorschau = await api(`/api/thema/${thema}/datei`, { method: "POST", body: fd });
    zustand.ergebnis = null;
    await standLaden();
    if (zustand.vorschau.pdf) return thema === "bohrungen" ? lageplanLaden(zustand.vorschau.datei.id) : pdfLaden(zustand.vorschau.datei.id);
    themaZeigen();
    $("zuordnung").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) { meldung(e.message, true); }
}

async function vorschauLaden(thema, id, blatt, kopfzeile) {
  const q = new URLSearchParams();
  if (blatt) q.set("blatt", blatt);
  if (kopfzeile) q.set("kopfzeile", kopfzeile);
  try {
    zustand.vorschau = await api(`/api/thema/${thema}/datei/${id}/vorschau?${q}`);
    const basis = `/api/thema/${thema}/datei/${id}/ergebnis`;
    zustand.ergebnis = zustand.vorschau.bericht
      ? { thema, bericht: zustand.vorschau.bericht, downloads: { parquet: `${basis}/parquet`, csv: `${basis}/csv`, bericht: `${basis}/bericht` } }
      : null;
    themaZeigen();
    $("zuordnung").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) { alert(e.message); }
}

async function uebernehmen(t, zeilen, profilSpeichern) {
  const v = zustand.vorschau;
  const befunde = $("befunde");
  befunde.textContent = "";
  try {
    const r = await api(`/api/thema/${t.id}/datei/${v.datei.id}/uebernehmen`, {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ blatt: v.blatt, kopfzeile: v.kopfzeile, zuordnung: gewaehlt(zeilen), profil_speichern: profilSpeichern }) });
    zustand.ergebnis = { thema: t.id, bericht: r.bericht, downloads: r.downloads };
    zustand.vorschau = null;
    await standLaden();
    themaZeigen();
    $("ergebnis").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) {
    befunde.append(el("ul", { klasse: "befunde" }, (e.befunde || [e.message]).map((b) => el("li", { text: b }))));
  }
}

async function entfernen(thema, id, name) {
  if (!confirm(`„${name}“ und sein Ergebnis entfernen?`)) return;
  await api(`/api/thema/${thema}/datei/${id}`, { method: "DELETE" });
  if (zustand.vorschau && zustand.vorschau.datei.id === id) zustand.vorschau = null;
  zustand.ergebnis = null;
  await standLaden();
  themaZeigen();
}

async function standLaden() {
  zustand.stand = await api("/api/stand");
  navigation();
}

function route() {
  const h = location.hash.slice(1);
  const neu = h === "modell" || zustand.wb.themen.some((t) => t.id === h) ? h : zustand.wb.themen[0].id;
  if (neu !== zustand.thema) { zustand.vorschau = null; zustand.ergebnis = null; zustand.pdf = null; zustand.lageplan = null; }
  zustand.thema = neu;
  zuletzt[schrittVon(neu).id] = neu;
  navigation();
  themaZeigen();
}

// ---- Uebergabe aus GroundModel (?pkg=<Manifest>, docs/04 §4) -------------------------------------------------
// Die Seite holt Manifest und Dateien bei GroundModel (CORS) und gibt sie dem eigenen Server; der Server selbst geht
// nicht ins Netz (GT10). Danach steht die Adresse ohne ?pkg= in der Leiste: Neuladen holt nichts zweimal.
function band(inhalt, fehler = false) {
  const b = $("uebergabe");
  b.hidden = false;
  b.className = "band" + (fehler ? " fehler" : "");
  b.textContent = "";
  b.append(...inhalt);
}

async function uebergabeAbholen(pkg) {
  band([el("span", { klasse: "kreisel" }), el("span", { text: "Baugrundmodell aus GroundModel wird übernommen …" })]);
  try {
    const url = new URL(pkg, location.href);
    if (!/^https?:$/.test(url.protocol)) throw new Error("Adresse des Pakets ist kein http(s)");
    // Eine fremde Adresse in einem Link soll nicht unbemerkt ein Paket ins Projekt legen (GT50)
    const bekannt = [location.hostname, "localhost", "127.0.0.1", new URL(zustand.info.groundmodel, location.href).hostname];
    if (!bekannt.includes(url.hostname) && !confirm(`Baugrundmodell von ${url.host} übernehmen? Das ist nicht die eingestellte Adresse von GroundModel.`)) {
      history.replaceState(null, "", location.pathname + "#baugrundmodell");
      $("uebergabe").hidden = true;
      return;
    }
    const holen = async (u) => {
      const r = await fetch(u, { credentials: "omit" });
      if (!r.ok) throw new Error(`${u.pathname.split("/").pop()}: HTTP ${r.status}${r.status === 404 ? " (Adresse abgelaufen? Sie gilt eine Stunde)" : ""}`);
      return r;
    };
    const manifest = await (await holen(url)).json();
    const fd = new FormData();
    const pfade = [];
    for (const f of [{ path: url.pathname.split("/").pop() }, ...(manifest.files || [])]) {
      const blob = await (await holen(new URL(f.path, url))).blob();
      pfade.push(f.path);
      fd.append("dateien", blob, f.path.split("/").pop());
    }
    fd.append("pfade", JSON.stringify(pfade));
    fd.append("quelle", url.href);
    const pr = await api("/api/baugrundmodell/dateien", { method: "POST", body: fd });
    history.replaceState(null, "", location.pathname + (pr.gueltig ? "#bohrungen" : "#baugrundmodell"));
    await standLaden();
    route();
    if (!pr.gueltig) {
      band([el("strong", { text: "✗ Paket nicht gültig: " }), el("span", { text: pr.befunde.join("; ") })], true);
      return;
    }
    const th = (pr.themen && pr.themen.themen) || {};
    const zeilen = (id) => (th[id] ? th[id].zeilen.uebernommen : 0);
    const ungeprueft = Object.values(th).reduce((n, x) => n + (((x.markierungen || {}).ungeprueft || {}).bohrung_id || 0), 0);
    const rueck = (pr.themen && pr.themen.ruecklink) || ((zustand.stand.baugrundmodell || []).find((p) => p.id === pr.id) || {}).ruecklink;
    band([el("strong", { klasse: "ok-text", text: "✓ Aus GroundModel übernommen" }),
      el("span", { text: `${pr.manifest.project}: ${zeilen("bohrungen")} Bohrungen und Sondierungen, ${zeilen("bohrprofile")} Schichten, `
        + `${zeilen("sondierungen")} Sondierwerte` + (ungeprueft ? ` · ${ungeprueft} Zeilen als ungeprüft markiert` : "")
        + (pr.themen.ersetzt.length ? " · ersetzt das frühere Paket" : "") }),
      el("span", { klasse: "fueller" }),
      el("a", { klasse: "knopf zweit klein", href: "#baugrundmodell", text: "Paket ansehen" }),
      rueck ? el("a", { klasse: "knopf zweit klein", href: rueck, target: "_blank", rel: "noopener", text: "⛰ Zurück zu GroundModel ↗" }) : null,
      el("button", { klasse: "knopf zweit klein", type: "button", text: "✕", "aria-label": "Schließen", onclick: () => { $("uebergabe").hidden = true; } })]);
  } catch (e) {
    history.replaceState(null, "", location.pathname + "#baugrundmodell");
    band([el("strong", { text: "✗ Paket nicht abholbar: " }), el("span", { text: e.message + ". Läuft GroundModel? Sonst dort das Paket als ZIP laden und hier hochladen." })], true);
  }
}

// Menue schliesst bei einem Klick daneben (wie in GroundModel)
document.addEventListener("click", (ev) => {
  for (const d of document.querySelectorAll("details.menue[open]")) if (!d.contains(ev.target)) d.removeAttribute("open");
});

async function start() {
  try {
    const [info, wb] = await Promise.all([api("/api/info"), api("/api/woerterbuch"), kartenLaden()]);
    zustand.wb = wb;
    zustand.info = info;
    $("wb").textContent = `${wb.version}`;
    $("katalog").href = "/api/woerterbuch/katalog.csv";
    $("info").textContent = `GroundTunnel ${info.version} · ${wb.kennung}`;
    $("quellcode").href = info.quellcode;
    await standLaden();
    window.addEventListener("hashchange", route);
    $("menue-projektdatei").addEventListener("click", (ev) => { ev.currentTarget.closest("details").removeAttribute("open"); setTimeout(() => { const b = $("projektdatei"); if (b) b.scrollIntoView({ block: "center" }); }, 400); });
    route();
    const suche = new URLSearchParams(location.search);
    const pkg = suche.get("pkg");
    if (pkg) await uebergabeAbholen(pkg);
    else if (suche.get("beispiel")) await beispielLaden();
    else beispielAngebot();
  } catch (e) {
    $("inhalt").textContent = "";
    $("inhalt").append(el("p", { klasse: "fehler-text", text: "Start fehlgeschlagen: " + e.message }));
  }
}

