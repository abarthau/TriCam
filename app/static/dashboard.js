'use strict'
// Tableau de bord, version et liens. Utilise ui.js, et app.js chargé juste après.
const DONATE = 'https://paypal.me/ThankYouCaVino'
const SERIES = [['false', T('Faux positifs')], ['review', T('À vérifier')], ['keep', T('À conserver')]]
const sum = (rows, k) => rows.reduce((a, r) => a + r[k], 0)
const count = r => r.false + r.review + r.keep
const percent = (a, b) => pct(b ? Math.round(a / b * 100) : 0)
const MONTHS = Array.from({length: 12}, (_, m) => new Date(2026, m, 1).toLocaleDateString(LOCALE, {month: 'short'}))
let dashRequest = 0

function periodLabel(key, long) {
  const [y, m, d] = key.split('-')
  if (!d) return `${MONTHS[m - 1]} ${long ? y : y.slice(2)}`
  return long ? new Date(+y, m - 1, +d).toLocaleDateString(LOCALE, {weekday: 'long', day: 'numeric', month: 'long', year: 'numeric'}) : `${d}/${m}`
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
  const show = () => placeTip(target, el('div', {className: 'tipTitle', textContent: title}), ...rows.map(([k, name, n]) =>
    el('div', {className: 'tipRow'}, el('i', {className: `s-${k}`}), el('b', {textContent: format(n)}), ` ${name}`)))
  target.tabIndex = 0; target.setAttribute('role', 'img')
  target.setAttribute('aria-label', `${title} : ${rows.map(r => `${format(r[2])} ${r[1]}`).join(', ')}`)
  target.onpointerenter = target.onfocus = show
  target.onpointerleave = target.onblur = hideTip
}

// asBytes : vrai pour des octets, ou une fonction pour une autre unité ; un débit se gradue comme des octets.
function columns(rows, series, short, long, every, asBytes) {
  const top = Math.max(...rows.map(r => sum(series.map(([k]) => ({n: r[k]})), 'n')), 1)
  const format = asBytes === true ? bytes : asBytes || (v => nf.format(v)), step = (asBytes && asBytes !== pct ? byteStep : niceStep)(top), max = Math.ceil(top / step) * step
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
  const s = svg(`${arcs}<text x="90" y="92"></text><text x="90" y="112">${T('images')}</text>`, '0 0 180 180', '')
  s.querySelector('text').textContent = nf.format(all)
  shown.forEach(([k, n], i) => tip(s.querySelectorAll('.arc')[i], n, [[k, `${T('images')}, ${percent(values[k], all)}`, values[k]]]))
  s.removeAttribute('aria-hidden')
  return el('div', {className: 'donut'}, s, el('ul', {className: 'keys'}, ...SERIES.map(([k, n]) =>
    el('li', {}, el('i', {className: `s-${k}`}), n, el('b', {textContent: percent(values[k], all)})))))
}
const SUBJECTS = {person: T('Personnes'), vehicle: T('Véhicules'), animal: T('Animaux')}
function subjectBars(subjects) {
  const max = Math.max(1, ...Object.values(subjects))
  return el('div', {}, ...Object.entries(subjects).map(([k, n]) => {
    const bar = el('i'); bar.style.width = n / max * 100 + '%'
    return el('div', {className: 'subject'}, icon(k), SUBJECTS[k], el('div', {className: 'track'}, bar), el('b', {textContent: nf.format(n)}))
  }), el('p', {className: 'help', textContent: T('Une image qui montre plusieurs sujets compte dans chacun.')}))
}
const DAYS = Array.from({length: 7}, (_, d) => new Date(2026, 5, 1 + d).toLocaleDateString(LOCALE, {weekday: 'long'})) // le 1er juin 2026 est un lundi
function heatmap(heat) {
  const max = Math.max(1, ...heat.flat()), grid = el('div', {className: 'heat'})
  heat.forEach((row, d) => {
    grid.append(el('span', {textContent: DAYS[d].slice(0, 3)}))
    row.forEach((n, h) => {
      const c = el('div', {className: 'cell'}); c.style.setProperty('--v', n ? 20 + 80 * n / max + '%' : '0%')
      tip(c, T('{day}, de {a} à {b}', {day: DAYS[d], a: hour(h), b: hour(h + 1)}), [['keep', n > 1 || !n && LANG === 'en' ? T('images') : T('image'), n]]); grid.append(c)
    })
  })
  grid.append(el('span'))
  for (let h = 0; h < 24; h++) grid.append(el('span', {textContent: h % 6 ? '' : hour(h)}))
  return el('div', {}, grid, el('div', {className: 'scaleKey'}, '0', el('i'), plural(max)),
    el('details', {}, el('summary', {textContent: T('Voir les chiffres')}), table([T('Heure'), ...DAYS.map(x => x.slice(0, 3))],
      Array.from({length: 24}, (_, h) => [hour(h), ...heat.map(r => nf.format(r[h]))]))))
}
function latestStrip(latest) {
  return el('div', {className: 'strip'}, ...latest.map((i, n) => tipped(el('button', {onclick: guard(async () => {
    $('camera').value = $('dCamera').value; $('folder').value = '*'
    await go('keep')
    const at = items.findIndex(x => x.id === i.id)
    if (at >= 0) show(at)
  })}, el('img', {src: `api/thumb/${i.id}?v=${i.taken}-${i.id}`, loading: 'lazy', alt: ''}), el('span', {textContent: (i.media === 'video' ? '▶ ' : '') + when(i)})), i.path)))
}
const tile = (name, label, value, note, tip, extra) => tipped(el('div', {className: 'tile'}, el('div', {className: 'tileLabel'}, icon(name), label),
  el('div', {className: 'tileValue', textContent: value}), el('div', {className: 'tileNote', textContent: note}), ...(extra ? [extra] : [])), tip)
const hero = (value, text) => el('section', {className: 'panel hero'}, el('div', {}, el('div', {className: 'heroValue', textContent: value}), el('p', {textContent: text})), scene())

// ---------- disposition ----------
// Blocs dans l'ordre d'origine : identifiant, nom, pleine largeur. Les premiers sont les chiffres du haut.
const TILES = [['progress', T("Avancement de l'analyse")], ['todo', T('Faux positifs à traiter')], ['review', T('À vérifier')], ['keep', T('À conserver')], ['archive', T('Archives')], ['trash', T('Corbeille')], ['disk', T('Espace libre sur le partage')]]
const BLOCKS = [['hero', T('Part de faux positifs'), true], ['split', T('Répartition des images')], ['subjects', T('Sujets détectés')], ['freed', T('Espace libéré'), true], ['periods', T('Images par jour ou par mois'), true],
  ['heat', T('Quand y a-t-il du passage ?')], ['hours', T("Faux positifs selon l'heure")], ['latest', T('Dernières images conservées'), true], ['cameras', T('Par caméra'), true]]
const BLOCK_NAMES = Object.fromEntries([...TILES, ...BLOCKS])
let dash = null, editing = null
// Ordre enregistré ; un bloc inconnu est oublié, un bloc nouveau prend place après celui qui le précède à l'origine.
function arrange(saved) {
  const all = [...TILES, ...BLOCKS], out = saved.filter(b => BLOCK_NAMES[b.id]).map(b => ({...b}))
  all.forEach(([id, , wide], i) => {
    if (!out.some(b => b.id === id)) out.splice(i ? out.findIndex(b => b.id === all[i - 1][0]) + 1 : 0, 0, {id, on: true, wide: !!wide})
  })
  return out
}
const isTile = id => TILES.some(t => t[0] === id)

function progressTile() {
  const f = stats.files, fill = el('i'); fill.style.width = (f.total ? f.done / f.total * 100 : 100) + '%'
  const t = tile('chip', T("Avancement de l'analyse"), f.total ? progress(f.done, f.total) : '–', f.listed ? T('{a} sur {b}', {a: nf.format(f.done), b: P(f.total, '{n} fichier', '{n} fichiers')}) : T('Total connu après la prochaine lecture des dossiers'),
    T('Part des fichiers du partage déjà analysés, hors corbeille'), el('div', {}, el('div', {className: 'meter'}, fill), button(T('Voir la frise'), () => go('timeline'), '', 'right')))
  t.id = 'progressTile'
  return t
}
function updateProgress() {
  const old = $('progressTile')
  if (!old || old.contains(document.activeElement) || editing) return
  const signature = JSON.stringify([stats.files.done, stats.files.total])
  if (old.dataset.n !== signature) { const t = progressTile(); t.dataset.n = signature; old.replaceWith(t) }
}
async function loadDashboard() {
  if (editing) return
  const mine = ++dashRequest, camera = $('dCamera').value
  $('dBody').style.opacity = .5
  let d
  try { d = await api('dashboard?' + new URLSearchParams({days: $('dDays').value, ...(camera && {camera})})) }
  finally { if (mine === dashRequest) $('dBody').style.opacity = '' }
  if (mine !== dashRequest || editing) return
  dash = d; drawDashboard()
}
function drawDashboard() {
  hideTip()
  const layout = editing || arrange(dash.layout), content = {...tileContent(dash), ...blockContent(dash)}
  const wrap = b => {
    const node = el('div', {className: `block${!isTile(b.id) && (b.wide || alone.has(b.id)) ? ' wide' : ''}`}, ...(content[b.id] ? [content[b.id]] : editing ? [card(BLOCK_NAMES[b.id], el('p', {className: 'help', textContent: T('Rien à afficher sur cette période.')}))] : []))
    return editing ? editable(node, b) : node
  }
  const visible = b => editing || b.on && content[b.id]
  // Un bloc étroit resté seul sur sa ligne prend toute la largeur.
  const shown = layout.filter(b => !isTile(b.id) && visible(b)), alone = new Set()
  for (let i = 0; i < shown.length; i++) if (!shown[i].wide) { if (shown[i + 1] && !shown[i + 1].wide) i++; else alone.add(shown[i].id) }
  $('now').replaceChildren(...layout.filter(b => isTile(b.id) && visible(b)).map(wrap))
  $('dBody').replaceChildren(...shown.map(wrap))
  if (!editing && !layout.some(b => b.on)) $('dBody').append(el('p', {className: 'empty', textContent: T('Tous les blocs sont masqués. « Personnaliser » permet de les afficher de nouveau.')}))
  $('dHelp').hidden = !editing; $('dDays').disabled = $('dCamera').disabled = !!editing
  $('dEdit').replaceChildren(...(editing ? [
    button(T("Disposition d'origine"), () => { editing = arrange([]); drawDashboard() }, '', 'undo', T("Tout afficher, dans l'ordre de départ")),
    button(T('Annuler'), () => { editing = null; drawDashboard() }, '', 'cross'),
    button(T('Enregistrer'), async () => { dash.layout = await api('dashboard', 'PUT', editing); editing = null; drawDashboard(); toast(T('Disposition enregistrée.')) }, 'primary', 'check')]
    : [button(T('Personnaliser'), () => { editing = arrange(dash.layout); drawDashboard() }, '', 'gear', T('Choisir les blocs affichés, leur ordre et leur largeur'))]))
}
let moved = null
function editable(node, b) {
  const name = BLOCK_NAMES[b.id], peers = () => editing.filter(o => isTile(o.id) === isTile(b.id))
  // Échange avec le voisin de la même zone, ou insertion à la place du bloc visé.
  const put = (id, target) => {
    const list = peers(), to = list.findIndex(o => o.id === target), from = list.findIndex(o => o.id === id)
    if (from < 0 || to < 0 || from === to) return
    list.splice(to, 0, ...list.splice(from, 1))
    editing = isTile(b.id) ? [...list, ...editing.filter(o => !isTile(o.id))] : [...editing.filter(o => isTile(o.id)), ...list]
  }
  const again = key => { drawDashboard(); const k = document.querySelector(`[data-block="${b.id}"] [data-do="${key}"]`); (k?.disabled ? k.parentElement.querySelector('button:not(:disabled)') : k)?.focus() }
  const tool = (key, symbol, text, act, off) => {
    const t = button('', () => { act(); again(key) }, '', symbol, text); t.dataset.do = key; t.disabled = !!off
    t.setAttribute('aria-label', `${text} : ${name}`); return t
  }
  const list = peers(), at = list.findIndex(o => o.id === b.id)
  const bar = el('div', {className: 'tools'}, el('b', {textContent: name}),
    tool('back', 'left', T('Avancer'), () => put(b.id, list[at - 1].id), !at), tool('next', 'right', T('Reculer'), () => put(b.id, list[at + 1].id), at === list.length - 1),
    ...(isTile(b.id) ? [] : [tool('wide', 'wide', b.wide ? T('Réduire à la moitié de la largeur') : T('Étendre à toute la largeur'), () => { b.wide = !b.wide })]),
    tool('on', b.on ? 'eye' : 'hide', b.on ? T('Masquer') : T('Afficher'), () => { b.on = !b.on }))
  node.firstChild.inert = true
  node.classList.add('editing'); node.classList.toggle('off', !b.on); node.dataset.block = b.id; node.draggable = true
  node.prepend(bar)
  node.ondragstart = e => { moved = b.id; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', b.id) }
  node.ondragover = e => { if (moved && moved !== b.id && isTile(moved) === isTile(b.id)) { e.preventDefault(); node.classList.add('over') } }
  node.ondragleave = () => node.classList.remove('over')
  node.ondrop = e => { e.preventDefault(); put(moved, b.id); moved = null; drawDashboard() }
  node.ondragend = () => { moved = null }
  return node
}

function tileContent(d) {
  const at = k => stats.tabs[k] || {count: 0, bytes: 0}, out = {progress: progressTile()}
  if (d.disk) {
    const fill = el('i'), used = d.disk.total - d.disk.free
    fill.style.width = used / d.disk.total * 100 + '%'
    out.disk = tile('disk', T('Espace libre sur le partage'), bytes(d.disk.free), T('sur {total}, occupé à {part}', {total: bytes(d.disk.total), part: percent(used, d.disk.total)}), T('Place restante sur le disque qui contient les images'), el('div', {className: 'meter'}, fill))
  }
  out.todo = tile('leaf', T('Faux positifs à traiter'), nf.format(at('false').count), bytes(at('false').bytes), T('Images sans sujet, pas encore mises à la corbeille'), button(T('Les parcourir'), () => go('false'), '', 'right'))
  out.review = tile('eye', T('À vérifier'), nf.format(at('review').count), bytes(at('review').bytes), T('Images dont TriCam doute : à vous de décider'), button(T('Vérifier'), () => go('review'), '', 'right'))
  out.keep = tile('check', T('À conserver'), bytes(at('keep').bytes), plural(at('keep').count), T('Place occupée par les images à conserver, hors archives et corbeille'), button(T('Les parcourir'), () => go('keep'), '', 'right'))
  out.archive = tile('archive', T('Archives'), bytes(at('archive').bytes), plural(at('archive').count), T('Place occupée par les images que vous avez archivées'), button(T('Les parcourir'), () => go('archive'), '', 'right'))
  out.trash = tile('bin', T('Corbeille'), bytes(at('trash').bytes), T('{n} à supprimer', {n: plural(at('trash').count)}), T('Espace libéré si vous videz la corbeille'), button(T('Ouvrir'), () => go('trash'), '', 'right'))
  return out
}
function blockContent(d) {
  const figures = (head, rows) => el('details', {}, el('summary', {textContent: T('Voir les chiffres')}), table(head, rows))
  const freed = sum(d.freed, 'freed'), erased = sum(d.freed, 'count'), unit = d.monthly ? T('Mois') : T('Jour')
  const freedCard = card(T('Espace libéré'), el('div', {className: 'tileValue', textContent: bytes(freed)}),
    el('div', {className: 'tileNote', textContent: erased ? P(erased, '{n} image supprimée définitivement', '{n} images supprimées définitivement') : T("Aucune suppression définitive sur cette période. L'espace est libéré quand la corbeille est vidée.")}),
    ...(freed ? [columns(d.freed, [['freed', T('libérés')]], k => periodLabel(k), k => periodLabel(k, true), Math.ceil(d.freed.length / 7), true),
      figures([unit, T('Images'), T('Espace libéré')], d.freed.filter(r => r.count).reverse().map(r => [periodLabel(r.key, true), nf.format(r.count), bytes(r.freed)]))] : []))
  const totals = Object.fromEntries(SERIES.map(([k]) => [k, sum(d.periods, k)])), all = count(totals)
  if (!all) return {freed: freedCard, hero: stats.scan.running ? hero(T('Analyse en cours'), T('Les statistiques arrivent bientôt.')) : hero(T('Aucune image'), T('Rien sur cette période. Essayez une période plus longue.'))}
  return {
    freed: freedCard,
    hero: hero(percent(totals.false, all), T('de faux positifs : {n} sur {all}, soit {size} inutiles.', {n: nf.format(totals.false), all: plural(all), size: bytes(sum(d.periods, 'false_bytes'))})),
    split: card(T('Répartition des images'), donut(totals, all)),
    subjects: card(T('Sujets détectés'), subjectBars(d.subjects)),
    periods: card(d.monthly ? T('Images par mois') : T('Images par jour'), legend(),
      columns(d.periods, SERIES, k => periodLabel(k), k => periodLabel(k, true), Math.ceil(d.periods.length / 7)),
      figures([unit, ...SERIES.map(s => s[1])], d.periods.filter(count).reverse().map(r => [periodLabel(r.key, true), ...SERIES.map(([k]) => nf.format(r[k]))]))),
    heat: card(T('Quand y a-t-il du passage ?'), heatmap(d.heat)),
    hours: card(T("Faux positifs selon l'heure"), columns(d.hours, [SERIES[0]], hour, k => T('De {a} à {b}', {a: hour(k), b: hour(k + 1)}), 4),
      figures([T('Heure'), T('Faux positifs')], d.hours.map(r => [hour(r.key), nf.format(r.false)]))),
    ...(d.latest.length && {latest: card(T('Dernières images conservées'), latestStrip(d.latest))}),
    cameras: card(T('Par caméra'), legend(), table([T('Caméra'), T('Images'), T('Répartition'), T('Faux positifs')], d.cameras.map(c => {
      const bar = el('div', {className: 'share'})
      for (const [k] of SERIES) if (c[k]) { const s = el('i', {className: `s-${k}`}); s.style.flexGrow = c[k]; bar.append(s) }
      tip(bar, c.key, SERIES.map(([k, n]) => [k, n.toLowerCase(), c[k]]))
      return [c.key, nf.format(count(c)), bar, percent(c.false, count(c))]
    }))),
  }
}

// ---------- version ----------
const link = (text, href, cls = '', symbol) => face(el('a', {href, target: '_blank', rel: 'noopener noreferrer', className: cls}), symbol, text)
function showVersion(v) {
  $('version').replaceChildren(el('span', {textContent: `v${v.current}`}), ...(v.update ? [tipped(link(T('Version {v} disponible', {v: v.latest}), v.repo + T('/blob/main/docs/INSTALL.fr.md#mettre-à-jour'), 'update'), T('Ouvrir la marche à suivre pour mettre à jour'))] : []))
  const status = v.update ? T('Version {v} disponible.', {v: v.latest}) : v.error ? T('Vérification des mises à jour impossible.') : v.latest ? T('À jour.') : ''
  $('sVersion').textContent = `${T('Version installée : {v}.', {v: v.current})} ${status}`
  $('footer').replaceChildren(el('span', {textContent: `TriCam ${v.current}. ${status}`}),
    ...!isAdmin() ? [] : [button(T('Vérifier les mises à jour'), async () => {
      const r = await api('version/check', 'POST'); showVersion(r)
      toast(r.error ? T('Vérification impossible : {reason}', {reason: S(r.error)}) : r.update ? T('La version {v} est disponible.', {v: r.latest}) : T('TriCam est à jour.'))
    }, '', 'refresh', T('Comparer avec la dernière version publiée sur GitHub'))], el('span', {className: 'grow'}), tipped(link(T('Code source'), v.repo, '', 'code'), T('Voir le projet, sa documentation et signaler un problème sur GitHub')), tipped(link(T('Faire un don'), DONATE, 'donate', 'heart'), T('Soutenir le projet avec PayPal')))
}
async function loadVersion() {
  showVersion(await api('version'))
  setTimeout(() => loadVersion().catch(() => {}), 1800000)
}
$('dDays').onchange = $('dCamera').onchange = () => loadDashboard().catch(e => toast(e.message))
