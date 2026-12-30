'use strict'
// Journal des évènements. Utilise les fonctions de app.js et dashboard.js.
const KINDS = {
  scan: [T('Analyse'), 'chip'], trash: [T('Corbeille'), 'bin'], restore: [T('Restauration'), 'undo'], purge: [T('Suppression'), 'cross'],
  classify: [T('Classement'), 'check'], settings: [T('Réglages'), 'gear'], system: [T('Système'), 'refresh'], alert: [T('Alerte'), 'bell'],
}
const LEVELS = {warning: T('Attention'), error: T('Erreur')}
let journalItems = [], journalRequest = 0

async function loadJournal(append = false) {
  const mine = ++journalRequest, kind = $('jKind').value
  const r = await api('events?' + new URLSearchParams({offset: append ? journalItems.length : 0, limit: 100, ...(kind && {kind})}))
  if (mine !== journalRequest) return
  const known = new Set(append ? journalItems.map(e => e.id) : [])
  journalItems = [...(append ? journalItems : []), ...r.items.filter(e => !known.has(e.id))]
  $('jBody').replaceChildren(journalItems.length ? el('ol', {className: 'events'}, ...journalItems.map(e => el('li', {},
    el('time', {textContent: new Date(e.at * 1000).toLocaleString(LOCALE, {dateStyle: 'short', timeStyle: 'short'})}),
    face(el('span', {className: 'kind'}), KINDS[e.kind]?.[1], KINDS[e.kind]?.[0] || e.kind),
    el('div', {}, el('div', {},
      ...(LEVELS[e.level] ? [el('b', {className: `level ${e.level}`, textContent: LEVELS[e.level]}), ' '] : []),
      (e.count === null ? S(e.label) : T('{verb} : {n}', {verb: S(e.label), n: plural(e.count)})) + (e.bytes ? `, ${bytes(e.bytes)}` : '')),
      ...(e.detail ? [el('div', {className: 'detail', textContent: S(e.detail)})] : [])))))
    : el('p', {className: 'empty', textContent: T('Aucun évènement.')}))
  const left = r.count - journalItems.length
  $('jMore').replaceChildren(...(left > 0 ? [button(T('Afficher la suite ({n} restants)', {n: nf.format(left)}), () => loadJournal(true), '', 'down')] : []))
}
$('jKind').onchange = () => loadJournal().catch(e => toast(e.message))
