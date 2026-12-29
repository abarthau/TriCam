'use strict'
// Tableau de bord, version et liens. Utilise les fonctions de app.js, chargé juste après.
const $ = id => document.getElementById(id)
const DONATE = 'https://paypal.me/ThankYouCaVino'
const SERIES = [['false', 'Faux positifs'], ['review', 'À vérifier'], ['keep', 'À conserver']]
const sum = (rows, k) => rows.reduce((a, r) => a + r[k], 0)
const count = r => r.false + r.review + r.keep
const percent = (a, b) => b ? `${Math.round(a / b * 100)} %` : '0 %'
const MONTHS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.']
let dashRequest = 0

function periodLabel(key, long) {
  const [y, m, d] = key.split('-')
  if (!d) return `${MONTHS[m - 1]} ${long ? y : y.slice(2)}`
  return long ? new Date(+y, m - 1, +d).toLocaleDateString('fr-FR', {weekday: 'long', day: 'numeric', month: 'long', year: 'numeric'}) : `${d}/${m}`
}
// Graduations en Ko, Mo, Go… selon la plus grande valeur.
function byteStep(max) {
  let unit = 1
  while (max / unit >= 1024) unit *= 1024
  return niceStep(max / unit) * unit
}
function niceStep(max) {
  const raw = Math.max(1, max / 4), p = 10 ** Math.floor(Math.log10(raw))
  return [1, 2, 5, 10].map(k => k * p).find(s => s >= raw)
}

function tip(target, title, rows, format = v => nf.format(v)) {
  const t = $('tip')
  const show = () => {
    t.replaceChildren(el('div', {className: 'tipTitle', textContent: title}), ...rows.map(([k, name, n]) =>
      el('div', {className: 'tipRow'}, el('i', {className: `s-${k}`}), el('b', {textContent: format(n)}), ` ${name}`)))
    t.hidden = false
    const r = target.getBoundingClientRect(), w = t.offsetWidth
    t.style.left = Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2)) + 'px'
    t.style.top = (r.top - t.offsetHeight - 6 > 0 ? r.top - t.offsetHeight - 6 : r.bottom + 6) + 'px'
  }
  target.tabIndex = 0; target.setAttribute('role', 'img')
  target.setAttribute('aria-label', `${title} : ${rows.map(r => `${format(r[2])} ${r[1]}`).join(', ')}`)
  target.onpointerenter = target.onfocus = show
  target.onpointerleave = target.onblur = () => { t.hidden = true }
}

function columns(rows, series, short, long, every, asBytes) {
  const top = Math.max(...rows.map(r => sum(series.map(([k]) => ({n: r[k]})), 'n')), 1)
  const format = asBytes ? bytes : v => nf.format(v), step = (asBytes ? byteStep : niceStep)(top), max = Math.ceil(top / step) * step
  const plot = el('div', {className: 'plot'})
  for (let v = 0; v <= max; v += step) {
    const line = el('div', {className: 'gridline'}, el('span', {textContent: format(v)}))
    line.style.bottom = v / max * 100 + '%'; plot.append(line)
  }
  const cols = el('div', {className: 'cols'})
  rows.forEach((r, i) => {
    const stack = el('div', {className: 'stack'}), slot = el('div', {className: 'slot'}, stack)
    for (const [k] of series) if (r[k]) { const s = el('div', {className: `seg s-${k}`}); s.style.height = r[k] / max * 100 + '%'; stack.prepend(s) }
    if (i % every === 0) slot.append(el('span', {className: i / every % 2 ? 'x wide' : 'x', textContent: short(r.key)}))
    tip(slot, long(r.key), [...series].reverse().map(([k, n]) => [k, n.toLowerCase(), r[k]]), format)
    cols.append(slot)
  })
  plot.append(cols)
  return plot
}

const legend = () => el('div', {className: 'legend'}, ...SERIES.map(([k, n]) => el('span', {}, el('i', {className: `s-${k}`}), n)))
function table(head, rows) {
  const tr = (cells, tag) => el('tr', {}, ...cells.map(c => el(tag, {}, c)))
  return el('div', {className: 'scroll'}, el('table', {}, el('thead', {}, tr(head, 'th')), el('tbody', {}, ...rows.map(r => tr(r, 'td')))))
}
const card = (title, ...kids) => el('section', {className: 'panel'}, el('h2', {textContent: title}), ...kids)
// ---------- illustrations ----------
const ICONS = {
  leaf: '<path d="M5 19C4 10 10 4 20 4c0 10-6 16-15 15zM5 19l8-8"/>',
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  bin: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5"/>',
  disk: '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M3 14h18M7 17h4"/><circle cx="17" cy="17" r=".6"/>',
  person: '<circle cx="12" cy="6" r="3.2"/><path d="M5 21v-3a7 7 0 0 1 14 0v3"/>',
  vehicle: '<path d="M3 16v-4l2.5-1L8 6h8l2.5 5 2.5 1v4zM5.500 11h13"/><circle cx="7.500" cy="16.500" r="2"/><circle cx="16.500" cy="16.500" r="2"/>',
  animal: '<circle cx="5.500" cy="11" r="1.800"/><circle cx="9.500" cy="6.500" r="1.800"/><circle cx="14.500" cy="6.500" r="1.800"/><circle cx="18.500" cy="11" r="1.800"/><path d="M12 11.500c-3 0-5.500 3.500-5.500 5.500s2.500 2.500 5.500 1.500c3 1 5.500.5 5.500-1.500s-2.500-5.500-5.500-5.500z"/>',
}
// Uniquement pour le balisage constant de ce fichier, jamais pour des données.
function svg(markup, viewBox, cls) {
  const t = document.createElement('template')
  t.innerHTML = `<svg viewBox="${viewBox}" class="${cls}" aria-hidden="true">${markup}</svg>`
  return t.content.firstChild
}
const icon = name => svg(ICONS[name], '0 0 24 24', 'icon')
const scene = () => svg(`<rect class="sky" width="420" height="200"/><rect class="ground" y="160" width="420" height="40"/>
  <rect class="wall" x="0" y="62" width="92" height="98"/><path class="roof" d="M0 34 108 62H0z"/><rect class="roof" x="28" y="112" width="32" height="48"/>
  <path class="beam" d="M126 88 420 44V176z"/>
  <path class="body" d="M92 78h10v14H92z"/><rect class="body" x="98" y="74" width="34" height="19" rx="5" transform="rotate(6 115 84)"/>
  <g class="rain"><path d="M176 18l-5 14M214 34l-5 14M252 12l-5 14M330 22l-5 14M372 40l-5 14M398 12l-5 14M292 38l-5 14"/></g>
  <path class="leaf" d="M196 118c0-14 9-22 24-22 0 15-9 24-24 22zM238 74c0-10 7-16 18-16 0 11-7 18-18 16zM214 150c0-9 6-14 16-14 0 10-6 16-16 14z"/>
  <g class="who"><circle cx="318" cy="92" r="11"/><path d="M302 164v-40a16 16 0 0 1 32 0v40h-11v-26h-10v26z"/></g>
  <path class="frame" d="M288 88V72h16M332 72h16v16M348 156v16h-16M304 172h-16v-16"/>`, '0 0 420 200', 'scene')

// ---------- graphiques ----------
function donut(values, all) {
  const R = 70, C = 2 * Math.PI * R, shown = SERIES.filter(([k]) => values[k]), gap = shown.length > 1 ? 3 : 0
  let at = 0
  const arcs = shown.map(([k]) => {
    const part = values[k] / all * C, from = at; at += part
    return `<circle class="arc a-${k}" cx="90" cy="90" r="${R}" stroke-dasharray="${Math.max(1.5, part - gap)} ${C}" stroke-dashoffset="${-from}" transform="rotate(-90 90 90)"/>`
  }).join('')
  const s = svg(`${arcs}<text x="90" y="92"></text><text x="90" y="112">images</text>`, '0 0 180 180', '')
  s.querySelector('text').textContent = nf.format(all)
  shown.forEach(([k, n], i) => tip(s.querySelectorAll('.arc')[i], n, [[k, `images, ${percent(values[k], all)}`, values[k]]]))
  s.removeAttribute('aria-hidden')
  return el('div', {className: 'donut'}, s, el('ul', {className: 'keys'}, ...SERIES.map(([k, n]) =>
    el('li', {}, el('i', {className: `s-${k}`}), n, el('b', {textContent: percent(values[k], all)})))))
}
const SUBJECTS = {person: 'Personnes', vehicle: 'Véhicules', animal: 'Animaux'}
function subjectBars(subjects) {
  const max = Math.max(1, ...Object.values(subjects))
  return el('div', {}, ...Object.entries(subjects).map(([k, n]) => {
    const bar = el('i'); bar.style.width = n / max * 100 + '%'
    return el('div', {className: 'subject'}, icon(k), SUBJECTS[k], el('div', {className: 'track'}, bar), el('b', {textContent: nf.format(n)}))
  }), el('p', {className: 'help', textContent: 'Une image qui montre plusieurs sujets compte dans chacun.'}))
}
const DAYS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']
function heatmap(heat) {
  const max = Math.max(1, ...heat.flat()), grid = el('div', {className: 'heat'})
  heat.forEach((row, d) => {
    grid.append(el('span', {textContent: DAYS[d].slice(0, 3)}))
    row.forEach((n, h) => {
      const c = el('div', {className: 'cell'}); c.style.setProperty('--v', n ? 20 + 80 * n / max + '%' : '0%')
      tip(c, `${DAYS[d]}, de ${h} h à ${h + 1} h`, [['keep', n > 1 ? 'images' : 'image', n]]); grid.append(c)
    })
  })
  grid.append(el('span'))
  for (let h = 0; h < 24; h++) grid.append(el('span', {textContent: h % 6 ? '' : `${h} h`}))
  return el('div', {}, grid, el('div', {className: 'scaleKey'}, '0', el('i'), nf.format(max) + (max > 1 ? ' images' : ' image')),
    el('details', {}, el('summary', {textContent: 'Voir les chiffres'}), table(['Heure', ...DAYS.map(x => x.slice(0, 3))],
      Array.from({length: 24}, (_, h) => [`${h} h`, ...heat.map(r => nf.format(r[h]))]))))
}
function latestStrip(latest) {
  return el('div', {className: 'strip'}, ...latest.map((i, n) => el('button', {title: i.path, onclick: guard(async () => {
    $('camera').value = $('dCamera').value; $('folder').value = '*'
    await go('keep')
    const at = items.findIndex(x => x.id === i.id)
    if (at >= 0) show(at)
  })}, el('img', {src: `api/thumb/${i.id}?v=${i.taken}-${i.id}`, loading: 'lazy', alt: ''}), el('span', {textContent: (i.media === 'video' ? '▶ ' : '') + when(i)}))))
}
const tile = (name, label, value, note, extra) => el('div', {className: 'tile'}, el('div', {className: 'tileLabel'}, icon(name), label),
  el('div', {className: 'tileValue', textContent: value}), el('div', {className: 'tileNote', textContent: note}), ...(extra ? [extra] : []))
const hero = (value, text) => el('section', {className: 'panel hero'}, el('div', {}, el('div', {className: 'heroValue', textContent: value}), el('p', {textContent: text})), scene())

async function loadDashboard() {
  const mine = ++dashRequest, camera = $('dCamera').value
  $('dBody').style.opacity = .5
  let d
  try { d = await api('dashboard?' + new URLSearchParams({days: $('dDays').value, ...(camera && {camera})})) }
  finally { if (mine === dashRequest) $('dBody').style.opacity = '' }
  if (mine !== dashRequest) return
  $('tip').hidden = true
  const at = k => stats.tabs[k] || {count: 0, bytes: 0}
  let disk = []
  if (d.disk) {
    const fill = el('i'), used = d.disk.total - d.disk.free
    fill.style.width = used / d.disk.total * 100 + '%'
    disk = [tile('disk', 'Espace libre sur le partage', bytes(d.disk.free), `sur ${bytes(d.disk.total)}, occupé à ${percent(used, d.disk.total)}`, el('div', {className: 'meter'}, fill))]
  }
  $('now').replaceChildren(
    tile('leaf', 'Faux positifs à traiter', nf.format(at('false').count), bytes(at('false').bytes), button('Les parcourir', () => go('false'))),
    tile('eye', 'À vérifier', nf.format(at('review').count), bytes(at('review').bytes), button('Vérifier', () => go('review'))),
    tile('bin', 'Corbeille', bytes(at('trash').bytes), `${plural(at('trash').count)} à supprimer`, button('Ouvrir', () => go('trash'))), ...disk)

  const freed = sum(d.freed, 'freed'), erased = sum(d.freed, 'count'), unit = d.monthly ? 'Mois' : 'Jour'
  const freedCard = card('Espace libéré', el('div', {className: 'tileValue', textContent: bytes(freed)}),
    el('div', {className: 'tileNote', textContent: erased ? `${plural(erased)} ${erased > 1 ? 'supprimées' : 'supprimée'} définitivement` : "Aucune suppression définitive sur cette période. L'espace est libéré quand la corbeille est vidée."}),
    ...(freed ? [columns(d.freed, [['freed', 'libérés']], k => periodLabel(k), k => periodLabel(k, true), Math.ceil(d.freed.length / 7), true),
      el('details', {}, el('summary', {textContent: 'Voir les chiffres'}), table([unit, 'Images', 'Espace libéré'],
        d.freed.filter(r => r.count).reverse().map(r => [periodLabel(r.key, true), nf.format(r.count), bytes(r.freed)])))] : []))
  const totals = Object.fromEntries(SERIES.map(([k]) => [k, sum(d.periods, k)])), all = count(totals)
  if (!all) {
    $('dBody').replaceChildren(stats.scan.running ? hero('Analyse en cours', 'Les statistiques arrivent bientôt.') : hero('Aucune image', 'Rien sur cette période. Essayez une période plus longue.'), freedCard)
    return
  }
  $('dBody').replaceChildren(
    hero(percent(totals.false, all), `de faux positifs : ${nf.format(totals.false)} sur ${plural(all)}, soit ${bytes(sum(d.periods, 'false_bytes'))} inutiles.`),
    el('div', {className: 'two'}, card('Répartition des images', donut(totals, all)), card('Sujets détectés', subjectBars(d.subjects))),
    freedCard,
    card(d.monthly ? 'Images par mois' : 'Images par jour', legend(),
      columns(d.periods, SERIES, k => periodLabel(k), k => periodLabel(k, true), Math.ceil(d.periods.length / 7)),
      el('details', {}, el('summary', {textContent: 'Voir les chiffres'}), table([unit, ...SERIES.map(s => s[1])],
        d.periods.filter(count).reverse().map(r => [periodLabel(r.key, true), ...SERIES.map(([k]) => nf.format(r[k]))])))),
    el('div', {className: 'two'},
      card('Quand y a-t-il du passage ?', heatmap(d.heat)),
      card('Faux positifs selon l\'heure', columns(d.hours, [SERIES[0]], k => `${k} h`, k => `De ${k} h à ${k + 1} h`, 4),
        el('details', {}, el('summary', {textContent: 'Voir les chiffres'}), table(['Heure', 'Faux positifs'], d.hours.map(r => [`${r.key} h`, nf.format(r.false)]))))),
    ...(d.latest.length ? [card('Dernières images conservées', latestStrip(d.latest))] : []),
    card('Par caméra', legend(), table(['Caméra', 'Images', 'Répartition', 'Faux positifs'], d.cameras.map(c => {
      const bar = el('div', {className: 'share'})
      for (const [k] of SERIES) if (c[k]) { const s = el('i', {className: `s-${k}`}); s.style.flexGrow = c[k]; bar.append(s) }
      tip(bar, c.key, SERIES.map(([k, n]) => [k, n.toLowerCase(), c[k]]))
      return [c.key, nf.format(count(c)), bar, percent(c.false, count(c))]
    }))))
}

// ---------- version ----------
const link = (text, href, cls = '') => el('a', {textContent: text, href, target: '_blank', rel: 'noopener noreferrer', className: cls})
function showVersion(v) {
  $('version').replaceChildren(el('span', {textContent: `v${v.current}`}), ...(v.update ? [link(`Version ${v.latest} disponible`, `${v.repo}/blob/main/docs/INSTALL.fr.md#mettre-à-jour`, 'update')] : []))
  const status = v.update ? `Version ${v.latest} disponible.` : v.error ? 'Vérification des mises à jour impossible.' : v.latest ? 'À jour.' : ''
  $('sVersion').textContent = `Version installée : ${v.current}. ${status}`
  $('footer').replaceChildren(el('span', {textContent: `TriCam ${v.current}. ${status}`}),
    button('Vérifier les mises à jour', async () => {
      const r = await api('version/check', 'POST'); showVersion(r)
      toast(r.error ? `Vérification impossible : ${r.error}` : r.update ? `La version ${r.latest} est disponible.` : 'TriCam est à jour.')
    }), el('span', {className: 'grow'}), link('Code source', v.repo), link('Faire un don', DONATE, 'donate'))
}
async function loadVersion() {
  showVersion(await api('version'))
  setTimeout(() => loadVersion().catch(() => {}), 1800000)
}
$('dDays').onchange = $('dCamera').onchange = () => loadDashboard().catch(e => toast(e.message))
