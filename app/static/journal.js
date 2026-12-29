'use strict'
// Journal des évènements. Utilise les fonctions de app.js et dashboard.js.
const KINDS = {scan: 'Analyse', trash: 'Corbeille', restore: 'Restauration', purge: 'Suppression', classify: 'Classement', settings: 'Réglages', system: 'Système', alert: 'Alerte'}
const LEVELS = {warning: 'Attention', error: 'Erreur'}
let journalItems = [], journalRequest = 0

async function loadJournal(append = false) {
  const mine = ++journalRequest, kind = $('jKind').value
  const r = await api('events?' + new URLSearchParams({offset: append ? journalItems.length : 0, limit: 100, ...(kind && {kind})}))
  if (mine !== journalRequest) return
  const known = new Set(append ? journalItems.map(e => e.id) : [])
  journalItems = [...(append ? journalItems : []), ...r.items.filter(e => !known.has(e.id))]
  $('jBody').replaceChildren(journalItems.length ? el('ol', {className: 'events'}, ...journalItems.map(e => el('li', {},
    el('time', {textContent: new Date(e.at * 1000).toLocaleString('fr-FR', {dateStyle: 'short', timeStyle: 'short'})}),
    el('span', {className: 'kind', textContent: KINDS[e.kind] || e.kind}),
    el('div', {}, el('div', {},
      ...(LEVELS[e.level] ? [el('b', {className: `level ${e.level}`, textContent: LEVELS[e.level]}), ' '] : []),
      e.label + (e.count === null ? '' : ` : ${plural(e.count)}`) + (e.bytes ? `, ${bytes(e.bytes)}` : '')),
      ...(e.detail ? [el('div', {className: 'detail', textContent: e.detail})] : [])))))
    : el('p', {className: 'empty', textContent: 'Aucun évènement.'}))
  const left = r.count - journalItems.length
  $('jMore').replaceChildren(...(left > 0 ? [button(`Afficher la suite (${nf.format(left)} restants)`, () => loadJournal(true))] : []))
}
$('jKind').onchange = () => loadJournal().catch(e => toast(e.message))
