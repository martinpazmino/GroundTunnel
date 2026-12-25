// GroundTunnel · Projekt und TBM, Längsschnitt aus PDF, Auswertung (Ringtabelle, Bohrungsfenster), 3D-Modell.
// docs/06 und docs/07. Nutzt el(), api(), zustand aus app.js; startet die Seite am Ende.
"use strict";

const SVG = "http://www.w3.org/2000/svg";
function svg(tag, attr = {}, ...kinder) {
  const e = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attr)) if (v !== null && v !== undefined) e.setAttribute(k === "klasse" ? "class" : k, v);
  for (const k of kinder.flat()) if (k) e.append(k);
  return e;
}
const fmt = (n, d = 1) => (n === null || n === undefined || Number.isNaN(n) ? "–" : Number(n).toLocaleString("de-DE", { maximumFractionDigits: d }));

// ---- Projekt und TBM ---------------------------------------------------------------------------------------
function projektBlock() {
  const block = el("div", { klasse: "block", id: "projekt" }, el("p", { klasse: "leise", text: "Lädt …" }));
  projektFuellen(block).catch((e) => block.append(el("p", { klasse: "fehler-text", text: e.message })));
  return block;
}

async function projektFuellen(block) {
  const p = await api("/api/projekt");
  block.textContent = "";
  const felder = {};
  const formular = el("div", { klasse: "formular" });
  for (const gr of p.gruppen) {
    const fs = el("fieldset", {}, el("legend", { text: gr.name }));
    for (const id of gr.felder) {
      const g = groesse(id);
      const wert = p.werte[id];
      let eingabe;
      if (g.typ === "kategorie") {
        eingabe = el("select", { id: `f-${id}` }, el("option", { value: "", text: "—" }),
          g.werte.map((w) => el("option", { value: w, text: w.replace(/_/g, " "), selected: w === wert })));
      } else {
        eingabe = el("input", { id: `f-${id}`, type: g.typ === "text" ? "text" : "number", step: g.typ === "ganzzahl" ? "1" : "any",
          value: wert === undefined || wert === null ? "" : String(wert) });
      }
      felder[id] = eingabe;
      const pflicht = themaVon("projekt").pflicht.flat().includes(id);
      fs.append(el("label", { klasse: "feld", for: `f-${id}`, title: g.beschreibung },
        el("span", {}, g.name, pflicht ? el("b", { klasse: "stern", text: " *" }) : null),
        el("span", { klasse: "eingabe" }, eingabe, g.einheit ? el("span", { klasse: "leise", text: g.einheit }) : null)));
    }
    formular.append(fs);
  }
  const fsA = el("fieldset", {}, el("legend", { text: "Auswertung (Bohrungsfenster, Modell)" }));
  const param = {};
  const AUSWAHL = { modell_ringe: ["alle", "roehre", "keine"], navigation: ["ja", "nein"], ringnummer_pruefen: ["ja", "nein"] };
  for (const [k, d] of Object.entries(p.parameter)) {
    const v = p.auswertung[k];
    let e;
    if (AUSWAHL[k]) e = el("select", {}, AUSWAHL[k].map((o) => el("option", { value: o, text: o, selected: o === v })));
    else e = el("input", { type: "text", value: Array.isArray(v) ? v.join("; ") : String(v) });
    param[k] = e;
    fsA.append(el("label", { klasse: "feld", title: d.text }, el("span", { text: d.text }), el("span", { klasse: "eingabe" }, e)));
  }
  formular.append(fsA);
  const status = el("div", {});
  const zeigen = (r) => {
    status.textContent = "";
    status.append(r.fehlt.length
      ? el("p", { klasse: "pflicht fehlt", text: "✗ Es fehlen: " + r.fehlt.join(", ") })
      : el("p", { klasse: "pflicht ok", text: "✓ Pflichtangaben vollständig" }));
    if (r.hinweise.length) status.append(el("ul", { klasse: "hinweise" }, r.hinweise.map((h) => el("li", { text: "⚑ " + h }))));
  };
  const speichern = el("button", { klasse: "knopf", type: "button", text: "Projekt speichern", onclick: async () => {
    const werte = {};
    for (const [id, e] of Object.entries(felder)) if (e.value !== "") werte[id] = e.value;
    const auswertung = {};
    for (const [k, e] of Object.entries(param)) {
      if (k === "fenster_kontrolle") auswertung[k] = e.value.split(/[;\s]+/).filter(Boolean);
      else auswertung[k] = e.value;
    }
    try {
      const r = await api("/api/projekt", { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ werte, auswertung }) });
      zeigen(r);
      await standLaden();
    } catch (e) {
      status.textContent = "";
      status.append(el("ul", { klasse: "befunde" }, (e.befunde || [e.message]).map((b) => el("li", { text: b }))));
    }
  } });
  block.append(el("h3", { text: "Angaben zu Beginn des Projekts" }),
    el("p", { klasse: "leise", text: "Baugrund, Maschine nach dem Maschinen-Deckblatt, Tübbingring und Vortrieb. Die Werte stehen im Wörterbuch (Thema „Projekt und TBM“) mit Einheit und Bereich; ein Wert außerhalb wird gespeichert und markiert." }),
    formular, status, el("div", { klasse: "leiste" }, speichern));
  zeigen(p);
}

// ---- Längsschnitt aus PDF ----------------------------------------------------------------------------------
const ROLLEN = { gelaende: "Gelände", achse: "Tunnelachse", firste: "Firste", sohle: "Sohle", grundwasser: "Grundwasser",
  schichtgrenze: "Schichtgrenze (Unterkante der Schicht darüber)", schicht: "Fläche = Schicht (Unterkante)", ignorieren: "ignorieren" };
const ROLLEN_FARBE = { gelaende: "#2f7d4f", achse: "#b3261e", firste: "#b3261e", sohle: "#b3261e", grundwasser: "#1e63c9",
  schichtgrenze: "#a26b00", schicht: "#6a4fa0", ignorieren: "#9a948e" };

async function pdfLaden(id) {
  try {
    zustand.pdf = await api(`/api/laengsschnitt/pdf/${id}`);
    zustand.pdf.wahl = Object.fromEntries(zustand.pdf.kandidaten.map((k) => [k.id, { rolle: k.vorschlag ? k.vorschlag.rolle : "ignorieren", name: (k.vorschlag && k.vorschlag.name) || "" }]));
    zustand.pdf.manuell = { station: [], hoehe: [] };
    zustand.vorschau = null;
    if (location.hash !== "#laengsschnitt") location.hash = "laengsschnitt";
    themaZeigen();
    $("pdf").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) { meldung(e.message, true); }
}

function pdfBlock() {
  const a = zustand.pdf;
  const block = el("div", { klasse: "block", id: "pdf" }, el("h3", { text: `Längsschnitt aus PDF: ${a.datei.name}` }));
  const k = a.kalibrierung;
  const kalText = (g, was) => g ? `${was}: ${g.punkte.length} Beschriftungen, Abweichung ≤ ${fmt(g.residuum, 3)} (${g.quelle})` : `${was}: nicht kalibriert`;
  block.append(el("div", { klasse: "chips" },
    el("span", { klasse: "chip" + (k.station ? "" : " warn"), text: kalText(k.station, "Station") }),
    el("span", { klasse: "chip" + (k.hoehe ? "" : " warn"), text: kalText(k.hoehe, "Höhe") }),
    k.ueberhoehung ? el("span", { klasse: "chip", text: `Überhöhung 1 : ${fmt(k.ueberhoehung, 1)}` }) : null,
    el("span", { klasse: "chip", text: `${a.kandidaten.length} Linien und Flächen gefunden` })));
  for (const h of a.hinweise) block.append(el("p", { klasse: "hinweis", text: "⚑ " + h }));

  // Bild mit Linien darüber (PDF-Koordinaten)
  const bild = svg("svg", { viewBox: `0 0 ${a.breite} ${a.hoehe}`, klasse: "pdf-bild", role: "img", "aria-label": "Seite des PDF mit den gefundenen Linien" });
  bild.append(svg("image", { href: a.bild, x: 0, y: 0, width: a.breite, height: a.hoehe }));
  const linien = {};
  for (const kd of a.kandidaten) {
    const pts = kd.pdf.map((p) => p.join(",")).join(" ");
    const l = svg("polyline", { points: pts, fill: "none", "stroke-width": 2.2, "vector-effect": "non-scaling-stroke", "data-id": kd.id });
    linien[kd.id] = l;
    bild.append(l);
  }
  const marken = svg("g", {});
  bild.append(marken);
  const faerben = () => {
    for (const [id, l] of Object.entries(linien)) {
      const r = a.wahl[id].rolle;
      l.setAttribute("stroke", ROLLEN_FARBE[r]);
      l.setAttribute("stroke-opacity", r === "ignorieren" ? "0.25" : "0.9");
      l.setAttribute("stroke-dasharray", r === "ignorieren" ? "4 4" : "");
    }
    marken.textContent = "";
    for (const [art, pkte] of Object.entries(a.manuell)) for (const p of pkte)
      marken.append(svg("circle", { cx: art === "station" ? p[0] : 8, cy: art === "hoehe" ? p[0] : a.hoehe - 8, r: 5, fill: "#b3261e" }));
  };
  let modus = null;
  bild.addEventListener("click", (e) => {
    if (!modus) return;
    const pt = bild.createSVGPoint(); pt.x = e.clientX; pt.y = e.clientY;
    const q = pt.matrixTransform(bild.getScreenCTM().inverse());
    const wert = prompt(modus === "station" ? "Station dieses Punkts (m, z. B. 1200 oder 1+200):" : "Höhe dieses Punkts (m NN):");
    if (wert === null || wert === "") return;
    let v = String(wert).trim().replace(",", ".");
    const km = /^(\d+)\+(\d+(?:\.\d*)?)$/.exec(v);
    v = km ? Number(km[1]) * 1000 + Number(km[2]) : Number(v);
    if (Number.isNaN(v)) return alert("keine Zahl");
    a.manuell[modus].push([modus === "station" ? q.x : q.y, v]);
    faerben(); manuellText();
  });
  const manuellInfo = el("span", { klasse: "leise" });
  const manuellText = () => { manuellInfo.textContent = `manuell: ${a.manuell.station.length} Stations-, ${a.manuell.hoehe.length} Höhenpunkte` + (modus ? ` – klicken Sie in das Bild (${modus})` : ""); };
  block.append(el("div", { klasse: "leiste" },
    el("button", { klasse: "knopf zweit klein", type: "button", text: "Station von Hand (2 Punkte)", onclick: () => { modus = "station"; a.manuell.station = []; manuellText(); } }),
    el("button", { klasse: "knopf zweit klein", type: "button", text: "Höhe von Hand (2 Punkte)", onclick: () => { modus = "hoehe"; a.manuell.hoehe = []; manuellText(); } }),
    el("button", { klasse: "knopf zweit klein", type: "button", text: "fertig", onclick: () => { modus = null; manuellText(); } }), manuellInfo));
  block.append(el("div", { klasse: "pdf-rahmen" }, bild));

  // Tabelle der Kandidaten
  const tbody = el("tbody");
  for (const kd of a.kandidaten) {
    const v = kd.vorschlag || {};
    const sel = el("select", { "aria-label": `Rolle von ${kd.id}` }, Object.entries(ROLLEN).map(([r, t]) => el("option", { value: r, text: t, selected: r === a.wahl[kd.id].rolle })));
    const name = el("input", { type: "text", value: a.wahl[kd.id].name, placeholder: "Name der Schicht", size: "22" });
    const nameZeigen = () => { name.hidden = !["schichtgrenze", "schicht"].includes(sel.value); };
    sel.addEventListener("change", () => { a.wahl[kd.id].rolle = sel.value; nameZeigen(); faerben(); });
    name.addEventListener("input", () => { a.wahl[kd.id].name = name.value; });
    nameZeigen();
    const tr = el("tr", { onmouseenter: () => linien[kd.id].setAttribute("stroke-width", 5), onmouseleave: () => linien[kd.id].setAttribute("stroke-width", 2.2) },
      el("td", {}, el("span", { klasse: "farbfeld", style: `background:${kd.farbe || "#000"}` }), " ", kd.id),
      el("td", { text: `${kd.art}${kd.gestrichelt ? ", gestrichelt" : ""}${kd.raster ? ", Raster" : ""}` }),
      el("td", { text: v.von !== undefined ? `${fmt(v.von, 0)} – ${fmt(v.bis, 0)} m` : "–" }),
      el("td", { text: v.hoehe_mittel !== undefined ? `${fmt(v.hoehe_mittel, 1)} m` : "–" }),
      el("td", {}, el("div", { klasse: "wahl" }, sel, name), v.grund ? el("div", { klasse: "grund", text: "Vorschlag: " + v.grund }) : null));
    tbody.append(tr);
  }
  block.append(el("div", { klasse: "tabelle-rahmen" }, el("table", {},
    el("thead", {}, el("tr", {}, ["Linie", "Art", "Station", "Höhe (Mittel)", "Rolle"].map((h) => el("th", { text: h })))), tbody)));
  const unterste = el("input", { type: "text", value: a.unterste || "", placeholder: "z. B. Tertiärer Ton", size: "22" });
  const befunde = el("div", {});
  block.append(el("div", { klasse: "leiste" }, el("label", {}, "Schicht unter der tiefsten Grenze", unterste)),
    el("p", { klasse: "leise", text: "Eine Schichtgrenze ist die Unterkante der Schicht darüber; ihr Name kommt aus den Beschriftungen zwischen den Linien. Übernommen wird nur, was hier steht." }),
    el("div", { klasse: "leiste" }, el("button", { klasse: "knopf", type: "button", id: "pdf-uebernehmen", text: "Längsschnitt übernehmen", onclick: async () => {
      befunde.textContent = "";
      const kalibrierung = {};
      if (a.manuell.station.length >= 2) kalibrierung.station = a.manuell.station;
      if (a.manuell.hoehe.length >= 2) kalibrierung.hoehe = a.manuell.hoehe;
      try {
        const r = await api(`/api/laengsschnitt/pdf/${a.datei.id}/uebernehmen`, { method: "POST", headers: { "content-type": "application/json" },
          body: JSON.stringify({ seite: a.seite, rollen: a.wahl, unterste: unterste.value, kalibrierung }) });
        zustand.ergebnis = { thema: "laengsschnitt", bericht: r.bericht, downloads: r.downloads };
        zustand.pdf = null;
        await standLaden(); themaZeigen();
        $("ergebnis").scrollIntoView({ behavior: "smooth", block: "start" });
      } catch (e) { befunde.append(el("ul", { klasse: "befunde" }, (e.befunde || [e.message]).map((b) => el("li", { text: b })))); }
    } }), el("button", { klasse: "knopf zweit", type: "button", text: "Schließen", onclick: () => { zustand.pdf = null; themaZeigen(); } })), befunde);
  if (a.flaechen) block.append(flaechenBlock(a));
  if (a.bohrungen && a.bohrungen.length) block.append(bohrungenBlock(a));
  faerben(); manuellText();
  return block;
}

// Farbflaechen: Schichten als gefuellte Flaechen, Namen aus der Legende (docs/06 §2.3)
function flaechenBlock(a) {
  const f = a.flaechen;
  const namen = {}, ignorieren = {};
  const ZUSTAND = { mehrdeutig: "⚑ mehrere Legendeneinträge: bitte benennen", ebene: "⚑ Name aus der CAD-Ebene: bitte prüfen",
    ohne_legende: "⚑ ohne Legende: bitte benennen" };
  const tbody = el("tbody");
  for (const fa of f.farben) {
    const k = fa.schluessel || fa.farbe;
    const eingabe = el("input", { type: "text", value: fa.vorschlag || "", size: "28", placeholder: "Name der Schicht",
      "aria-label": `Name der Fläche ${fa.ebene || fa.farbe}` });
    const keine = el("input", { type: "checkbox", checked: !!fa.ignoriert, "aria-label": `${fa.ebene || fa.farbe} ist keine Schicht` });
    keine.addEventListener("change", () => { eingabe.disabled = keine.checked; });
    eingabe.disabled = keine.checked;
    namen[k] = eingabe; ignorieren[k] = keine;
    const im_plan = (fa.beschriftungen || []).map(([t, n]) => `${t}${f.abkuerzungen && f.abkuerzungen[t] ? " = " + f.abkuerzungen[t] : ""} (${n}×)`).join(", ");
    tbody.append(el("tr", {},
      el("td", {}, el("span", { klasse: "farbfeld", style: `background:${fa.farbe}` }), " ", fa.farbe,
        fa.ebene ? el("div", { klasse: "grund", text: `Ebene: ${fa.ebene}` }) : null),
      el("td", {}, fa.legende.length ? fa.legende.join(" / ") : "–", (fa.zusatz || []).length ? el("div", { klasse: "grund", text: fa.zusatz.join(" · ") }) : null),
      el("td", { text: `${fmt(100 * fa.anteil, 1)} %` }),
      el("td", {}, eingabe, ZUSTAND[fa.zustand] ? el("div", { klasse: "grund warn", text: ZUSTAND[fa.zustand] }) : null,
        im_plan ? el("div", { klasse: "grund", text: "im Plan beschriftet: " + im_plan }) : null),
      el("td", {}, el("label", {}, keine, " keine Schicht"))));
  }
  const befunde = el("div", {});
  const knopf = el("button", { klasse: "knopf", type: "button", id: "flaechen-uebernehmen", text: "Flächen als Boden übernehmen", onclick: async () => {
    befunde.textContent = "";
    try {
      const r = await api(`/api/laengsschnitt/pdf/${a.datei.id}/flaechen`, { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ seite: a.seite, namen: Object.fromEntries(Object.entries(namen).map(([k, i]) => [k, i.value])),
          ignorieren: Object.entries(ignorieren).filter(([, b]) => b.checked).map(([k]) => k) }) });
      befunde.append(el("p", { klasse: "ok-text", text: `Übernommen: ${r.namen.join(", ")}` + (r.offen.length ? ` – noch ohne bestätigten Namen: ${r.offen.length}` : "") }));
      for (const h of r.hinweise) befunde.append(el("p", { klasse: "hinweis", text: "⚑ " + h }));
      await standLaden();
    } catch (e) { befunde.append(el("ul", { klasse: "befunde" }, (e.befunde || [e.message]).map((b) => el("li", { text: b })))); }
  } });
  return el("div", { klasse: "block", id: "flaechen" },
    el("h3", { text: "Farbflächen (Schichten als Flächen)" }),
    el("p", { klasse: "leise", text: `Station ${fmt(f.bereich[0], 0)} – ${fmt(f.bereich[1], 0)} m, Höhe ${fmt(f.hoehen[0], 1)} – ${fmt(f.hoehen[1], 1)} m, Zelle ${fmt(f.aufloesung.station, 2)} m × ${fmt(f.aufloesung.hoehe, 2)} m. Eine Fläche ist eine Farbe und, wenn das PDF sie trägt, eine CAD-Ebene; der Name kommt aus der Legende. Was nicht eindeutig ist, bleibt markiert, bis es benannt ist; der Text im Namensfeld wird mit dem Klick übernommen. „keine Schicht“ (z. B. Tübbing, Symbol): dort gilt die nächste Schicht darüber oder darunter. Die Flächen geben den Boden an der Ortsbrust; die Achse kommt weiter aus den Linien, der Trasse oder den Ringen.` }),
    ...f.hinweise.map((h) => el("p", { klasse: "hinweis", text: "⚑ " + h })),
    el("div", { klasse: "tabelle-rahmen" }, el("table", {},
      el("thead", {}, el("tr", {}, ["Fläche", "Legende", "Anteil am Plot", "Name", ""].map((h) => el("th", { text: h })))), tbody)),
    el("div", { klasse: "leiste" }, knopf), befunde);
}

// Beschriftete Aufschluesse des Laengsschnitts: Kennung und Station (Mitte der Beschriftung)
function bohrungenBlock(a) {
  const wahl = {};
  const tbody = el("tbody");
  for (const b of a.bohrungen) {
    const box = el("input", { type: "checkbox", checked: true, "aria-label": `${b.bohrung_id} übernehmen` });
    wahl[b.bohrung_id] = box;
    tbody.append(el("tr", {}, el("td", {}, box), el("td", { text: b.bohrung_id }), el("td", { text: `${fmt(b.station, 1)} m` }),
      el("td", { text: `± ${fmt(b.unsicherheit, 1)} m` }), el("td", { text: b.hinweis || "" })));
  }
  const befunde = el("div", {});
  const knopf = el("button", { klasse: "knopf", type: "button", id: "bohrungen-uebernehmen", text: "Als Bohrungen übernehmen", onclick: async () => {
    befunde.textContent = "";
    try {
      const auswahl = Object.entries(wahl).filter(([, b]) => b.checked).map(([k]) => k);
      const r = await api(`/api/laengsschnitt/pdf/${a.datei.id}/bohrungen`, { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ seite: a.seite, auswahl }) });
      befunde.append(el("p", { klasse: "ok-text", text: `${r.bericht.zeilen.uebernommen} Bohrungen übernommen (Thema Bohrungen), jede Station markiert.` }));
      await standLaden();
    } catch (e) { befunde.append(el("ul", { klasse: "befunde" }, (e.befunde || [e.message]).map((b) => el("li", { text: b })))); }
  } });
  return el("div", { klasse: "block", id: "pdf-bohrungen" },
    el("h3", { text: `Bohrungen im Längsschnitt (${a.bohrungen.length})` }),
    el("p", { klasse: "leise", text: "Kennung und Station aus der Beschriftung. Die Mitte der Beschriftung ist nicht die Bohrsäule: die Unsicherheit ist die halbe Breite der Beschriftung. Ein Fenster, das schmaler ist, wird ausgeschlossen. Versatz, Ansatzhöhe, Aufschlussart und Schichten kommen aus dem Gutachten (Thema Bohrprofile) oder einer Tabelle." }),
    el("div", { klasse: "tabelle-rahmen" }, el("table", {},
      el("thead", {}, el("tr", {}, ["", "Kennung", "Station", "Unsicherheit", "Hinweis"].map((h) => el("th", { text: h })))), tbody)),
    el("div", { klasse: "leiste" }, knopf), befunde);
}

// ---- Lageplan als PDF: Station und Versatz der Aufschlüsse (docs/06 §2.5) ----------------------------------
async function lageplanLaden(id) {
  try {
    meldung("Lese den Lageplan … (ein großer Plan braucht einige Sekunden)");
    zustand.lageplan = await api(`/api/lageplan/pdf/${id}`);
    zustand.lageplan.reihe = zustand.lageplan.vorschlag;
    zustand.lageplan.gewaehlt = null;
    zustand.vorschau = null;
    meldung("");
    if (location.hash !== "#bohrungen") location.hash = "bohrungen";
    themaZeigen();
    $("lageplan").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) { meldung(e.message, true); }
}

function lageplanBlock() {
  const a = zustand.lageplan;
  const block = el("div", { klasse: "block", id: "lageplan" }, el("h3", { text: `Lageplan aus PDF: ${a.datei.name}` }));
  for (const h of a.hinweise) block.append(el("p", { klasse: "hinweis", text: "⚑ " + h }));
  if (!a.reihen.length) return block;
  // Stationsreihen: eine wählen (vorgeschlagen: die zum Längsschnitt passt)
  const reihenWahl = el("div", { klasse: "reihen" });
  for (const r of a.reihen) {
    const knopf = el("input", { type: "radio", name: "lp-reihe", value: r.id, checked: r.id === a.reihe,
      onchange: () => { a.reihe = r.id; a.gewaehlt = null; themaZeigen(); } });
    const achse = r.achsenpunkte >= 2 && !r.hinweise.some((h) => h.startsWith("Achse nicht gefunden"));
    reihenWahl.append(el("label", { klasse: "chip" + (achse ? "" : " warn") }, knopf, " ",
      el("b", { text: r.ebene || "ohne Ebene" }),
      ` · ${r.anzahl} Stationen ${fmt(r.bereich[0], 0)}–${fmt(r.bereich[1], 0)} m · `
      + (achse ? `Abweichung ≤ ${fmt(r.abweichung_m, 2)} m, ${fmt(r.massstab_m_je_pt, 3)} m/pt` : "keine Achse")
      + (r.id === a.vorschlag ? " · vorgeschlagen" : "")));
  }
  block.append(el("p", { klasse: "leise", text: a.laengsschnitt_bereich
    ? `Längsschnitt im Projekt: Station ${fmt(a.laengsschnitt_bereich[0], 0)}–${fmt(a.laengsschnitt_bereich[1], 0)} m. Vorgeschlagen ist die Reihe, die dazu passt.`
    : "Noch kein Längsschnitt übernommen: vorgeschlagen ist die Reihe mit den meisten Achsenpunkten." }), reihenWahl);
  const r = a.reihen.find((x) => x.id === a.reihe);
  for (const h of r.hinweise) block.append(el("p", { klasse: "hinweis", text: "⚑ " + h }));
  const liste = a.bohrungen[r.id] || [];
  // Plan mit Achse und den gefundenen Punkten
  const farbeVon = (b) => (b.entfallen ? "#9a948e" : b.weit ? "#a26b00" : "#b3261e");
  const ganz = `0 0 ${a.breite} ${a.hoehe}`;
  const plan = svg("svg", { viewBox: ganz, klasse: "pdf-bild lp-plan", role: "img", "aria-label": "Lageplan mit Achse und Aufschlüssen" });
  plan.append(svg("image", { href: a.bild, x: 0, y: 0, width: a.breite, height: a.hoehe }));
  if (r.achse_pdf.length >= 2) plan.append(svg("polyline", { points: r.achse_pdf.map((p) => p.join(",")).join(" "), fill: "none", stroke: "#1e63c9", "stroke-width": 2.5, "vector-effect": "non-scaling-stroke", "stroke-opacity": 0.8 }));
  for (const b of liste) plan.append(svg("circle", { cx: b.pdf[0], cy: b.pdf[1], r: 6, fill: "none", stroke: farbeVon(b), "stroke-width": 2, "vector-effect": "non-scaling-stroke" }));
  // Ausschnitt in hoher Auflösung um den gewählten Aufschluss
  const detail = el("div", { klasse: "lp-detail" });
  const zeigen = (b) => {
    a.gewaehlt = b.bohrung_id;
    for (const tr of tbody.children) tr.classList.toggle("gewaehlt", tr.dataset.id === b.bohrung_id);
    const w = 160, h = 100, [x, y] = b.pdf;
    const box = [x - w / 2, y - h / 2, x + w / 2, y + h / 2];
    const bild = svg("svg", { viewBox: `${box[0]} ${box[1]} ${w} ${h}`, klasse: "lp-ausschnitt", role: "img", "aria-label": `Ausschnitt um ${b.bohrung_id}` });
    bild.append(svg("image", { href: `/api/lageplan/pdf/${a.datei.id}/ausschnitt?seite=${a.seite}&x0=${box[0]}&y0=${box[1]}&x1=${box[2]}&y1=${box[3]}`, x: box[0], y: box[1], width: w, height: h }));
    if (r.achse_pdf.length >= 2) bild.append(svg("polyline", { points: r.achse_pdf.map((p) => p.join(",")).join(" "), fill: "none", stroke: "#1e63c9", "stroke-width": 2, "vector-effect": "non-scaling-stroke", "stroke-opacity": 0.7 }));
    bild.append(svg("circle", { cx: x, cy: y, r: 3.5, fill: "none", stroke: farbeVon(b), "stroke-width": 2.5, "vector-effect": "non-scaling-stroke" }));
    detail.textContent = "";
    detail.append(bild, el("div", {}, el("p", {}, el("b", { text: b.bohrung_id }), ` · Station ${fmt(b.station, 2)} m ± ${fmt(b.unsicherheit, 1)} m · Versatz ${fmt(b.versatz, 2)} m (rechts positiv)`),
      el("p", { klasse: "leise", text: `Punkt: ${b.symbol}. Blau die Achse, wie sie gelesen wurde; der Kreis ist der Punkt, der auf sie projiziert wird.` }),
      b.hinweis ? el("p", { klasse: "hinweis", text: "⚑ " + b.hinweis }) : null));
  };
  block.append(el("div", { klasse: "pdf-rahmen" }, plan), detail);
  // Tabelle: gewählt sind alle außer den entfallenen und denen weit neben der Achse
  const wahl = {};
  const tbody = el("tbody");
  for (const b of liste) {
    const box = el("input", { type: "checkbox", checked: !b.entfallen && !b.weit, "aria-label": `${b.bohrung_id} übernehmen` });
    wahl[b.bohrung_id] = box;
    const tr = el("tr", { "data-id": b.bohrung_id, onclick: (e) => { if (e.target !== box) zeigen(b); } },
      el("td", {}, box), el("td", { text: b.bohrung_id }), el("td", { text: `${fmt(b.station, 2)} m` }),
      el("td", { text: `${fmt(b.versatz, 2)} m` }), el("td", { text: `± ${fmt(b.unsicherheit, 1)} m` }),
      el("td", { text: b.symbol }), el("td", { text: [b.entfallen ? "entfallen" : "", b.hinweis].filter(Boolean).join("; ").replace(/^entfallen; im Plan als entfallen bezeichnet/, "entfallen") }));
    tbody.append(tr);
  }
  const befunde = el("div", {});
  const knopf = el("button", { klasse: "knopf", type: "button", id: "lageplan-uebernehmen", text: "Als Bohrungen übernehmen", onclick: async () => {
    befunde.textContent = "";
    try {
      const auswahl = Object.entries(wahl).filter(([, b]) => b.checked).map(([k]) => k);
      const res = await api(`/api/lageplan/pdf/${a.datei.id}/uebernehmen`, { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ seite: a.seite, reihe: r.id, auswahl }) });
      zustand.ergebnis = { thema: "bohrungen", bericht: res.bericht, downloads: res.downloads };
      befunde.append(el("p", { klasse: "ok-text", text: `${res.bericht.zeilen.uebernommen} Aufschlüsse übernommen (Station und Versatz), jede Station mit ihrer Unsicherheit markiert. Kommt eine Bohrung auch aus dem Längsschnitt, gilt die genauere Station.` }));
      await standLaden();
    } catch (e) { befunde.append(el("ul", { klasse: "befunde" }, (e.befunde || [e.message]).map((x) => el("li", { text: x })))); }
  } });
  block.append(el("p", { klasse: "leise", text: "Station und Versatz sind die Projektion des Symbols (Schnitt des Fadenkreuzes, sonst die Mitte) auf die Achse der gewählten Reihe. Eine Zeile anklicken zeigt den Ausschnitt im Plan. Entfallene und weit neben der Achse liegende sind nicht gewählt." }),
    el("div", { klasse: "tabelle-rahmen" }, el("table", { klasse: "lp-tabelle" },
      el("thead", {}, el("tr", {}, ["", "Kennung", "Station", "Versatz", "Unsicherheit", "Punkt", "Hinweis"].map((h) => el("th", { text: h })))), tbody)),
    el("div", { klasse: "leiste" }, knopf, el("button", { klasse: "knopf zweit", type: "button", text: "Schließen", onclick: () => { zustand.lageplan = null; themaZeigen(); } })), befunde);
  const erst = liste.find((b) => b.bohrung_id === a.gewaehlt) || liste.find((b) => !b.entfallen && !b.weit);
  if (erst) zeigen(erst);
  return block;
}

// ---- Längsschnitt mit Tunnel, Bohrungen und Fenstern (SVG) -------------------------------------------------
/** Muster fuer Extrapoliertes, dasselbe Zeichen wie in GroundModel. */
function schraffur(id) {
  return svg("pattern", { id, width: 7, height: 7, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" },
    svg("line", { x1: 0, y1: 0, x2: 0, y2: 7, stroke: "#1b1917", "stroke-width": 1.8, "stroke-opacity": 0.75 }));
}

function laengsschnittSvg(an) {
  const B = 1000, H = 320, rand = { l: 48, r: 10, o: 10, u: 26 };
  const [s0, s1] = an.station;
  const alle = [];
  for (const sch of an.schichten) alle.push(...sch.oben, ...sch.unten);
  for (const l of Object.values(an.linien)) alle.push(...l);
  const z = alle.filter((v) => v !== null);
  const z0 = Math.min(...z), z1 = Math.max(...z);
  const X = (s) => rand.l + ((s - s0) / (s1 - s0)) * (B - rand.l - rand.r);
  const Y = (h) => rand.o + ((z1 - h) / (z1 - z0 || 1)) * (H - rand.o - rand.u);
  const g = svg("svg", { viewBox: `0 0 ${B} ${H}`, klasse: "ls-svg", role: "img", "aria-label": "Längsschnitt mit Tunnel, Bohrungen und Bohrungsfenstern (überhöht)" });
  for (const sch of an.schichten) {
    const st = sch.s || an.s;                       // Farbflaechen: eigene Stationen je Streifen
    const ok = st.map((_, i) => sch.oben[i] !== null && sch.unten[i] !== null);
    const oben = st.map((s, i) => [X(s), Y(sch.oben[i])]).filter((_, i) => ok[i]);
    const unten = st.map((s, i) => [X(s), Y(sch.unten[i])]).filter((_, i) => ok[i]).reverse();
    g.append(svg("polygon", { points: [...oben, ...unten].map((p) => p.join(",")).join(" "), fill: sch.farbe, stroke: "none" },
      svg("title", {}, document.createTextNode(sch.name))));
  }
  // unter den Endteufen: schraffiert, nur ueber den gezeichneten Schichten (GT51)
  if (an.endteufe) {
    const boden = Y(z0);
    const punkte = an.s.map((s, i) => `${X(s).toFixed(1)},${Math.min(boden, Y(an.endteufe[i])).toFixed(1)}`);
    const maske = svg("clipPath", { id: "ls-schichten" }, [...g.querySelectorAll("polygon")].map((p) => svg("polygon", { points: p.getAttribute("points") })));
    g.append(svg("defs", {}, schraffur("ls-schraffur"), maske),
      svg("g", { "clip-path": "url(#ls-schichten)", id: "unter-endteufe" },
        svg("polygon", { points: [...punkte, `${X(s1)},${boden}`, `${X(s0)},${boden}`].join(" "), fill: "url(#ls-schraffur)" },
          svg("title", {}, document.createTextNode("unter den Endteufen: keine Bohrung reicht so tief"))),
        svg("polyline", { points: punkte.join(" "), fill: "none", stroke: "#1b1917", "stroke-width": 1.4, "stroke-dasharray": "5 3" })));
  }
  const linie = (werte, attr) => {
    let d = "", an_ = false;
    werte.forEach((v, i) => { if (v === null) { an_ = false; return; } d += `${an_ ? "L" : "M"}${X(an.s[i]).toFixed(1)},${Y(v).toFixed(1)} `; an_ = true; });
    return svg("path", { d, fill: "none", ...attr });
  };
  for (const f of an.fenster) {
    const zm = an.linien.firste[an.s.findIndex((s) => s >= f.station)];
    g.append(svg("rect", { x: X(f.station - f.w), width: Math.max(2, X(f.station + f.w) - X(f.station - f.w)), y: rand.o, height: H - rand.o - rand.u,
      fill: f.referenz ? "#2f7d4f" : "#b3261e", "fill-opacity": 0.18 }, svg("title", {}, document.createTextNode(`${f.id}${f.ausschluss ? ": " + f.ausschluss : " (Referenz)"}`))));
  }
  if (an.linien.grundwasser) g.append(linie(an.linien.grundwasser, { stroke: "#1e63c9", "stroke-dasharray": "6 4", "stroke-width": 1.5 }));
  g.append(linie(an.linien.firste, { stroke: "#1b1917", "stroke-width": 2 }), linie(an.linien.sohle, { stroke: "#1b1917", "stroke-width": 2 }));
  for (const b of an.bohrungen) {
    for (const [n, o, u] of b.schichten) g.append(svg("rect", { x: X(b.station) - 3, width: 6, y: Y(o), height: Math.max(0.5, Y(u) - Y(o)), fill: an.farben[n] || "#999", stroke: "#1b1917", "stroke-width": 0.5 },
      svg("title", {}, document.createTextNode(`${b.id}: ${n}`))));
    g.append(svg("text", { x: X(b.station), y: rand.o + 10, "text-anchor": "middle", "font-size": 11, fill: "currentColor" }, document.createTextNode(b.id)));
  }
  // Achsen
  for (let s = Math.ceil(s0 / 100) * 100; s <= s1; s += 100)
    g.append(svg("text", { x: X(s), y: H - 8, "text-anchor": "middle", "font-size": 11, fill: "currentColor" }, document.createTextNode(`${Math.floor(s / 1000)}+${String(s % 1000).padStart(3, "0")}`)));
  const schritt = (z1 - z0) > 40 ? 10 : 5;
  for (let h = Math.ceil(z0 / schritt) * schritt; h <= z1; h += schritt)
    g.append(svg("text", { x: rand.l - 6, y: Y(h) + 4, "text-anchor": "end", "font-size": 11, fill: "currentColor" }, document.createTextNode(String(h))));
  return g;
}

const BODENQUELLE = { prognose: "Prognose aus dem Längsschnitt", interpretation: "zwischen den Bohrungen interpoliert", beobachtung: "in der Bohrung beobachtet" };

function ringDiagramm(an, groesse_) {
  const r = an.ringe;
  const werte = r[groesse_] || [];
  const B = 1000, H = 220, rand = { l: 48, r: 10, o: 10, u: 22 };
  const [s0, s1] = an.station;
  const z = werte.filter((v) => v !== null);
  const g = svg("svg", { viewBox: `0 0 ${B} ${H}`, klasse: "ls-svg", role: "img", "aria-label": `Ringwerte ${groesse_} über der Station` });
  if (!z.length) { g.append(svg("text", { x: B / 2, y: H / 2, "text-anchor": "middle", fill: "currentColor" }, document.createTextNode("keine Werte"))); return g; }
  const z0 = Math.min(...z), z1 = Math.max(...z);
  const X = (s) => rand.l + ((s - s0) / (s1 - s0)) * (B - rand.l - rand.r);
  const Y = (h) => rand.o + ((z1 - h) / (z1 - z0 || 1)) * (H - rand.o - rand.u);
  for (let i = 0; i < werte.length; i++) {
    if (werte[i] === null) continue;
    const imFenster = r.fenster[i], beobachtet = r.quelle[i] === "beobachtung", farbe = an.farben[r.einheit[i]] || "#888";
    g.append(svg("circle", { cx: X(r.station[i]), cy: Y(werte[i]), r: imFenster ? 3.6 : 2, fill: beobachtet ? farbe : "none",
      stroke: beobachtet ? "currentColor" : farbe, "stroke-width": beobachtet ? 0.8 : 1.3 },
      svg("title", {}, document.createTextNode(`Ring ${r.ring[i]} · ${fmt(werte[i], 1)} · ${r.einheit[i] || "–"} (${BODENQUELLE[r.quelle[i]] || "–"})${imFenster ? " · " + imFenster : ""}`))));
  }
  for (const v of [z0, (z0 + z1) / 2, z1]) g.append(svg("text", { x: rand.l - 6, y: Y(v) + 4, "text-anchor": "end", "font-size": 11, fill: "currentColor" }, document.createTextNode(fmt(v, 0))));
  for (let s = Math.ceil(s0 / 100) * 100; s <= s1; s += 100)
    g.append(svg("text", { x: X(s), y: H - 6, "text-anchor": "middle", "font-size": 11, fill: "currentColor" }, document.createTextNode(`${Math.floor(s / 1000)}+${String(s % 1000).padStart(3, "0")}`)));
  return g;
}

function legende(farben, zusatz = []) {
  return el("div", { klasse: "legende" }, Object.entries(farben).map(([n, f]) => el("span", {}, el("span", { klasse: "farbfeld", style: `background:${f}` }), " ", n)),
    zusatz.map(([klasse, text]) => el("span", {}, el("span", { klasse: `farbfeld ${klasse}` }), " ", text)));
}

// ---- Auswertung --------------------------------------------------------------------------------------------
function auswertungBlock() {
  const block = el("div", { klasse: "block", id: "auswertung" });
  const inhalt = el("div", {});
  const knopf = el("button", { klasse: "knopf", type: "button", text: "Ringtabelle und Fenster rechnen", onclick: async () => {
    knopf.disabled = true; knopf.textContent = "rechnet …";
    try { await api("/api/auswertung", { method: "POST" }); await standLaden(); await laden(); }
    catch (e) { inhalt.textContent = ""; inhalt.append(el("ul", { klasse: "befunde" }, (e.befunde || [e.message]).map((b) => el("li", { text: b })))); }
    knopf.disabled = false; knopf.textContent = "neu rechnen";
  } });
  block.append(el("h3", { text: "Ringtabelle, Bohrungsfenster und Modell" }),
    el("p", { klasse: "leise", text: "Rechnet aus allen übernommenen Eingaben: Lage der Ringe, Maschinenwerte im Vortrieb (Median und IQR je Ring), FPI, TPI und spezifische Energie, den Boden an der Ortsbrust (Flächenanteile), die Bohrungsfenster und das 3D-Modell." }),
    el("div", { klasse: "leiste" }, knopf), inhalt);
  async function laden() {
    const r = await api("/api/auswertung");
    inhalt.textContent = "";
    if (!r.bericht) { inhalt.append(el("p", { klasse: "leise", text: "Noch nicht gerechnet." })); return; }
    knopf.textContent = "neu rechnen";
    const b = r.bericht;
    const haupt = `±${b.parameter.fenster_halbbreite}`;
    inhalt.append(el("div", { klasse: "zahlen" },
      kachel(b.ringe, "Ringe"), kachel(b.ringe_im_fenster, "Ringe in Referenzfenstern"),
      kachel(`${b.fenster[haupt].referenz} / ${b.fenster[haupt].gesamt}`, `Fenster ${haupt} m Referenz / alle`),
      kachel(b.bohrungen_mit_station, "Bohrungen mit Station"), kachel(b.schichten.length, "Schichten")));
    inhalt.append(el("ul", { klasse: "quellen" },
      el("li", { text: `Lage der Ringe: ${b.lage_der_ringe}` }), el("li", { text: `Höhe der Achse: ${b.achshoehe || "–"}` }),
      el("li", { text: `Boden: ${b.boden || "–"} (${b.boden_klasse || "–"})` }), el("li", { text: `Vortrieb: ${b.vortrieb_regel}` }),
      el("li", { text: `Fenster: ${Object.entries(b.fenster).map(([w, f]) => `${w} m ${f.referenz}/${f.gesamt}`).join(" · ")}` }),
      b.sondierungen ? el("li", { text: `Sondierungen: ${b.sondierungen}, davon ${b.sondierungen_an_der_ortsbrust} mit Werten an der Ortsbrust (Kontext in Ring und Fenster, nie Referenz)` }) : null,
      b.ringe_unter_endteufe ? el("li", { text: `Unter den Endteufen: ${b.ringe_unter_endteufe} von ${b.ringe} Ringen. Dort hat keine Bohrung die ganze Ortsbrust gesehen.` }) : null,
      el("li", { text: `Gerechnet ${b.erstellt.replace("T", " ").replace("Z", " UTC")} · ${b.woerterbuch}` })));
    if (r.veraltet) inhalt.append(el("p", { klasse: "hinweis", text: "⚑ Eingaben oder Projekt sind seit diesem Lauf geändert: die Zahlen hier sind veraltet, bitte neu rechnen" }));
    for (const h of b.hinweise) inhalt.append(el("p", { klasse: "hinweis", text: "⚑ " + h }));
    if (b.projekt_fehlt && b.projekt_fehlt.length) inhalt.append(el("p", { klasse: "hinweis", text: "⚑ Im Projekt fehlen: " + b.projekt_fehlt.join(", ") }));
    const d = r.dateien;
    inhalt.append(el("div", { klasse: "leiste" },
      el("a", { klasse: "knopf", href: d["ringtabelle.csv"], text: "Ringtabelle CSV" }), el("a", { klasse: "knopf zweit", href: d["ringtabelle.parquet"], text: "Parquet" }),
      el("a", { klasse: "knopf zweit", href: d["fenster.csv"], text: "Fenster CSV" }), el("a", { klasse: "knopf zweit", href: d["bohrungen.csv"], text: "Bohrungen CSV" }),
      b.sondierungen ? el("a", { klasse: "knopf zweit", href: d["sondierungen.csv"], text: "Sondierungen CSV" }) : null,
      el("a", { klasse: "knopf zweit", href: d["bericht.json"], text: "Bericht" }), el("a", { klasse: "knopf zweit", href: d["modell.ifc"], text: "IFC 4.3" }),
      el("a", { klasse: "knopf zweit", href: "#modell", text: "3D-Modell ansehen" })));
    inhalt.append(el("div", { klasse: "block familie-block" },
      el("h3", { text: "Weiter in GroundML" }),
      el("p", { klasse: "leise", text: "Paket aus diesem Lauf: Ringtabelle, Bohrungsfenster, Bericht und das Paket aus GroundModel (Prüfstand der Bohrungen). »Weiter in GroundML« öffnet die Seite von GroundML mit dem Paket (eine Stunde abholbar); das ZIP geht auch in Orange (Widget Ground-Paket) oder an python -m groundml lernen." }),
      el("div", { klasse: "leiste" },
        el("button", { klasse: "knopf", type: "button", text: "◆ Weiter in GroundML", onclick: (ev) => weiterInGroundML(ev.currentTarget) }),
        el("a", { klasse: "knopf zweit", href: "/api/paket/ground-ml", download: "", text: "Paket (ZIP)" }))));
    if (r.ansicht) {
      const an = r.ansicht;
      inhalt.append(el("h3", {}, "Längsschnitt (überhöht): Schichten, Tunnel, Bohrungen, Fenster", karteKnopf(karteFinden("ortsbrust"))), laengsschnittSvg(an),
        legende(an.farben, an.endteufe ? [["schraffiert", "unter den Endteufen: keine Bohrung reicht so tief"]] : []));
      const wahl = el("select", {}, [["tpi_median", "TPI (Drehmoment je Penetration)"], ["fpi_median", "FPI (Vorschubkraft je Penetration)"],
        ["se_rot_median", "spezifische Energie"], ["penetration_median", "Penetration"], ["vortriebsgeschwindigkeit_median", "Vortriebsgeschwindigkeit"]]
        .filter(([k]) => an.ringe[k]).map(([k, t]) => el("option", { value: k, text: t })));
      const platz = el("div", {}), erklaert = el("span", {});
      const zeichnen = () => { platz.replaceChildren(ringDiagramm(an, wahl.value)); erklaert.replaceChildren(karteKnopf(karteZuSpalte(wahl.value)) || ""); };
      wahl.addEventListener("change", zeichnen);
      zeichnen();
      inhalt.append(el("h3", { text: "Ringwerte (Median im Vortrieb) über der Station" }),
        el("p", { klasse: "leise", id: "ringfarbe", text: `Farbe = Schicht an der Ortsbrust, ${BODENQUELLE[b.boden_klasse] || "ohne Längsschnitt"}. Gefüllt: in der Bohrung beobachtet. Leer: nicht beobachtet.` }),
        el("div", { klasse: "leiste" }, el("label", {}, "Größe", wahl), erklaert, el("span", { klasse: "leise", text: "groß = Ring in einem Referenzfenster" })), platz);
    }
  }
  laden().catch((e) => inhalt.append(el("p", { klasse: "fehler-text", text: e.message })));
  return block;
}

function fensterBlock() {
  const block = el("div", { klasse: "block", id: "fenster" }, el("h3", {}, "Bohrungsfenster", karteKnopf(karteFinden("bohrungsfenster"))));
  fensterFuellen(block).catch((e) => block.append(el("p", { klasse: "fehler-text", text: e.message })));
  return block;
}

async function fensterFuellen(block) {
  const r = await api("/api/auswertung");
  if (!r.bericht) { block.append(el("p", { klasse: "leise", text: "Noch nicht gerechnet: im Thema Ringtabelle „rechnen“." })); return; }
  const tab = await fetch(r.dateien["fenster.csv"]).then((x) => x.text());
  const zeilen = tab.trim().split(/\r?\n/).map((z) => parseCsv(z));
  const kopf = zeilen[0];
  const zeigen = ["fenster_id", "station", "versatz", "halbbreite", "ringe_gueltig", "ausschluss", "ortsbrust_einheit", "laengsschnitt_einheit", "tpi_median", "fpi_median", "se_rot_median", "sondierungen_kontext", "spitzenwiderstand_ortsbrust"];
  const idx = zeigen.map((k) => kopf.indexOf(k)).filter((i) => i >= 0);
  const filter = el("select", {}, el("option", { value: "", text: "alle Breiten" }),
    [...new Set(zeilen.slice(1).map((z) => z[kopf.indexOf("halbbreite")]))].map((w) => el("option", { value: w, text: `±${w} m` })));
  const tbody = el("tbody");
  const fuellen = () => {
    tbody.textContent = "";
    for (const z of zeilen.slice(1)) {
      if (filter.value && z[kopf.indexOf("halbbreite")] !== filter.value) continue;
      const aus = z[kopf.indexOf("ausschluss")];
      tbody.append(el("tr", { klasse: aus ? "offen" : "" }, idx.map((i) => {
        const v = z[i]; const n = Number(v);
        return el("td", { text: v === "" ? (kopf[i] === "ausschluss" ? "✓ Referenz" : "–") : Number.isNaN(n) ? v : fmt(n, 2) });
      })));
    }
  };
  filter.addEventListener("change", fuellen);
  fuellen();
  block.append(el("p", { klasse: "leise", text: "Ringe nahe einer Bohrung, wo der Boden am besten bekannt ist. Referenz sind Fenster ohne Ausschlussgrund; Kennwerte sind Median und IQR der Ring-Mediane. Sondierungen im Fenster stehen als Kontext daneben (q_c an der Ortsbrust), sie ändern die Referenz nicht." }),
    el("div", { klasse: "leiste" }, el("label", {}, "Breite", filter), el("a", { klasse: "knopf zweit klein", href: r.dateien["fenster.csv"], text: "CSV" })),
    el("div", { klasse: "tabelle-rahmen" }, el("table", {}, el("thead", {}, el("tr", {}, idx.map((i) => el("th", {}, kopf[i], karteKnopf(karteZuSpalte(kopf[i])))))), tbody)));
  if (r.bericht.sondierungen) block.append(await sondierungenTabelle(r));
}

// Sondierungen: Werte an der Ortsbrust je Sondierung (docs/07 §5)
async function sondierungenTabelle(r) {
  const tab = await fetch(r.dateien["sondierungen.csv"]).then((x) => x.text());
  const zeilen = tab.trim().split(/\r?\n/).map((z) => parseCsv(z));
  const kopf = zeilen[0];
  const zeigen = ["bohrung_id", "art", "station", "versatz", "gok_hoehe", "endteufe", "ortsbrust_von", "ortsbrust_bis", "abdeckung_prozent", "q_c_median", "q_c_iqr", "f_s_median", "R_f_median", "N10_median", "hinweise"];
  const idx = zeigen.map((k) => kopf.indexOf(k)).filter((i) => i >= 0);
  const tbody = el("tbody", {}, zeilen.slice(1).map((z) => el("tr", {}, idx.map((i) => {
    const v = z[i]; const n = Number(v);
    return el("td", { text: v === "" ? "–" : Number.isNaN(n) ? v : fmt(n, 2) });
  }))));
  return el("div", { klasse: "block", id: "sondierungen" }, el("h3", { text: `Sondierungen (${zeilen.length - 1})` }),
    el("p", { klasse: "leise", text: "Messwerte, keine Schichten: Median und IQR zwischen Firste und Sohle (Tiefe unter GOK), die Abdeckung der Ortsbrust und was fehlt. Lage und Ansatzhöhe aus dem Thema Bohrungen (Tabelle oder Lageplan)." }),
    el("div", { klasse: "leiste" }, el("a", { klasse: "knopf zweit klein", href: r.dateien["sondierungen.csv"], text: "CSV" })),
    el("div", { klasse: "tabelle-rahmen" }, el("table", {}, el("thead", {}, el("tr", {}, idx.map((i) => el("th", { text: kopf[i] })))), tbody)));
}

function parseCsv(zeile) {
  const out = []; let feld = "", inQ = false;
  for (let i = 0; i < zeile.length; i++) {
    const c = zeile[i];
    if (inQ) { if (c === '"' && zeile[i + 1] === '"') { feld += '"'; i++; } else if (c === '"') inQ = false; else feld += c; }
    else if (c === '"') inQ = true; else if (c === ",") { out.push(feld); feld = ""; } else feld += c;
  }
  out.push(feld);
  return out;
}

// ---- 3D-Modell ---------------------------------------------------------------------------------------------
/* Klick auf einen Koerper zeigt seine Werte im Feld rechts im Viewer (GT52), nicht darunter: dort lagen sie ausserhalb des
   Fensters. Bezeichnung und Einheit der Kennzahlen kommen aus dem Data Dictionary; was hier keinen Platz hat, steht unter
   „Weitere“, damit nichts verschwindet. */
const ART_NAME = { schicht: "Schicht", ring: "Tübbingring", roehre: "Tunnelröhre", bohrung: "Bohrung", sondierung: "Sondierung", fenster: "Bohrungsfenster" };
const EIGENSCHAFT = {                                    // Schluessel des Modells → [Gruppe, Bezeichnung, Einheit, Nachkommastellen]
  Ortsbrust_Einheit: ["Boden", "Schicht an der Ortsbrust"], Geo_Quelle: ["Boden", "Herkunft"], Schicht: ["Boden", "Schicht"],
  Klasse: ["Boden", "Herkunft"], Klasse_Boden: ["Boden", "Bodenklasse"], Farbe_Zeichnung: ["Boden", "Farbe in der Zeichnung"],
  Station: ["Lage", "Station", "m", 2], Station_Ring: ["Lage", "Station Ring", "m", 2], Station_Schneidrad: ["Lage", "Station Schneidrad", "m", 2],
  Station_von: ["Lage", "Station von", "m", 2], Station_bis: ["Lage", "Station bis", "m", 2], Station_unsicher: ["Lage", "Unsicherheit der Station", "m", 1],
  Versatz: ["Lage", "Versatz zur Achse (rechts positiv)", "m", 2], Oberkante: ["Lage", "Oberkante", "m NHN", 2], Unterkante: ["Lage", "Unterkante", "m NHN", 2],
  GOK: ["Lage", "GOK", "m NHN", 2], Endteufe: ["Lage", "Endteufe", "m unter GOK", 2], Lage: ["Lage", "Lage aus"],
  abstand_bohrung: ["Lage", "Abstand zur nächsten Bohrung", "m", 1], abstand_grenze: ["Lage", "Abstand zur Schichtgrenze", "m", 1],
  Halbbreite: ["Referenz", "Halbe Breite", "m", 1], Bohrung: ["Referenz", "Bohrung"], Fenster: ["Referenz", "Bohrungsfenster"], Referenz: ["Referenz", "Als Referenz verwendet"],
  Ausschluss: ["Referenz", "Ausschlussgrund"], Ringe_gueltig: ["Referenz", "Gültige Ringe", "", 0], TPI_Median: ["Maschine (Median)", "TPI", "tpi", 1],
  Datensaetze_Vortrieb: ["Daten", "Datensätze im Vortrieb", "", 0], Anlaufphase: ["Daten", "Anlaufphase"], Quelle: ["Daten", "Quelle"], Teil: ["Daten", "Teilkörper", "", 0],
  Ringe: ["Daten", "Ringe", "", 0], Art: ["Messung", "Art"], Werte_n: ["Messung", "Messwerte", "", 0], Ortsbrust_von: ["Messung", "Ortsbrust von", "m unter GOK", 2],
  Ortsbrust_bis: ["Messung", "Ortsbrust bis", "m unter GOK", 2], Abdeckung_Prozent: ["Messung", "Abdeckung der Ortsbrust", "%", 1],
  Hinweise: ["Messung", "Hinweise"], Kontext: ["Messung", "Bedeutung"],
};
const GRUPPEN = ["Boden", "Referenz", "Lage", "Maschine (Median)", "Messung", "Daten", "Weitere"];
const HERKUNFT = { prognose: "Prognose des Längsschnitts, keine Beobachtung", interpretation: "Interpretation zwischen Bohrungen, keine Beobachtung" };

/** Eine Eigenschaft als [Gruppe, Bezeichnung, Text]; null, wenn sie leer ist. */
function eigenschaftText(k, v) {
  if (v === null || v === undefined || v === "") return null;
  const wert = (n, einheit, d) => (typeof v === "number" ? `${fmt(n, d)}${einheit ? ` ${einheit}` : ""}` : String(v));
  if (typeof v === "boolean") return [...(EIGENSCHAFT[k] || ["Weitere", k.replace(/_/g, " ")]).slice(0, 2), v ? "ja" : "nein"];
  if (k === "Klasse" || k === "Geo_Quelle") return ["Boden", "Herkunft", HERKUNFT[v] || String(v)];
  if (k.startsWith("Anteil_")) return ["Boden", `Anteil ${k.slice(7)}`, wert(v, "%", 1)];
  const e = EIGENSCHAFT[k];
  if (e) return [e[0], e[1], wert(v, e[2] === "tpi" ? (groesse("tpi") || {}).einheit : e[2], e[3] ?? 2)];
  const g = k.endsWith("_median") ? groesse(k.slice(0, -7)) : null;
  if (g) return ["Maschine (Median)", g.name, wert(v, g.einheit, 2)];
  return ["Weitere", k.replace(/_/g, " "), wert(v, "", 3)];
}

/** Inhalt des Felds: Gruppen in fester Reihenfolge; eine Bohrung zeigt alle ihre Schichten. */
function eigenschaftenInhalt(k, koerper, farben, waehlen) {
  const out = [], gruppen = Object.fromEntries(GRUPPEN.map((g) => [g, []]));
  const e = k.eigenschaften;
  if (k.art === "fenster") out.push(el("p", { klasse: `urteil ${e.Referenz ? "ok" : "warn"}`, text: e.Referenz ? "✓ Referenz: hier ist der Boden beobachtet" : `✗ keine Referenz: ${e.Ausschluss}` }));
  if (k.art === "bohrung") {
    const teile = koerper.filter((x) => x.art === "bohrung" && x.eigenschaften.Bohrung === e.Bohrung);
    out.push(el("h4", { text: "Schichten von oben nach unten" }), el("div", { klasse: "saeule" }, teile.map((x) => el("button", { type: "button", "aria-pressed": String(x === k), onclick: () => waehlen(x) },
      el("i", { klasse: "farbfeld", style: `background:${farben[x.eigenschaften.Schicht] || "#999"}` }), el("span", { text: x.eigenschaften.Schicht }),
      el("span", { klasse: "leise", text: `${fmt(x.eigenschaften.Oberkante, 2)} bis ${fmt(x.eigenschaften.Unterkante, 2)} m` })))));
  }
  for (const [name, v] of Object.entries(e)) {
    if (["Ring", "Sondierung", "Bohrung"].includes(name) && k.art !== "fenster") continue;                // steht im Titel
    if (k.art === "fenster" && ["Fenster", "Referenz", "Ausschluss"].includes(name)) continue;
    if (name.startsWith("Anteil_") && v < 0.05) continue;                                                 // gerundet 0,0 %
    const z = eigenschaftText(name, v);
    if (z) gruppen[z[0]].push([z[1], z[2], name === "Ortsbrust_Einheit" || name === "Schicht" ? farben[v] : null,
      karteZuSpalte({ TPI_Median: "tpi", Ortsbrust_Einheit: "ortsbrust_einheit" }[name] || name)]);
  }
  for (const [g, zeilen] of Object.entries(gruppen)) {
    if (!zeilen.length) continue;
    out.push(el("h4", { text: g }), el("dl", {}, zeilen.flatMap(([a, t, farbe, karte]) => [el("dt", {}, a, karteKnopf(karte)),
      el("dd", {}, farbe ? el("i", { klasse: "farbfeld", style: `background:${farbe}` }) : null, farbe ? ` ${t}` : t)])));
  }
  return out;
}

let three = null, modellEnde = null;
async function modellZeigen() {
  if (modellEnde) { modellEnde(); modellEnde = null; }             // sonst bleibt bei jedem Besuch ein WebGL-Kontext offen
  const main = $("inhalt");
  main.textContent = "";
  const kopf = el("section", { klasse: "thema modell-seite" });
  const kopfzeile = el("div", { klasse: "modell-kopf" }, el("h2", {}, "3D-Modell", el("span", { klasse: "en", text: "straightened model" })));
  kopf.append(kopfzeile);
  main.append(kopf);
  const r = await api("/api/auswertung");
  if (!r.bericht) { kopf.append(el("p", { klasse: "leise", text: "Noch nicht gerechnet: im Thema Ringtabelle „rechnen“." })); return; }
  const daten = await api(r.dateien["vorschau.json"]);
  const leinwand = el("div", { klasse: "viewer", id: "viewer" });
  const schalter = el("div", { klasse: "leiste" });
  kopfzeile.append(el("details", { klasse: "modell-erklaerung" }, el("summary", { text: "Was zeigt das Modell?" }),
    el("p", { text: "Die Trasse gerade gelegt (x = Station), die Gradiente bleibt: Schichten des Längsschnitts, die Tübbingringe in der Farbe der Schicht, die der Längsschnitt an der Ortsbrust angibt (keine Beobachtung), die Bohrungen und die Bohrungsfenster. Dieselbe Geometrie wie im IFC 4.3." })),
    el("a", { klasse: "knopf klein", href: r.dateien["modell.ifc"], text: "IFC 4.3 herunterladen" }));
  kopf.append(schalter, leinwand);
  try {
    if (!three) {
      const T = await import("/static/vendor/three.module.min.js");
      const O = await import("/static/vendor/OrbitControls.js");
      three = { T, OrbitControls: O.OrbitControls };
    }
  } catch (e) { leinwand.append(el("p", { klasse: "fehler-text", text: "three.js nicht geladen: " + e.message })); return; }
  const { T } = three;
  // so hoch, dass der Viewer ganz im Fenster steht
  const masse = () => { const b = leinwand.clientWidth || 800; const oben = leinwand.getBoundingClientRect().top + window.scrollY;
    return [b, Math.round(Math.max(360, window.innerHeight - oben - 18))]; };
  const [breite, hoehe] = masse();
  const renderer = new T.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  renderer.setSize(breite, hoehe);
  renderer.localClippingEnabled = true;
  const name = el("div", { klasse: "viewer-name", hidden: true });
  const titel = el("h3", {}), art = el("span", { klasse: "leise klein" }), inhalt = el("div", { klasse: "eigenschaften-inhalt" }), knoepfe = el("div", { klasse: "eigenschaften-knoepfe" });
  const feld = el("section", { klasse: "eigenschaften", id: "eigenschaften", "aria-label": "Eigenschaften des gewählten Elements", hidden: true },
    el("header", {}, el("div", {}, art, titel), el("button", { klasse: "zu", type: "button", title: "Schließen (Esc)", "aria-label": "Eigenschaften schließen", text: "×", onclick: () => waehlen(null) })), knoepfe, inhalt);
  leinwand.append(renderer.domElement, el("div", { klasse: "viewer-legende" }, legende(daten.info.farben)),
    el("p", { klasse: "viewer-hilfe leise klein", text: "Klick: Werte · Ziehen: drehen · Mausrad: zoomen · rechte Taste: verschieben" }), name, feld);
  const szene = new T.Scene();
  szene.background = new T.Color(getComputedStyle(document.body).getPropertyValue("--karte").trim() || "#f7f4f1");
  const kamera = new T.PerspectiveCamera(35, breite / hoehe, 1, 20000);
  kamera.up.set(0, 0, 1);
  szene.add(new T.AmbientLight(0xffffff, 1.1));
  const licht = new T.DirectionalLight(0xffffff, 0.9); licht.position.set(-0.4, -1, 1.2); szene.add(licht);
  const gruppe = new T.Group(); szene.add(gruppe);
  const schnitt = new T.Plane(new T.Vector3(0, 1, 0), 0);          // behaelt y ≥ 0: die hintere Haelfte
  const meshes = [];
  const box = new T.Box3();
  for (const k of daten.koerper) {
    const geo = new T.BufferGeometry();
    geo.setAttribute("position", new T.Float32BufferAttribute(k.knoten, 3));
    geo.setIndex(k.dreiecke);
    geo.computeVertexNormals();
    const mat = new T.MeshStandardMaterial({ color: k.farbe, roughness: 0.85, metalness: 0, flatShading: k.art !== "ring",
      transparent: k.transparenz > 0, opacity: 1 - k.transparenz, side: T.DoubleSide, depthWrite: k.transparenz === 0 });
    const m = new T.Mesh(geo, mat);
    m.userData = k;
    gruppe.add(m); meshes.push(m);
    geo.computeBoundingBox(); box.union(geo.boundingBox);
  }
  const mitte = box.getCenter(new T.Vector3());
  gruppe.position.set(-mitte.x, -mitte.y, 0);
  let ueber = 5;
  const setzeUeber = () => { gruppe.scale.set(1, 1, ueber); gruppe.position.z = -mitte.z * ueber; };
  setzeUeber();
  const laenge = box.max.x - box.min.x;
  const steuerung = new three.OrbitControls(kamera, renderer.domElement);
  // Namen der Bohrungen: ihre Saeulen sind in der ganzen Trasse duenner als ein Bildpunkt und nicht zu treffen
  const schilder = [];
  const schilderFeld = el("div", { klasse: "schilder", "aria-label": "Bohrungen" });
  leinwand.append(schilderFeld);
  const schilderSetzen = () => {
    if (schilderFeld.hidden) return;
    const b = leinwand.clientWidth, h = leinwand.clientHeight, belegt = [];
    for (const s of schilder) {
      const p = s.ort.clone().applyMatrix4(gruppe.matrixWorld).project(kamera);
      const x = ((p.x + 1) / 2) * b;
      let y = ((1 - p.y) / 2) * h - 12;
      s.knopf.hidden = p.z > 1 || x < 0 || x > b || y < 0 || y > h;
      if (s.knopf.hidden) continue;
      let stufe = 0;
      while (belegt.some(([bx, by, bw]) => Math.abs(bx - x) < (bw + s.breite) / 2 + 3 && Math.abs(by - y) < 20)) { y -= 21; stufe += 1; }
      if (stufe > 2 && s.knopf.getAttribute("aria-pressed") !== "true") { s.knopf.hidden = true; continue; }   // zu dicht: beim Heranholen wieder da
      belegt.push([x, y, s.breite]);
      s.knopf.style.transform = `translate(-50%, -100%) translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
    }
  };
  const zeichnen = () => { renderer.render(szene, kamera); schilderSetzen(); };
  steuerung.addEventListener("change", zeichnen);

  // ---- Kamera: ganze Trasse, heranholen, unter dem Feld hervorholen ----
  const ruhig = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let fahrt = 0;
  const fahren = (ort, ziel) => {
    cancelAnimationFrame(fahrt);
    const p0 = kamera.position.clone(), z0 = steuerung.target.clone(), t0 = performance.now(), dauer = ruhig ? 1 : 260;
    const schritt = (t) => {
      const u = Math.min(1, (t - t0) / dauer), s = u * u * (3 - 2 * u);
      kamera.position.lerpVectors(p0, ort, s); steuerung.target.lerpVectors(z0, ziel, s); steuerung.update(); zeichnen();
      if (u < 1) fahrt = requestAnimationFrame(schritt);
    };
    fahrt = requestAnimationFrame(schritt);
  };
  const ganz = () => {                                              // Abstand so, dass die Trasse die Breite fuellt
    const d = (laenge / 2) * 1.12 / (Math.tan((kamera.fov * Math.PI) / 360) * kamera.aspect) + (box.max.y - box.min.y) / 2;
    return new T.Vector3(-0.07, -0.94, 0.34).normalize().multiplyScalar(Math.max(d, laenge * 0.55));
  };
  kamera.position.copy(ganz()); steuerung.target.set(0, 0, 0); steuerung.update();
  const weltBox = (m) => { gruppe.updateMatrixWorld(); return saeule(m).reduce((b, x) => b.union(x.geometry.boundingBox.clone().applyMatrix4(x.matrixWorld)), new T.Box3()); };
  const heranholen = (m) => {
    const b = weltBox(m), c = b.getCenter(new T.Vector3()), g = b.getSize(new T.Vector3());
    const richtung = kamera.position.clone().sub(steuerung.target).normalize();
    const d = Math.max(60, Math.max(g.x / kamera.aspect, g.z) * 3);
    const verdeckt = feld.offsetWidth > leinwand.clientWidth * 0.6 ? 0 : (feld.offsetWidth + 20) / 2;   // Mitte der freien Flaeche
    c.add(new T.Vector3().setFromMatrixColumn(kamera.matrix, 0).multiplyScalar((verdeckt * 2 * Math.tan((kamera.fov * Math.PI) / 360) * d) / leinwand.clientHeight));
    fahren(c.clone().add(richtung.multiplyScalar(d)), c);
  };
  const freistellen = (m, punkt) => {                               // liegt der Klick unter dem Feld, rueckt das Bild nach links
    const p = (punkt || weltBox(m).getCenter(new T.Vector3())).clone(), b = leinwand.clientWidth, platz = b - feld.offsetWidth - 60;
    if (platz < 200) return;                                        // schmaler Bildschirm: das Feld liegt unten im Viewer
    const x = ((p.clone().project(kamera).x + 1) / 2) * b;
    if (x <= platz) return;
    const jePixel = (2 * Math.tan((kamera.fov * Math.PI) / 360) * p.distanceTo(kamera.position)) / leinwand.clientHeight;
    const rechts = new T.Vector3().setFromMatrixColumn(kamera.matrix, 0).multiplyScalar((x - platz) * jePixel);
    fahren(kamera.position.clone().add(rechts), steuerung.target.clone().add(rechts));
  };

  // ---- Auswahl ----
  let gewaehlt = null, rand = [];
  const saeule = (m) => (m.userData.art === "bohrung" ? meshes.filter((x) => x.userData.art === "bohrung" && x.userData.eigenschaften.Bohrung === m.userData.eigenschaften.Bohrung) : [m]);
  const ringe = meshes.filter((m) => m.userData.art === "ring");
  const waehlen = (m, punkt) => {
    if (m && !m.isObject3D) m = meshes.find((x) => x.userData === m);
    for (const x of rand) { x.removeFromParent(); x.geometry.dispose(); x.material.dispose(); }
    rand = [];
    if (gewaehlt) gewaehlt.material.emissive.setHex(0);
    gewaehlt = m || null;
    feld.hidden = !gewaehlt;
    for (const s of schilder) s.knopf.setAttribute("aria-pressed", String(!!gewaehlt && gewaehlt.userData.art === "bohrung" && gewaehlt.userData.eigenschaften.Bohrung === s.id));
    if (gewaehlt) {
      const k = gewaehlt.userData;
      gewaehlt.material.emissive.setHex(k.art === "schicht" ? 0x1c2204 : 0x3f4d08);
      for (const x of saeule(gewaehlt)) {
        const l = new T.LineSegments(new T.EdgesGeometry(x.geometry, 25), new T.LineBasicMaterial({ color: 0xd3f23a, depthTest: false, transparent: true,
          clippingPlanes: k.art === "schicht" && aufschneiden.checked ? [schnitt] : [] }));
        l.renderOrder = 10; gruppe.add(l); rand.push(l);
      }
      art.textContent = ART_NAME[k.art] || k.art;
      titel.textContent = k.art === "bohrung" ? k.eigenschaften.Bohrung : k.art === "fenster" ? `${k.eigenschaften.Bohrung} ± ${fmt(k.eigenschaften.Halbbreite, 1)} m` : k.name;
      knoepfe.textContent = "";
      knoepfe.append(el("button", { klasse: "knopf zweit klein", type: "button", text: "Heranholen", onclick: () => heranholen(gewaehlt) }));
      if (k.art === "ring") {
        const i = ringe.indexOf(gewaehlt), geh = (n) => () => { waehlen(ringe[n]); freistellen(ringe[n]); };
        knoepfe.append(el("button", { klasse: "knopf zweit klein", type: "button", "aria-label": "voriger Ring", text: "‹ Ring", disabled: i <= 0, onclick: geh(i - 1) }),
          el("button", { klasse: "knopf zweit klein", type: "button", "aria-label": "nächster Ring", text: "Ring ›", disabled: i >= ringe.length - 1, onclick: geh(i + 1) }));
      }
      inhalt.textContent = "";
      inhalt.append(...eigenschaftenInhalt(k, daten.koerper, daten.info.farben, waehlen));
      inhalt.scrollTop = 0;
      if (punkt) freistellen(gewaehlt, punkt);
    }
    zeichnen();
  };

  for (const m of meshes) {
    const e = m.userData.eigenschaften;
    if (m.userData.art !== "bohrung" || schilder.some((s) => s.id === e.Bohrung)) continue;
    const c = m.geometry.boundingBox.getCenter(new T.Vector3());
    const knopf = el("button", { type: "button", text: e.Bohrung, onclick: () => { waehlen(m); freistellen(m); } });
    schilderFeld.append(knopf);
    schilder.push({ id: e.Bohrung, knopf, breite: knopf.offsetWidth, ort: new T.Vector3(c.x, c.y, Math.max(...saeule(m).map((x) => x.geometry.boundingBox.max.z))) });
  }
  schilder.sort((a, b) => a.ort.x - b.ort.x);

  const sichtbar = { schicht: true, ring: true, bohrung: true, sondierung: true, fenster: true, roehre: true };
  const anwenden = () => { for (const m of meshes) m.visible = sichtbar[m.userData.art]; if (gewaehlt && !gewaehlt.visible) waehlen(null); schilderFeld.hidden = !sichtbar.bohrung; zeichnen(); };
  for (const [a, text] of [["schicht", "Schichten"], ["ring", "Ringe"], ["bohrung", "Bohrungen"], ["sondierung", "Sondierungen"], ["fenster", "Bohrungsfenster"]]) {
    if (!meshes.some((m) => m.userData.art === a)) continue;        // ein Schalter ohne Wirkung sieht kaputt aus
    const c = el("input", { type: "checkbox", checked: true });
    c.addEventListener("change", () => { sichtbar[a] = c.checked; anwenden(); });
    schalter.append(el("label", {}, c, text));
  }
  const aufschneiden = el("input", { type: "checkbox", checked: true });
  const schneiden = () => { for (const m of meshes) if (m.userData.art === "schicht") { m.material.clippingPlanes = aufschneiden.checked ? [schnitt] : []; m.material.needsUpdate = true; } if (gewaehlt) waehlen(gewaehlt); zeichnen(); };
  aufschneiden.addEventListener("change", schneiden);
  const regler = el("input", { type: "range", min: "1", max: "20", step: "1", value: String(ueber), "aria-label": "Überhöhung" });
  const reglerText = el("span", { text: `${ueber}×` });
  regler.addEventListener("input", () => { ueber = Number(regler.value); reglerText.textContent = `${ueber}×`; setzeUeber(); zeichnen(); });
  schalter.append(el("label", { title: "die vordere Hälfte der Schichten weglassen, damit die Ringe zu sehen sind" }, aufschneiden, "Schichten aufschneiden"), el("label", {}, "Überhöhung", regler, reglerText),
    el("button", { klasse: "knopf zweit klein", type: "button", text: "Ganze Trasse", onclick: () => fahren(ganz(), new T.Vector3(0, 0, 0)) }));
  schneiden();

  // ---- Zeiger: Name unter dem Zeiger, Klick waehlt; Ziehen dreht und waehlt nicht ----
  const strahl = new T.Raycaster();
  const unter = (e) => {
    const rect = renderer.domElement.getBoundingClientRect();
    strahl.setFromCamera(new T.Vector2(((e.clientX - rect.left) / rect.width) * 2 - 1, -((e.clientY - rect.top) / rect.height) * 2 + 1), kamera);
    return strahl.intersectObjects(meshes.filter((m) => m.visible), false)
      .filter((t) => !(t.object.userData.art === "schicht" && aufschneiden.checked && t.point.y < 0))[0];
  };
  let gedrueckt = null, frage = 0;
  renderer.domElement.addEventListener("pointerdown", (e) => { gedrueckt = [e.clientX, e.clientY]; name.hidden = true; });
  renderer.domElement.addEventListener("click", (e) => {
    if (gedrueckt && Math.hypot(e.clientX - gedrueckt[0], e.clientY - gedrueckt[1]) > 4) return;
    const t = unter(e);
    waehlen(t ? t.object : null, t && t.point);
  });
  renderer.domElement.addEventListener("pointermove", (e) => {
    if (e.buttons || e.pointerType === "touch") return;
    cancelAnimationFrame(frage);
    frage = requestAnimationFrame(() => {
      const t = unter(e), rect = leinwand.getBoundingClientRect();
      renderer.domElement.style.cursor = t ? "pointer" : "grab";
      name.hidden = !t;
      if (t) { name.textContent = t.object.userData.name; name.style.left = `${Math.min(rect.width - 160, e.clientX - rect.left + 14)}px`; name.style.top = `${e.clientY - rect.top + 16}px`; }
    });
  });
  renderer.domElement.addEventListener("pointerleave", () => { cancelAnimationFrame(frage); name.hidden = true; });
  const taste = (e) => { if (e.key === "Escape" && gewaehlt) waehlen(null); };
  document.addEventListener("keydown", taste);
  const anpassen = () => {
    if (!leinwand.isConnected) return;
    const [b, h] = masse();
    renderer.setSize(b, h); kamera.aspect = b / h; kamera.updateProjectionMatrix(); zeichnen();
  };
  const beobachter = new ResizeObserver(anpassen);
  beobachter.observe(leinwand);
  window.addEventListener("resize", anpassen);
  modellEnde = () => {
    cancelAnimationFrame(fahrt); cancelAnimationFrame(frage); beobachter.disconnect(); window.removeEventListener("resize", anpassen);
    document.removeEventListener("keydown", taste); steuerung.dispose();
    for (const m of meshes) { m.geometry.dispose(); m.material.dispose(); }
    renderer.dispose(); renderer.forceContextLoss();
  };
  zeichnen();
}

start();
