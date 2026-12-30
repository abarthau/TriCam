'use strict'
// Frise des enregistrements. Les périodes sont des textes « 2026-01-05T08:00 », à l'heure de l'installation.
const FILES = [['done', T('Analysés')], ['trash', T('À la corbeille')], ['error', T('Illisibles')], ['wait', T('En attente')]]
const MAX_COLUMNS = 1000
let frise = null, friseRequest = 0, span = null, spanInfo = null, anchor = null, dragging = false, hours = null
const two = n => String(n).padStart(2, '0')
const dayKey = d => `${d.getUTCFullYear()}-${two(d.getUTCMonth() + 1)}-${two(d.getUTCDate())}`
// Calculs en UTC : seuls des noms de jour ou d'heure sont manipulés, sans changement d'heure.
const utc = key => Date.parse(key.length === 7 ? `${key}-01T00:00Z` : key.length === 10 ? `${key}T00:00Z` : `${key}:00Z`)
const STEP = {day: 864e5, hour: 36e5}
const keyAt = (ms, by) => by === 'day' ? dayKey(new Date(ms)) : `${dayKey(new Date(ms))}T${two(new Date(ms).getUTCHours())}`
function bounds(key) {
  if (key.length === 7) { const [y, m] = key.split('-'); return [`${key}-01T00:00`, `${key}-${two(new Date(Date.UTC(y, m, 0)).getUTCDate())}T23:59`] }
  return key.length === 10 ? [`${key}T00:00`, `${key}T23:59`] : [`${key}:00`, `${key}:59`]
}
const friseLabel = (key, long) => key.length === 13 ? (long ? `${periodLabel(key.slice(0, 10), true)}, ` : '') + hour(+key.slice(11)) : periodLabel(key, long)
const moment = t => `${t.slice(8, 10)}/${t.slice(5, 7)}/${t.slice(0, 4)} ${t.slice(11)}`

// Complète les jours ou les heures sans fichier. Un long vide devient une coupure.
function continuous({by, rows}) {
  if (by === 'month') return rows
  const out = [], none = key => ({key, done: 0, trash: 0, error: 0, wait: 0})
  for (const r of rows) {
    const last = out.at(-1)
    if (last) {
      let at = utc(last.key) + STEP[by]
      if (utc(r.key) - at > 45 * STEP[by]) out.push({...none(`${keyAt(at, by)}/${keyAt(utc(r.key) - STEP[by], by)}`), cut: true})
      else for (; at < utc(r.key); at += STEP[by]) out.push(none(keyAt(at, by)))
    }
    out.push(r)
  }
  return out
}
// Heures : la période choisie, sept jours au plus.
function hoursRange() {
  const end = span?.[1] ?? `${dayKey(new Date(Date.now()))}T23:59`, first = `${keyAt(utc(end.slice(0, 13)) - 6 * STEP.day, 'day')}T00:00`
  return {start: span && span[0] > first ? span[0] : span ? first : `${end.slice(0, 10)}T00:00`, end}
}
async function loadTimeline() {
  if (dragging) return
  const mine = ++friseRequest, by = $('fBy').value
  let d = await api('timeline?' + new URLSearchParams({by, ...(by === 'hour' && (hours ??= hoursRange()))})), rows = continuous(d)
  if (mine !== friseRequest || dragging) return
  if (rows.length > MAX_COLUMNS && by === 'day') { $('fBy').value = 'month'; return loadTimeline() }
  frise = {by, rows}
  drawFrise(); await showSpan()
}
function drawFrise() {
  const {by, rows} = frise, old = $('fChart').querySelector('.frise'), at = old && old.dataset.by === by ? old.scrollLeft : null
  const files = stats.files, wait = files.total - files.done
  $('fInfo').textContent = [files.total ? T('{part} des fichiers sont analysés : {a} sur {b}.', {part: progress(files.done, files.total), a: nf.format(files.done), b: nf.format(files.total)}) : '',
    files.listed ? T('Dossiers lus le {date}.', {date: new Date(files.listed * 1000).toLocaleString(LOCALE, {dateStyle: 'short', timeStyle: 'short'})}) : T('Les fichiers en attente apparaîtront après la prochaine lecture des dossiers.')].filter(Boolean).join(' ')
  if (!rows.length) return $('fChart').replaceChildren(el('p', {className: 'empty', textContent: by === 'hour' ? T('Aucun fichier sur cette période.') : T('Aucun fichier.')}))
  const shown = FILES.filter(([k]) => k !== 'error' || sum(rows, 'error'))
  const plot = columns(rows, shown, k => k.includes('/') ? '···' : friseLabel(k), k => k.includes('/') ? T('Aucun fichier du {a} au {b}', {a: friseLabel(k.split('/')[0], true), b: friseLabel(k.split('/')[1], true)}) : friseLabel(k, true), by === 'month' ? 1 : by === 'day' ? 7 : 6)
  plot.style.minWidth = rows.length * (by === 'month' ? 46 : 15) + 'px'
  const box = el('div', {className: 'frise'}, plot); box.dataset.by = by
  const slots = [...plot.querySelectorAll('.slot')]
  slots.forEach((s, i) => {
    const r = rows[i]; s.dataset.i = i; s.tabIndex = -1
    if (r.cut) return s.classList.add('cut')
    s.setAttribute('role', 'button')
    s.addEventListener('pointerdown', e => { if (!e.button && e.pointerType !== 'touch') pick(i, e.shiftKey, true) })
    s.addEventListener('pointerenter', () => { if (dragging) extend(i) })
    s.onclick = e => { if (e.pointerType === 'touch') pick(i) } // au doigt, glisser fait défiler
  })
  slots.at(-1).tabIndex = 0
  box.onkeydown = e => {
    const i = +e.target.dataset?.i, d = {ArrowLeft: -1, ArrowRight: 1}[e.key]
    if (Number.isNaN(i)) return
    if (d && slots[i + d]) { e.preventDefault(); slots[i].tabIndex = -1; slots[i + d].tabIndex = 0; slots[i + d].focus(); if (e.shiftKey) { anchor ??= i; extend(i + d); showSpanSoon() } }
    else if ((e.key === 'Enter' || e.key === ' ') && !rows[i].cut) { e.preventDefault(); pick(i, e.shiftKey) }
  }
  const focused = $('fChart').contains(document.activeElement) ? +document.activeElement.dataset.i : null
  $('fChart').replaceChildren(el('div', {className: 'legend'}, ...shown.map(([k, n]) => el('span', {}, el('i', {className: `s-${k}`}), n))), box,
    el('details', {}, el('summary', {textContent: T('Voir les chiffres')}), table([T('Période'), ...shown.map(s => s[1])],
      rows.filter(r => !r.cut && FILES.some(([k]) => r[k])).reverse().map(r => [friseLabel(r.key, true), ...shown.map(([k]) => nf.format(r[k]))]))))
  box.scrollLeft = at ?? box.scrollWidth
  if (focused !== null && slots[focused]) slots[focused].focus({preventScroll: true})
  paint()
}
function paint() {
  $('fChart').querySelectorAll('.slot').forEach((s, i) => {
    const r = frise.rows[i]; if (r.cut) return
    const [a, b] = bounds(r.key), on = !!span && a <= span[1] && b >= span[0]
    s.classList.toggle('on', on); s.setAttribute('aria-pressed', on)
  })
}
function extend(i) {
  const ends = [anchor, i].sort((a, b) => a - b).map(k => frise.rows[k].key.split('/'))
  span = [bounds(ends[0][0])[0], bounds(ends[1].at(-1))[1]]
  $('fFrom').value = span[0]; $('fTo').value = span[1]; paint()
}
// Clic : une colonne. Maj + clic ou glissement : une série.
function pick(i, more, drag) {
  if (!more || anchor === null || !frise.rows[anchor]) anchor = i
  extend(i)
  if (!drag) return showSpanSoon()
  dragging = true
  addEventListener('pointerup', () => { dragging = false; showSpanSoon() }, {once: true})
  addEventListener('pointercancel', () => { dragging = false }, {once: true})
}
let spanTimer
const showSpanSoon = () => { clearTimeout(spanTimer); spanTimer = setTimeout(guard(showSpan), 150) }
async function showSpan() {
  $('fClear').hidden = !span
  if (!span) return $('fDetail').replaceChildren(el('p', {className: 'help', textContent: T('Cliquez sur une colonne, ou glissez sur plusieurs, pour voir le détail et réanalyser la période.')}))
  const wanted = span, i = await api('period?' + new URLSearchParams({start: span[0], end: span[1]}))
  if (wanted !== span) return
  spanInfo = i
  const again = Math.max(0, i.total - i.own), line = (k, n, name) => el('span', {}, el('i', {className: `s-${k}`}), `${name} `, el('b', {textContent: nf.format(n)}))
  const ask_ = everything => scanSpan(everything, everything ? again : i.wait)
  $('fDetail').replaceChildren(
    el('h2', {textContent: T('Du {a} au {b}', {a: moment(span[0]), b: moment(span[1])})}),
    el('p', {textContent: i.total ? T('{part} analysés : {a} sur {b}', {part: progress(i.done, i.total), a: nf.format(i.done), b: P(i.total, '{n} fichier', '{n} fichiers')}) : T('Aucun fichier à analyser sur cette période.')}),
    el('div', {className: 'legend'}, ...[...SERIES, ['error', T('Illisibles')], ['trash', T('À la corbeille')], ['wait', T('En attente')]].filter(([k]) => i[k]).map(([k, n]) => line(k, i[k], n))),
    el('div', {className: 'buttons'},
      ...(i.wait ? [button(T('Analyser ce qui attend ({n})', {n: nf.format(i.wait)}), () => ask_(false), 'primary', 'play', T('Passe devant les autres fichiers'))] : []),
      ...(again ? [button(T('Réanalyser la période ({n})', {n: nf.format(again)}), () => ask_(true), '', 'refresh', T('Relit tous les fichiers de la période, avec les réglages actuels'))] : []),
      ...($('fBy').value !== 'hour' && i.total + i.trash ? [button(T('Voir par heure'), () => { $('fBy').value = 'hour'; hours = anchor = null; return loadTimeline() }, '', 'zoom', T('Détail heure par heure, sur sept jours au plus'))] : [])))
}
async function scanSpan(everything, n) {
  const [start, end] = span
  if (everything && !await ask(T('Réanalyser {n} ?', {n: P(n, '{n} fichier', '{n} fichiers')}), T('Ils passent devant les autres, même hors des plages horaires. Les images que vous avez classées et celles de la corbeille ne changent pas.'), T('Réanalyser'), false, 'refresh')) return
  const r = await api('period/scan', 'POST', {start, end, everything})
  toast(P(r.count, "{n} fichier va être analysé.", '{n} fichiers vont être analysés.'))
  await refresh(); await loadTimeline()
}
$('fBy').onchange = guard(() => { hours = anchor = null; return loadTimeline() })
$('fFrom').onchange = $('fTo').onchange = guard(async () => {
  const a = $('fFrom').value, b = $('fTo').value
  if (!a || !b) return
  if (a > b) return toast(T('La fin est avant le début.'))
  span = [a, b]; anchor = hours = null
  if ($('fBy').value === 'hour') await loadTimeline(); else { paint(); await showSpan() }
})
$('fClear').onclick = guard(async () => { span = anchor = hours = null; $('fFrom').value = $('fTo').value = ''; if ($('fBy').value === 'hour') $('fBy').value = 'day'; await loadTimeline() })
