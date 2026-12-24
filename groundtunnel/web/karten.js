"use strict";
/* Erklärungen (ground-cards): ein Knopf neben einem Wert oder Schritt öffnet seine Karte (Bedeutung, Rechnung, Vorsicht,
   Quelle mit Stand), das Menü alle Karten und Begriffe. Dieselbe Datei in GroundTunnel und GroundML, byte-gleich; sie
   nutzt nur el() der Seite und rechnet nichts. */
const erklaerungen = { karten: [], glossar: [], quellen: {}, staende: {} };

async function kartenLaden() {
  try { Object.assign(erklaerungen, await (await fetch("/api/karten")).json()); }
  catch (e) { console.warn("Erklärungen nicht geladen:", e.message); }               // die Seite geht auch ohne sie
}
const karteFinden = (id) => erklaerungen.karten.find((k) => k.id === id);
/** Karte zu einer Spalte wie tpi_median, se_rot_iqr oder ortsbrust_anteil[Sand]; undefined, wenn es keine gibt. */
function karteZuSpalte(spalte) {
  const groesse = String(spalte).replace(/\[.*\]$/, "").replace(/_(median|iqr)$/, "");
  return erklaerungen.karten.find((k) => k.groessen.includes(groesse));
}
/** Knopf zur Karte: nur »?« neben einem Namen, mit Titel als Verweis in einer Liste. null ohne Karte. */
function karteKnopf(karte, mitTitel = false) {
  if (!karte) return null;
  return el("button", { klasse: mitTitel ? "karte-verweis" : "karte-knopf", type: "button", title: `Erklärung: ${karte.titel}`,
    "aria-label": `Erklärung: ${karte.titel}`, "aria-haspopup": "dialog", text: mitTitel ? karte.titel : "?",
    onclick: (ev) => { ev.preventDefault(); ev.stopPropagation(); karteZeigen(karte.id); } });
}

function karteDialog() {
  let d = document.getElementById("karte-dialog");
  if (!d) {
    d = el("dialog", { id: "karte-dialog", klasse: "karte-dialog", "aria-labelledby": "karte-titel" });
    d.addEventListener("click", (ev) => { if (ev.target === d) d.close(); });         // Klick neben die Karte schliesst
    document.body.append(d);
  }
  return d;
}
function dialogFuellen(titel, inhalt, fuss) {
  const d = karteDialog();
  d.textContent = "";
  d.append(el("div", { klasse: "karte-kopf" }, el("h2", { id: "karte-titel", text: titel }),
    el("button", { klasse: "karte-zu", type: "button", "aria-label": "Schließen", text: "✕", onclick: () => d.close() })),
  el("div", { klasse: "karte-rumpf" }, inhalt), fuss ? el("div", { klasse: "karte-fuss" }, fuss) : "");
  if (!d.open) d.showModal();
  d.querySelector(".karte-rumpf").scrollTop = 0;
}
function quelleZeile(q) {
  const werk = q.werk ? erklaerungen.quellen[q.werk] : null, stand = erklaerungen.staende[q.stand] || q.stand;
  return el("li", {}, el("span", { text: `${q.wofuer[0].toUpperCase()}${q.wofuer.slice(1)}. ` }),
    el("span", { klasse: "leise", text: werk ? `${werk.titel}, ${q.stelle}. ` : `${q.stelle}. ` }),
    werk && werk.doi ? el("a", { href: `https://doi.org/${werk.doi}`, target: "_blank", rel: "noopener noreferrer", text: "Zur Arbeit" }) : null,
    el("span", { klasse: `karte-stand ${q.stand}`, text: stand }));
}
function karteZeigen(id) {
  const k = karteFinden(id);
  if (!k) return;
  const teil = (name, text) => [el("dt", { text: name }), el("dd", { text })];
  dialogFuellen(k.titel, [el("dl", {}, teil("Bedeutung", k.bedeutung), teil("Rechnung", k.rechnung), teil("Vorsicht", k.vorsicht)),
    el("h3", { text: "Quellen" }), el("ul", { klasse: "karte-quellen" }, k.quellen.map(quelleZeile))],
  el("button", { klasse: "karte-verweis", type: "button", text: "Alle Erklärungen und Begriffe", onclick: () => begriffeZeigen() }));
}
/** Alle Karten und das Glossar, mit einer Suche über beide. */
function begriffeZeigen() {
  const suche = el("input", { type: "search", klasse: "karte-suche", placeholder: "Suchen …", "aria-label": "Erklärungen und Begriffe durchsuchen" });
  const treffer = el("div", {});
  const zeichnen = () => {
    const f = suche.value.trim().toLowerCase(), passt = (...t) => !f || t.some((x) => x.toLowerCase().includes(f));
    const karten = erklaerungen.karten.filter((k) => passt(k.titel, k.bedeutung));
    const begriffe = erklaerungen.glossar.filter((g) => passt(g.begriff, g.erklaerung));
    treffer.textContent = "";
    if (karten.length) treffer.append(el("h3", { text: "Werte und Schritte" }), el("div", { klasse: "karte-liste" }, karten.map((k) => karteKnopf(k, true))));
    if (begriffe.length) treffer.append(el("h3", { text: "Begriffe" }), el("dl", { klasse: "karte-begriffe" }, begriffe.flatMap((g) => [
      el("dt", { text: g.begriff }), el("dd", {}, g.erklaerung, " ", g.karte ? karteKnopf(karteFinden(g.karte)) : null)])));
    if (!karten.length && !begriffe.length) treffer.append(el("p", { klasse: "leise", text: erklaerungen.karten.length ? "Nichts gefunden." : "Die Erklärungen sind nicht geladen: die Seite neu laden." }));
  };
  suche.addEventListener("input", zeichnen);
  zeichnen();
  dialogFuellen("Erklärungen und Begriffe", [suche, treffer]);
  suche.focus();
}
document.addEventListener("DOMContentLoaded", () => {
  const m = document.getElementById("menue-erklaerungen");
  if (m) m.addEventListener("click", () => { m.closest("details").removeAttribute("open"); begriffeZeigen(); });
});
