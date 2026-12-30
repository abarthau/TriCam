'use strict'

const TABS = [
  ['dashboard', 'Tableau de bord', ''],
  ['false', 'Faux positifs', "Aucun sujet détecté. Parcourez la liste, puis mettez-la à la corbeille."],
  ['review', 'À vérifier', "Détection incertaine, ou image prise juste avant ou après une image à conserver."],
  ['keep', 'À conserver', "Un sujet a été détecté. Cliquez sur les photos pour les sélectionner (Maj + clic pour une série), ou sur « Agrandir » pour les voir en grand."],
  ['trash', 'Corbeille', "Les fichiers sont dans le dossier .tricam-corbeille du partage. L'espace est libéré quand vous la videz."],
  ['journal', 'Journal', ''],
  ['error', 'Illisibles', "Fichiers corrompus ou incomplets. TriCam n'y touche pas."],
]
const NAMES = {person: 'personne', vehicle: 'véhicule', animal: 'animal'}
const PAGE = 100
let tab = 'dashboard', items = [], total = 0, stats = null, listed = {}, selected = new Set(), lastPick = null, current = -1, request = 0, wasRunning = false

const nf = new Intl.NumberFormat('fr-FR')
const plural = n => `${nf.format(n)} image${n > 1 ? 's' : ''}`
function bytes(b) {
  const u = ['o', 'Ko', 'Mo', 'Go', 'To']; let i = 0
  while (b >= 1024 && i < 4) { b /= 1024; i++ }
  return `${b.toLocaleString('fr-FR', {maximumFractionDigits: b < 10 && i ? 1 : 0})} ${u[i]}`
}
async function api(url, method = 'GET', body) {
  const r = await fetch('api/' + url, {method, headers: {'X-TriCam': '1', 'Content-Type': 'application/json'}, body: body && JSON.stringify(body)})
  if (!r.ok) {
    const e = await r.json().catch(() => ({}))
    throw new Error(typeof e.detail === 'string' ? e.detail : `Erreur ${r.status}`)
  }
  return r.json()
}
const duration = s => s >= 5400 ? `environ ${Math.round(s / 3600)} h` : `environ ${Math.round(s / 60)} min`
let toastTimer
function toast(text) {
  $('toast').textContent = text; $('toast').classList.add('on')
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $('toast').classList.remove('on'), 5000)
}
const guard = fn => async (...a) => { try { return await fn(...a) } catch (e) { toast(e.message) } }
function el(tag, props = {}, ...kids) { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n }
const button = (text, onclick, cls = '') => el('button', {textContent: text, onclick: guard(onclick), className: cls})

function ask(title, text, ok, danger) {
  $('cTitle').textContent = title; $('cText').textContent = text; $('cOk').textContent = ok
  $('cOk').className = danger ? 'danger' : 'primary'
  const d = $('confirm'); d.showModal()
  // L'événement « close » attend un rafraîchissement de l'écran : on écoute le bouton et Échap.
  return new Promise(res => { d.querySelector('form').onsubmit = e => res(e.submitter?.value === 'yes'); d.oncancel = () => res(false) })
}

const filters = () => ({...($('camera').value && {camera: $('camera').value}), ...($('folder').value !== '*' && {folder: $('folder').value}), ...($('media').value && {media: $('media').value}), ...($('subject').value && {subject: $('subject').value})})

async function load(append = false) {
  const page = {dashboard: loadDashboard, journal: loadJournal}[tab]
  $('dash').hidden = tab !== 'dashboard'; $('journal').hidden = tab !== 'journal'; $('gallery').hidden = !!page
  if (page) { items = []; selected.clear(); total = 0; return page() }
  const mine = ++request
  const r = await api('images?' + new URLSearchParams({tab, offset: append ? items.length : 0, limit: PAGE, ...filters()}))
  if (mine !== request || $('gallery').hidden) return
  if (!append) { items = []; selected.clear(); lastPick = null; listed = {list: r.list, count: r.count} }
  const known = new Set(items.map(i => i.id))
  items.push(...r.items.filter(i => !known.has(i.id)))
  total = r.count
  $('summary').textContent = `${plural(r.count)}, ${bytes(r.bytes)}`
  render()
}

function why(i) {
  if (i.error) return i.error
  if (i.override) return i.override === 'keep' ? 'Gardée par vous' : 'Écartée par vous'
  const best = Object.keys(NAMES).map(k => [k, i[k] || 0]).sort((a, b) => b[1] - a[1])[0]
  if (i.near) return "Proche d'une image à conserver"
  return best[1] < .05 ? 'Rien détecté' : `${NAMES[best[0]]} ${Math.round(best[1] * 100)} %`
}
const when = i => new Date(i.taken * 1000).toLocaleString('fr-FR', {dateStyle: 'short', timeStyle: 'medium'})

function render() {
  const g = $('grid'), clickSelects = tab === 'keep'; g.replaceChildren()
  items.forEach((it, n) => {
    const box = el('input', {type: 'checkbox', checked: selected.has(it.id)})
    box.setAttribute('aria-label', `Sélectionner ${it.path}`)
    const pick = (on, shift) => {
      const range = shift && lastPick !== null ? [Math.min(lastPick, n), Math.max(lastPick, n)] : [n, n]
      for (let k = range[0]; k <= range[1]; k++) {
        on ? selected.add(items[k].id) : selected.delete(items[k].id)
        const c = g.children[k]
        c.classList.toggle('sel', on); c.querySelector('input').checked = on
        if (clickSelects) c.querySelector('.open').setAttribute('aria-pressed', on)
      }
      lastPick = n; renderActions()
    }
    box.onclick = e => pick(box.checked, e.shiftKey)
    const open = el('button', {className: 'open', onclick: e => clickSelects ? pick(!selected.has(it.id), e.shiftKey) : show(n)}, el('img', {src: `api/thumb/${it.id}?v=${it.taken}-${it.id}`, loading: 'lazy', alt: it.error ? 'Aperçu impossible' : `Image du ${when(it)}`}))
    if (clickSelects) open.setAttribute('aria-pressed', selected.has(it.id))
    g.append(el('div', {className: 'card' + (selected.has(it.id) ? ' sel' : ''), title: it.path}, open, el('label', {className: 'pick'}, box),
      ...(clickSelects ? [el('button', {className: 'zoom', textContent: 'Agrandir', onclick: () => show(n)})] : []),
      ...(it.media === 'video' ? [el('span', {className: 'badge', textContent: `▶ ${Math.max(1, Math.round(it.duration || 0))} s`})] : []),
      el('div', {className: 'meta'}, el('div', {textContent: when(it)}), el('div', {className: 'why', textContent: why(it)}))))
  })
  if (!items.length) g.append(el('p', {className: 'empty', textContent: stats?.scan.running ? "Analyse en cours : les images arrivent ici au fur et à mesure." : 'Aucune image ici.'}))
  $('more').replaceChildren(...(items.length < total ? [button(`Afficher la suite (${nf.format(total - items.length)} restantes)`, () => load(true))] : []))
  renderActions()
}

const adjusted = r => r.adjusted?.length ? ` Seuils ajustés : ${r.adjusted.join(' ; ')}.` : ''
async function run(url, body, verb) {
  const watch = setInterval(() => refresh().catch(() => {}), 1500) // avancement des grosses sélections
  let r
  try { r = await api(url, 'POST', body) } catch (e) { await load().catch(() => {}); throw e } finally { clearInterval(watch) }
  toast(`${verb} : ${plural(r.done)}${r.failed ? `, ${r.failed} en échec : ${r.errors[0]}` : '.'}${adjusted(r)}`)
  await refresh(); await load()
}
const mark = async (ids, value) => { const r = await api('override', 'POST', {ids, value}); toast((value === 'keep' ? 'Classement : à conserver.' : 'Classement : faux positif.') + adjusted(r)); await refresh(); await load() }
const PURGE_TEXT = 'Les fichiers seront supprimés définitivement. Cette action est irréversible.'

function renderActions() {
  const ids = [...selected], a = []
  if (ids.length) {
    a.push(button('Désélectionner', () => { selected.clear(); render() }))
    if (tab === 'trash') {
      a.push(button(`Restaurer (${ids.length})`, () => run('restore', {ids}, 'Restauration'), 'primary'))
      a.push(button(`Supprimer définitivement (${ids.length})`, async () => await ask(`Supprimer ${plural(ids.length)} ?`, PURGE_TEXT, 'Supprimer définitivement', true) && run('purge', {ids}, 'Suppression définitive'), 'danger'))
    } else if (tab !== 'error') {
      if (tab !== 'keep') a.push(button(`À conserver (${ids.length})`, () => mark(ids, 'keep')))
      if (tab !== 'false') a.push(button(`Faux positif (${ids.length})`, () => mark(ids, 'false')))
      a.push(button(`Mettre à la corbeille (${ids.length})`, () => run('trash', {ids}, 'Mise à la corbeille'), 'primary'))
    }
  } else if (total) {
    // L'action porte sur la liste affichée : ce qui est arrivé depuis reste en place.
    const all = {tab, shown: listed.list, ...filters()}, total = listed.count, later = ' Les images arrivées depuis ne sont pas concernées.'
    if (tab === 'false' || tab === 'review') a.push(button(`Tout mettre à la corbeille (${nf.format(total)})`, async () =>
      await ask(`Mettre ${plural(total)} à la corbeille ?`, 'Vous pourrez les restaurer depuis la corbeille.' + later, 'Mettre à la corbeille') && run('trash', all, 'Mise à la corbeille'), tab === 'false' ? 'primary' : ''))
    if (tab === 'trash') {
      a.push(button('Tout restaurer', async () => await ask(`Restaurer ${plural(total)} ?`, 'Elles seront classées « à conserver ».' + later, 'Restaurer') && run('restore', all, 'Restauration')))
      a.push(button(`Vider (${nf.format(total)})`, async () => await ask(`Supprimer ${plural(total)} ?`, PURGE_TEXT + later, 'Supprimer définitivement', true) && run('purge', all, 'Suppression définitive'), 'danger'))
    }
  }
  $('actions').replaceChildren(...a)
}

function options(select, first, values, label = v => v) {
  const signature = JSON.stringify(values)
  if (select.dataset.values === signature) return
  const old = select.value; select.dataset.values = signature
  select.replaceChildren(el('option', {value: first, textContent: select.id !== 'folder' ? 'Toutes' : 'Tous'}), ...values.map(v => el('option', {value: v, textContent: label(v)})))
  if (values.includes(old)) select.value = old
}

async function go(k) { tab = k; $('hint').textContent = TABS.find(t => t[0] === k)[2]; await refresh(); await load() }

async function refresh() {
  stats = await api('stats')
  $('tabs').replaceChildren(...TABS.filter(([k]) => k !== 'error' || stats.tabs.error || tab === 'error').map(([k, name]) => {
    const b = el('button', {onclick: guard(() => go(k))}, name, ...(k === 'dashboard' || k === 'journal' ? [] : [el('small', {textContent: nf.format(stats.tabs[k]?.count || 0)})]))
    b.setAttribute('aria-current', k === tab); return b
  }))
  options($('camera'), '', stats.cameras)
  options($('dCamera'), '', stats.cameras)
  options($('folder'), '*', stats.folders, f => /^20\d{6}$/.test(f) ? `${f.slice(6)}/${f.slice(4, 6)}/${f.slice(0, 4)}` : f || '(racine)')
  const s = stats.scan
  $('scanBtn').textContent = s.running ? "Arrêter l'analyse" : 'Analyser maintenant'
  const t = stats.task
  if (t) $('scan').replaceChildren(el('progress', {max: Math.max(1, t.total), value: t.done}), ` ${t.label} : ${nf.format(t.done)} / ${nf.format(t.total)}`)
  else if (s.phase === 'cameras') $('scan').textContent = `Identification des caméras : ${nf.format(s.done)} / ${nf.format(s.total)}`
  else if (s.running && s.phase === 'analysing') $('scan').replaceChildren(el('progress', {max: Math.max(1, s.total), value: s.done}), ` ${nf.format(s.done)} / ${nf.format(s.total)} analysées${s.eta > 60 ? `, reste ${duration(s.eta)}` : ''}`)
  else $('scan').textContent = s.running ? `Lecture des dossiers : ${plural(s.total)}…` : s.message || (s.resumes && (s.paused || !s.finished_at) ? `En pause, reprise à ${s.resumes}` : '') || (s.finished_at ? `Dernière analyse à ${new Date(s.finished_at * 1000).toLocaleTimeString('fr-FR', {timeStyle: 'short'})}` : '')
}

// ---------- visionneuse ----------
function show(n) {
  current = n
  const it = items[n], img = $('vImg')
  $('vTitle').textContent = `${when(it)} · ${it.camera} · ${why(it)} · ${it.path}`
  stopVideo(); $('boxes').replaceChildren(); $('frame').style.visibility = 'hidden'
  img.onload = () => { $('frame').style.visibility = ''; fit(); $('boxes').replaceChildren(...it.boxes.filter(b => b[1] >= .15).map(([k, s, x1, y1, x2, y2]) => {
    const i = el('i', {}, el('b', {textContent: `${NAMES[k]} ${Math.round(s * 100)} %`}))
    Object.assign(i.style, {left: x1 * 100 + '%', top: y1 * 100 + '%', width: (x2 - x1) * 100 + '%', height: (y2 - y1) * 100 + '%'}); return i })) }
  img.onerror = () => { $('vTitle').textContent = `Impossible d'afficher ${it.path}` }
  img.src = `api/image/${it.id}`; img.alt = `Image du ${when(it)}`
  const act = it.media === 'video' && !it.error ? [button('Lire la vidéo (Espace)', () => playVideo(it))] : []
  if (tab === 'trash') act.push(button('Restaurer (G)', () => decide('restore'), 'primary'))
  else if (tab !== 'error') act.push(button('À conserver (G)', () => decide('keep')), button('Corbeille (Suppr)', () => decide('trash'), 'primary'))
  $('vActions').replaceChildren(...act)
  if (!$('viewer').open) $('viewer').showModal()
}
// La vidéo est convertie en MP4 par le serveur, sans perte ; H.265 dépend du navigateur.
function stopVideo() { const v = $('vVideo'); v.onerror = null; v.pause(); v.removeAttribute('src'); v.load(); v.hidden = true; $('frame').hidden = false }
function playVideo(it) {
  const v = $('vVideo'), url = `api/video/${it.id}`
  if (!v.hidden) return v.paused ? v.play() : v.pause()
  v.onerror = () => {
    stopVideo(); fit()
    toast('Ce navigateur ne lit pas ce format (H.265). Le fichier MP4 se télécharge.')
    el('a', {href: url, download: ''}).click()
  }
  v.src = url; v.hidden = false; $('frame').hidden = true
  v.play().catch(() => {})
}
function fit() {
  const img = $('vImg'), s = $('stage'), k = Math.min(s.clientWidth / img.naturalWidth, s.clientHeight / img.naturalHeight)
  $('frame').style.width = img.naturalWidth * k + 'px'; $('frame').style.height = img.naturalHeight * k + 'px'
}
async function step(d) {
  if (current + d >= items.length && items.length < total) await load(true)
  if (items[current + d]) show(current + d)
}
let deciding = false
async function decide(action) {
  if (deciding || !items[current]) return
  deciding = true
  try {
    const it = items[current]
    const r = action === 'keep' ? await api('override', 'POST', {ids: [it.id], value: 'keep'}) : await api(action, 'POST', {ids: [it.id]})
    if (r.failed) throw new Error(r.errors[0])
    if (r.adjusted?.length) toast(adjusted(r).trim())
    if (action === 'keep' && tab === 'keep') return step(1)
    items.splice(current, 1); selected.delete(it.id); total--; listed.count--
    if (!items.length && total) await load()
    render(); await refresh()
    if (items.length) show(Math.min(current, items.length - 1)); else $('viewer').close()
  } finally { deciding = false }
}
$('viewer').onclick = guard(async e => {
  const v = e.target.dataset?.v
  if (v === 'close') $('viewer').close(); else if (v) await step(v === 'next' ? 1 : -1)
})
$('viewer').onkeydown = guard(async e => {
  if (e.key === ' ' && items[current]?.media === 'video' && !items[current].error) { e.preventDefault(); playVideo(items[current]) }
  else if (e.key === 'ArrowRight') await step(1)
  else if (e.key === 'ArrowLeft') await step(-1)
  else if (e.key.toLowerCase() === 'g' && tab !== 'error') await decide(tab === 'trash' ? 'restore' : 'keep')
  else if (e.key === 'Delete' && tab !== 'trash' && tab !== 'error') await decide('trash')
})
// Recharge la liste après la visionneuse, sans perdre la sélection en cours.
$('viewer').onclose = guard(async () => {
  stopVideo()
  const kept = new Set(selected)
  await load()
  for (const i of items) if (kept.has(i.id)) selected.add(i.id)
  if (selected.size) render()
})
addEventListener('resize', () => $('viewer').open && fit())

$('scanBtn').onclick = guard(async () => { await api(stats.scan.running ? 'scan/stop' : 'scan', 'POST'); await refresh() })
$('camera').onchange = $('folder').onchange = $('media').onchange = $('subject').onchange = guard(() => load())
async function tick() {
  try {
    await refresh()
    const running = stats.scan.running
    // Ne recharge pas la grille pendant une sélection ou une lecture en cours.
    if ((running || wasRunning) && !selected.size && !document.querySelector('dialog[open]') && items.length <= PAGE && scrollY < 200) await load()
    wasRunning = running
  } catch (e) { $('scan').textContent = `Connexion perdue : ${e.message}` }
  setTimeout(tick, stats?.scan.running ? 3000 : 15000)
}
guard(async () => { await refresh(); await load(); await loadVersion(); saveLook(await api('settings')) })().finally(() => setTimeout(tick, 2000))
