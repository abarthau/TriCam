'use strict'
// Onglet Direct : lecture, pilotage et sujets vus par les caméras surveillées.
// Toutes les caméras arrivent par une seule connexion : un navigateur n'en ouvre que six par site.
let liveCams = [], liveOff = false, liveOne = null, liveRun = null, liveKey = ''
const liveTiles = new Map()

async function loadLive() {
  const all = await api('live'), cams = all.filter(c => c.on)
  liveOff = all.length > cams.length
  if (tab !== 'live') return
  liveSeen(cams).catch(() => {}) // la lecture n'attend pas cette liste
  const key = JSON.stringify(cams)
  if (key === liveKey && liveRun) return // rafraîchissement automatique : la lecture continue
  liveKey = key; liveCams = cams
  if (!cams.some(c => c.id === liveOne)) liveOne = null
  showLive()
}
function stopLive() { liveRun?.abort(); liveRun = null; phoneApp?.awake(false) }

function liveTile(c, k) {
  const canvas = el('canvas', {width: 16, height: 9}), frames = el('canvas', {className: 'liveFrames', width: 16, height: 9, ariaHidden: 'true'}), state = el('span', {className: 'liveState', textContent: T('Connexion…')}), alone = liveOne === c.id
  canvas.setAttribute('role', 'img'); canvas.setAttribute('aria-label', T('Direct : {name}', {name: c.name})); state.setAttribute('role', 'status')
  const box = el('div', {className: 'liveTile'}, canvas, frames, state, el('span', {className: 'liveName', textContent: c.name}))
  if (!alone && liveCams.length > 1) box.append(tipped(el('button', {className: 'liveOpen', onclick: () => { liveOne = c.id; showLive() }, ariaLabel: T('Agrandir {name}', {name: c.name})}), T('Voir cette caméra en grand')))
  liveTiles.set(k, {canvas, frames, state, box, next: null, busy: false, live: false})
  return box
}
function showLive() {
  stopLive(); liveTiles.clear()
  const shown = liveOne ? liveCams.filter(c => c.id === liveOne) : liveCams
  $('lGrid').className = shown.length === 1 ? 'alone' : ''
  $('lGrid').replaceChildren(...shown.map(liveTile), ...(liveCams.length ? [] : [el('div', {className: 'empty'}, el('p', {textContent: liveOff ? T('Toutes vos caméras sont désactivées.') : T('Aucune caméra en direct pour le moment.')}), button(liveOff ? T('Choisir les caméras') : T('Ajouter une caméra'), () => openSettings(panes.indexOf($('addLive').closest('.pane'))), 'primary', liveOff ? 'camera' : 'plus'))]))
  $('lBar').replaceChildren(...(liveOne ? [button(T('Toutes les caméras'), () => { liveOne = null; showLive() }, '', 'left')] : []), ...(shown.length === 1 ? [
    button(T("Enregistrer l'image"), saveLive, '', 'down', T('Une photo de ce qui est affiché')), button(T('Plein écran'), () => $('lGrid').requestFullscreen(), '', 'zoom')] : []))
  if (shown.length === 1 && shown[0].steer) { $('lGrid').append(livePad(shown[0])); livePresets(shown[0]) }
  if (shown.length && !document.hidden) followLive(shown, shown.length === 1)
}
async function saveLive() {
  const t = liveTiles.get(0), name = (liveOne ? liveCams.find(c => c.id === liveOne) : liveCams[0]).name
  if (!t?.live) return toast(T("Aucune image reçue pour l'instant."))
  const d = new Date()
  const at = `${d.getFullYear()}${two(d.getMonth() + 1)}${two(d.getDate())}-${two(d.getHours())}${two(d.getMinutes())}${two(d.getSeconds())}`
  await saveFile(await new Promise(done => t.canvas.toBlob(done, 'image/jpeg', .95)), `${name.replace(/[^\p{L}\p{N}_-]+/gu, '-')}-${at}.jpg`)
}

// Lit la suite de messages : rang de la caméra, genre, taille, contenu. Reprend seule après une coupure.
async function followLive(shown, large) {
  const run = liveRun = new AbortController()
  phoneApp?.awake(true)
  setTimeout(() => { if (liveRun === run) refresh().catch(() => {}) }, 1200) // montre vite que l'analyse est suspendue
  for (let pause = 1000; !run.signal.aborted; pause = Math.min(pause * 2, 15000)) {
    try {
      const r = await fetch('api/live/stream?' + new URLSearchParams({ids: shown.map(c => c.id).join(','), large}), {headers: {'X-TriCam': '1'}, signal: run.signal})
      if (!r.ok) throw new Error(r.statusText)
      const reader = r.body.getReader(); let rest = new Uint8Array(0)
      for (;;) {
        const {done, value} = await reader.read()
        if (done) break
        const data = new Uint8Array(rest.length + value.length); data.set(rest); data.set(value, rest.length)
        let at = 0
        while (data.length - at >= 6) {
          const size = new DataView(data.buffer, at + 2, 4).getUint32(0)
          if (data.length - at - 6 < size) break
          const body = data.slice(at + 6, at + 6 + size)
          if (data[at + 1] === 2) liveBoxes(data[at], JSON.parse(new TextDecoder().decode(body))); else if (data[at + 1]) liveState(data[at], ...JSON.parse(new TextDecoder().decode(body))); else { pause = 1000; liveFrame(data[at], body) }
          at += 6 + size
        }
        rest = data.slice(at)
      }
    } catch { if (run.signal.aborted) return }
    for (const k of liveTiles.keys()) if (liveRun === run) liveState(k, 'error', T('Connexion perdue'))
    await new Promise(done => setTimeout(done, pause))
  }
}
function liveState(k, state, text) {
  const t = liveTiles.get(k)
  if (!t) return
  t.box.classList.toggle('off', state !== 'ok')
  t.state.textContent = state === 'ok' ? '' : state === 'error' ? S(text) : T('Connexion…')
}
// Si le navigateur ne suit pas, seule la dernière image compte.
async function liveFrame(k, jpeg) {
  const t = liveTiles.get(k)
  if (!t) return
  t.next = jpeg
  if (t.busy) return
  t.busy = true
  while (t.next) {
    const blob = new Blob([t.next], {type: 'image/jpeg'}); t.next = null
    try {
      const image = await createImageBitmap(blob)
      if (t.canvas.width !== image.width || t.canvas.height !== image.height) for (const x of [t.canvas, t.frames]) Object.assign(x, {width: image.width, height: image.height})
      t.canvas.getContext('2d').drawImage(image, 0, 0); image.close(); t.live = true
    } catch { /* image abîmée : la suivante arrive */ }
  }
  t.busy = false
}

// ---------- pilotage ONVIF ----------
// La caméra bouge tant que le bouton est tenu. Au clavier, une pression donne un petit mouvement.
function livePad(c) {
  const steps = c.steer === 'dlink', send = (what, body = {}) => api(`live/${c.id}/${what}`, 'POST', body)
  const key = (symbol, label, way, cls) => {
    let going = null, again = 0
    // Une D-Link avance d'un pas par ordre : on les enchaîne tant que le bouton est tenu.
    const step = async () => { await going; if (going) { going = send('move', way).catch(e => { toast(e.message); clearInterval(again) }) } }
    const start = () => { if (steps && !going) again = setInterval(step, 700); going ||= send('move', way).catch(e => { toast(e.message) }) }
    // L'arrêt part toujours après la réponse au départ, jamais avant.
    const end = async () => { if (!going) return; const first = going; going = null; clearInterval(again); await first; if (!steps) await send('stop').catch(() => send('stop')).catch(e => toast(e.message)) }
    const b = el('button', {type: 'button', className: cls, ariaLabel: label}, ...(ICONS[symbol] ? [icon(symbol)] : [symbol]))
    b.onpointerdown = e => { if (e.button) return; b.setPointerCapture(e.pointerId); start() }
    b.onpointerup = b.onpointercancel = b.onlostpointercapture = end
    b.oncontextmenu = e => e.preventDefault()
    b.onclick = async e => { if (e.detail === 0 && !going) { start(); await new Promise(done => setTimeout(done, 400)); await end() } }
    return b
  }
  const pad = el('div', {className: 'livePad'}, key('up', T('Vers le haut'), {tilt: .5}, 'up'), key('left', T('Vers la gauche'), {pan: -.5}, 'left'), key('right', T('Vers la droite'), {pan: .5}, 'right'),
    key('down', T('Vers le bas'), {tilt: -.5}, 'down'),
    ...(steps ? [] : [key('−', T('Zoom arrière'), {zoom: -.5}, 'out'), key('+', T('Zoom avant'), {zoom: .5}, 'in')]))
  pad.setAttribute('role', 'group'); pad.setAttribute('aria-label', T('Orienter {name}', {name: c.name}))
  return pad
}
async function livePresets(c) {
  const list = await api(`live/${c.id}/presets`).catch(() => [])
  if (!list.length || !(liveOne === c.id || liveCams.length === 1) || $('lPlaces')) return
  const pick = el('select', {id: 'lPlaces'}, el('option', {value: '', textContent: T('Aller à…')}), ...list.map(p => el('option', {value: p.token, textContent: S(p.name)})))
  pick.setAttribute('aria-label', T('Positions enregistrées dans la caméra'))
  pick.onchange = guard(async () => { const token = pick.value; pick.value = ''; if (token) await api(`live/${c.id}/presets`, 'POST', {token}) })
  $('lBar').append(pick)
}

// ---------- détection en direct ----------
function drawBoxes(canvas, boxes) {
  const x = canvas.getContext('2d'), {width: w, height: h} = canvas, unit = Math.max(w / 640, .5)
  x.clearRect(0, 0, w, h); x.font = `600 ${15 * unit}px system-ui`; x.textBaseline = 'top'
  for (const [group, x1, y1, x2, y2] of boxes) {
    const text = GROUPS[group], wide = x.measureText(text).width + 10 * unit, top = Math.max(0, y1 * h - 21 * unit)
    x.lineWidth = 5 * unit; x.strokeStyle = '#000a'; x.strokeRect(x1 * w, y1 * h, (x2 - x1) * w, (y2 - y1) * h)
    x.lineWidth = 2.5 * unit; x.strokeStyle = '#ffd34d'; x.strokeRect(x1 * w, y1 * h, (x2 - x1) * w, (y2 - y1) * h)
    x.fillStyle = '#ffd34d'; x.fillRect(Math.min(x1 * w, w - wide), top, wide, 21 * unit)
    x.fillStyle = '#17211e'; x.fillText(text, Math.min(x1 * w, w - wide) + 5 * unit, top + 3 * unit)
  }
}
let seenKey = '', seenTimer = 0
function liveBoxes(k, boxes) {
  const t = liveTiles.get(k)
  if (t) drawBoxes(t.frames, boxes)
  if (boxes.length && !seenTimer) seenTimer = setTimeout(() => { seenTimer = 0; if (tab === 'live') liveSeen(liveCams).catch(() => {}) }, 1500)
}
setInterval(() => { if (tab === 'live' && liveRun) liveSeen(liveCams).catch(() => {}) }, 8000)
async function liveSeen(cams) {
  const {cameras, items} = await api('sightings'), names = Object.fromEntries(cams.map(c => [c.id, c.name]))
  $('lSeen').hidden = !items.length && !Object.keys(cameras).length; $('seenClear').hidden = !items.length || !isAdmin()
  $('lNotes').replaceChildren(...Object.entries(cameras).map(([id, c]) => {
    const what = c.state === 'error' ? S(c.text) : c.state === 'asleep' ? T('en attente d\'un mouvement signalé par la caméra') : c.state === 'ok' ? T('surveillance en cours') : T('Connexion…')
    return el('p', {className: c.state === 'error' ? 'bad' : ''}, el('b', {textContent: names[id] || id}), ` : ${what}`, ...(c.signal === false ? [` (${T('signal de la caméra indisponible, le flux est lu en permanence')})`] : []))
  }))
  const key = JSON.stringify(items.map(i => i.id))
  if (key === seenKey && $('lItems').childElementCount) return
  seenKey = key
  $('lItems').replaceChildren(...items.map(i => {
    const what = i.subjects.map(s => GROUPS[s]).join(', '), when = WHEN.format(i.at * 1000)
    return el('button', {type: 'button', className: 'seenItem', onclick: () => showSeen(i, `${what} : ${i.camera}, ${when}`)}, el('img', {src: `api/sightings/${i.id}`, alt: '', loading: 'lazy'}), el('b', {textContent: what}), el('span', {textContent: `${i.camera}, ${when}`}))
  }), ...(items.length ? [] : [el('p', {className: 'help', textContent: T('Rien vu pour le moment.')})]))
}
async function showSeen(item, title) {
  $('seenTitle').textContent = title; $('seenImg').src = `api/sightings/${item.id}`; $('seenImg').alt = title
  await $('seenImg').decode().catch(() => {})
  Object.assign($('seenBoxes'), {width: $('seenImg').naturalWidth || 16, height: $('seenImg').naturalHeight || 9})
  drawBoxes($('seenBoxes'), item.boxes.map(b => [b[0], ...b.slice(2, 6)]))
  $('seen').showModal()
}
$('seenClose').onclick = () => $('seen').close()
$('seenClear').onclick = guard(async () => {
  if (!await ask(T('Effacer les images vues en direct ?'), T('Les fichiers de vos caméras ne changent pas.'), T('Tout effacer'), true)) return
  await api('sightings', 'DELETE'); seenKey = ''; await liveSeen(liveCams)
})

// Rien n'est lu quand la page n'est pas visible.
document.addEventListener('visibilitychange', () => { if (tab === 'live' && liveCams.length) document.hidden ? stopLive() : showLive() })
addEventListener('keydown', e => { if (e.key === 'Escape' && tab === 'live' && liveOne && !document.fullscreenElement && !document.querySelector('dialog[open]')) { liveOne = null; showLive() } })
