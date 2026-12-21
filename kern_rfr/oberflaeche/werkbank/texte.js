// UI strings (German/English), served by /api/texte from kern_rfr/texte/{de,en}.json.
// t(key, values) returns HTML (values are escaped, `roh(html)` passes markup through); tt(...) returns plain text.
"use strict";
let T = {}, SPRACHE = "de", WECHSELBAR = false;
const esc = (x) => String(x ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const roh = (h) => ({ roh: String(h ?? "") });
function t(k, v, text) {
  const s = T[k] ?? k;
  return v ? s.replace(/\{(\w+)\}/g, (m, n) => !(n in v) ? m : v[n] && v[n].roh !== undefined ? v[n].roh : text ? String(v[n] ?? "") : esc(v[n])) : s;
}
const tt = (k, v) => t(k, v, true);
async function texteLaden() {
  try {
    const r = await (await fetch("/api/texte")).json();
    T = r.texte; SPRACHE = r.sprache; WECHSELBAR = !!r.wechselbar;
  } catch (_) { /* without a text source the keys stay visible */ }
  document.documentElement.lang = SPRACHE;
  document.querySelectorAll("[data-t]").forEach((e) => { e.textContent = tt(e.dataset.t); });
  document.querySelectorAll("[data-t-html]").forEach((e) => { e.innerHTML = t(e.dataset.tHtml); });
  document.querySelectorAll("[data-t-attr]").forEach((e) => { const [a, k] = e.dataset.tAttr.split(":"); e.setAttribute(a, tt(k)); });
  const w = document.getElementById("sprachwahl");
  if (w && WECHSELBAR) {
    w.innerHTML = `<select aria-label="${esc(tt("sprache.label"))}">${["de", "en"].map((s) => `<option value="${s}" ${s === SPRACHE ? "selected" : ""}>${esc(tt(s === "de" ? "sprache.de" : "sprache.en"))}</option>`).join("")}</select>`;
    w.firstChild.onchange = async (e) => {
      await fetch("/api/sprache", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ sprache: e.target.value }) });
      location.reload();
    };
  }
}
