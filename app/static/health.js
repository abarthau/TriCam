'use strict'
// Diagnostic : état de TriCam et de la machine, dans les réglages. Utilise ui.js, app.js, dashboard.js et settings.js.
const healthPane = $('healthBody').closest('.pane'), perSecond = v => `${bytes(v)}/s`, share = v => pct(Math.round(v * 100))
let healthNow = null, healthRows = [], healthTimer

// Chaque point : [à surveiller ?, symbole, titre, explication].
function healthChecks(h) {
  const n = h.now, host = h.host, out = [], add = (bad, symbol, title, text) => out.push([bad, symbol, title, text])
  if (host) {
    const tight = host.available < host.total * .1, moved = host.swapped > host.total * .2
    add(tight || moved, 'chip', T('Mémoire de la machine'), T('{a} disponibles sur {b}.', {a: bytes(host.available), b: bytes(host.total)})
      + (host.swapped > 1e8 ? ' ' + T('{n} repoussés sur le disque.', {n: bytes(host.swapped)}) : '') + (tight ? ' ' + T('La machine manque de mémoire : tous ses programmes ralentissent.') : ''))
  }
  if (n.ram != null) {
    const used = n.ram + n.swap
    add(used > 1e9, 'chip', T('Mémoire de TriCam'), T('{n} en tout, dont {m} repoussés sur le disque.', {n: bytes(used), m: bytes(n.swap)}) + (used > 1e9 ? ' ' + T('Un redémarrage la libère : voir Réglages > Système.') : ''))
  }
  if (n.wait != null) {
    const busy = n.wait > .4, known = n.all > 1e6 && n.own != null
    add(busy, 'disk', T('Attente des disques'), T('{n} du temps.', {n: share(n.wait)}) + (known ? ' ' + T('{n} lus en tout, dont {m} par TriCam.', {n: perSecond(n.all), m: perSecond(Math.min(n.own, n.all))}) : '')
      + (busy && known ? ' ' + (n.own < n.all / 2 ? T('Un autre programme de la machine occupe les disques.') : T("TriCam est le premier lecteur : l'analyse est plus rapide que les disques.")) : ''))
  }
  if (n.load != null) add(false, 'chart', T('Processeur de la machine'), T('Occupé à {n}.', {n: share(n.load)}))
  if (n.late != null) add(n.late > 2, 'clock', T('Réactivité de TriCam'), n.late > 2 ? T('{n} de retard à la dernière mesure : les pages peuvent tarder.', {n: `${nf.format(Math.round(n.late * 10) / 10)} s`}) : T('Aucun retard notable à la dernière mesure.'))
  const f = h.folders
  add(f.silent > 0, 'folder', T('Répertoires des images'), f.silent ? T('{n} sur {total} ne répondent pas. Vérifiez le partage ou le montage.', {n: f.silent, total: f.count}) : f.ms > 500 ? T('Tous répondent, en {n} ms : le partage est lent.', {n: nf.format(f.ms)}) : T('Tous répondent, en {n} ms.', {n: nf.format(f.ms)}))
  add(h.base.room !== null && h.base.room < 1e9, 'disk', T('Base de TriCam'), T('{n}, avec {m} libres à cet endroit.', {n: bytes(h.base.size), m: h.base.room === null ? '?' : bytes(h.base.room)}))
  const s = stats.scan
  add(!!s.halted && h.base.waiting > 0, 'play', T('Analyse'), (s.running ? T('En cours.') : s.halted ? T('Arrêtée à distance.') : T('Au repos.')) + ' ' + P(h.base.images, '{n} fichier analysé', '{n} fichiers analysés') + ', ' + P(h.base.waiting, '{n} en attente.', '{n} en attente.') + ' ' + (h.model ? T('Modèle en mémoire.') : T('Modèle retiré de la mémoire.')))
  if (h.unreadable) add(false, 'warning', T('Fichiers illisibles'), P(h.unreadable, '{n} fichier', '{n} fichiers'))
  const b = h.backup
  add(!!b && (!b.ok || b.copy?.ok === false), 'check', T('Dernière sauvegarde'), !b ? T('Aucune pour le moment.') : !b.ok ? T('En échec. Voir Réglages > Système > Sauvegardes.') : b.copy?.ok === false ? T('Réussie, mais pas copiée sur le serveur Samba.') : T('Réussie le {date}.', {date: new Date(b.at * 1000).toLocaleString(LOCALE, {dateStyle: 'short', timeStyle: 'short'})}))
  return out
}

function drawHealth() {
  const checks = healthChecks(healthNow), bad = checks.filter(c => c[0]).length
  $('healthLead').textContent = bad ? P(bad, '{n} point à surveiller.', '{n} points à surveiller.') : T('Tout va bien.')
  $('healthBody').replaceChildren(...[...checks].sort((a, b) => b[0] - a[0]).map(([warn, symbol, title, text]) => el('div', {className: 'health' + (warn ? ' warn' : '')}, icon(warn ? 'warning' : symbol),
    el('div', {}, el('b', {textContent: title + (warn ? ` (${T('à surveiller')})` : '')}), el('small', {textContent: text})))))
}
const slotLabel = at => { const d = new Date(at * 1000); return $('healthHours').value === '24' ? hour(d.getHours()) : `${d.getDate()}/${d.getMonth() + 1}` }
const slotTitle = at => new Date(at * 1000).toLocaleString(LOCALE, {weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit'})
function drawHistory() {
  const rows = healthRows.map(r => ({key: r.at, ram: r.ram || 0, swap: r.swap || 0, own: Math.min(r.own || 0, r.all ?? r.own ?? 0), other: Math.max(0, (r.all || 0) - (r.own || 0)), wait: Math.round((r.wait || 0) * 100)}))
  const has = k => healthRows.some(r => r[k] != null), every = $('healthHours').value === '24' ? 4 : 8
  const keys = series => el('div', {className: 'legend'}, ...series.map(([k, name]) => el('span', {}, el('i', {className: `s-${k}`}), name)))
  const chart = (title, note, series, format) => [el('h4', {textContent: title}), el('p', {className: 'note', textContent: note}), ...(series.length > 1 ? [keys(series)] : []), columns(rows, series, slotLabel, slotTitle, every, format)]
  const parts = [
    ...(has('wait') ? chart(T('Attente des disques'), T('Part du temps où les processeurs attendent les disques, en moyenne'), [['wait', T('Attente')]], pct) : []),
    ...(has('all') ? chart(T('Lectures sur les disques'), T('Débit moyen de toute la machine'), [['own', 'TriCam'], ['other', T('Autres programmes')]], perSecond) : []),
    ...(has('ram') ? chart(T('Mémoire de TriCam'), T('Plus grande valeur de chaque période'), [['ram', T('Mémoire vive')], ['swap', T('Repoussée sur le disque')]], true) : []),
  ]
  $('healthCharts').replaceChildren(...(parts.length ? [...parts, el('details', {}, el('summary', {textContent: T('Voir les chiffres')}), historyTable())] : [el('p', {className: 'help', textContent: T("Les graphiques se remplissent après quelques minutes de marche. Ils demandent TriCam sous Linux, comme dans l'image Docker.")})]))
}
const historyCells = (r, f = v => v) => [slotTitle(r.at), ...[['wait', share], ['load', share], ['own', perSecond], ['all', perSecond], ['ram', bytes], ['swap', bytes], ['free', bytes], ['late', v => `${nf.format(Math.round(v * 10) / 10)} s`]].map(([k, show]) => r[k] == null ? '–' : f(show(r[k])))]
const historyHead = () => [T('Période'), T('Attente des disques'), T('Processeur'), T('Lu par TriCam'), T('Lu en tout'), T('Mémoire vive'), T('Repoussée sur le disque'), T('Mémoire libre, au plus bas'), T('Retard maximal')]
const historyTable = () => table(historyHead(), healthRows.filter(r => r.known).reverse().map(r => historyCells(r)))

async function loadHealth(whole) {
  clearTimeout(healthTimer)
  if (!$('settings').open || healthPane.hidden) return
  try {
    const [now, rows] = await Promise.all([api('health'), whole ? api('health/history?hours=' + $('healthHours').value) : null])
    healthNow = now; drawHealth()
    if (rows) { healthRows = rows; drawHistory() }
  } finally { clearTimeout(healthTimer); healthTimer = setTimeout(() => loadHealth().catch(() => {}), 10000) }
}
$('healthHours').onchange = guard(() => loadHealth(true))
// À chaque fois que le volet apparaît, même si les réglages se rouvrent sur lui.
new IntersectionObserver(seen => { if (seen.at(-1).isIntersecting) guard(() => loadHealth(true))() }).observe(healthPane)

// Rapport sans nom de caméra, adresse ni chemin : il peut être joint à une demande d'aide.
function healthReport() {
  const h = healthNow, m = h.machine
  return [`TriCam ${h.version}, ${new Date().toLocaleString(LOCALE)}`, `${m.system}, ${m.arch}, ${m.cores} cores, Python ${m.python}`, T('En marche depuis {time}.', {time: duration(Math.max(60, Date.now() / 1000 - h.started))}),
    ...(h.engine ? [S(h.engine)] : []), '', ...healthChecks(h).map(([warn, , title, text]) => `${warn ? '[!]' : '[ok]'} ${title} : ${text}`), '',
    Object.entries(h.settings).map(([k, v]) => `${k}=${v}`).join(', '), '', historyHead().join(' | '), ...healthRows.filter(r => r.known).map(r => historyCells(r).join(' | '))].join('\n')
}
$('healthCopy').onclick = guard(async () => {
  await loadHealth(true)
  const text = healthReport()
  // Le presse-papiers direct demande https ; sur une adresse locale, on passe par une zone de texte.
  if (navigator.clipboard && isSecureContext) await navigator.clipboard.writeText(text)
  else {
    const area = el('textarea', {value: text, readOnly: true, className: 'offscreen'}); healthPane.append(area); area.select()
    const done = document.execCommand('copy'); area.remove()
    if (!done) throw new Error(T('Le navigateur a refusé la copie.'))
  }
  toast(T('Diagnostic copié.'))
})
