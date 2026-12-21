const $ = s => document.querySelector(s);
let neu = null, sel = null, daten = null, original = false, poll = null, entwurf = {};
const api = (p, b) => fetch(p, b ? {method:'POST', body:JSON.stringify(b)} : {}).then(r => r.json());

let converter = false;   // converter mode (user library): developer controls hidden, recipe buttons shown
async function ladeListe() {
  const l = await api('/api/liste');
  if (l.converter && !converter) {
    converter = true; setInterval(() => fetch('/api/puls').catch(() => {}), 10000); fetch('/api/puls').catch(() => {});
    document.querySelectorAll('.dev').forEach(e => e.hidden = true); document.querySelectorAll('.conv').forEach(e => e.hidden = false);
  }
  const hin = l.hinweise || []; $('#hinweise').hidden = !hin.length; $('#hinweise').textContent = hin.join(' ');
  const v = $('#volk'); if (v.options.length == 1) l.voelker.forEach(x => v.add(new Option(x, x)));
  if (l.converter) {   // readable names by nation, preview images once the originals are there
    const z = (g, frei) => `<div class="g ${g.name==sel?'sel':''}" title="${esc(g.name)}" onclick="waehle('${g.name}')">${l.bilder ? `<img class="mini" loading="lazy" alt="" onerror="this.style.visibility='hidden'" src="/bild/roh/${g.name}">` : ''}<span>${esc(g.titel)}</span>${frei ? `<small class="ok">✓</small>` : ''}</div>`;
    const frei = new Set(l.freigegeben.map(g => g.name)), alle = [...l.uebrige, ...l.freigegeben].filter(g => !v.value || g.volk == v.value);
    $('#liste').innerHTML = [...new Set(alle.map(g => g.volk))].sort().map(x => { const a = alle.filter(g => g.volk == x).sort((p, q) => p.titel.localeCompare(q.titel, SPRACHE));
      return `<h3>${esc(x || '–')} (${a.length})</h3>` + a.map(g => z(g, frei.has(g.name))).join(''); }).join('');
    return;
  }
  const f = n => !v.value || n.startsWith(v.value + '_');
  const grp = (t, a, z, alle) => a.filter(g => alle || f(g.name)).length ? `<h3>${t} (${a.filter(g => alle || f(g.name)).length})</h3>` +
    a.filter(g => alle || f(g.name)).map(g => `<div class="g ${g.name==sel?'sel':''}" onclick="waehle('${g.name}')"><span>${g.name}</span>${z(g)}</div>`).join('') : '';
  // building site icons first (six entries), independent of the nation filter
  $('#liste').innerHTML = grp(tt('g.bauplatz'), l.bauplatz || [], g => `<small>${esc(g.titel)}</small>` + (g.frei ? ` <small class="ok">${t('g.frei.klein')}</small>` : ''), true) +
    grp(tt('g.nachbessern'), l.nachbessern || [], g => `<small>${t('g.zurueck')}</small>`) + grp(tt('g.haerte'), l.haertefaelle, g => `<small>${t('g.durchg', {n: g.durchgaenge})}</small>`) +
    grp(tt('g.uebrige'), l.uebrige, g => '') + grp(tt('g.frei'), l.freigegeben, g => `<small class="ok">${t('g.frei.klein')}</small>`) +
    grp(tt('g.objekte'), l.objekte || [], g => g.frei ? `<small class="ok">${t('g.frei.klein')}</small>` : g.zurueck ? `<small>${t('g.zurueck')}</small>` : '', true);
}
$('#volk').onchange = ladeListe;

let ansicht = null, pollP = null;
async function zeigePipeline(art) {
  // pipeline and finished jobs live in the collapsible bottom bar; the building view stays in place
  ansicht = art; $('#pipeleiste').open = true; clearInterval(pollP);
  await zeichnePipeline(); pollP = setInterval(zeichnePipeline, 5000);
}
async function zeichnePipeline() {
  if (!ansicht) return;
  const p = await api('/api/pipeline');
  const zeile = (inhalt, n) => `<tr class="g" ${n ? `onclick="waehle('${n}')"` : ''}>${inhalt}</tr>`;
  let h;
  if (ansicht == 'schlange') {
    h = `<h3>${t('p.titel', {n: p.schlange.length})}</h3><p class="zeit">${t('p.text', {zustand: p.zustand, grund: p.grund ? ' – ' + p.grund : ''})}</p>
      <table class="tab"><tr><th>${t('p.col.platz')}</th><th>${t('p.col.gebaeude')}</th><th>${t('p.col.lauf')}</th><th>${t('p.col.bilder')}</th><th></th></tr>` +
      p.schlange.map(a => zeile(`<td>${a.platz}</td><td>${esc(a.gebaeude || tt('p.serie'))}</td><td class="zeit">${esc(a.job || a.auftrag)}</td>
        <td>${a.fertig}/${a.von}</td><td>${a.rechnet ? `<span class="ok">${t('p.rechnet')}</span>` : ''}</td>`, a.gebaeude)).join('') + '</table>';
  } else {
    h = `<h3>${t('p.fertig.titel', {n: p.fertig.length})}</h3><p class="zeit">${t('p.fertig.text')}</p>
      <table class="tab"><tr><th>${t('p.col.berechnet')}</th><th>${t('p.col.gebaeude')}</th><th>${t('p.col.lauf')}</th><th>${t('p.col.bilder')}</th><th></th></tr>` +
      p.fertig.map(a => zeile(`<td>${zeitText(a.berechnet)}</td><td>${esc(a.gebaeude)}</td><td class="zeit">${esc(a.job)}</td>
        <td>${a.seeds}</td><td>${a.vorschlag ? '<span class="ok">★</span>' : ''}</td>`, a.gebaeude)).join('') + '</table>';
  }
  $('#pipe').innerHTML = h;
  $('#pipekopf').textContent = ansicht == 'schlange' ? tt('p.kopf.schlange', {n: p.schlange.length, zustand: p.zustand}) : tt('p.kopf.fertig', {n: p.fertig.length});
}
async function waehle(n) {
  sel = n; original = false; neu = null; daten = await api('/api/gebaeude/' + n); ladeListe(); zeichne(true);
  clearInterval(poll); poll = setInterval(aktualisiere, 4000);
}
async function aktualisiere() {
  if (!sel) return; const d = await api('/api/gebaeude/' + sel);
  const alt = JSON.stringify([daten.jobs, daten.frei]); daten.jobs = d.jobs; daten.frei = d.frei;
  if (alt != JSON.stringify([d.jobs, d.frei])) zeichneBilder();
}
function bild(url, titel, extra) {
  return `<div class="k"><div class="t">${titel}</div><img src="${original ? '/bild/original/' + sel : url}" onclick="toggleOrig()">${extra || ''}</div>`;
}
function vergleichBild(url, titel, klasse) {
  return `<figure class="vk ${klasse || ''}"><figcaption>${titel}</figcaption><img src="${original ? '/bild/original/' + sel : url}" onclick="toggleOrig()"></figure>`;
}
function waehleNeu(j, s) { neu = {job: j, seed: s}; zeichneVergleich(); window.scrollTo(0, 0); $('#mitte').scrollTop = 0; }
function toggleOrig() { original = !original; zeichneBilder(); }
document.onkeydown = e => { if (e.key == 'o' && !/TEXTAREA|INPUT/.test(e.target.tagName)) toggleOrig(); };

function zeichne() {
  const d = daten, e = entwurf[sel] || {};
  const text = e.text ?? d.beschreibung, vorl = e.vorlage ?? d.vorlagen[0];
  $('#mitte').innerHTML = `<h2>${d.converter ? esc(d.titel) + (d.volk ? ` <small>${esc(d.volk)}</small>` : '') : d.name}${d.bauplatz ? ' · ' + esc(d.bauplatz) : ''} ${d.haertefall ? `<small class="fehler">${t('d.haertefall', {n: d.haertefall})}</small>` : ''}</h2>
  ${d.zurueck ? `<div class="fehler" style="margin:0 0 8px">${t('d.zurueckgezogen', {grund: d.zurueck})}</div>` : ''}
  <div id="bilder"></div>
  <div class="zeile"><button onclick="toggleOrig()">${t('d.toggle')}</button><span class="t">${t('d.toggle.hilfe')}</span></div>
  <div id="jobs"></div>`;
  $('#rechts').innerHTML = `<h3>${t('d.beschreibung')}</h3>
  <textarea id="text" oninput="pruefe()">${esc(text)}</textarea>
  <div id="pruef"></div>
  <div class="zeile">${t('d.vorlage')} <select id="vorlage" onchange="pruefe()">${d.vorlagen.map(v => `<option ${v==vorl?'selected':''}>${v}</option>`).join('')}</select>
   ${t('d.seeds.anzahl')} <select id="anzahl">${[1,2,3,4,5,6].map(i => `<option ${i==3?'selected':''}>${i}</option>`).join('')}</select>
   ${t('d.seeds.liste')} <input id="seeds" placeholder="${t('d.seeds.platzhalter')}" size="14">
   ${d.uebermalung ? `<label><input type="checkbox" id="mitebene" checked> ${t('d.mitebene')}</label>` : ''}
   <button class="p" id="rechnen" onclick="rechnen()">${t('d.rechnen')}</button></div>
  ${d.converter ? '' : `<h3>${t('d.ebene.titel')}</h3>`}
  <div class="zeile" ${d.converter ? 'hidden' : ''}><a href="/bild/roh/${d.name}" download="${d.name}.png"><button type="button">${t('d.original.png')}</button></a>
   <input type="file" id="ebene" accept="image/png" onchange="ladeEbene(this)">
   ${d.uebermalung ? `<button onclick="loescheEbene(this)">${t('d.ebene.entfernen')}</button>` : ''}</div>
  <div class="t" ${d.converter ? 'hidden' : ''} style="color:var(--farbe-pergament-leise);font-size:13px">${t('d.ebene.hilfe')}
   ${d.uebermalung ? ebeneText(d.uebermalung) : ''}</div>
  <details><summary>${t('d.prompt')}</summary><div id="prompt"></div></details>
  <details ${d.converter ? 'hidden' : ''}><summary>${t('d.paket')}</summary><pre id="paket">${esc(d.paket.join('\n'))}</pre></details>`;
  zeichneBilder(); pruefe();
}
function balken(s) {
  // progress bar: waiting = oscillating, running = share of raw images (animated stripes), post-processing = full and striped
  if (s.zustand == 'fertig' || s.zustand == 'fehler') return '';
  if (s.zustand != 'rechnet') return `<div class="balken unbestimmt" title="${t('j.wartet')}"><i></i></div>`;
  const p = s.phase == 'nacharbeit' ? 100 : Math.max(4, Math.round(100 * (s.roh || 0) / Math.max(1, s.roh_von || 1)));
  return `<div class="balken laeuft" title="${p} %"><i style="width:${p}%"></i></div>`;
}
function neuBild() {
  // Preview shows only the seed explicitly picked via "compare"; there is no automatic choice, so the preview never
  // shows an image the user has not selected.
  const d = daten;
  return neu && d.jobs.find(j => j.id == neu.job) ? neu : null;
}
function zeichneVergleich() {
  const d = daten, n = neuBild(); let h = `<figure class="vk"><figcaption>${t('a.original.gras')}</figcaption><img src="/bild/original/${sel}" alt="–" onclick="toggleOrig()"></figure>`;
  // building site icons: current HD image of the game copy next to the original (custom layer or selected set, else another package)
  if (d.bauplatz) h += d.hd ? vergleichBild('/bild/hd/' + sel, d.hd.aktiv ? t('a.hd.aktiv', {paket: d.hd.titel}) : t('a.hd.set', {paket: d.hd.titel, set: d.hd.set || '–'}))
    : `<figure class="vk leer"><figcaption>HD</figcaption><div>${t('a.hd.leer')}</div></figure>`;
  if (d.uebermalung) h += `<figure class="vk"><figcaption>${t('a.ebene.eingang')}</figcaption><img src="/bild/ebene/${sel}?v=${d.uebermalung.sha256.slice(0, 12)}" onclick="toggleOrig()"></figure>`;
  h += d.frei && d.frei.bild ? vergleichBild('/bild/frei/' + sel, d.frei.aktuell ? tt('a.alt.aktuell') : tt('a.alt.frei', {seed: d.frei.seed, vorlage: d.frei.vorlage})) : `<figure class="vk leer"><figcaption>${t(d.converter ? 'a.conv.alt' : 'a.alt')}</figcaption><div>${t(d.converter ? 'a.conv.leer' : 'a.alt.leer')}</div></figure>`;
  h += n ? vergleichBild(`/bild/job/${n.job}/${n.seed}`, tt('a.neu', {job: n.job, seed: n.seed}), 'neu') : `<figure class="vk leer"><figcaption>${t('a.neu.kurz')}</figcaption><div>${t('a.neu.leer')}</div></figure>`;
  $('#bilder').innerHTML = h;
  const z = (d.frei && d.frei.hand ? `<div class="zeile"><button onclick="nimmZurueck(this)">${t('a.zurueck.uebernahme')}</button></div>` : '')
    + (d.converter ? `<div class="zeile"><button onclick="rezeptEintrag()" title="${t('a.rez.eintrag.hilfe')}">${t('a.rez.eintrag')}</button>`
      + (d.ersetzen && d.ersetzen.moeglich ? ` <button onclick="ersetzeZurueck()">${t('a.ersetzung.zurueck')}</button>` : '') + `</div>` : '');
  const alt = document.getElementById('zurueck'); if (alt) alt.remove();
  if (z) $('#bilder').insertAdjacentHTML('afterend', `<div id="zurueck">${z}</div>`);
}
function zeichneBilder() {
  const d = daten; if (!$('#bilder')) return; zeichneVergleich();
  // Redrawing while polling must keep unsaved comments, focus and cursor position, and expanded descriptions.
  // A field is saved on blur or Enter if its text differs from the saved value (defaultValue).
  const roh = [...document.querySelectorAll('#jobs input')].filter(e => e.value !== e.defaultValue).map(e => [e.id, e.value]);
  const fokus = document.activeElement && document.activeElement.closest && document.activeElement.closest('#jobs') ? document.activeElement : null;
  const cursor = fokus ? [fokus.id, fokus.selectionStart, fokus.selectionEnd] : null;
  const offen = [...document.querySelectorAll('#jobs details[open]')].map(e => e.dataset.k);
  $('#jobs').innerHTML = d.jobs.map(j => `<div class="job"><b>${j.id}</b> ${t('j.seeds', {vorlage: j.vorlage, seeds: j.seeds.join(', ')})}
    ${j.uebermalung ? `· <a href="/bild/jobebene/${j.id}" target="_blank" style="color:var(--farbe-gleich)">${t('j.mitebene')}</a>` : ''}
    <span class="zeit">${t('j.eingereiht', {zeit: zeitText(j.zeit)})}${j.status.berechnet ? t('j.berechnet', {zeit: zeitText(j.status.berechnet)}) : ''}</span>
    <span class="${j.status.zustand=='fehler'?'fehler':j.status.zustand=='fertig'?'ok':''}">${esc(j.status.text)}</span>${balken(j.status)}
    ${j.agent.map(t => `<div class="agent">🤖 ${esc(t)}</div>`).join('')}
    <div class="zeile"><input id="k-${j.id}-lauf" value="${esc(j.kommentar)}" placeholder="${t('j.kommentar.lauf')}" style="flex:1;min-width:240px" onblur="kommentiereLauf('${j.id}')" onkeydown="if(event.key=='Enter')this.blur()"></div>
    <details data-k="${j.id}"><summary>${t('j.beschreibung')}</summary><div id="prompt">${esc(j.beschreibung)}</div>
      <button onclick="uebernimmText('${j.id}')">${t('j.text.editor')}</button></details>
    <div style="display:flex;flex-wrap:wrap;gap:10px">${j.bilder.map(b => bild(`/bild/job/${j.id}/${b.seed}`, tt('j.seed', {seed: b.seed}),
      `<div class="zeile"><input id="k-${j.id}-${b.seed}" value="${esc(b.kommentar)}" placeholder="${t('j.kommentar')}" size="22" onblur="kommentiere('${j.id}',${b.seed})" onkeydown="if(event.key=='Enter')this.blur()">
       <button onclick="waehleNeu('${j.id}',${b.seed})">${t('j.vergleichen')}</button> <button onclick="uebernehme('${j.id}',${b.seed},this)">${d.converter ? t('j.behalten') : t('j.uebernehmen')}</button>${d.ersetzen && d.ersetzen.moeglich ? ` <button onclick="ersetze('${j.id}',${b.seed},this)" title="${t('j.ersetzen.hilfe')}">${t('j.ersetzen')}</button>` : ''}</div>`)).join('')}</div></div>`).join('');
  for (const [id, v] of roh) { const e = document.getElementById(id); if (e) e.value = v; }
  for (const k of offen) { const e = document.querySelector(`#jobs details[data-k="${k}"]`); if (e) e.open = true; }
  if (cursor) { const e = document.getElementById(cursor[0]); if (e) { e.focus(); try { e.setSelectionRange(cursor[1], cursor[2]); } catch (_) {} } }
}
async function pruefe() {
  const txt = $('#text').value; entwurf[sel] = {text: txt, vorlage: $('#vorlage').value};
  const r = await api('/api/pruefen', {text: txt, vorlage: $('#vorlage').value});
  $('#pruef').innerHTML = r.fehler.length ? r.fehler.map(f => `<div class="fehler">✗ ${esc(f)}</div>`).join('') : `<div class="ok">${t('pr.gueltig', {n: r.woerter})}</div>`;
  $('#prompt').textContent = r.prompt; $('#rechnen').disabled = r.fehler.length > 0;
}
async function rechnen() {
  const r = await api('/api/rechnen', {name: sel, text: $('#text').value, vorlage: $('#vorlage').value,
    seeds: $('#seeds').value, anzahl: +$('#anzahl').value, uebermalung: !!($('#mitebene') && $('#mitebene').checked)});
  if (!r.ok) return meldung('✗ ' + r.fehler, false); aktualisiere();
}
function ebeneText(u) {
  return `<div style="margin-top:4px;color:var(--farbe-pergament)">${t('e.aktuell', {pixel: u.pixel, groesse: u.faktor == 1 ? tt('e.orig') : '×4'})}`
    + (u.aussen ? t('e.aussen', {n: u.aussen}) : '')
    + (u.magenta ? t('e.magenta', {n: u.magenta}) : '') + '</div>';
}
function ladeEbene(inp) {
  const f = inp.files[0]; if (!f) return;
  const r = new FileReader();
  r.onload = async () => {
    const a = await api('/api/uebermalung', {name: sel, png: r.result});
    if (!a.ok) { inp.value = ''; return meldung('✗ ' + a.fehler, false); }
    daten.uebermalung = a; meldung(tt('m.ebene.gespeichert', {pixel: a.pixel}), true); zeichne();
  };
  r.readAsDataURL(f);
}
async function loescheEbene(knopf) {
  if (!knopf.dataset.sicher) { knopf.dataset.sicher = 1; knopf.textContent = tt('d.wirklich.entfernen');
    setTimeout(() => { if (knopf.isConnected) { delete knopf.dataset.sicher; knopf.textContent = tt('d.ebene.entfernen'); } }, 5000); return; }
  const a = await api('/api/uebermalung_loeschen', {name: sel});
  if (!a.ok) return meldung('✗ ' + a.fehler, false);
  daten.uebermalung = null; meldung(tt('m.ebene.entfernt'), true); zeichne();
}
function zeitText(t) {   // "YYYY-MM-DDThh:mm:ss" → "DD.MM. hh:mm"
  if (!t) return '?';
  const [d, u] = t.split('T'); const [, m, tag] = d.split('-');
  return `${tag}.${m}. ${u.slice(0, 5)}`;
}
function uebernimmText(id) { entwurf[sel] = {text: daten.jobs.find(j => j.id == id).beschreibung, vorlage: $('#vorlage').value}; zeichne(); }
async function kommentiereLauf(j) { const e = $(`#k-${j}-lauf`); if (e.value === e.defaultValue) return; await api('/api/kommentar', {job: j, seed: null, text: e.value}); e.defaultValue = e.value; meldung(tt('m.lauf.kommentar'), true); }
async function kommentiere(j, s) { const e = $(`#k-${j}-${s}`); if (e.value === e.defaultValue) return; await api('/api/kommentar', {job: j, seed: s, text: e.value}); e.defaultValue = e.value; meldung(tt('m.kommentar'), true); }
async function uebernehme(j, s, knopf) {
  // no browser dialogs: some browsers (mobile, Steam Deck, "prevent additional dialogs") block them silently
  if (knopf) { knopf.disabled = true; knopf.textContent = tt('m.uebernehme'); }
  const r = await api('/api/uebernehmen', {job: j, seed: s, grund: '', kommentar: $(`#k-${j}-${s}`)?.value || ''});
  meldung(r.ok ? tt('m.uebernommen', {gebaeude: r.gebaeude, seed: s}) + (r.beschreibung_geaendert ? tt('m.uebernommen.db') : '') : '✗ ' + r.fehler, r.ok);
  ladeListe(); aktualisiere();
}
async function ersetze(j, s, knopf) {
  // a second click confirms (no browser dialogs, see uebernehme); the package changes only after the deployment check
  if (!knopf.dataset.sicher) { knopf.dataset.sicher = 1; knopf.textContent = tt('d.wirklich.ersetzen');
    setTimeout(() => { if (knopf.isConnected) { delete knopf.dataset.sicher; knopf.textContent = tt('j.ersetzen'); } }, 5000); return; }
  knopf.disabled = true; knopf.textContent = tt('m.ersetze');
  const r = await api('/api/ersetzen', {job: j, seed: s});
  meldung(r.ok ? tt('m.ersetzt', {gebaeude: r.gebaeude, paket: r.paket, n: r.dateien.length, sicherung: r.sicherung}) + (r.winter ? ' ' + r.winter : '')
    : '✗ ' + r.fehler, r.ok);
  ladeListe(); aktualisiere();
}
async function ersetzeZurueck() {
  const r = await api('/api/ersetzen_zurueck', {name: sel});
  meldung(r.ok ? tt('m.ersetzung.zurueck', {gebaeude: r.gebaeude}) : '✗ ' + r.fehler, r.ok);
  aktualisiere();
}
async function rezeptEintrag() {
  const r = await api('/api/rezept_eintrag', {name: sel});
  meldung(r.ok ? tt('m.rez.eintrag', {name: sel, seed: r.seed, datei: r.datei}) : '✗ ' + r.fehler, r.ok);
}
async function nimmZurueck(knopf) {
  // a second click confirms (no browser dialogs, see uebernehme)
  if (!knopf.dataset.sicher) { knopf.dataset.sicher = 1; knopf.textContent = tt('d.wirklich.zurueck');
    setTimeout(() => { if (knopf.isConnected) { delete knopf.dataset.sicher; knopf.textContent = tt('a.zurueck.uebernahme'); } }, 5000); return; }
  knopf.disabled = true; knopf.textContent = tt('m.nehme');
  const r = await api('/api/zuruecknehmen', {name: sel});
  meldung(r.ok ? tt('m.zurueck', {gebaeude: r.gebaeude, seed: r.seed}) + (r.wieder ? tt('m.zurueck.wieder', {seed: r.wieder}) : '')
    + (r.beschreibung_zurueck ? tt('m.zurueck.db') : '') : '✗ ' + r.fehler, r.ok);
  ladeListe(); aktualisiere();
}
function meldung(text, ok) {
  const m = $('#meldung'); m.textContent = text; m.className = ok ? 'ok' : 'fehler'; m.style.display = 'block';
  clearTimeout(meldung.t); meldung.t = setTimeout(() => m.style.display = 'none', 12000);
}
texteLaden().then(() => { ladeListe(); if (location.hash == '#pipeline' || location.hash == '#fertig') zeigePipeline(location.hash == '#fertig' ? 'fertig' : 'schlange');
else if (location.hash.length > 1) waehle(location.hash.slice(1)); });

async function rezeptExport() {
  const r = await api('/api/rezept_export', {});
  $('#rezmeld').textContent = r.ok ? tt('m.rez.export', {n: r.eintraege, datei: r.datei}) : '✗ ' + r.fehler;
  if (r.ok) { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([r.text], {type: 'text/plain'})); a.download = r.datei.split(/[\\/]/).pop(); a.click(); }
}
async function rezeptImport(inp) {
  const f = inp.files[0]; if (!f) return; const r = await api('/api/rezept_import', {text: await f.text()}); inp.value = '';
  $('#rezmeld').textContent = r.ok ? tt('m.rez.import', {n: r.eintraege, datei: r.datei}) : '✗ ' + r.fehler;
}
