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
const tile = (label, value, note, action) => el('div', {className: 'tile'}, el('div', {className: 'tileLabel', textContent: label}),
  el('div', {className: 'tileValue', textContent: value}), el('div', {className: 'tileNote', textContent: note}), ...(action ? [action] : []))

async function loadDashboard() {
  const mine = ++dashRequest, camera = $('dCamera').value
  $('dBody').style.opacity = .5
  let d
  try { d = await api('dashboard?' + new URLSearchParams({days: $('dDays').value, ...(camera && {camera})})) }
  finally { if (mine === dashRequest) $('dBody').style.opacity = '' }
  if (mine !== dashRequest) return
  const at = k => stats.tabs[k] || {count: 0, bytes: 0}
  $('now').replaceChildren(
    tile('Faux positifs à traiter', nf.format(at('false').count), bytes(at('false').bytes), button('Les parcourir', () => go('false'))),
    tile('À vérifier', nf.format(at('review').count), bytes(at('review').bytes), button('Vérifier', () => go('review'))),
    tile('Corbeille', bytes(at('trash').bytes), `${plural(at('trash').count)} à supprimer`, button('Ouvrir', () => go('trash'))),
    ...(d.disk ? [tile('Espace libre sur le partage', bytes(d.disk.free), `sur ${bytes(d.disk.total)}`)] : []))

  const freed = sum(d.freed, 'freed'), erased = sum(d.freed, 'count')
  const freedCard = card('Espace libéré', el('div', {className: 'tileValue', textContent: bytes(freed)}),
    el('div', {className: 'tileNote', textContent: erased ? `${plural(erased)} ${erased > 1 ? 'supprimées' : 'supprimée'} définitivement` : "Aucune suppression définitive sur cette période. L'espace est libéré quand la corbeille est vidée."}),
    ...(freed ? [columns(d.freed, [['freed', 'libérés']], k => periodLabel(k), k => periodLabel(k, true), Math.ceil(d.freed.length / 7), true),
      el('details', {}, el('summary', {textContent: 'Voir les chiffres'}), table([d.monthly ? 'Mois' : 'Jour', 'Images', 'Espace libéré'],
        d.freed.filter(r => r.count).reverse().map(r => [periodLabel(r.key, true), nf.format(r.count), bytes(r.freed)])))] : []))
  const all = sum(d.periods, 'false') + sum(d.periods, 'review') + sum(d.periods, 'keep')
  if (!all) {
    $('dBody').replaceChildren(freedCard, el('p', {className: 'empty', textContent: stats.scan.running ? 'Analyse en cours : les statistiques arrivent bientôt.' : 'Aucune image sur cette période. Essayez une période plus longue.'}))
    return
  }
  const falses = sum(d.periods, 'false'), last = d.periods.length
  $('dBody').replaceChildren(
    el('p', {className: 'headline'}, el('b', {textContent: `${percent(falses, all)} de faux positifs`}), ` : ${nf.format(falses)} sur ${plural(all)}, soit ${bytes(sum(d.periods, 'false_bytes'))} inutiles.`),
    freedCard,
    card(d.monthly ? 'Images par mois' : 'Images par jour', legend(),
      columns(d.periods, SERIES, k => periodLabel(k), k => periodLabel(k, true), Math.ceil(last / 7)),
      el('details', {}, el('summary', {textContent: 'Voir les chiffres'}), table([d.monthly ? 'Mois' : 'Jour', ...SERIES.map(s => s[1])],
        d.periods.filter(count).reverse().map(r => [periodLabel(r.key, true), ...SERIES.map(([k]) => nf.format(r[k]))])))),
    el('div', {className: 'two'},
      card('Faux positifs selon l\'heure', columns(d.hours, [SERIES[0]], k => `${k} h`, k => `De ${k} h à ${k + 1} h`, 4),
        el('details', {}, el('summary', {textContent: 'Voir les chiffres'}), table(['Heure', 'Faux positifs'], d.hours.map(r => [`${r.key} h`, nf.format(r.false)])))),
      card('Par caméra', legend(), table(['Caméra', 'Images', 'Répartition', 'Faux positifs'], d.cameras.map(c => {
        const bar = el('div', {className: 'share'})
        for (const [k] of SERIES) if (c[k]) { const s = el('i', {className: `s-${k}`}); s.style.flexGrow = c[k]; bar.append(s) }
        tip(bar, c.key, SERIES.map(([k, n]) => [k, n.toLowerCase(), c[k]]))
        return [c.key, nf.format(count(c)), bar, percent(c.false, count(c))]
      })))))
}

// ---------- version ----------
const link = (text, href, cls = '') => el('a', {textContent: text, href, target: '_blank', rel: 'noopener', className: cls})
function showVersion(v) {
  $('version').replaceChildren(el('span', {textContent: `v${v.current}`}), ...(v.update ? [link(`Version ${v.latest} disponible`, `${v.repo}#mettre-à-jour`, 'update')] : []))
  const status = v.update ? `Version ${v.latest} disponible.` : v.error ? 'Vérification des mises à jour impossible.' : v.latest ? 'À jour.' : ''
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
