'use strict'

const TABS = [
  ['dashboard', T('Tableau de bord'), '', 'chart', T('Statistiques, espace disque et dernières images conservées')],
  ['false', T('Faux positifs'), T("Aucun sujet détecté. Parcourez la liste, puis mettez-la à la corbeille."), 'leaf', T('Images sans sujet : pluie, feuilles, insectes…')],
  ['review', T('À vérifier'), T("Détection incertaine, ou image prise juste avant ou après une image à conserver."), 'eye', T('Images dont TriCam doute : à vous de décider')],
  ['keep', T('À conserver'), T("Un sujet a été détecté. Cliquez sur les photos pour les sélectionner (glissez, ou Maj + clic, pour une série), ou sur « Agrandir » pour les voir en grand."), 'check', T('Images où un sujet est détecté')],
  ['favorite', T('Favoris'), T("Images marquées d'une étoile, archives comprises. Elles ne partent jamais à la corbeille automatiquement."), 'star', T('Vos images marquées d\'une étoile')],
  ['archive', T('Archives'), T("Images rangées hors de « À conserver ». Les fichiers restent à leur place, et vous pouvez les y remettre à tout moment."), 'archive', T('Images à conserver que vous avez rangées')],
  ['trash', T('Corbeille'), T("Les fichiers sont dans le dossier .tricam-corbeille du partage. L'espace est libéré quand vous la videz."), 'bin', T('Images écartées, encore récupérables')],
  ['live', T('Direct'), '', 'camera', T('Vos caméras réseau en direct')],
  ['timeline', T('Frise'), '', 'timeline', T('Enregistrements par date, analysés ou en attente')],
  ['journal', T('Journal'), '', 'book', T('Analyses, suppressions, alertes et réglages, du plus récent au plus ancien')],
  ['suggest', T('Suggestions'), T("Belles images d'une personne ou d'un animal, prises dans « À conserver » et « Archives », les meilleures d'abord. Une étoile les ajoute à vos favoris."), 'star', ''],
  ['tidy-keep', T('Ménage'), T("Images qui ont peu d'intérêt, pour faire de la place. Cochez plusieurs motifs pour ne voir que celles qui les cumulent. Vos favoris n'y sont pas, et TriCam n'apprend rien de ce tri."), 'disk', ''],
  ['tidy-archive', T('Ménage'), T("Images qui ont peu d'intérêt, pour faire de la place. Cochez plusieurs motifs pour ne voir que celles qui les cumulent. Vos favoris n'y sont pas, et TriCam n'apprend rien de ce tri."), 'disk', ''],
  ['error', T('Illisibles'), T("Fichiers vides, coupés ou abîmés. TriCam ne les déplace jamais de lui-même : à vous de les mettre à la corbeille."), 'warning', T("Fichiers que TriCam n'a pas pu lire")],
]
const NAMES = {person: T('personne'), vehicle: T('véhicule'), animal: T('animal')}
const PAGE = 100
// Ménage : motifs de clutter.py, à additionner. « tidy-keep » cherche dans « À conserver », « tidy-archive » dans les archives.
const tidying = () => tab.startsWith('tidy-'), ranked = () => tab === 'suggest' || tidying()
const home = () => tab === 'suggest' ? 'favorite' : tidying() ? tab.slice(5) : tab
const dull = it => [[4, () => P(it.twins, 'Presque identique à {n} autre', 'Presque identique à {n} autres')], [1, () => T('Sujet loin')], [2, () => T('Dans la rue')], [8, () => T('Ancienne')]].filter(([b]) => it.dull & b).map(([, text]) => text()).join(' · ')
const reasons = () => [...$('tidyBar').querySelectorAll('input:checked')].reduce((n, b) => n + +b.value, 0)
let tab = 'dashboard', items = [], total = 0, stats = null, listed = {}, selected = new Set(), lastPick = null, current = -1, request = 0, wasRunning = false, groupTimer

const plural = n => P(n, '{n} image', '{n} images')
function bytes(b) {
  const u = LANG === 'en' ? ['B', 'KB', 'MB', 'GB', 'TB'] : ['o', 'Ko', 'Mo', 'Go', 'To']; let i = 0
  while (b >= 1024 && i < 4) { b /= 1024; i++ }
  return `${b.toLocaleString(LOCALE, {maximumFractionDigits: b < 10 && i ? 1 : 0})} ${u[i]}`
}
async function api(url, method = 'GET', body) {
  const r = await fetch('api/' + url, {method, headers: {'X-TriCam': '1', 'Content-Type': 'application/json'}, body: body && JSON.stringify(body)})
  if (r.status === 401) location.reload() // session terminée : le serveur affiche la page de connexion
  if (!r.ok) {
    const e = await r.json().catch(() => ({}))
    throw new Error(typeof e.detail === 'string' ? S(e.detail) : T('Erreur {n}', {n: r.status}))
  }
  return r.json()
}
// Avancement arrondi vers le bas : 100 % seulement quand tout est fait.
const progress = (done, all) => { const k = all >= 1000 ? 10 : 1; return pct((all ? Math.floor(done / all * 100 * k) / k : 100).toLocaleString(LOCALE)) }
const duration = s => s >= 5400 ? T('environ {n} h', {n: Math.round(s / 3600)}) : T('environ {n} min', {n: Math.round(s / 60)})
let toastTimer
function toast(text) {
  $('toast').textContent = text; $('toast').classList.add('on')
  // Rouverte, la « popover » passe devant les fenêtres de dialogue.
  if ($('toast').showPopover) { if ($('toast').matches(':popover-open')) $('toast').hidePopover(); $('toast').showPopover() }
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $('toast').classList.remove('on'), 5000)
}
const guard = fn => async (...a) => { try { return await fn(...a) } catch (e) { toast(e.message) } }
function el(tag, props = {}, ...kids) { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n }
const face = (b, symbol, text) => { b.replaceChildren(...(symbol ? [icon(symbol)] : []), text); return b }
// key : touche qui vaut un clic, quand des images sont sélectionnées dans une liste.
const KEYS = {Delete: T('Suppr'), Escape: T('Échap')}
const button = (text, onclick, cls = '', symbol, tip, key) => {
  const b = tipped(face(el('button', {onclick: guard(onclick), className: cls}), symbol, text), key ? `${tip} (${T('touche {key}', {key: KEYS[key] || key.toUpperCase()})})` : tip)
  if (key) { b.dataset.key = key; b.setAttribute('aria-keyshortcuts', key) }
  return b
}

function ask(title, text, ok, danger, symbol = 'bin') {
  $('cTitle').textContent = title; $('cText').textContent = text; face($('cOk'), symbol, ok)
  $('cOk').className = danger ? 'danger' : 'primary'
  const d = $('confirm'); d.showModal()
  // Entrée confirme, sauf pour une suppression définitive : il faut alors choisir le bouton.
  d.querySelector(danger ? '[value=no]' : '#cOk').focus()
  // L'événement « close » attend un rafraîchissement de l'écran : on écoute le bouton et Échap.
  return new Promise(res => { d.querySelector('form').onsubmit = e => res(e.submitter?.value === 'yes'); d.oncancel = () => res(false) })
}

const filters = () => ({...($('camera').value && {camera: $('camera').value}), ...($('folder').value !== '*' && {folder: $('folder').value}), ...($('media').value && {media: $('media').value}), ...($('subject').value && {subject: $('subject').value}), ...(tidying() && {why: reasons(), older: +$('older').value})})
// Images d'une vignette : tout son groupe s'il est replié.
const idsOf = i => i.ids || [i.id]
const loaded = () => items.filter(i => !i.inside).length

function summary() {
  $('summary').textContent = plural(listed.count) + (listed.bytes === null ? '' : `, ${bytes(listed.bytes)}`) + (listed.groups === null ? '' : `, ${P(total, '{n} groupe', '{n} groupes')}`) + (listed.ungrouped ? ` (${T('regroupement en cours, reste {n}', {n: plural(listed.ungrouped)})})` : '') + (listed.unjudged ? ` (${T('recherche en cours, reste {n}', {n: plural(listed.unjudged)})})` : '')
}

// auto : rafraîchissement automatique, qui ne demande pas à l'analyse de laisser la place.
async function load(append = false, auto = false, size = PAGE) {
  const page = {dashboard: loadDashboard, journal: loadJournal, timeline: loadTimeline, live: loadLive}[tab]
  $('dash').hidden = tab !== 'dashboard'; $('journal').hidden = tab !== 'journal'; $('timeline').hidden = tab !== 'timeline'; $('live').hidden = tab !== 'live'; if (tab !== 'live') stopLive(); $('gallery').hidden = !!page
  if (page) { items = []; selected.clear(); total = 0; return page() }
  $('tidyBar').hidden = !tidying(); $('streetBtn').hidden = !isAdmin()
  for (const k of ['grouped', 'moments']) $(k).closest('label').hidden = ranked()
  const mine = ++request
  const r = await api('images?' + new URLSearchParams({tab, offset: append ? loaded() : 0, limit: size, ...filters(), ...($('grouped').checked && {grouped: true}), ...(auto && {auto: 1})}))
  if (mine !== request || $('gallery').hidden) return
  if (!append) { items = []; selected.clear(); lastPick = null; listed = {list: r.list, favorites: r.favorites} }
  Object.assign(listed, {count: r.count, bytes: r.bytes, groups: r.groups, ungrouped: r.ungrouped, unjudged: r.unjudged})
  const known = new Set(items.map(i => i.id)), from = append ? items.length : 0
  items.push(...r.items.filter(i => !known.has(i.id)))
  total = r.groups ?? r.count
  summary()
  from ? draw(from) : render()  // la suite s'ajoute sans redessiner ce qui est déjà là
  clearTimeout(groupTimer)
  if (r.ungrouped || r.unjudged) groupTimer = setTimeout(guard(async () => { if (mine === request && idle()) await load(false, true) }), tidying() ? 15000 : 5000) // les groupes se forment peu à peu
}

function why(i) {
  if (i.error) return S(i.error)
  if (i.override === 'archive' && tab === 'favorite') return T('Archivée')
  const best = Object.keys(NAMES).map(k => [k, i[k] || 0]).sort((a, b) => b[1] - a[1])[0], seen = `${NAMES[best[0]]} ${pct(Math.round(best[1] * 100))}`
  if (i.override && i.override !== 'archive') return (i.override === 'keep' ? T('Gardée par vous') : T('Écartée par vous')) + (best[1] < .05 ? '' : `, ${seen}`)
  if (i.hints?.includes('-1') && i.verdict !== 'keep' && !i.near) return T('Ressemble à des images que vous avez écartées')
  if (i.hints?.match(/(^|[^-])1/) && i.verdict === 'review' && !i.near) return T('Ressemble à des images que vous avez gardées')
  if (i.near) return T("Proche d'une image à conserver")
  if (best[1] < .05 && i.boxes.some(b => b[6] && b[1] >= .15)) return i.boxes.some(b => b[6] === 1 && b[1] >= .15) ? T('Détection dans une zone ignorée') : T('Détection trop petite')
  return best[1] < .05 ? T('Rien détecté') : seen + (i.people > 1 ? `, ${T('{n} personnes', {n: i.people})}` : '')
}
// Du rouge (10 % et moins) au vert (90 % et plus), orange au milieu. Le texte noir reste lisible sur toutes ces teintes.
const tint = v => `hsl(${Math.round(v <= .5 ? Math.max(0, v - .1) / .4 * 35 : 35 + Math.min(1, (v - .5) / .4) * 95)} 85% 60%)`
// Le texte de why(), avec son pourcentage mis en couleur.
function whyParts(i) {
  const text = why(i), best = Math.max(...Object.keys(NAMES).map(k => i[k] || 0)), rate = pct(Math.round(best * 100)), at = i.error ? -1 : text.indexOf(rate)
  if (at < 0) return [text]
  const b = el('b', {className: 'rate', textContent: rate}); b.style.background = tint(best)
  return [text.slice(0, at), b, text.slice(at + rate.length)]
}
// Pourquoi un faux positif n'est pas parti seul à la corbeille : résumé, puis explication.
const HELD = {
  favorite: [T('Favori : reste ici'), T('Un favori ne part jamais automatiquement à la corbeille.')],
  weak: [T('Détection faible : reste ici'), T("Un sujet atteint 5 % ou plus, même si aucun cadre n'est affiché. Seules les images sous 5 % partent automatiquement. Pour tout envoyer, activez « Tous les faux positifs » dans Réglages > Nettoyage.")],
  end: [T("Partira après l'analyse"), T("Les faux positifs partent à la corbeille quand une analyse va jusqu'au bout. Une analyse arrêtée ou en pause ne suffit pas.")],
  off: ['', T("La mise à la corbeille automatique des images vides n'est pas activée. Vous la trouverez dans Réglages > Nettoyage.")],
  refused: [T('Déplacement en échec'), T('Dernier essai refusé : {reason}. TriCam réessaie dix minutes plus tard.')],
  again: [T("Attend d'être relue"), T("Cette image doit être analysée de nouveau, par exemple après une mise à jour ou un changement de réglage. Elle partira ensuite si rien n'est toujours détecté.")],
  future: [T('Date dans le futur'), T("La date de cette image est en avance sur celle de TriCam : vérifiez l'heure de la caméra. L'image partira une fois cette heure passée.")],
  recent: [T('Image récente : attend'), T("Une image voisine pouvait encore arriver à la dernière lecture des dossiers. L'image partira après la prochaine analyse.")],
  manual: [T('Image récente : attend'), T("Une image voisine pouvait encore arriver à la dernière lecture des dossiers. L'analyse automatique est désactivée : cliquez sur « Analyser maintenant ».")],
  beside: [T('Attend une image voisine'), T("{path}, prise presque au même moment, reste à analyser. Si elle montre un sujet, cette image passera dans « À vérifier ».")],
  soon: [T('Partira bientôt'), T('Rien ne la retient : TriCam déplace ces images par petits lots, en quelques minutes.')],
}
const heldText = i => i.held ? HELD[i.held[0]][1].replace('{reason}', () => S(i.held[1])).replace('{path}', () => i.held[1]) : ''
// Un seul formateur pour toute la page : en créer un par date prenait la moitié du temps d'affichage.
const WHEN = new Intl.DateTimeFormat(LOCALE, {dateStyle: 'short', timeStyle: 'medium'}), DAY = new Intl.DateTimeFormat(LOCALE, {weekday: 'long', day: 'numeric', month: 'long', year: 'numeric'})
const when = i => WHEN.format(i.taken * 1000)

// Les titres de jour partagent la grille : une vignette se repère parmi les vignettes seules.
let cards = [], days = [], lastDay = ''
const folded = new Set() // jours repliés, tant que la page reste ouverte
function dayTitle(i) {
  const d = new Date(i.taken * 1000), text = DAY.format(d)
  const today = new Date(), yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1), same = o => d.toDateString() === o.toDateString()
  return same(today) ? T("Aujourd'hui, {date}", {date: text}) : same(yesterday) ? T('Hier, {date}', {date: text}) : text[0].toUpperCase() + text.slice(1)
}

// Titre d'un jour : une case pour tout le jour, un bouton pour le replier. Un jour replié reste sélectionnable.
function dayHead(title, key, moment) {
  const day = {from: 0, to: 0, key, moment, name: document.createTextNode(title), box: el('input', {type: 'checkbox'}), fold: el('button', {className: 'dayFold'}), count: el('span', {className: 'dayCount'})}
  day.box.setAttribute('aria-label', T('Sélectionner : {day}', {day: title}))
  day.box.onclick = e => {
    if (dragged) return
    const on = day.box.checked
    for (let k = day.from; k < day.to; k++) setCard(k, on)
    lastPick = null; keepUnder(day.box, renderActions)
  }
  day.fold.append(icon('chevron'), day.name)
  day.fold.onclick = () => { folded.has(key) ? folded.delete(key) : folded.add(key); foldDays() }
  day.all = button('', () => { const on = days.some(d => !folded.has(d.key)); for (const d of days) on ? folded.add(d.key) : folded.delete(d.key); foldDays() }, 'dayAll')
  day.head = el('h2', {className: 'day'}, tipped(el('label', {className: 'dayPick'}, day.box), moment ? T('Sélectionner toutes les images affichées de ce moment') : T('Sélectionner toutes les images affichées de ce jour')), tipped(day.fold, moment ? T('Replier ou déplier ce moment') : T('Replier ou déplier ce jour')), day.count)
  days.push(day)
  return day.head
}
// Un moment : des prises séparées de moins d'une minute. La liste va de la plus récente à la plus ancienne.
const MOMENT = 60, CLOCK = new Intl.DateTimeFormat(LOCALE, {timeStyle: 'short'})
const apart = (day, it) => day.oldest - it.taken - (it.media === 'video' ? it.duration || 0 : 0) > MOMENT
function nameMoment(d) {
  const from = CLOCK.format(d.oldest * 1000), to = CLOCK.format(d.newest * 1000), text = `${d.title}, ${from === to ? from : `${from} – ${to}`}`
  if (d.name.data !== text) { d.name.data = text; d.box.setAttribute('aria-label', T('Sélectionner : {day}', {day: text})) }
}
// La barre d'actions change de hauteur avec la sélection : ce qu'on vient de cliquer reste sous le pointeur.
function keepUnder(node, change) { const top = node.getBoundingClientRect().top; change(); scrollBy(0, node.getBoundingClientRect().top - top) }
function foldDays() {
  for (const d of days) {
    if (d.moment) nameMoment(d)
    const shut = folded.has(d.key)
    d.fold.setAttribute('aria-expanded', !shut); d.head.classList.toggle('shut', shut)
    for (let k = d.from; k < d.to; k++) cards[k].hidden = shut
  }
  if (days.length > 1) { days[0].all.textContent = days.some(d => !folded.has(d.key)) ? T('Tout replier') : T('Tout déplier'); days[0].head.append(days[0].all) }
}
function checkDays() {
  for (const d of days) {
    let all = 0, on = 0
    for (let k = d.from; k < d.to; k++) for (const i of idsOf(items[k])) { all++; on += selected.has(i) }
    d.box.checked = on === all; d.box.indeterminate = on > 0 && on < all
    d.count.textContent = on ? T('{n} sur {total}', {n: nf.format(on), total: plural(all)}) : d.moment ? [d.photos && P(d.photos, '{n} photo', '{n} photos'), d.videos && P(d.videos, '{n} vidéo', '{n} vidéos')].filter(Boolean).join(', ') : plural(all)
  }
}

// Coche ou décoche une vignette, avec tout son groupe s'il est replié.
function setCard(k, on) {
  for (const i of idsOf(items[k])) on ? selected.add(i) : selected.delete(i)
  const c = cards[k], open = c.querySelector('.open')
  c.classList.toggle('sel', on)
  if (!open) return // pas encore remplie
  c.querySelector('input').checked = on
  if (open.hasAttribute('aria-pressed')) open.setAttribute('aria-pressed', on)
}
const isOn = k => idsOf(items[k]).every(i => selected.has(i))

// Une longue liste ne remplit que les vignettes proches de l'écran : les autres gardent leur place, vides.
const near = new IntersectionObserver(seen => {
  for (const e of seen) if (e.isIntersecting) fillCard(e.target); else emptyCard(e.target, e.boundingClientRect.height)
}, {rootMargin: '1500px 0px'})
const filled = new Set()
function emptyCard(card, height) {
  if (!card.firstChild || card.contains(document.activeElement)) return
  if (height) card.style.minHeight = `${height}px`
  card.replaceChildren(); filled.delete(card)
}
addEventListener('resize', () => { for (const c of cards) c.style.minHeight = '' })
function fillCard(card) {
  if (!card || card.firstChild) return
  const n = card.n, it = items[n], clickSelects = tab === 'keep' || tab === 'archive' || tidying()
  card.style.minHeight = ''; filled.add(card); tipped(card, it.path)
  const on_ = idsOf(it).every(i => selected.has(i)), box = el('input', {type: 'checkbox', checked: on_})
  box.setAttribute('aria-label', T('Sélectionner {path}', {path: it.path}))
  const pick = (on, shift) => {
    const range = shift && lastPick !== null ? [Math.min(lastPick, n), Math.max(lastPick, n)] : [n, n]
    for (let k = range[0]; k <= range[1]; k++) setCard(k, on)
    lastPick = n; renderActions()
  }
  box.onclick = e => pick(box.checked, e.shiftKey)
  const open = el('button', {className: 'open', onclick: e => clickSelects ? pick(!idsOf(it).every(i => selected.has(i)), e.shiftKey) : show(n)}, el('img', {src: `api/thumb/${it.id}?v=${it.taken}-${it.id}`, loading: 'lazy', alt: it.error ? T('Aperçu impossible') : T('Image du {date}', {date: when(it)})}))
  if (clickSelects) open.setAttribute('aria-pressed', on_)
  card.append(open, tipped(el('label', {className: 'pick'}, box), T('Sélectionner. Pour une série : clic maintenu et glissé, ou Maj + clic')),
    ...(starred() ? [starButton(it)] : []),
    ...(clickSelects ? [button(T('Agrandir'), () => show(n), 'zoom', 'zoom', T('Voir en grand'))] : []),
    ...(tab === 'suggest' ? [button('', () => decline([it.id]), 'zoom', 'cross', T('Ne plus proposer'))] : []),
    ...(it.media === 'video' ? [el('span', {className: 'badge', textContent: `▶ ${Math.max(1, Math.round(it.duration || 0))} s`})] : []),
    el('div', {className: 'meta'}, el('div', {textContent: when(it)}), el('div', {className: 'why'}, ...whyParts(it)), ...(it.dull ? [tipped(el('div', {className: 'dull', textContent: dull(it)}), dull(it))] : []), ...(it.held && HELD[it.held[0]][0] ? [tipped(el('div', {className: 'held', textContent: HELD[it.held[0]][0]}), heldText(it))] : []), ...(it.ids ? [button(P(it.ids.length, '{n} image', '{n} images'), () => unfold(it), 'fold', 'stack', T('Voir toutes les images de ce groupe'))] : it.first ? [button(T('Replier'), () => fold(it), 'fold', 'up', T('Revenir à une seule vignette pour ce groupe'))] : [])))
}

function render() {
  const seen = [...filled].map(c => c.n), first = seen.length ? Math.min(...seen) : 0, last = Math.max(first + 40, ...seen)
  const model = cards.find(c => filled.has(c) && c.offsetHeight)
  if (model) $('grid').style.setProperty('--card', `${model.offsetHeight}px`) // hauteur d'une place vide
  dragEnd(); near.disconnect(); filled.clear(); $('grid').replaceChildren(); cards = []; days = []; lastDay = ''
  draw(0)
  for (let k = first; k <= Math.min(last, first + 200); k++) fillCard(cards[k]) // déjà remplies à l'écran : pas de clignotement
}
// Ajoute les vignettes à partir de la n° `from`.
function draw(from) {
  const g = $('grid')
  let day = lastDay
  items.slice(from).forEach((it, k) => {
    const n = from + k
    // Un groupe déplié reste entier sous le jour de sa première image.
    if (ranked()) { /* de la plus belle à la moins belle, ou de la moins utile à la plus utile : pas de dates */ }
    else if ($('moments').checked) {
      if (!days.length || apart(days.at(-1), it)) { g.append(dayHead('', `${tab} ${it.taken}`, true)); Object.assign(days.at(-1), {from: n, title: dayTitle(it), newest: it.taken, photos: 0, videos: 0}) }
      const d = days.at(-1)
      d.to = n + 1; d.oldest = it.taken; d[it.media === 'video' ? 'videos' : 'photos']++
    } else if (currentLook.split_days !== false) {
      const date = it.inside ? day : new Date(it.taken * 1000).toDateString()
      if (date !== day) { g.append(dayHead(dayTitle(it), `${tab} ${date}`)); days.at(-1).from = n; day = date }
      days.at(-1).to = n + 1
    }
    const card = el('div', {className: 'card' + (isOn(n) ? ' sel' : '') + (it.ids ? ' stacked' : it.inside ? ' inside' : '')})
    card.n = n; cards.push(card); g.append(card); near.observe(card)
  })
  if (!items.length) g.append(el('p', {className: 'empty', textContent: stats?.scan.running ? T("Analyse en cours : les images arrivent ici au fur et à mesure.") : T('Aucune image ici.')}))
  lastDay = day; foldDays(); showMore()
  renderActions()
}

// Toute la liste : elle arrive par lots, et reste utilisable pendant ce temps.
let filling = false
function showMore() {
  const left = total - loaded()
  $('more').replaceChildren(...(left <= 0 ? [] : filling ? [el('progress', {max: total, value: loaded()}), ` ${T('{n} affichées', {n: `${nf.format(loaded())} / ${nf.format(total)}`})} `, button(T('Arrêter'), () => { filling = false; showMore() }, '', 'stop', T('Garder ce qui est déjà affiché'))]
    : [button(T('Afficher la suite ({n} restantes)', {n: nf.format(left)}), () => load(true), '', 'down'), ...(left > PAGE ? [' ', button(T('Tout afficher'), fillAll, '', 'stack', T('Charger toute la liste, sans revenir ici'))] : [])]))
}
async function fillAll() {
  filling = true; showMore()
  try {
    while (filling && loaded() < total) {
      const before = items.length, mine = request + 1
      await load(true, false, 500)
      if (request !== mine || items.length === before) break // autre vue, action en cours ou liste épuisée
      await new Promise(r => setTimeout(r)) // laisse la main aux clics
    }
  } finally { filling = false; showMore() }
}

// Favoris : l'étoile vaut pour l'image montrée, pas pour tout son groupe.
const starred = () => tab !== 'trash' && tab !== 'error'
function star(b, it, text) {
  face(b, 'star', text ? (it.fav ? T('Retirer des favoris (F)') : T('Favori (F)')) : ''); b.classList.add('star')
  b.setAttribute('aria-pressed', !!it.fav); b.setAttribute('aria-label', it.fav ? T('Retirer des favoris') : T('Ajouter aux favoris'))
  return tipped(b, it.fav ? T('Retirer des favoris') : T('Ajouter aux favoris'))
}
function starButton(it, text) { const b = el('button'); b.onclick = guard(() => favorite(it)); b.dataset.fav = it.id; return star(b, it, text) }
async function favorite(it) {
  const value = !it.fav
  await api('favorite', 'POST', {ids: [it.id], value}); it.fav = +value
  for (const b of document.querySelectorAll(`[data-fav="${it.id}"]`)) star(b, it, !!b.closest('#viewer'))
  if (listed.favorites !== undefined) listed.favorites += value ? 1 : -1
  renderActions(); await refresh()
}
// Des favoris dans la sélection : le serveur ne touche à rien avant une confirmation.
async function send(url, body) {
  if (url === 'trash' && tidying()) body = {...body, tidy: true} // juste mais sans intérêt : aucune leçon à en tirer
  const r = await api(url, 'POST', body)
  if (!r.favorites) return r
  return await ask(T('Mettre aussi vos favoris à la corbeille ?'), P(r.favorites, 'La sélection contient {n} favori.', 'La sélection contient {n} favoris.'), T('Mettre à la corbeille')) ? api(url, 'POST', {...body, favorites: true}) : null
}

// Clic maintenu puis glissé : sélectionne la série parcourue, ou la désélectionne si la première image l'était.
// Revenir en arrière rend aux images leur état d'avant.
const HOLD = 350, SLIP = 8, EDGE = 70
let sweep = null, dragged = false
function dragTo(k) {
  if (k === sweep.at) return
  sweep.at = k
  const lo = Math.min(sweep.from, k), hi = Math.max(sweep.from, k)
  for (const j of sweep.before.keys()) if (j < lo || j > hi) { setCard(j, sweep.before.get(j)); sweep.before.delete(j) }
  for (let j = lo; j <= hi; j++) if (!sweep.before.has(j)) { sweep.before.set(j, isOn(j)); setCard(j, sweep.on) }
  lastPick = k; renderActions()
}
function dragStart() {
  clearTimeout(sweep.timer); sweep.active = dragged = true; sweep.on = !isOn(sweep.from)
  // Les boutons qui apparaissent décalent la liste : l'image doit rester sous le pointeur.
  const card = cards[sweep.from], top = card.getBoundingClientRect().top
  $('grid').classList.add('dragging'); dragTo(sweep.from); scrollBy(0, card.getBoundingClientRect().top - top); sweep.frame = requestAnimationFrame(dragScroll)
}
// Près du haut ou du bas de l'écran, la page défile et la sélection suit.
function dragScroll() {
  if (!sweep?.active) return
  const top = $('bar').getBoundingClientRect().bottom, y = sweep.y
  const by = y < top + EDGE ? y - top - EDGE : y > innerHeight - EDGE ? y - innerHeight + EDGE : 0
  if (by) { scrollBy(0, Math.max(-14, Math.min(14, by / 4))); dragOver() }
  sweep.frame = requestAnimationFrame(dragScroll)
}
function dragOver() {
  const y = Math.max($('bar').getBoundingClientRect().bottom + 2, Math.min(innerHeight - 2, sweep.y))
  const card = document.elementFromPoint(Math.max(0, Math.min(innerWidth - 1, sweep.x)), y)?.closest('#grid > .card')
  if (card) dragTo(card.n)
}
function dragEnd() {
  if (!sweep) return
  clearTimeout(sweep.timer); cancelAnimationFrame(sweep.frame); $('grid').classList.remove('dragging'); sweep = null
  setTimeout(() => { dragged = false }) // le clic qui suit le relâchement est ignoré
}
$('grid').onpointerdown = e => {
  const card = e.target.closest('.card')
  if (e.pointerType !== 'mouse' || e.button || e.shiftKey || !card || e.target.closest('.star, .fold, .zoom')) return
  sweep = {from: card.n, x: e.clientX, y: e.clientY, before: new Map(), timer: setTimeout(dragStart, HOLD)}
}
addEventListener('pointermove', e => {
  if (!sweep) return
  if (!sweep.active && Math.hypot(e.clientX - sweep.x, e.clientY - sweep.y) < SLIP) return
  if (!sweep.active) dragStart()
  sweep.x = e.clientX; sweep.y = e.clientY; dragOver()
})
addEventListener('pointerup', dragEnd)
addEventListener('pointercancel', dragEnd)
addEventListener('blur', dragEnd)
$('grid').ondragstart = e => e.preventDefault() // sinon le navigateur déplace l'image elle-même
$('grid').addEventListener('click', e => { if (dragged) { e.preventDefault(); e.stopPropagation() } }, true)

// Déplie un groupe sur place ; la première image garde de quoi le replier.
async function unfold(it) {
  const mine = request, all = []
  for (let more = true; more;) {
    const r = await api('images?' + new URLSearchParams({tab, batch: it.batch, offset: all.length, limit: 500, ...filters()}))
    all.push(...r.items); more = r.items.length && all.length < r.count
  }
  const at = items.indexOf(it)
  if (mine !== request || at < 0 || !all.length) return
  items.splice(at, 1, ...all.map((x, i) => i ? {...x, inside: true} : {...x, first: all.map(y => y.id)}))
  lastPick = null; render(); fillCard(cards[at]); cards[at]?.querySelector('.fold')?.focus()
}
function fold(it) {
  const at = items.indexOf(it); let end = at + 1
  while (items[end]?.inside) end++
  const {first, ...rest} = it, ids = items.slice(at, end).map(i => i.id)
  items.splice(at, end - at, {...rest, ...(ids.length > 1 && {ids})})
  lastPick = null; render(); fillCard(cards[at]); cards[at]?.querySelector('.fold')?.focus()
}
const adjusted = r => r.adjusted?.length ? ' ' + T('Seuils ajustés : {list}.', {list: S(r.adjusted.join(' ; '))}) : ''
// Actions confiées au serveur : l'écran change tout de suite, le résultat arrive avec les totaux.
const jobs = new Map()
let jobTimer
function follow(job, verb) {
  if (!job) return
  jobs.set(job, verb); clearTimeout(jobTimer)
  const look = async () => { try { await refresh() } catch {} if (jobs.size) jobTimer = setTimeout(look, 700) }
  jobTimer = setTimeout(look, 250)
}
async function finished() {
  let again = false
  for (const r of stats.jobs) {
    if (!jobs.has(r.job)) continue
    const verb = jobs.get(r.job); jobs.delete(r.job)
    const text = (verb ? T('{verb} : {n}', {verb, n: plural(r.done)}) + (r.failed ? `, ${T('{n} en échec : {reason}', {n: r.failed, reason: S(r.errors[0])})}` : '.') : '') + adjusted(r)
    if (text) toast(text.trim())
    again ||= r.failed || r.adjusted.length || idle()
  }
  // Une image dont le déplacement a échoué revient dans la liste. La sélection en cours n'est jamais perdue.
  if (again && !selected.size && !$('viewer').open) await load(false, true)
}
// Retire des images de la liste affichée, sans la recharger : la page ne bouge pas.
async function drop(ids) {
  const gone = new Set(ids), left = []
  const edge = $('bar').getBoundingClientRect().bottom, kept = [...filled].filter(c => c.offsetHeight && c.getBoundingClientRect().top >= edge && !idsOf(items[c.n]).some(i => gone.has(i))).sort((a, b) => a.n - b.n)[0]
  const mark = scrollY > 200 && kept && {item: items[kept.n], top: kept.getBoundingClientRect().top}
  let lost = 0, size = 0, exact = true
  for (const i of items) {
    const mine = idsOf(i), out = mine.filter(x => gone.has(x)).length
    if (!out) { left.push(i); continue }
    if (out < mine.length || i.first || i.inside) return load()  // groupe entamé ou déplié : le serveur le recompose
    lost++; size += i.size; exact &&= !i.ids
    if (i.fav && listed.favorites) listed.favorites--
  }
  request++; items = left; total -= lost; listed.count -= gone.size
  listed.bytes = exact && listed.bytes !== null ? listed.bytes - size : null
  selected.clear(); lastPick = null
  if (total > 0 && items.length < Math.min(total, PAGE / 2)) return load()
  summary(); render()
  // Ce qui suit reste sous les yeux, même si les places vides au-dessus n'ont pas exactement la bonne hauteur.
  if (mark) scrollBy(0, cards[items.indexOf(mark.item)].getBoundingClientRect().top - mark.top)
}
let acting = false // une action à la fois : une touche pressée deux fois ne doit pas s'appliquer à la suite
async function run(...a) { acting = true; try { await act(...a) } finally { acting = false } }
async function act(url, body, verb) {
  if (['trash', 'restore', 'purge'].includes(url)) {
    const r = await send(url, {...body, background: true})
    if (!r) return
    follow(r.job, verb)
    return body.ids ? drop(body.ids) : load()
  }
  const watch = setInterval(() => refresh().catch(() => {}), 1500) // avancement des grosses sélections
  let r
  try { r = await send(url, body) } catch (e) { await load().catch(() => {}); throw e } finally { clearInterval(watch) }
  if (!r) return
  toast(T('{verb} : {n}', {verb, n: plural(r.done)}) + (r.failed ? `, ${T('{n} en échec : {reason}', {n: r.failed, reason: S(r.errors[0])})}` : '.') + adjusted(r))
  // Une étoile de plus ne change pas la liste ; tout le reste en fait sortir les images.
  if (url === 'favorite' && body.value !== false) { const on = new Set(body.ids); for (const i of items) if (on.has(i.id) && !i.fav) { i.fav = 1; listed.favorites++ } selected.clear(); render() }
  else if (body.ids) await drop(body.ids)
  else await load()
  await refresh()
}
const mark = async (ids, value) => {
  const r = await api('override', 'POST', {ids, value, background: true})
  toast(value === 'keep' ? T('Classement : à conserver.') : T('Classement : faux positif.')); follow(r.job)
  await (tab === 'favorite' ? load() : drop(ids))
}
const PURGE_TEXT = T('Les fichiers seront supprimés définitivement. Cette action est irréversible.')

const decline = async ids => { await api(tidying() ? 'spare' : 'decline', 'POST', {ids}); await drop(ids) }
function renderActions() {
  const ids = [...selected], a = [], shown = items.flatMap(idsOf)
  if (shown.some(i => !selected.has(i))) a.push(button(T('Tout sélectionner ({n})', {n: nf.format(new Set(shown).size)}), () => { for (const i of shown) selected.add(i); render() }, '', 'check', loaded() < total ? T('Sélectionner les images affichées. « Afficher la suite » en ajoute d\'autres') : T('Sélectionner toutes les images affichées')))
  if (ids.length) {
    a.push(button(T('Désélectionner'), () => { selected.clear(); render() }, '', 'cross', T('Annuler la sélection'), 'Escape'))
    if (tab === 'trash') {
      a.push(button(T('Restaurer ({n})', {n: ids.length}), () => run('restore', {ids}, T('Restauration')), 'primary', 'undo', T('Remettre ces images à leur place, classées « à conserver »'), 'g'))
      if (isAdmin()) a.push(button(T('Supprimer définitivement ({n})', {n: ids.length}), async () => await ask(T('Supprimer {n} ?', {n: plural(ids.length)}), PURGE_TEXT, T('Supprimer définitivement'), true) && run('purge', {ids}, T('Suppression définitive')), 'danger', 'bin', T('Libère l\'espace. Irréversible')))
    } else {
      if (tab === 'suggest') return $('actions').replaceChildren(...a, button(T('Favoris ({n})', {n: ids.length}), () => run('favorite', {ids}, T('Ajout aux favoris')), 'primary', 'star', T('Marquer ces images d\'une étoile'), 'f'), button(T('Ne plus proposer ({n})', {n: ids.length}), () => decline(ids), '', 'cross', T('Elles restent à leur place'), 'n'))
      if (tidying()) return $('actions').replaceChildren(...a, button(T('Favoris ({n})', {n: ids.length}), async () => { await run('favorite', {ids}, T('Ajout aux favoris')); await drop(ids) }, '', 'star', T('Marquer ces images d\'une étoile'), 'f'),
        button(T('Garder ({n})', {n: ids.length}), () => decline(ids), '', 'check', T('Elles restent à leur place et ne seront plus proposées au ménage'), 'g'),
        button(T('Mettre à la corbeille ({n})', {n: ids.length}), () => run('trash', {ids}, T('Mise à la corbeille')), 'primary', 'bin', T('Récupérables depuis la corbeille. TriCam n\'en apprend rien'), 'Delete'))
      if (tab === 'error') { /* rien à classer dans un fichier illisible */ }
      else if (tab === 'favorite') a.push(button(T('Retirer des favoris ({n})', {n: ids.length}), () => run('favorite', {ids, value: false}, T('Retrait des favoris')), '', 'star', T('Enlever l\'étoile de ces images'), 'f'))
      else a.push(button(T('Favoris ({n})', {n: ids.length}), () => run('favorite', {ids}, T('Ajout aux favoris')), '', 'star', T('Marquer ces images d\'une étoile'), 'f'))
      if (tab === 'keep') a.push(button(T('Archiver ({n})', {n: ids.length}), () => run('archive', {ids}, T('Archivage')), 'primary', 'archive', T('Ranger ces images dans les archives, sans déplacer les fichiers'), 'a'))
      if (tab === 'archive') a.push(button(T('Remettre dans « À conserver » ({n})', {n: ids.length}), () => run('archive', {ids, value: false}, T('Sortie des archives')), '', 'undo', T('Sortir ces images des archives'), 'g'))
      else if (tab !== 'keep' && tab !== 'error') a.push(button(T('À conserver ({n})', {n: ids.length}), () => mark(ids, 'keep'), '', 'check', T('Classer ces images « à conserver ». Aide aussi à ajuster les seuils'), 'g'))
      if (tab !== 'false' && tab !== 'archive' && tab !== 'error') a.push(button(T('Faux positif ({n})', {n: ids.length}), () => mark(ids, 'false'), '', 'leaf', T('Classer ces images en faux positifs, sans les déplacer'), 'x'))
      a.push(button(T('Mettre à la corbeille ({n})', {n: ids.length}), () => run('trash', {ids}, T('Mise à la corbeille')), tab === 'keep' ? '' : 'primary', 'bin', T('Les images restent récupérables depuis la corbeille'), 'Delete'))
    }
  } else if (tab === 'favorite') a.push(button(T('Suggestions'), () => go('suggest'), '', 'eye', T('Chercher de belles images à ajouter à vos favoris')))
  else if (tab === 'suggest') a.push(button(T('Retour aux favoris'), () => go('favorite'), '', 'star'))
  else if (tidying()) {
    const all = {tab, shown: listed.list, ...filters()}, n = listed.count
    a.push(button(home() === 'keep' ? T('Retour à « À conserver »') : T('Retour aux archives'), () => go(home()), '', 'left'))
    // Sans motif choisi, la liste mélange tout : on ne propose pas de la jeter en bloc.
    if (n && all.why) a.push(button(T('Tout mettre à la corbeille ({n})', {n: nf.format(n)}), async () =>
      await ask(T('Mettre {n} à la corbeille ?', {n: plural(n)}), T('Vous pourrez les restaurer depuis la corbeille.') + ' ' + T('Les images arrivées depuis ne sont pas concernées.'), T('Mettre à la corbeille')) && run('trash', all, T('Mise à la corbeille')), 'primary', 'bin', T('Toute la liste, y compris les images non affichées. Les filtres sont respectés')))
  }
  else if (total) {
    // L'action porte sur la liste affichée : ce qui est arrivé depuis reste en place.
    const all = {tab, shown: listed.list, ...filters()}, total = listed.count, later = ' ' + T('Les images arrivées depuis ne sont pas concernées.')
    const spared = listed.favorites || 0
    if (tab === 'keep' || tab === 'archive') a.push(button(T('Ménage'), () => go(`tidy-${tab}`), '', 'disk', T('Chercher les images de peu d\'intérêt, pour faire de la place')))
    if (tab === 'keep') a.push(button(T('Tout archiver ({n})', {n: nf.format(total)}), async () =>
      await ask(T('Archiver {n} ?', {n: plural(total)}), T('Vous pourrez les remettre dans « À conserver » depuis les archives.') + later, T('Archiver'), false, 'archive') && run('archive', all, T('Archivage')), '', 'archive', T('Toute la liste, y compris les images non affichées. Les filtres sont respectés')))
    if (['false', 'review', 'error'].includes(tab) && total > spared) a.push(button(T('Tout mettre à la corbeille ({n})', {n: nf.format(total - spared)}), async () =>
      await ask(T('Mettre {n} à la corbeille ?', {n: plural(total - spared)}), T('Vous pourrez les restaurer depuis la corbeille.') + (spared ? ' ' + T('Vos favoris restent en place.') : '') + later, T('Mettre à la corbeille')) && run('trash', all, T('Mise à la corbeille')), tab === 'false' ? 'primary' : '', 'bin', T('Toute la liste, y compris les images non affichées. Les filtres sont respectés')))
    if (tab === 'trash') {
      a.push(button(T('Tout restaurer'), async () => await ask(T('Restaurer {n} ?', {n: plural(total)}), T('Elles seront classées « à conserver ».') + later, T('Restaurer'), false, 'undo') && run('restore', all, T('Restauration')), '', 'undo', T('Remettre toute la liste à sa place')))
      if (isAdmin()) a.push(button(T('Vider ({n})', {n: nf.format(total)}), async () => await ask(T('Supprimer {n} ?', {n: plural(total)}), PURGE_TEXT + later, T('Supprimer définitivement'), true) && run('purge', all, T('Suppression définitive')), 'danger', 'bin', T('Supprimer définitivement toute la liste')))
    }
  }
  $('actions').replaceChildren(...a); checkDays()
}

function options(select, first, values, label = v => v) {
  const signature = JSON.stringify(values)
  if (select.dataset.values === signature) return
  const old = select.value; select.dataset.values = signature
  select.replaceChildren(el('option', {value: first, textContent: select.id !== 'folder' ? T('Toutes') : T('Tous')}), ...values.map(v => el('option', {value: v, textContent: label(v)})))
  if (values.includes(old)) select.value = old
}

// Dans une liste, une touche vaut un clic sur le bouton du même nom. Sans sélection, rien ne bouge.
addEventListener('keydown', e => {
  if ($('gallery').hidden || e.altKey || e.repeat || e.defaultPrevented || document.querySelector('dialog[open]')) return
  if (e.target.closest?.('input:not([type=checkbox]), select, textarea')) return
  const key = e.key.length === 1 ? e.key.toLowerCase() : e.key
  if (e.ctrlKey || e.metaKey) {
    if (key !== 'a' || e.shiftKey || !items.length) return
    e.preventDefault(); for (const i of items.flatMap(idsOf)) selected.add(i)
    return render()
  }
  const b = selected.size && [...$('actions').querySelectorAll('[data-key]')].find(b => b.dataset.key === key)
  if (b && !acting) { e.preventDefault(); b.click() }
})
async function go(k) { tab = k; await Promise.all([refresh(), load()]) }

async function refresh() {
  stats = await api('stats')
  if (jobs.size) finished().catch(e => toast(e.message))
  $('hint').textContent = TABS.find(t => t[0] === tab)[2] + (tab === 'false' && stats.refused ? ' ' + T('Mise à la corbeille automatique en échec pour {n} ({reason}). Nouvel essai dans quelques minutes.', {n: plural(stats.refused.count), reason: S(stats.refused.reason)}) : '')
  updateProgress()
  $('tabs').replaceChildren(...TABS.filter(([k]) => k !== 'suggest' && !k.startsWith('tidy-') && (k !== 'error' || stats.tabs.error || tab === 'error')).map(([k, name, , symbol, tip]) => {
    const b = tipped(el('button', {onclick: guard(() => go(k))}, icon(symbol), name, ...(['dashboard', 'timeline', 'journal', 'live'].includes(k) ? [] : [el('small', {textContent: nf.format(stats.tabs[k]?.count || 0)})])), tip)
    b.setAttribute('aria-current', k === home()); return b
  }))
  options($('camera'), '', stats.cameras)
  options($('dCamera'), '', stats.cameras)
  options($('folder'), '*', stats.folders, f => /^20\d{6}$/.test(f) ? `${f.slice(6)}/${f.slice(4, 6)}/${f.slice(0, 4)}` : f || T('(racine)'))
  const s = stats.scan
  const step = s.stopping ? 'stopping' : String(s.running)
  if ($('scanBtn').dataset.on !== step) {
    $('scanBtn').dataset.on = step; $('scanBtn').disabled = s.stopping
    if (s.stopping) tipped(face($('scanBtn'), 'stop', T('Arrêt en cours…')), T("TriCam termine ce qu'il a commencé"))
    else tipped(s.running ? face($('scanBtn'), 'stop', T("Arrêter l'analyse")) : face($('scanBtn'), 'play', T('Analyser maintenant')), s.running ? T('Les images déjà analysées sont gardées') : T('Chercher et analyser les nouveaux fichiers, même hors des plages horaires'))
  }
  const t = stats.task
  if (t) $('scan').replaceChildren(el('progress', {max: Math.max(1, t.total), value: t.done}), ' ' + T('{verb} : {n}', {verb: S(t.label), n: `${nf.format(t.done)} / ${nf.format(t.total)}`}))
  else if (s.running && s.live) $('scan').textContent = T('Analyse suspendue pendant le direct')
  else if (s.phase === 'cameras') $('scan').textContent = T('Identification des caméras : {n}', {n: `${nf.format(s.done)} / ${nf.format(s.total)}`})
  else if (s.running && s.phase === 'analysing') $('scan').replaceChildren(el('progress', {max: Math.max(1, s.total), value: s.done}), ' ' + T('{n} analysées', {n: `${nf.format(s.done)} / ${nf.format(s.total)}`}) + ` (${progress(s.done, s.total)})` + (s.eta > 60 ? T(', reste {time}', {time: duration(s.eta)}) : ''))
  else $('scan').textContent = s.running ? T('Lecture des dossiers : {n}…', {n: plural(s.total)}) : s.halted ? T('Analyse arrêtée à distance') : S(s.message) || (s.resumes && (s.paused || !s.finished_at) ? T('En pause, reprise à {time}', {time: s.resumes}) : '') || (s.finished_at ? T('Dernière analyse à {time}', {time: new Date(s.finished_at * 1000).toLocaleTimeString(LOCALE, {timeStyle: 'short'})}) : '')
}

// ---------- visionneuse ----------
function show(n) {
  current = n
  const it = items[n], img = $('vImg')
  $('vTitle').replaceChildren(`${when(it)} · ${it.camera} · `, ...whyParts(it), ` · ${it.path}` + (it.ids ? ` · ${T('groupe de {n}', {n: plural(it.ids.length)})}` : ''))
  $('vHeld').textContent = it.dull ? T('Proposée au ménage : {text}', {text: dull(it)}) : tab === 'false' && it.held ? T('Pourquoi elle est encore ici : {text}', {text: heldText(it)}) : ''; $('vHeld').hidden = !$('vHeld').textContent
  stopVideo(); resetZoom(); $('boxes').replaceChildren(); $('frame').style.visibility = 'hidden'
  img.onload = () => { $('frame').style.visibility = ''; fit(); $('boxes').replaceChildren(...it.boxes.filter(b => b[1] >= .15).map(([k, s, x1, y1, x2, y2, off]) => {
    const i = el('i', {className: off ? 'off' : ''}, el('b', {textContent: `${NAMES[k]} ${pct(Math.round(s * 100))}${off ? ` (${off === 2 ? T('trop petit : {n}', {n: pct(Math.round(Math.max(x2 - x1, y2 - y1) * 100))}) : T('ignorée')})` : ''}`}))
    if (!off) i.style.borderColor = i.firstChild.style.background = tint(s)
    Object.assign(i.style, {left: x1 * 100 + '%', top: y1 * 100 + '%', width: (x2 - x1) * 100 + '%', height: (y2 - y1) * 100 + '%'}); return i })) }
  img.onerror = () => { $('vTitle').textContent = T("Impossible d'afficher {path}", {path: it.path}) }
  img.src = `api/image/${it.id}`; img.alt = T('Image du {date}', {date: when(it)})
  const act = it.media === 'video' && !it.error ? [button(T('Lire la vidéo (Espace)'), () => playVideo(it), '', 'play', T('Lecture et pause'))] : []
  if (tab === 'trash') act.push(button(T('Restaurer (G)'), () => decide('restore'), 'primary', 'undo', T('Remettre cette image à sa place')))
  else if (tab === 'suggest') act.push(starButton(it, true), button(T('Ne plus proposer (N)'), () => refuse(), '', 'cross', T('Passer à la suivante. Cette image reste à sa place')))
  else if (tidying()) act.push(starButton(it, true), button(T('Garder (G)'), () => refuse(), '', 'check', T('Passer à la suivante. Cette image ne sera plus proposée au ménage')), button(T('Corbeille (Suppr)'), () => decide('trash'), 'primary', 'bin', T('Récupérables depuis la corbeille. TriCam n\'en apprend rien')))
  else if (tab !== 'error') act.push(starButton(it, true), ...(tab === 'archive' ? [button(T('Remettre dans « À conserver » (G)'), () => decide('unarchive'), '', 'undo', T('Sortir cette image des archives'))]
    : [button(T('À conserver (G)'), () => decide('keep'), '', 'check', T('Garder cette image et passer à la suivante'))]), ...(tab === 'keep' ? [button(T('Archiver (A)'), () => decide('archive'), 'primary', 'archive', T('Ranger cette image et passer à la suivante'))] : []), button(T('Corbeille (Suppr)'), () => decide('trash'), tab === 'keep' ? '' : 'primary', 'bin', T('Écarter cette image et passer à la suivante')),
    ...!isAdmin() ? [] : [button(T('Ignorer cet endroit…'), () => openZones(it.camera, it, it.boxes.find(b => !b[6] && b[1] >= .15)), '', 'mask', T('Ne plus compter les détections à cet endroit pour cette caméra'))])
  else act.push(button(T('Corbeille (Suppr)'), () => decide('trash'), 'primary', 'bin', T('Écarter ce fichier et passer au suivant')))
  $('vActions').replaceChildren(...act)
  if (!$('viewer').open) $('viewer').showModal()
  // Un court délai : passer vite d'une vidéo à l'autre ne doit pas toutes les faire convertir.
  if (it.media === 'video' && !it.error) autoTimer = setTimeout(() => { if (items[current] === it && $('viewer').open && !document.querySelector('dialog[open]:not(#viewer)')) playVideo(it, true) }, 300)
}
// La vidéo est convertie en MP4 par le serveur, sans perte ; H.265 dépend du navigateur.
let autoTimer
function stopVideo() {
  const v = $('vVideo')
  clearTimeout(autoTimer); v.onerror = v.onplaying = null; v.pause(); v.removeAttribute('src'); v.load(); v.hidden = true; $('frame').hidden = $('zoomBar').hidden = false
}
// auto : lancée à l'ouverture. L'image repérée reste affichée jusqu'au démarrage, et rien n'est téléchargé en cas d'échec.
function playVideo(it, auto) {
  const v = $('vVideo'), url = `api/video/${it.id}`
  if (!v.hidden) return v.paused ? v.play() : v.pause()
  clearTimeout(autoTimer)
  const reveal = () => { v.onplaying = null; v.hidden = false; $('frame').hidden = $('zoomBar').hidden = true }
  v.onerror = () => {
    stopVideo(); fit()
    if (auto) return toast(T("La vidéo n'a pas pu démarrer toute seule. « Lire la vidéo » réessaie ou la télécharge."))
    toast(T('Ce navigateur ne lit pas ce format (H.265). Le fichier MP4 se télécharge.'))
    el('a', {href: url, download: ''}).click()
  }
  if (auto) v.onplaying = reveal; else reveal()
  v.src = url
  v.play().catch(e => { if (e.name === 'NotAllowedError') reveal() }) // lecture automatique refusée : les commandes restent visibles
}
async function step(d) {
  if (current + d >= items.length && loaded() < total) await load(true)
  if (items[current + d]) show(current + d)
}
async function refuse() {
  await decline([items[current].id])
  if (items.length) show(Math.min(current, items.length - 1)); else $('viewer').close()
}
let deciding = false
async function decide(action) {
  if (deciding || !items[current]) return
  deciding = true
  try {
    const it = items[current]
    const r = action === 'keep' ? await api('override', 'POST', {ids: [it.id], value: 'keep', background: true}) : action === 'unarchive' ? await api('archive', 'POST', {ids: [it.id], value: false}) : await send(action, {ids: [it.id], background: true})
    if (!r) return
    if (r.failed) throw new Error(r.errors[0])
    follow(r.job, action === 'trash' ? T('Mise à la corbeille') : action === 'restore' ? T('Restauration') : '')
    if (action === 'keep' && (tab === 'keep' || tab === 'favorite')) { it.override = 'keep'; return step(1) }
    selected.delete(it.id); listed.count--; if (it.fav) listed.favorites--
    const next = items[current + 1]
    if (it.ids) {  // seule l'image affichée est traitée : le reste du groupe reste en place
      const ids = it.ids.filter(i => i !== it.id), left = (await api('images?' + new URLSearchParams({tab, batch: it.batch, limit: 1, ...filters()}))).items[0]
      if (left) items.splice(current, 1, {...left, ...(ids.length > 1 && {ids})}); else { items.splice(current, 1); total-- }
    } else {
      items.splice(current, 1)
      if (it.first && next?.inside) { delete next.inside; next.first = it.first } else if (!it.inside) total--
    }
    if (!items.length && total) await load()
    render(); summary()
    if (items.length) show(Math.min(current, items.length - 1)); else $('viewer').close()
  } finally { deciding = false }
}
// Une touche Entrée restée enfoncée ne doit pas confirmer à peine la question posée.
$('confirm').onkeydown = e => { if (e.key === 'Enter' && e.repeat) e.preventDefault() }
// Cadres autour des détections : le choix vaut pour toutes les images, sur ce navigateur.
function frames(on) {
  localStorage.setItem('tricam-frames', on ? '1' : '0'); $('boxes').hidden = !on
  tipped(face($('boxesBtn'), on ? 'hide' : 'eye', on ? T('Masquer les cadres') : T('Afficher les cadres')), T('Cadres autour des détections (touche C)'))
}
$('boxesBtn').onclick = () => frames($('boxes').hidden)
frames(localStorage.getItem('tricam-frames') !== '0')
$('viewer').onclick = guard(async e => {
  const v = e.target.closest('[data-v]')?.dataset.v
  if (v === 'close') $('viewer').close(); else if (v) await step(v === 'next' ? 1 : -1)
})
$('viewer').onkeydown = guard(async e => {
  if (e.key === ' ' && items[current]?.media === 'video' && !items[current].error) { e.preventDefault(); playVideo(items[current]) }
  else if ('+=-0'.includes(e.key) && !e.ctrlKey && !e.metaKey) zoomTo(e.key === '0' ? 1 : e.key === '-' ? zoomK / 1.5 : zoomK * 1.5)
  else if (e.key.toLowerCase() === 'e' && !e.ctrlKey && !e.metaKey) openEditor(items[current])
  else if (e.key.toLowerCase() === 'p' && !e.ctrlKey && !e.metaKey) await shareOriginal(items[current])
  else if (e.key.toLowerCase() === 'c' && !e.ctrlKey && !e.metaKey) frames($('boxes').hidden)
  else if (e.key === 'ArrowRight') await step(1)
  else if (e.key === 'ArrowLeft') await step(-1)
  else if (tab === 'suggest') { // les autres touches déplaceraient l'image
    if (e.key.toLowerCase() === 'f' && !e.ctrlKey && !e.metaKey && !e.repeat) await favorite(items[current])
    else if (e.key.toLowerCase() === 'n' && !e.ctrlKey && !e.metaKey && !e.repeat) await refuse()
  }
  else if (tidying() && e.key.toLowerCase() === 'g') { if (!e.ctrlKey && !e.metaKey && !e.repeat) await refuse() }
  else if (e.key.toLowerCase() === 'g' && tab !== 'error') await decide({trash: 'restore', archive: 'unarchive'}[tab] || 'keep')
  else if (e.key.toLowerCase() === 'a' && tab === 'keep' && !e.ctrlKey && !e.metaKey) await decide('archive')
  else if (e.key.toLowerCase() === 'f' && starred() && !e.ctrlKey && !e.metaKey && !e.repeat) await favorite(items[current])
  else if (e.key === 'Delete' && tab !== 'trash') await decide('trash')
})
// Après la visionneuse, la liste n'est rechargée que s'il n'y a rien à perdre : sélection, groupe déplié ou suite affichée.
$('viewer').onclose = guard(async () => {
  stopVideo()
  if (selected.size || loaded() > PAGE || items.some(i => i.first)) render(); else await load()
})
addEventListener('resize', () => $('viewer').open && fit())

face($('langBtn'), 'globe', LANG === 'en' ? 'Français' : 'English')
tipped($('langBtn'), LANG === 'en' ? "Afficher l'interface en français" : 'Switch the interface to English')
$('langBtn').onclick = guard(async () => {
  const language = LANG === 'en' ? 'fr' : 'en'
  // La langue d'un utilisateur n'engage que lui ; celle d'un administrateur sert aussi aux alertes.
  if (isAdmin()) saveLook(await api('settings', 'PUT', {...await api('settings'), language}))
  else { await api('me', 'PUT', {language}); saveLook(await api('settings')) }
  followLanguage()
})
$('tidyBar').onchange = guard(() => load())
$('streetBtn').onclick = guard(() => {
  const camera = $('camera').value || (stats.cameras.length === 1 && stats.cameras[0])
  return camera ? openZones(camera, null, null, true) : toast(T('Choisissez d\'abord une caméra dans le filtre « Caméra ».'))
})
$('scanBtn').onclick = guard(async () => { await api(stats.scan.running ? 'scan/stop' : 'scan', 'POST'); await refresh() })
// Par ressemblance ou par moment : les deux à la fois éloigneraient une photo de la vidéo prise avec elle.
$('grouped').checked = localStorage.getItem('tricam-grouped') === '1'
$('moments').checked = !$('grouped').checked && localStorage.getItem('tricam-moments') === '1'
const regroup = other => guard(() => {
  $(other).checked = false
  localStorage.setItem('tricam-grouped', $('grouped').checked ? '1' : '0'); localStorage.setItem('tricam-moments', $('moments').checked ? '1' : '0')
  return load()
})
$('grouped').onchange = regroup('moments'); $('moments').onchange = regroup('grouped')
$('camera').onchange = $('folder').onchange = $('media').onchange = $('subject').onchange = guard(() => load())
const idle = () => !selected.size && !document.querySelector('dialog[open]') && loaded() <= PAGE && !items.some(i => i.first) && scrollY < 200
async function tick() {
  try {
    await refresh()
    const running = stats.scan.running
    // Ne recharge pas la grille pendant une sélection ou une lecture en cours.
    if ((running || wasRunning) && idle()) await load(false, true)
    wasRunning = running
  } catch (e) { $('scan').textContent = T('Connexion perdue : {reason}', {reason: e.message}) }
  setTimeout(tick, stats?.scan.running ? 3000 : 15000)
}
// Les scripts suivants doivent être arrivés : load() s'en sert.
addEventListener('DOMContentLoaded', () => guard(async () => { await loadMe(); await refresh(); await load(); await loadVersion(); const split = currentLook.split_days; saveLook(await api('settings')); if (currentLook.split_days !== split && items.length) render(); followLanguage() })().finally(() => setTimeout(tick, 2000)))
