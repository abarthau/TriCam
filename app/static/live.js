'use strict'
// Onglet Direct. Toutes les caméras arrivent par une seule connexion : un navigateur n'en ouvre que six par site.
let liveCams = [], liveOne = null, liveRun = null, liveKey = ''
const liveTiles = new Map()

async function loadLive() {
  const cams = await api('live')
  if (tab !== 'live') return
  const key = JSON.stringify(cams)
  if (key === liveKey && liveRun) return // rafraîchissement automatique : la lecture continue
  liveKey = key; liveCams = cams
  if (!cams.some(c => c.id === liveOne)) liveOne = null
  showLive()
}
function stopLive() { liveRun?.abort(); liveRun = null; phoneApp?.awake(false) }

function liveTile(c, k) {
  const canvas = el('canvas', {width: 16, height: 9}), state = el('span', {className: 'liveState', textContent: T('Connexion…')}), alone = liveOne === c.id
  canvas.setAttribute('role', 'img'); canvas.setAttribute('aria-label', T('Direct : {name}', {name: c.name})); state.setAttribute('role', 'status')
  const box = el('div', {className: 'liveTile'}, canvas, state, el('span', {className: 'liveName', textContent: c.name}))
  if (!alone && liveCams.length > 1) box.append(tipped(el('button', {className: 'liveOpen', onclick: () => { liveOne = c.id; showLive() }, ariaLabel: T('Agrandir {name}', {name: c.name})}), T('Voir cette caméra en grand')))
  liveTiles.set(k, {canvas, state, box, next: null, busy: false, live: false})
  return box
}
function showLive() {
  stopLive(); liveTiles.clear()
  const shown = liveOne ? liveCams.filter(c => c.id === liveOne) : liveCams
  $('lGrid').className = shown.length === 1 ? 'alone' : ''
  $('lGrid').replaceChildren(...shown.map(liveTile), ...(liveCams.length ? [] : [el('div', {className: 'empty'}, el('p', {textContent: T('Aucune caméra en direct pour le moment.')}), button(T('Ajouter une caméra'), () => openSettings(panes.indexOf($('addLive').closest('.pane'))), 'primary', 'plus'))]))
  $('lBar').replaceChildren(...(liveOne ? [button(T('Toutes les caméras'), () => { liveOne = null; showLive() }, '', 'left')] : []), ...(shown.length === 1 ? [
    button(T("Enregistrer l'image"), saveLive, '', 'down', T('Une photo de ce qui est affiché')), button(T('Plein écran'), () => $('lGrid').requestFullscreen(), '', 'zoom')] : []))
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
          if (data[at + 1]) liveState(data[at], ...JSON.parse(new TextDecoder().decode(body))); else { pause = 1000; liveFrame(data[at], body) }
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
      if (t.canvas.width !== image.width || t.canvas.height !== image.height) Object.assign(t.canvas, {width: image.width, height: image.height})
      t.canvas.getContext('2d').drawImage(image, 0, 0); image.close(); t.live = true
    } catch { /* image abîmée : la suivante arrive */ }
  }
  t.busy = false
}
// Rien n'est lu quand la page n'est pas visible.
document.addEventListener('visibilitychange', () => { if (tab === 'live' && liveCams.length) document.hidden ? stopLive() : showLive() })
addEventListener('keydown', e => { if (e.key === 'Escape' && tab === 'live' && liveOne && !document.fullscreenElement && !document.querySelector('dialog[open]')) { liveOne = null; showLive() } })
