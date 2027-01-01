'use strict'
// Base commune : traduction, symboles et infobulles. Chargé avant les autres scripts de la page.
const $ = id => document.getElementById(id)

// ---------- traduction ----------
// Les textes du code sont en français ; en.js donne leur équivalent anglais. LANG vient de theme.js.
const LOCALE = LANG === 'en' ? 'en-GB' : 'fr-FR'
const nf = new Intl.NumberFormat(LOCALE)
const fill = (text, values) => text.replace(/\{(\w+)\}/g, (m, k) => values[k] ?? m)
const T = (text, values = {}) => fill(LANG === 'en' ? EN[text] ?? text : text, values)
// Singulier ou pluriel : 0 est singulier en français, pluriel en anglais.
const P = (n, one, many) => T((LANG === 'en' ? n === 1 : n < 2) ? one : many, {n: nf.format(n)})
const pct = n => LANG === 'en' ? `${n}%` : `${n} %`
const hour = h => LANG === 'en' ? `${h}:00` : `${h} h`

// Messages du serveur, en français. Dans EN_SERVER, {=x} est une donnée (nom, chemin) à garder telle quelle.
const serverRules = LANG === 'en' ? Object.entries(EN_SERVER).map(([from, to]) => {
  const names = [...from.matchAll(/\{(=?)(\w+)\}/g)].map(m => [m[2], !!m[1]])
  const source = from.split(/\{=?\w+\}/).map(s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('(.+?)')
  return {pattern: new RegExp(`^${source}$`, 's'), names, to}
}) : []
function S(text) {
  if (LANG !== 'en' || !text) return text
  if (Object.hasOwn(EN_SERVER, text)) return EN_SERVER[text]
  if (text.includes(' ; ')) return text.split(' ; ').map(S).join('; ')
  for (const {pattern, names, to} of serverRules) {
    const m = names.length && text.match(pattern)
    if (m) return fill(to, Object.fromEntries(names.map(([k, raw], i) => [k, raw ? m[i + 1] : S(m[i + 1])])))
  }
  for (const [cut, glue] of [[/\. (?=.)/, '. '], [/ : /, ': '], [/, /, ', ']]) {
    const at = text.search(cut)
    // Avant « : » se trouve une donnée : caméra ou chemin.
    if (at > 0) return (glue === ': ' ? text.slice(0, at) : S(text.slice(0, at))) + glue + S(text.slice(at + text.slice(at).match(cut)[0].length))
  }
  return text
}

// ---------- symboles ----------
const ICONS = {
  leaf: '<path d="M5 19C4 10 10 4 20 4c0 10-6 16-15 15zM5 19l8-8"/>',
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  bin: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5"/>',
  disk: '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M3 14h18M7 17h4"/><circle cx="17" cy="17" r=".6"/>',
  person: '<circle cx="12" cy="6" r="3.2"/><path d="M5 21v-3a7 7 0 0 1 14 0v3"/>',
  vehicle: '<path d="M3 16v-4l2.5-1L8 6h8l2.5 5 2.5 1v4zM5.500 11h13"/><circle cx="7.500" cy="16.500" r="2"/><circle cx="16.500" cy="16.500" r="2"/>',
  animal: '<circle cx="5.500" cy="11" r="1.800"/><circle cx="9.500" cy="6.500" r="1.800"/><circle cx="14.500" cy="6.500" r="1.800"/><circle cx="18.500" cy="11" r="1.800"/><path d="M12 11.500c-3 0-5.500 3.500-5.500 5.500s2.500 2.500 5.500 1.500c3 1 5.500.5 5.500-1.500s-2.500-5.500-5.500-5.500z"/>',
  chart: '<path d="M4 20V4M4 20h16M8.500 16v-4M13 16V7M17.500 16v-6"/>',
  check: '<path d="M4 12.500 9.500 18 20 6.500"/>',
  star: '<path d="M12 3.500l2.600 5.500 6 .8-4.400 4.200 1.100 6L12 17.100 6.700 20l1.100-6L3.400 9.800l6-.8z"/>',
  archive: '<path d="M3 5h18v4H3zM5 9v10h14V9M10 13h4"/>',
  cross: '<path d="M6 6l12 12M18 6 6 18"/>',
  book: '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
  warning: '<path d="M12 4 2.500 20h19zM12 10v4.500M12 17.300v.1"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.500 2"/>',
  play: '<path d="M7 4.500v15l12-7.500z"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="1.500"/>',
  gear: '<path d="M4 7h9M19 7h1M4 17h1M11 17h9"/><circle cx="16" cy="7" r="2.700"/><circle cx="8" cy="17" r="2.700"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 4 6 4 9s-1 6-4 9c-3-3-4-6-4-9s1-6 4-9z"/>',
  camera: '<path d="M3 8h13v9H3zM16 11l5-3v9l-5-3"/>',
  folder: '<path d="M3 6h6l2 2.500h10V19H3z"/>',
  photo: '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="8.500" cy="10" r="1.500"/><path d="M4 18l5.500-5 3.500 3 3-2.500 4.500 4"/>',
  filter: '<path d="M3 5h18l-7 8.500V20l-4-2v-4.500z"/>',
  calendar: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M8.500 3v4M15.500 3v4"/>',
  undo: '<path d="M8 4 4 8l4 4M4 8h10a5.500 5.500 0 0 1 0 11H8"/>',
  zoom: '<path d="M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5"/>',
  left: '<path d="M20 12H4M10 6l-6 6 6 6"/>',
  right: '<path d="M4 12h16M14 6l6 6-6 6"/>',
  down: '<path d="M12 4v16M6 14l6 6 6-6"/>',
  chevron: '<path d="M6 9l6 6 6-6"/>',
  up: '<path d="M12 20V4M6 10l6-6 6 6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  bell: '<path d="M6 16.500V11a6 6 0 0 1 12 0v5.500l1.500 1.500h-15zM10 21h4"/>',
  palette: '<path d="M12 3a9 9 0 1 0 0 18c2 0 2-1.500 1.500-2.500-.7-1.500.3-2.500 1.500-2.500h2.500c2 0 3.500-1.500 3.500-4 0-5-4-9-9-9z"/><path d="M7.500 12h.01M10 7.500h.01M15 7.500h.01"/>',
  chip: '<rect x="7" y="7" width="10" height="10" rx="1.500"/><path d="M10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4"/>',
  refresh: '<path d="M20 12a8 8 0 1 1-2.500-5.800M20 3v5h-5"/>',
  code: '<path d="M8 6l-6 6 6 6M16 6l6 6-6 6"/>',
  heart: '<path d="M12 20S3.500 15 3.500 9A4.500 4.500 0 0 1 12 7a4.500 4.500 0 0 1 8.500 2c0 6-8.500 11-8.500 11z"/>',
  timeline: '<path d="M3 20h18M5 16.500v-4M9 16.500v-9M13 16.500v-6M17 16.500V5M21 16.500v-3"/>',
  hide: '<path d="M4 4l16 16M9.500 5.500A9.500 9.500 0 0 1 12 5c6 0 10 7 10 7a17 17 0 0 1-3 3.800M6 7.500A16 16 0 0 0 2 12s4 7 10 7c1.500 0 2.800-.4 4-1"/>',
  wide: '<path d="M3 12h18M7 8l-4 4 4 4M17 8l4 4-4 4"/>',
  stack: '<rect x="3.500" y="8" width="13" height="12" rx="2"/><path d="M7.500 8V6a2 2 0 0 1 2-2H18.500a2 2 0 0 1 2 2v8.500a2 2 0 0 1-2 2h-2"/>',
  mask: '<rect x="3.500" y="3.500" width="17" height="17" rx="2" stroke-dasharray="3.500 3"/><path d="M8 16l8-8"/>',
  crop: '<path d="M7 2v15h15M2 7h15v15"/>',
  mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3.500 7l8.500 6 8.500-6"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.500 9.500a2.500 2.500 0 1 1 3.500 2.300c-.7.300-1 .8-1 1.700M12 16.800v.1"/>',
  wand: '<path d="M4 20 15 9M13 7l4 4M18 3v4M16 5h4M7 4v3M5.500 5.500h3M19 14v3M17.500 15.500h3"/>',
  turnLeft: '<path d="M4 4v5h5M4.500 9a8 8 0 1 1-.5 5"/>',
  turnRight: '<path d="M20 4v5h-5M19.500 9a8 8 0 1 0 .5 5"/>',
  send: '<path d="M3 11.500 21 4l-6.500 17-3.500-7zM11 14l10-10"/>',
}
// Uniquement pour le balisage constant de ces fichiers, jamais pour des données.
function svg(markup, viewBox, cls) {
  const t = document.createElement('template')
  t.innerHTML = `<svg viewBox="${viewBox}" class="${cls}" aria-hidden="true">${markup}</svg>`
  return t.content.firstChild
}
const icon = name => svg(ICONS[name], '0 0 24 24', 'icon')

// ---------- infobulles ----------
function tipped(node, text) {
  if (text) { node.dataset.tip = text; node.setAttribute('aria-description', text) }
  return node
}
let tipFor = null, tipWanted = null, tipTimer
function placeTip(target, ...content) {
  const t = $('tip')
  t.replaceChildren(...content); t.hidden = false; tipFor = target
  // Une « popover » rouverte passe devant les fenêtres de dialogue.
  if (t.showPopover) { if (t.matches(':popover-open')) t.hidePopover(); t.showPopover() }
  const r = target.getBoundingClientRect(), w = t.offsetWidth, h = t.offsetHeight
  t.style.left = Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2)) + 'px'
  t.style.top = Math.max(8, r.top - h - 6 > 0 ? r.top - h - 6 : Math.min(innerHeight - h - 8, r.bottom + 6)) + 'px'
}
function hideTip() {
  const t = $('tip'); clearTimeout(tipTimer); tipFor = null
  if (t.showPopover && t.matches(':popover-open')) t.hidePopover()
  t.hidden = true
}
function wantTip(node, delay) {
  if (node === tipWanted) return
  hideTip(); tipWanted = node
  if (node) tipTimer = setTimeout(() => { if (node.isConnected && node.dataset.tip) placeTip(node, node.dataset.tip) }, delay)
}
document.addEventListener('pointerover', e => {
  if (e.pointerType === 'touch') return
  const node = e.target.closest('[data-tip]')
  if (!node && tipFor && !tipFor.dataset.tip && tipFor.contains(e.target)) return // infobulle d'un graphique
  wantTip(node, 450)
})
document.addEventListener('focusin', e => {
  if (e.target.matches(':focus-visible') && !e.target.matches('input:not([type=checkbox],[type=radio])')) wantTip(e.target.closest('[data-tip]'), 450)
})
document.addEventListener('focusout', () => wantTip(null))
document.addEventListener('pointerleave', () => wantTip(null))
document.addEventListener('pointerdown', hideTip)
document.addEventListener('keydown', hideTip)
document.addEventListener('scroll', hideTip, true)
setInterval(() => { if (tipFor && !tipFor.isConnected) hideTip() }, 300)

// ---------- page ----------
// Met en place la langue, les symboles et les infobulles écrits dans index.html.
document.documentElement.lang = LANG
if (LANG === 'en') {
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  while (walk.nextNode()) {
    const text = walk.currentNode.data.trim()
    if (text && EN[text]) walk.currentNode.data = walk.currentNode.data.replace(text, () => EN[text])
  }
  for (const name of ['aria-label', 'data-tip', 'data-name'])
    for (const n of document.querySelectorAll(`[${name}]`)) n.setAttribute(name, T(n.getAttribute(name)))
}
for (const n of document.querySelectorAll('[data-icon]')) n.prepend(icon(n.dataset.icon))
for (const n of document.querySelectorAll('[data-tip]')) tipped(n, n.dataset.tip)
