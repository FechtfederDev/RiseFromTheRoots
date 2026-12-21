// Setup wizard. The state comes from the server (/api/stand); all server values are escaped.
// Two paths: with a prebuilt set only game copy, deployment (progress in percent) and play; system check, licence and
// model choice appear only on the convert-yourself path (where supported). "Start game" and the start menu and desktop
// shortcuts require a deployed graphics set; without one only Return to the Roots starts, with an error message.
"use strict";
const $ = (s) => document.querySelector(s);
// step "ziel" (install location, start menu, desktop) follows the start page on both paths
const WEGE = { set: ["start", "ziel", "einsetzen", "spielen"], umwandlung: ["start", "ziel", "system", "lizenz", "modell", "lauf", "abschluss"] };
const TITEL = { start: "s.schritt.0", ziel: "s.schritt.ziel", system: "s.schritt.1", lizenz: "s.schritt.2", modell: "s.schritt.3", lauf: "s.schritt.4",
  abschluss: "s.schritt.5", einsetzen: "s.schritt.einsetzen", spielen: "s.schritt.spielen" };
let schritt = 0, stand = null, modelle = null, wahl = "", timer = null, busy = false, eingabePfad = "", setPfad = "", setTimer = null;
let vs = { pfade: [], sets: [] }, autoErkannt = false, sysSet = false, zielPfad = "";
const weg = () => stand.wahl || (vs.sets.length || stand.experimentell ? "set" : "umwandlung");
const SCHRITTE = () => WEGE[weg()];
const seite = () => SCHRITTE()[schritt];
const STUFE = { installieren: "se.stufe.installieren", spiel: "se.stufe.spiel", entpacken: "se.stufe.entpacken", pruefsummen: "se.stufe.pruefsummen", originale: "se.stufe.originale",
  grafiken: "se.stufe.grafiken", einsetzen: "se.stufe.einsetzen" };
const s2ok = () => !!stand.s2 && stand.s2.status !== "keine" && !stand.s2.fehler.length;
// While a job runs the page redraws every second. Expanded logs stay open (`offen`) and keep following their end;
// a log scrolled up stays at its position, so the content does not jump.
const offen = {};
let gezeigt = "";
const protokoll = (id, zeilen) => `<details data-merk="${id}" ${offen[id] ? "open" : ""}><summary>${t("s4.protokoll")}</summary><pre data-roll="${id}">${
  (zeilen || []).length ? esc(zeilen.join("\n")) : `<span class="zeit">${t("s.protokoll.leer")}</span>`}</pre></details>`;
function merken(el) {
  const roll = {};
  el.querySelectorAll("[data-roll]").forEach((x) => (roll[x.dataset.roll] = { oben: x.scrollTop, ende: x.scrollTop + x.clientHeight >= x.scrollHeight - 4 }));
  return { seite: gezeigt, oben: el.scrollTop, roll };
}
function wiederherstellen(el, alt) {
  const gleich = alt.seite === seite();
  el.querySelectorAll("details[data-merk]").forEach((d) => {
    d.ontoggle = () => { offen[d.dataset.merk] = d.open; const p = d.querySelector("pre"); if (d.open && p) p.scrollTop = p.scrollHeight; };
  });
  el.querySelectorAll("[data-roll]").forEach((x) => {
    const r = gleich ? alt.roll[x.dataset.roll] : null;
    const pre = x.tagName === "PRE";   // logs follow their end, tables start at the top
    x.scrollTop = r ? (r.ende && pre ? x.scrollHeight : r.oben) : pre ? x.scrollHeight : 0;
  });
  if (gleich) el.scrollTop = alt.oben;
  gezeigt = seite();
}

async function api(pfad, daten) {
  const r = await fetch(pfad, daten === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(daten) });
  const j = await r.json();
  if (j.ok === false) throw new Error(j.fehler || r.status);
  return j;
}
function meldung(t, klasse = "fehler") {
  const m = $("#meldung"); m.textContent = t; m.className = klasse; m.style.display = "block";
  clearTimeout(meldung.t); meldung.t = setTimeout(() => (m.style.display = "none"), 7000);
}
async function aktion(fn) {
  if (busy) return; busy = true; zeichneKnoepfe();
  try { await fn(); } catch (e) { meldung(e.message); } finally { busy = false; }
  await laden(); zeige();
}
async function laden() { stand = await api("/api/stand"); }
const lizenzOk = (id) => stand.bestaetigt.includes(id);
const phase = () => stand.lauf.phase;
const laeuft = () => ["modelle", "comfyui", "erzeugen", "sommer", "winter", "paket", "boden"].includes(phase());

function gehe(n) { schritt = Math.max(0, Math.min(SCHRITTE().length - 1, n)); zeige(); }

function nav() {
  $("#nav").innerHTML = SCHRITTE().map((s, i) => `<li class="${i === schritt ? "jetzt" : i < schritt ? "fertig" : ""}"><span>${esc(tt(TITEL[s]))}</span></li>`).join("");
  $("#schrittzahl").textContent = tt("s.schrittzahl", { i: schritt + 1, n: SCHRITTE().length });
}

// detect S2 automatically once a path is suggested or chosen in the file dialog
function erkennen() {
  if (!eingabePfad.trim()) return;
  if ($("#s2erg")) $("#s2erg").innerHTML = `<p class="zeit">${t("s0.erkenne")}</p>`;
  // detected: the field shows the path found by detection (e.g. the S2 subfolder), otherwise "detect" would reappear
  return aktion(async () => { const r = await api("/api/s2", { pfad: eingabePfad }); if (r.status !== "keine" && r.pfad) eingabePfad = r.pfad; });
}
// "Browse…": native file dialog via the local server; falls back to the text field if unavailable
async function durchsuchen(art, knopf) {
  const feld = art === "s2" ? "#pfad" : "#setpfad", alt = knopf.textContent;
  knopf.disabled = true; knopf.textContent = tt("s0.dialog.offen");
  try {
    const r = await api("/api/durchsuchen", { art, start: $(feld).value });
    if (r.rueckfall) { meldung(tt("s0.dialog.keins"), "warn"); $(feld).focus(); return; }
    if (!r.pfad) return;
    if (art === "s2") { eingabePfad = r.pfad; $(feld).value = r.pfad; await erkennen(); }
    else { setPfad = r.pfad; $(feld).value = r.pfad; zeichneKnoepfe(); }
  } catch (e) { meldung(e.message); } finally { if (document.contains(knopf)) { knopf.disabled = false; knopf.textContent = alt; } }
}
const VK = { startmenue: "vk.art.startmenue", desktop: "vk.art.desktop" };
const durchsucheZiel = async (knopf) => {
  const alt = knopf.textContent; knopf.disabled = true; knopf.textContent = tt("s0.dialog.offen");
  try {
    const r = await api("/api/durchsuchen", { art: "ziel", start: $("#ziel").value });
    if (r.rueckfall) { meldung(tt("s0.dialog.keins"), "warn"); $("#ziel").focus(); return; }
    if (r.pfad) { zielPfad = r.pfad; await aktion(() => api("/api/ziel", { ziel: zielPfad })); }
  } catch (e) { meldung(e.message); } finally { if (document.contains(knopf)) { knopf.disabled = false; knopf.textContent = alt; } }
};
const suchKnopf = (id) => (stand.durchsuchen ? `<button id="${id}" type="button">${t("s0.durchsuchen")}</button>` : "");

function lizenzBlock(m) {
  return `<div class="karte"><h4>${esc(m.name)}</h4><p class="zeit">${t("s.lizenz.titel", { lizenz: m.lizenz })}${m.lizenz_url ? ` · <a href="${esc(m.lizenz_url)}" target="_blank" rel="noopener">${t("s.lizenz.text")}</a>` : ""}</p>
  <pre>${esc(m.lizenz_text)}</pre></div>
  <label class="bestaetigung"><input type="checkbox" data-lizenz="${esc(m.id)}" ${lizenzOk(m.id) ? "checked" : ""}><span>${t("s.lizenz.ok", { name: m.name })}</span></label>`;
}
function bindLizenz() {
  document.querySelectorAll("[data-lizenz]").forEach((c) => c.addEventListener("change", () =>
    aktion(() => api("/api/lizenz", { modell: c.dataset.lizenz, ja: c.checked }))));
}

const seiten = {
  async start(el) {
    const s = stand.s2, vor = vs.pfade, sets = vs.sets, w = weg(), grund = stand.umwandlung_grund;
    if (!eingabePfad) eingabePfad = (s && s.pfad) || vor[0] || "";
    if (!setPfad) setPfad = stand.set.quelle || sets[0] || "";
    const erkannt = s && s.pfad === eingabePfad && s.status !== "keine";
    el.innerHTML = `<h2>${t("s0.titel")}</h2>
    <p class="lead">${t("s0.lead")}</p>
    <h3>${t("s0.kopie.titel")}</h3>
    <p>${t("s0.kopie.frage")}</p>
    <div class="zeile"><input type="text" id="pfad" value="${esc(eingabePfad)}" placeholder="${esc(tt("s0.pfad.platzhalter"))}" spellcheck="false">${suchKnopf("s2such")}${erkannt ? "" : `<button class="p" id="erkenne">${t("s0.erkennen")}</button>`}</div>
    ${vor.length > 1 ? `<p class="zeit">${t("s0.gefunden")} ${vor.map((p) => `<a href="#" data-pfad="${esc(p)}">${esc(p)}</a>`).join(", ")}</p>` : ""}
    <div id="s2erg">${s ? s2Block(s) : ""}</div>
    <h3>${t("s0.weg.titel")}</h3>
    <label class="weg karte ${w === "set" ? "gewaehlt" : ""}"><input type="radio" name="weg" value="set" ${w === "set" ? "checked" : ""}>
      <span><h4>${t("s0.set.titel")} <span class="pille ok">${t("s0.weg.empfohlen")}</span></h4><p class="zeit">${t("s0.set.text")}</p><p class="zeit">${t("s0.set.recht")}</p></span></label>
    ${w === "set" ? `<div class="zeile einzug"><input type="text" id="setpfad" value="${esc(setPfad)}" placeholder="${esc(tt("s0.set.platzhalter"))}" spellcheck="false">${suchKnopf("setsuch")}</div>
    ${sets.length > 1 ? `<p class="zeit einzug">${t("s0.set.gefunden")} ${sets.map((p) => `<a href="#" data-setpfad="${esc(p)}">${esc(p)}</a>`).join(", ")}</p>` : ""}` : ""}
    <label class="weg karte ${w === "umwandlung" ? "gewaehlt" : ""} ${grund ? "aus" : ""}"><input type="radio" name="weg" value="umwandlung" ${w === "umwandlung" ? "checked" : ""} ${grund ? "disabled" : ""}>
      <span><h4>${t("s0.karte.titel")}${stand.experimentell ? ` <span class="pille">${t("s0.weg.experimentell")}</span>` : ""}</h4><p class="zeit">${t("s0.karte.text")}</p>${stand.experimentell ? `<p class="warn">${grund ? esc(grund) : t("s0.weg.windows")}</p>` : ""}</span></label>`;
    $("#pfad").addEventListener("input", (e) => { eingabePfad = e.target.value; zeichneKnoepfe(); });
    $("#pfad").addEventListener("keydown", (e) => { if (e.key === "Enter") erkennen(); });
    if ($("#erkenne")) $("#erkenne").onclick = () => erkennen();
    if ($("#s2such")) $("#s2such").onclick = (e) => durchsuchen("s2", e.currentTarget);
    if ($("#setsuch")) $("#setsuch").onclick = (e) => durchsuchen("set", e.currentTarget);
    if ($("#setpfad")) $("#setpfad").addEventListener("input", (e) => { setPfad = e.target.value; zeichneKnoepfe(); });
    el.querySelectorAll("[name=weg]").forEach((r) => (r.onchange = () => aktion(() => api("/api/weg", { weg: r.value }))));
    el.querySelectorAll("[data-setpfad]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); setPfad = a.dataset.setpfad; $("#setpfad").value = setPfad; zeichneKnoepfe(); }));
    el.querySelectorAll("[data-pfad]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); eingabePfad = a.dataset.pfad; $("#pfad").value = eingabePfad; erkennen(); }));
    // check a suggested path once automatically, without a click on "detect"
    if (!s && eingabePfad && !autoErkannt) { autoErkannt = true; setTimeout(erkennen, 0); }
  },
  ziel(el) {
    const I = stand.installation;
    if (!zielPfad) zielPfad = I.ziel || "";
    const vk = Object.entries(I.verknuepfungen || {}).filter(([, b]) => b.status === "angelegt" || b.status === "fehler");
    el.innerHTML = `<h2>${t("sz.titel")}</h2><p class="lead">${t("sz.lead")}</p>
    ${I.moeglich ? `<h3>${t("sz.ort")}</h3>
    <div class="zeile"><input type="text" id="ziel" value="${esc(zielPfad)}" placeholder="${esc(I.vorgabe)}" spellcheck="false">${suchKnopf("zielsuch")}</div>
    <p class="${I.vorhanden && zielPfad === I.ziel ? "ok haken" : "zeit"}">${I.vorhanden && zielPfad === I.ziel ? t("sz.vorhanden") : t("sz.neu")}</p>`
      : `<p>${t("sz.fest", { ordner: I.ziel })}</p>`}
    <h3>${t("sz.verknuepfung.titel")}</h3>
    <label class="bestaetigung"><input type="checkbox" data-vk="startmenue" ${I.startmenue ? "checked" : ""}><span>${t("sz.startmenue")}</span></label>
    <label class="bestaetigung"><input type="checkbox" data-vk="desktop" ${I.desktop ? "checked" : ""}><span>${t("sz.desktop")}</span></label>
    <p class="zeit">${t("sz.verknuepfung.wann")}</p>
    ${vk.map(([a, b]) => `<p class="${b.status === "angelegt" ? "ok" : "warn"} zeit">${esc(tt(VK[a]))}: ${esc(b.pfad || b.fehler)}</p>`).join("")}`;
    if ($("#ziel")) {
      $("#ziel").addEventListener("input", (e) => { zielPfad = e.target.value; zeichneKnoepfe(); });
      $("#ziel").addEventListener("change", () => aktion(() => api("/api/ziel", { ziel: zielPfad })));
    }
    if ($("#zielsuch")) $("#zielsuch").onclick = (e) => durchsucheZiel(e.currentTarget);
    el.querySelectorAll("[data-vk]").forEach((c) => (c.onchange = () => aktion(() => api("/api/ziel", { [c.dataset.vk]: c.checked }))));
  },
  einsetzen(el) {
    const x = stand.set, pr = Math.floor((x.anteil || 0) * 100);
    const kopf = `<h2>${t("se.titel")}</h2><p class="lead">${t("se.lead")}</p><p class="zeit">${esc(x.quelle || setPfad)}</p>`;
    const log = protokoll("set", x.log);
    if (x.zustand === "leer") { el.innerHTML = kopf; return; }
    if (x.zustand === "fehler") { el.innerHTML = `${kopf}<p class="fehler">${x.ohne_grafik ? esc(x.fehler) : t("b.set.fehler", { fehler: x.fehler })}</p>${log}`; return; }
    const fertig = x.zustand === "fertig";
    el.innerHTML = `${kopf}
    <div class="fortschritt" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pr}">
      <div class="balken gross"><i style="width:${pr}%"></i></div><span class="prozent ${fertig ? "ok haken" : ""}">${pr} %</span></div>
    ${fertig ? "" : `<p class="zeit">${t(STUFE[x.stufe] || STUFE.spiel)}</p>`}
    ${fertig ? setBlock(x) : ""}${log}`;
    if (!fertig) { clearTimeout(setTimer); setTimer = setTimeout(async () => { await laden(); if (seite() === "einsetzen") zeige(); }, 1000); }
  },
  async spielen(el) {
    const x = stand.set;
    if (!sysSet) { sysSet = true; try { stand.system = await api("/api/system", { weg: "set" }); } catch (_) { /* hints only */ } }
    const s = stand.system && stand.system.weg === "set" ? stand.system : null;
    el.innerHTML = `<h2>${t("sp.titel")}</h2>
    <p class="lead ok haken">${t("sp.lead")}</p>
    ${stand.installation.bericht ? `<p class="zeit">${t("sp.ort", { ordner: stand.installation.bericht.ziel })}</p>` : ""}
    ${Object.entries(stand.installation.verknuepfungen || {}).filter(([, b]) => b.status === "angelegt").map(([a, b]) => `<p class="zeit ok">${esc(tt(VK[a]))}: ${esc(b.pfad)}</p>`).join("")}
    <div class="zeile"><button class="p gross" id="spielen" ${x.start ? "" : "disabled"}>${t("b.set.spielen")}</button></div>
    ${x.start ? `<p class="zeit">${t("sp.spaeter", { datei: x.start })}</p>` : `<p class="fehler">${t("u.spielen.keins")}</p>`}
    ${s && (s.warnungen.length || s.probleme.length) ? `<h3>${t("sp.hinweise")}</h3>${s.probleme.concat(s.warnungen).map((p) => `<p class="warn">${esc(p)}</p>`).join("")}` : ""}
    <h3>${t("sp.mehr.titel")}</h3><p class="zeit">${t("sp.mehr.text")}</p>`;
    if ($("#spielen")) $("#spielen").onclick = () => aktion(async () => { await api("/api/spielen", {}); meldung(tt("sp.gestartet"), "ok"); });
  },
  system(el) {
    const s = stand.system;
    el.innerHTML = `<h2>${t("s1.titel")}</h2><p class="lead">${t("s1.lead")}</p>
    ${s && s.weg === "set" ? `<p>${t("s1.set.text")}</p>` : ""}
    <div class="zeile"><button class="p" id="pruefe">${s ? t("s1.erneut") : t("s1.pruefen")}</button>${s && s.weg === "set" ? `<button id="umwandlung">${t("s1.umwandlung")}</button>` : ""}</div><div id="sys">${s ? sysBlock(s) : ""}</div>`;
    $("#pruefe").onclick = () => aktion(() => api("/api/system", {}));
    if ($("#umwandlung")) $("#umwandlung").onclick = () => aktion(() => api("/api/system", { weg: "umwandlung" }));
    if ($("#trotzdem")) $("#trotzdem").onclick = () => aktion(() => api("/api/system", { vram_ignorieren: true }));
    if (!s) $("#pruefe").click();
  },
  lizenz(el) {
    const m = modelle.modelle.find((x) => x.standard);
    el.innerHTML = `<h2>${t("s2.titel")}</h2><p class="lead">${t("s2.lead")}</p>
    <div class="karte"><h4>${t("s2.k1.titel")}</h4><p>${t("s2.k1.text")}</p></div>
    <div class="karte"><h4>${t("s2.k2.titel")}</h4><p>${t("s2.k2.text")}</p></div>
    <h3>${t("s2.modell")}</h3>${lizenzBlock(m)}`;
    bindLizenz();
  },
  modell(el) {
    if (!wahl) wahl = stand.modell || modelle.standard;
    const std = modelle.modelle.find((x) => x.standard), m = modelle.modelle.find((x) => x.id === wahl) || std;
    const mehr = modelle.modelle.filter((x) => !x.standard);
    el.innerHTML = `<h2>${t("s3.titel")}</h2><p class="lead">${t("s3.lead")}</p>
    <div class="karte gewaehlt"><h4>${esc(std.name)} <span class="pille ok">${t("s3.standard")}</span></h4>
      <p class="zeit">${t("s3.info", { lizenz: std.lizenz, gb: std.groesse_gb, vram: std.vram_gb })}</p></div>
    <details id="erweitert" ${wahl !== std.id ? "open" : ""}><summary>${t("s3.erweitert")}</summary>
      <p class="zeit">${t("s3.erweitert.text")}</p>
      ${mehr.length ? mehr.map((x) => `<label class="bestaetigung"><input type="radio" name="modell" value="${esc(x.id)}" ${wahl === x.id ? "checked" : ""}><span>${esc(x.name)} (${esc(x.lizenz)})</span></label>`).join("")
        : `<p>${t("s3.keine")}</p>`}
      ${mehr.length ? `<label class="bestaetigung"><input type="radio" name="modell" value="${esc(std.id)}" ${wahl === std.id ? "checked" : ""}><span>${t("s3.standardmodell")}</span></label>` : ""}
    </details>
    ${m.id !== std.id ? lizenzBlock(m) : `<p class="${lizenzOk(m.id) ? "ok" : "warn"}">${lizenzOk(m.id) ? t("s3.bestaetigt") : t("s3.offen")}</p>`}
    <p class="zeit">${t("s3.nach")}</p>`;
    el.querySelectorAll("[name=modell]").forEach((r) => (r.onchange = () => { wahl = r.value; zeige(); }));
    bindLizenz();
  },
  lauf(el) {
    const L = stand.lauf, sehr = L.phase;
    if (sehr === "leer") { el.innerHTML = `<h2>${t("s4.titel")}</h2><p>${t("s4.leer")}</p>`; return; }
    const es = L.eintraege || [], fertig = es.filter((e) => e.status === "ok" || e.status === "abweichung").length;
    const proz = es.length ? Math.round((fertig / es.length) * 100) : 0;
    const dat = Object.entries(L.dateien || {});
    el.innerHTML = `<h2>${t("s4.titel")}</h2>
    <p class="lead">${esc(L.text || "")}${L.rest_min != null && sehr === "erzeugen" ? ` <span class="zeit">${t("s4.rest", { min: L.rest_min })}</span>` : ""}</p>
    ${sehr === "modelle" && dat.length ? dat.map(([n, d]) => `<div class="zeit">${esc(n)}: ${Math.round((d.i * 100) / d.g)} %</div>`).join("") : ""}
    <div class="balken"><i style="width:${proz}%"></i></div>
    <p>${t("s4.bilder", { fertig, n: es.length, ok: L.ok || 0 })}${fertig - (L.ok || 0) ? t("s4.abw", { n: fertig - L.ok }) : ""}</p>
    ${L.vorschau ? `<div id="vorschau-platz"></div>` : ""}
    ${L.sommer ? `<p>${t("s4.sommer", L.sommer)}${L.sommer.originale_fehlen ? t("s4.sommer.fehlt", { n: L.sommer.originale_fehlen }) : ""}</p>` : ""}
    ${L.einsetzen && L.einsetzen.ziel ? `<p>${t("s4.imspiel", { n: L.einsetzen.eintraege, winter: L.einsetzen.winter })}</p>` : ""}
    ${L.winter ? `<p>${t("s4.winter", L.winter)}${L.winter.originale_fehlen ? t("s4.winter.fehlt", { n: L.winter.originale_fehlen }) : ""}</p>` : ""}
    ${L.fehler ? `<p class="fehler">${esc(L.fehler)}</p>` : ""}
    ${laeuft() ? `<div class="zeile"><button id="stopp">${t("s4.abbrechen")}</button></div>` : sehr === "fertig" ? "" : `<div class="zeile"><button class="p" id="nochmal">${t("s4.nochmal")}</button></div>`}
    <h3>${t("s4.je")}</h3>
    <div class="liste" data-roll="liste"><table class="tab"><tr><th>${t("s4.col.gebaeude")}</th><th>${t("s4.col.seed")}</th><th>${t("s4.col.ergebnis")}</th><th>${t("s4.col.s")}</th></tr>${es.map(zeile).join("")}</table></div>
    ${protokoll("lauf", L.log)}`;
    const vp = el.querySelector("#vorschau-platz");
    if (vp) vp.replaceWith(vorschauKnoten(L.vorschau));
    const st = $("#stopp"), nm = $("#nochmal");
    if (st) st.onclick = () => aktion(() => api("/api/abbrechen", {}));
    if (nm) nm.onclick = () => aktion(() => api("/api/start", { modell: stand.modell || wahl }));
  },
  abschluss(el) {
    const L = stand.lauf, A = stand.abschluss, m = modelle.modelle.find((x) => x.id === stand.modell) || modelle.modelle[0];
    const ab = (L.eintraege || []).filter((e) => e.status === "abweichung");
    el.innerHTML = `<h2>${t("s5.titel")}</h2>
    <p class="lead">${t("s5.lead", { ok: L.ok, gesamt: L.gesamt, abw: roh(ab.length ? t("s5.abw", { n: ab.length }) : ""), paket: L.paket || "" })}</p>
    <p>${t("s5.genau", { gleich: (L.eintraege || []).filter((e) => e.status === "ok" && e.pixel_gleich).length, tol: (L.eintraege || []).filter((e) => e.status === "ok" && !e.pixel_gleich).length })}</p>
    ${ab.length ? `<div class="liste"><table class="tab">${ab.map(zeile).join("")}</table></div>` : ""}
    ${L.start ? `${Object.entries(stand.installation.verknuepfungen || {}).filter(([, b]) => b.status === "angelegt").map(([a, b]) => `<p class="zeit ok">${esc(tt(VK[a]))}: ${esc(b.pfad)}</p>`).join("")}
    <div class="zeile"><button class="p gross" id="spielen">${t("b.set.spielen")}</button></div><p class="zeit">${t("sp.spaeter", { datei: L.start })}</p>`
      : L.ohne_grafik ? `<p class="fehler">${t("u.lauf.ohne_grafik")}</p>` : ""}
    <h3>${t("s5.behalten.titel")}</h3>
    <p>${t("s5.behalten.text", { gb: m.groesse_gb })}</p>
    ${A.behalten === null ? `<div class="zeile"><button class="p" id="ja">${t("s5.ja")}</button><button id="nein">${t("s5.nein")}</button></div>`
      : `<p class="ok">${A.behalten ? t("s5.blieb") : t("s5.entfernt", { n: A.entfernt.length })}</p>`}
    ${L.umgebung_gb || A.umgebung ? `<h3>${t("s5.umgebung.titel")}</h3>
    ${A.umgebung ? `<p class="ok">${t("s5.umgebung.entfernt", { gb: A.umgebung.gb })}</p>`
      : `<p>${t("s5.umgebung.text", { gb: L.umgebung_gb })}</p><div class="zeile"><button id="umgebung">${t("s5.umgebung.knopf", { gb: L.umgebung_gb })}</button></div>`}` : ""}
    <h3>${t("s5.aktual.titel")}</h3>
    <p>${t("s5.aktual.text")}</p>
    <h3>${t("s5.rezept.titel")}</h3>
    <p>${t("s5.rezept.text")}</p>`;
    if ($("#spielen")) $("#spielen").onclick = () => aktion(async () => { await api("/api/spielen", {}); meldung(tt("sp.gestartet"), "ok"); });
    if ($("#umgebung")) $("#umgebung").onclick = () => aktion(() => api("/api/umgebung", {}));
    if ($("#ja")) { $("#ja").onclick = () => aktion(() => api("/api/behalten", { behalten: true })); $("#nein").onclick = () => aktion(() => api("/api/behalten", { behalten: false })); }
  },
};

// Progress preview: the most recently finished image (n-1 while n is running), the original enlarged pixel-exact next
// to the new image. The node survives page redraws (every 1.5 s); new images are preloaded and swapped together with
// the caption, so nothing flickers and original and result always belong to the same graphic.
const vorschau = { el: null, schluessel: "", ziel: "" };
function vorschauKnoten(v) {
  if (!vorschau.el) {
    vorschau.el = document.createElement("div");
    vorschau.el.className = "karte vorschau";
    vorschau.el.style.visibility = "hidden";   // until the first images have loaded (space is reserved, nothing jumps)
    vorschau.el.innerHTML = `<h4><span class="v-titel"></span> <span class="zeit v-nr"></span></h4><div class="v-bilder">
      <figure class="v-orig"><img alt=""><figcaption></figcaption></figure><span class="v-pfeil">&rarr;</span>
      <figure class="v-neu"><img alt=""><span class="v-leer zeit"></span><figcaption></figcaption></figure></div>
      <p class="v-status"></p>`;
  }
  const k = vorschau.el;
  if (v.schluessel !== vorschau.schluessel && v.schluessel !== vorschau.ziel) {
    vorschau.ziel = v.schluessel;
    const q = (art) => `/api/vorschau/${art}?v=${encodeURIComponent(v.schluessel)}`;
    const o = new Image(), n = v.bild ? new Image() : null;
    let offen = n ? 2 : 1;
    const fertig = () => {
      if (--offen || vorschau.ziel !== v.schluessel) return;
      vorschau.schluessel = v.schluessel;
      k.style.visibility = "";
      const io = k.querySelector(".v-orig img"), inn = k.querySelector(".v-neu img");
      // original at its real size (very small sprites at integer 2x, pixels stay sharp); the new image fills the height
      const f = o.naturalHeight && o.naturalHeight < 60 ? 2 : 1;
      io.src = o.src; io.style.width = o.naturalWidth ? `${o.naturalWidth * f}px` : "";
      inn.src = n ? n.src : ""; inn.style.display = n && n.naturalWidth ? "" : "none";
      k.querySelector(".v-leer").textContent = n && n.naturalWidth ? "" : tt("s4.vorschau.keinbild");
      k.querySelector(".v-titel").textContent = v.gebaeude;
      k.querySelector(".v-nr").textContent = tt("s4.vorschau.nr", { i: v.i, n: v.n });
      k.querySelector(".v-orig figcaption").textContent = f > 1 ? tt("s4.vorschau.original.f", { f }) : tt("s4.vorschau.original");
      k.querySelector(".v-neu figcaption").textContent = tt("s4.vorschau.neu");
      const s = k.querySelector(".v-status");
      s.className = `v-status ${v.status === "ok" ? "ok haken" : "fehler"}`;
      s.textContent = v.status === "ok" ? (v.uebersprungen ? tt("s4.vorschau.da") : tt("s4.vorschau.ok"))
        : tt("s4.vorschau.abw") + (v.grund ? ` (${v.grund})` : "");
    };
    o.onload = o.onerror = fertig; o.src = q("original");
    if (n) { n.onload = n.onerror = fertig; n.src = q("neu"); }
  }
  return k;
}

function s2Block(s) {
  if (s.status === "keine") return `<p class="fehler">${t("b.s2.keine", { grund: s.grund })}</p>`;
  return `<div class="karte"><h4 class="${s.status === "erkannt" && !s.fehler.length ? "ok haken" : "warn"}">${s.status === "erkannt" ? t("b.s2.erkannt") : t("b.s2.unbekannt")}${s.name ? ": " + esc(s.name) : ""}</h4>
  <p class="zeit">${esc(s.pfad)}</p>
  <p>${s.von ? t("b.s2.summen", s) : ""}${t("b.s2.sprites", { n: s.sprites })}</p>
  ${s.status !== "erkannt" ? `<p class="warn">${t("b.s2.warn")}</p>` : ""}
  ${s.fehler.length ? `<p class="fehler">${s.fehler.map(esc).join("<br>")}</p>` : ""}</div>`;
}
function setBlock(x) {
  if (!x || x.zustand === "leer") return "";
  const log = protokoll("set", x.log);
  if (x.zustand === "laeuft") return `<p class="zeit">${t("b.set.laeuft")}</p>${log}`;
  if (x.zustand === "fehler") return `<p class="fehler">${t("b.set.fehler", { fehler: x.fehler })}</p>`;
  const z = Object.entries(x.pakete).map(([id, p]) => `<tr><th>${esc(id)}</th><td class="${p.status === "ok" ? "ok" : "fehler"}">${p.status === "ok" ? `${t("b.set.eingesetzt")}${p.eintraege != null ? t("b.set.grafiken", { n: p.eintraege }) : ""}${p.rueckfall ? t("b.set.rueck", { n: p.rueckfall }) : ""}` : esc(p.grund)}</td></tr>`).join("");
  return `<p class="${x.status === "ok" ? "ok haken" : "warn"}">${x.status === "ok" ? t("b.set.ok") : t("b.set.teil")}${x.schlecht ? t("b.set.schlecht", { n: x.schlecht }) : ""}${x.sekunden != null ? ` <span class="zeit">${t("b.set.dauer", { s: x.sekunden })}</span>` : ""}</p><table class="tab">${z}</table>`;
}
function sysBlock(s) {
  const i = s.info, g = i.gpus.map((x) => `${x.hersteller} ${x.name}${x.vram_gb ? ", " + x.vram_gb + " GB" : ""}`).join("; ") || tt("b.sys.keine");
  const zeilen = [[tt("b.sys.system"), i.distribution || i.os], [tt("b.sys.cpu"), tt("b.sys.cpu.wert", i)], [tt("b.sys.ram"), i.ram_gb != null ? i.ram_gb + " GB" : tt("b.sys.unbekannt")],
    [tt("b.sys.platz"), i.frei_gb == null ? tt("b.sys.unbekannt") : s.platz_gb == null ? tt("b.sys.platz.frei", { frei: i.frei_gb }) : tt("b.sys.platz.wert", { frei: i.frei_gb, noetig: s.platz_gb })],
    [tt("b.sys.gpu"), g], [tt("b.sys.weg"), s.weg === "set" ? tt("b.sys.weg.set") : s.backend]];
  return `<table class="tab">${zeilen.map(([a, b]) => `<tr><th>${a}</th><td>${esc(b)}</td></tr>`).join("")}</table>
  ${s.platz_gb != null ? `<p class="zeit">${t("b.sys.platz.wofuer")}</p>` : ""}
  ${s.probleme.map((p) => `<p class="fehler">${esc(p)}</p>`).join("")}${s.warnungen.map((p) => `<p class="warn">${esc(p)}</p>`).join("")}
  ${s.vram_sperre ? `<p class="warn">${t("b.sys.trotzdem.text")}</p><div class="zeile"><button id="trotzdem">${t("b.sys.trotzdem")}</button></div>` : ""}
  ${s.ok ? `<p class="ok">${t("b.sys.bereit")}</p>` : ""}`;
}
function zeile(e) {
  const t = { wartet: [tt("z.wartet"), "zeit"], laeuft: [tt("z.laeuft"), "warn"], ok: [e.pixel_gleich ? tt("z.bitgleich") : tt("z.toleranz"), "ok"], abweichung: [tt("z.abw"), "fehler"] }[e.status];
  return `<tr><td>${esc(e.gebaeude)}</td><td>${esc(e.seed)}</td><td class="${t[1]}">${t[0]}${e.fehler || e.status === "abweichung" ? ` <span class="zeit">${esc(e.fehler || tt("z.abw.text"))}</span>` : ""}</td><td>${e.sekunden ?? ""}</td></tr>`;
}

function zeichneKnoepfe() {
  const z = $("#zurueck"), w = $("#weiter"), h = $("#hinweis");
  if (!stand) return;
  const std = modelle ? modelle.modelle.find((x) => x.standard) : null;
  let ok = true, text = tt("s.weiter"), hin = "";
  const sn = seite(), setLaeuft = stand.set.zustand === "laeuft";
  if (sn === "start") {
    ok = s2ok(); hin = ok ? "" : tt("h.s2");
    if (ok && weg() === "set") { ok = !!setPfad.trim(); hin = ok ? "" : tt("h.set"); }
  }
  if (sn === "ziel") {
    const schonDa = stand.set.zustand === "fertig" && stand.set.quelle === setPfad;
    ok = !stand.installation.moeglich || !!zielPfad.trim(); hin = ok ? "" : tt("h.ziel");
    if (weg() === "set") text = schonDa ? tt("s.weiter") : tt("s.einsetzen");
  }
  if (sn === "einsetzen") { ok = stand.set.zustand === "fertig"; hin = setLaeuft ? tt("h.laeuft") : ""; }
  if (sn === "system") { ok = !!stand.system && stand.system.ok; hin = ok ? "" : tt("h.sys"); }
  if (sn === "lizenz") { ok = !!std && lizenzOk(std.id); hin = ok ? "" : tt("h.lizenz"); }
  if (sn === "modell") { ok = lizenzOk(wahl || (std && std.id)); text = tt("s.starten"); hin = ok ? "" : tt("h.lizenz"); }
  if (sn === "lauf") { ok = phase() === "fertig"; hin = laeuft() ? tt("h.laeuft") : ""; }
  w.style.visibility = schritt === SCHRITTE().length - 1 ? "hidden" : "visible";
  w.textContent = text; w.disabled = !ok || busy; h.textContent = hin;
  z.disabled = schritt === 0 || (sn === "lauf" && laeuft()) || (sn === "einsetzen" && setLaeuft) || busy; z.style.visibility = schritt === 0 ? "hidden" : "visible";
}

async function zeige() {
  schritt = Math.min(schritt, SCHRITTE().length - 1);
  nav();
  modelle = await api("/api/modelle");
  const el = $("#inhalt"), alt = merken(el);
  await seiten[seite()](el);
  wiederherstellen(el, alt);
  zeichneKnoepfe();
  clearInterval(timer);
  if (seite() === "lauf" && laeuft()) timer = setInterval(async () => { await laden(); if (seite() === "lauf") zeige(); }, 1500);
}

$("#zurueck").onclick = () => gehe(schritt - 1);
$("#weiter").onclick = () => {
  const sn = seite();
  if (sn === "modell") return aktion(async () => { await api("/api/start", { modell: wahl || modelle.standard }); gehe(SCHRITTE().indexOf("lauf")); });
  // apply the install location (validates it); on the set path "deploy" then starts the deployment (if it is
  // already running or the same set is done, just advance)
  if (sn === "ziel") return aktion(async () => {
    if (stand.installation.moeglich) await api("/api/ziel", { ziel: zielPfad });
    if (weg() === "set") {
      const x = stand.set;
      if (!(x.zustand === "laeuft" || (x.zustand === "fertig" && x.quelle === setPfad))) await api("/api/set", { quelle: setPfad });
    }
    await laden(); gehe(schritt + 1);
  });
  gehe(schritt + 1);
};
// If the window exceeds the available screen area (unknown to fenster.py), fit it; effective only in the app window,
// browser tabs ignore this.
if (window.outerHeight > screen.availHeight || window.outerWidth > screen.availWidth) {
  try { window.moveTo(screen.availLeft || 0, screen.availTop || 0); window.resizeTo(Math.min(window.outerWidth, screen.availWidth), Math.min(window.outerHeight, screen.availHeight)); } catch (_) { /* not permitted */ }
}
// heartbeat: the setup server exits when the player closes the window (kern_rfr/fenster.py)
setInterval(() => fetch("/api/puls").catch(() => {}), 10000);
fetch("/api/puls").catch(() => {});
(async () => {
  await texteLaden(); await laden();
  try { vs = await api("/api/vorschlaege"); } catch (_) { /* without suggestions the fields stay empty */ }
  if (stand.lauf.phase !== "leer") schritt = SCHRITTE().indexOf(phase() === "fertig" ? "abschluss" : "lauf");
  else if (weg() === "set" && stand.set.zustand !== "leer") schritt = SCHRITTE().indexOf(stand.set.zustand === "fertig" ? "spielen" : "einsetzen");
  const h = /#(\d)$/.exec(location.hash); if (h) schritt = Math.min(+h[1], SCHRITTE().length - 1);
  modelle = await api("/api/modelle"); zeige();
})();
