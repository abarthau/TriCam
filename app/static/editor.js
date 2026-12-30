'use strict'
// Zoom de la visionneuse, retouche et partage d'une image. Le fichier d'origine n'est jamais modifié.

// ---------- zoom ----------
const MAX_ZOOM = 8, fingers = new Map()
let zoomK = 1, panX = 0, panY = 0
function fit() {
  const img = $('vImg'), s = $('stage')
  if (!img.naturalWidth) return
  const k = Math.min(s.clientWidth / img.naturalWidth, s.clientHeight / img.naturalHeight) * zoomK, w = img.naturalWidth * k, h = img.naturalHeight * k
  const limit = (v, room) => { room = Math.max(0, room) / 2; return Math.min(room, Math.max(-room, v)) }
  panX = limit(panX, w - s.clientWidth); panY = limit(panY, h - s.clientHeight)
  Object.assign($('frame').style, {width: w + 'px', height: h + 'px', transform: `translate(${panX}px,${panY}px)`})
  s.classList.toggle('zoomed', zoomK > 1)
  $('zoomLevel').textContent = pct(Math.round(zoomK * 100))
  $('zoomOut').disabled = zoomK === 1; $('zoomIn').disabled = zoomK === MAX_ZOOM
}
// Le point visé (centre de l'écran par défaut) reste en place.
function zoomTo(k, at) {
  if ($('frame').hidden) return
  k = Math.min(MAX_ZOOM, Math.max(1, k))
  const r = $('stage').getBoundingClientRect(), x = at ? at.x - r.left - r.width / 2 : 0, y = at ? at.y - r.top - r.height / 2 : 0
  panX = x - (x - panX) * k / zoomK; panY = y - (y - panY) * k / zoomK; zoomK = k; fit()
}
const resetZoom = () => { zoomK = 1; panX = panY = 0; fingers.clear() }
$('zoomIn').onclick = () => zoomTo(zoomK * 1.5)
$('zoomOut').onclick = () => zoomTo(zoomK / 1.5)
$('zoomLevel').onclick = () => zoomTo(1)
$('stage').addEventListener('wheel', e => { if ($('frame').hidden) return; e.preventDefault(); zoomTo(zoomK * Math.exp(-e.deltaY * (e.deltaMode ? .05 : .0018)), {x: e.clientX, y: e.clientY}) }, {passive: false})
$('stage').ondblclick = e => { if (!e.target.closest('button')) zoomTo(zoomK > 1 ? 1 : 2.5, {x: e.clientX, y: e.clientY}) }
$('stage').ondragstart = e => e.preventDefault()
$('stage').onpointerdown = e => {
  if ($('frame').hidden || e.button || e.target.closest('button')) return
  $('stage').setPointerCapture(e.pointerId); fingers.set(e.pointerId, {x: e.clientX, y: e.clientY})
}
$('stage').onpointermove = e => {
  const from = fingers.get(e.pointerId)
  if (!from) return
  const now = {x: e.clientX, y: e.clientY}, other = [...fingers].find(([id]) => id !== e.pointerId)?.[1]
  if (other) {  // deux doigts : écarter pour agrandir
    const gap = p => Math.max(20, Math.hypot(p.x - other.x, p.y - other.y))
    zoomTo(zoomK * gap(now) / gap(from), {x: (now.x + other.x) / 2, y: (now.y + other.y) / 2})
  } else { panX += now.x - from.x; panY += now.y - from.y; fit() }
  fingers.set(e.pointerId, now)
}
$('stage').onpointerup = $('stage').onpointercancel = e => fingers.delete(e.pointerId)

// ---------- retouche ----------
const TUNING = ['light', 'contrast', 'shadows', 'color', 'sharp'], PREVIEW = 1600
let edit = null
const slider = k => $('e-' + k)
const turned = () => edit.turn % 2 ? [edit.h, edit.w] : [edit.w, edit.h]
// Dessine la partie `box` (0 à 1) de l'image tournée, réduite de `scale`.
function drawPart(canvas, scale, box = [0, 0, 1, 1]) {
  const [w, h] = turned(), c = canvas.getContext('2d', {willReadFrequently: true})
  canvas.width = Math.max(1, Math.round(w * (box[2] - box[0]) * scale)); canvas.height = Math.max(1, Math.round(h * (box[3] - box[1]) * scale))
  c.scale(scale, scale); c.translate(w / 2 - box[0] * w, h / 2 - box[1] * h); c.rotate(edit.turn * Math.PI / 2)
  c.drawImage(edit.source, -edit.w / 2, -edit.h / 2, edit.w, edit.h)
  return c.getImageData(0, 0, canvas.width, canvas.height)
}
function adjust(image, v) {
  const d = image.data, [lo, hi, ...cast] = v.auto || [0, 255, 1, 1, 1]
  const gamma = 2 ** (-v.shadows / 100), slope = v.contrast > 0 ? 1 + v.contrast / 60 : 1 + v.contrast / 125
  // Une table par couleur : la correction d'une dominante diffère pour le rouge, le vert et le bleu.
  const [reds, greens, blues] = cast.map(k => Float32Array.from({length: 256}, (_, i) => (((Math.min(1, Math.max(0, (i * k - lo) / (hi - lo))) ** gamma - .5) * slope + .5) + v.light / 200) * 255))
  const color = 1 + v.color / 100
  for (let i = 0; i < d.length; i += 4) {
    const r = reds[d[i]], g = greens[d[i + 1]], b = blues[d[i + 2]], gray = .299 * r + .587 * g + .114 * b
    d[i] = gray + (r - gray) * color; d[i + 1] = gray + (g - gray) * color; d[i + 2] = gray + (b - gray) * color
  }
  if (v.sharp > 0) {  // renforce l'écart entre un point et ses quatre voisins
    const from = new Uint8ClampedArray(d), row = image.width * 4, k = v.sharp / 100
    for (let y = 1; y < image.height - 1; y++) for (let i = y * row + 4; i < (y + 1) * row - 4; i++)
      if (i % 4 !== 3) d[i] = from[i] * (1 + 4 * k) - k * (from[i - 4] + from[i + 4] + from[i - row] + from[i + row])
  }
  return image
}
const wanted = () => ({auto: edit.auto, ...Object.fromEntries(TUNING.map(k => [k, +slider(k).value]))})
const plain = v => !v.auto && TUNING.every(k => !v[k])
const touched = () => edit.turn % 4 !== 0 || edit.crop.join() !== '0,0,1,1' || !plain(wanted())
function drawEdit() {
  const v = wanted(), before = $('eBefore').getAttribute('aria-pressed') === 'true', base = edit.base
  const copy = new ImageData(new Uint8ClampedArray(base.data), base.width, base.height)
  $('eCanvas').getContext('2d').putImageData(before || plain(v) ? copy : adjust(copy, v), 0, 0)
  for (const k of TUNING) $('o-' + k).textContent = v[k] > 0 && k !== 'sharp' ? `+${v[k]}` : v[k]
  $('eAuto').setAttribute('aria-pressed', !!edit.auto); $('eReset').disabled = !touched()
  place($('eCrop'), edit.crop)
  const [w, h] = turned(), [x1, y1, x2, y2] = edit.crop
  $('eSize').textContent = `${Math.round(w * (x2 - x1))} × ${Math.round(h * (y2 - y1))}`
}
function redraw() { cancelAnimationFrame(edit.frame); edit.frame = requestAnimationFrame(drawEdit) }
function fitEdit() {
  const [w, h] = turned(), s = $('eStage'), k = Math.min((s.clientWidth - 16) / w, (s.clientHeight - 16) / h)
  Object.assign($('eFrame').style, {width: w * k + 'px', height: h * k + 'px'})
}
function prepare() {
  const [w, h] = turned()
  edit.base = drawPart($('eCanvas'), Math.min(1, PREVIEW / Math.max(w, h))); fitEdit(); drawEdit()
}
function openEditor(it, improve = false) {
  const video = $('vVideo'), playing = !video.hidden && video.readyState >= 2, source = playing ? video : $('vImg')
  if (playing) video.pause()
  const w = playing ? video.videoWidth : source.naturalWidth, h = playing ? video.videoHeight : source.naturalHeight
  if (!w || !source.complete && !playing) return toast(T("L'image n'est pas encore affichée."))
  edit = {it, source, w, h, turn: 0, crop: [0, 0, 1, 1], auto: null, saved: true}
  for (const k of TUNING) slider(k).value = 0
  $('eRatio').value = ''; $('eBefore').setAttribute('aria-pressed', false)
  $('editor').showModal(); prepare(); if (improve) improveAuto()
}
for (const k of TUNING) slider(k).oninput = () => { edit.saved = false; redraw() }
// Dominante de couleur, puis niveaux étirés du plus sombre au plus clair, ombres d'une image de nuit et couleurs ternes.
$('eAuto').onclick = () => {
  if (!edit.auto) return improveAuto()
  edit.saved = false; edit.auto = null
  for (const k of ['shadows', 'color']) slider(k).value = 0
  drawEdit()
}
function improveAuto() {
  const d = edit.base.data, count = new Uint32Array(256), sum = [0, 0, 0]
  let vivid = 0, used = 0
  for (let i = 0; i < d.length; i += 4) {
    const r = d[i], g = d[i + 1], b = d[i + 2], top = Math.max(r, g, b)
    if (top < 20 || Math.min(r, g, b) > 245) continue  // noir ou brûlé : aucune couleur à lire
    sum[0] += r; sum[1] += g; sum[2] += b; vivid += (top - Math.min(r, g, b)) / top; used++
  }
  vivid /= used || 1
  // Moitié de l'écart seulement : une pelouse ou un coucher de soleil n'est pas une dominante. Rien sur une image de nuit, grise ou à peine teintée.
  const mean = (sum[0] + sum[1] + sum[2]) / 3, gray = vivid < .1
  const cast = sum.map(s => gray ? 1 : Math.min(1.2, Math.max(.85, 1 + (mean / (s || 1) - 1) / 2)))
  for (let i = 0; i < d.length; i += 4) count[Math.min(255, Math.round(.299 * d[i] * cast[0] + .587 * d[i + 1] * cast[1] + .114 * d[i + 2] * cast[2]))]++
  const at = part => { let left = d.length / 4 * part, i = 0; while (i < 255 && (left -= count[i]) > 0) i++; return i }
  const lo = Math.min(at(.005), 100), hi = Math.max(at(.995), lo + 60), middle = Math.min(.98, Math.max(.02, (at(.5) - lo) / (hi - lo)))
  edit.saved = false; edit.auto = [lo, hi, ...cast]; slider('color').value = gray ? 0 : Math.round(Math.min(25, Math.max(0, (.3 - vivid) * 100)))
  slider('shadows').value = Math.round(Math.min(80, Math.max(0, -Math.log2(Math.log(.42) / Math.log(middle)) * 100)))
  drawEdit()
}
$('eBefore').onclick = () => { $('eBefore').setAttribute('aria-pressed', $('eBefore').getAttribute('aria-pressed') !== 'true'); drawEdit() }
$('eReset').onclick = () => {
  for (const k of TUNING) slider(k).value = 0
  Object.assign(edit, {turn: 0, crop: [0, 0, 1, 1], auto: null, saved: true}); $('eRatio').value = ''; prepare(); $('eCrop').focus()
}
const turn = d => {
  const [x1, y1, x2, y2] = edit.crop
  edit.turn = (edit.turn + d + 4) % 4; edit.saved = false
  edit.crop = d > 0 ? [1 - y2, x1, 1 - y1, x2] : [y1, 1 - x2, y2, 1 - x1]; $('eRatio').value = ''; prepare()
}
$('eLeft').onclick = () => turn(-1)
$('eRight').onclick = () => turn(1)
// Rapport largeur / hauteur imposé, en proportion de l'image ; 0 si le cadre est libre.
const ratio = () => { const [w, h] = turned(); return +$('eRatio').value * h / w }
$('eRatio').onchange = () => {
  const r = ratio()
  if (r) { const w = Math.min(1, r), h = w / r; edit.crop = [(1 - w) / 2, (1 - h) / 2, (1 + w) / 2, (1 + h) / 2]; edit.saved = false }
  drawEdit()
}
// Déplace les bords nommés par `side` (n, s, e, w) ; le côté opposé reste fixe.
function stretch([x1, y1, x2, y2], side, dx, dy) {
  const r = ratio(), least = .03, left = side.includes('w'), up = side.includes('n')
  let w = x2 - x1 + (left ? -dx : side.includes('e') ? dx : 0), h = y2 - y1 + (up ? -dy : side.includes('s') ? dy : 0)
  const roomW = left ? x2 : 1 - x1, roomH = up ? y2 : 1 - y1
  if (r) { w = side.length === 1 && 'ns'.includes(side) ? h * r : w; w = Math.min(roomW, roomH * r, Math.max(least, least * r, w)); h = w / r }
  else { w = Math.min(roomW, Math.max(least, w)); h = Math.min(roomH, Math.max(least, h)) }
  return [left ? x2 - w : x1, up ? y2 - h : y1, left ? x2 : x1 + w, up ? y2 : y1 + h]
}
$('eCrop').append(...['nw', 'n', 'ne', 'e', 'se', 's', 'sw', 'w'].map(side => { const n = el('span', {className: `edge ${side}`}); n.dataset.side = side; return n }))
$('eCrop').onpointerdown = e => {
  if (e.button) return
  const box = $('eFrame').getBoundingClientRect(), start = edit.crop, side = e.target.dataset.side, id = e.pointerId, c = $('eCrop')
  c.setPointerCapture(id)
  c.onpointermove = m => {
    if (m.pointerId !== id) return
    const dx = (m.clientX - e.clientX) / box.width, dy = (m.clientY - e.clientY) / box.height
    edit.crop = side ? stretch(start, side, dx, dy) : shifted(start, dx, dy); edit.saved = false; redraw()
  }
  c.onpointerup = c.onpointercancel = () => { c.onpointermove = c.onpointerup = c.onpointercancel = null }
}
$('eCrop').onkeydown = e => {
  const d = {ArrowLeft: [-.01, 0], ArrowRight: [.01, 0], ArrowUp: [0, -.01], ArrowDown: [0, .01]}[e.key]
  if (!d) return
  e.preventDefault(); edit.saved = false
  edit.crop = e.shiftKey ? stretch(edit.crop, d[0] ? 'e' : 's', ...d) : shifted(edit.crop, ...d); drawEdit()
}
async function editedBlob() {
  const canvas = document.createElement('canvas'), image = drawPart(canvas, 1, edit.crop), v = wanted()
  if (!plain(v)) canvas.getContext('2d').putImageData(adjust(image, v), 0, 0)
  const blob = await new Promise(done => canvas.toBlob(done, 'image/jpeg', .92))
  if (!blob) throw new Error(T("Impossible de préparer l'image."))
  return blob
}
const baseName = it => it.path.split('/').pop().replace(/\.\w+$/, '')
const editedName = () => `${baseName(edit.it)}-${T('retouche')}.jpg`
async function closeEditor() {
  if (!edit.saved && touched() && !await ask(T('Quitter sans enregistrer ?'), T('Les retouches seront perdues.'), T('Quitter'), true, 'cross')) return
  cancelAnimationFrame(edit.frame); $('editor').close()
}
$('eClose').onclick = guard(closeEditor)
$('editor').oncancel = e => { e.preventDefault(); guard(closeEditor)() }
$('eSave').onclick = guard(async () => { if (await saveFile(await editedBlob(), editedName())) edit.saved = true })
$('eShare').onclick = guard(async () => { await openShare(edit.it, await editedBlob(), editedName()); edit.saved = true })
addEventListener('resize', () => { if ($('editor').open) fitEdit() })

// ---------- enregistrement et partage ----------
// Avec une adresse HTTPS, certains navigateurs laissent choisir le dossier. Sinon, le fichier est téléchargé.
async function saveFile(blob, name) {
  if (phoneApp) {
    if (!phoneApp.save(name, blob.type, await toBase64(blob))) throw new Error(T("Impossible d'enregistrer l'image."))
    toast(T('Image enregistrée dans la galerie.')); return true
  }
  if (window.showSaveFilePicker) {
    try {
      const file = await (await showSaveFilePicker({suggestedName: name})).createWritable()
      await file.write(blob); await file.close(); toast(T('Image enregistrée.')); return true
    } catch (e) { if (e.name === 'AbortError') return false }
  }
  const url = URL.createObjectURL(blob)
  el('a', {href: url, download: name}).click(); setTimeout(() => URL.revokeObjectURL(url), 60000)
  toast(T('Image téléchargée : {name}', {name})); return true
}
let shareUrl = ''
async function openShare(it, blob, name) {
  const file = new File([blob], name, {type: blob.type}), text = T('{camera}, le {date}', {camera: it.camera, date: when(it)})
  const phones = (await api('settings')).alerts.filter(a => a.kind === 'ntfy'), native = !!phoneApp || !!navigator.canShare?.({files: [file]})
  URL.revokeObjectURL(shareUrl); shareUrl = URL.createObjectURL(blob); $('pImg').src = shareUrl
  $('pImg').alt = T('Image à partager');   $('pName').textContent = `${name} · ${bytes(blob.size)}`; $('pStatus').textContent = ''
  const act = (label, run, symbol, tip) => { const b = tipped(button(label, guard(run), '', symbol), tip); b.type = 'button'; return b }
  $('pActions').replaceChildren(
    act(T("Enregistrer l'image"), () => saveFile(blob, name), 'down', T("Une copie sur cet appareil. L'original ne bouge pas")),
    ...(it.media === 'video' ? [act(T('Enregistrer la vidéo (MP4)'), () => el('a', {href: `api/video/${it.id}`, download: `${baseName(it)}.mp4`}).click(), 'camera', T('Toute la vidéo, sans retouche'))] : []),
    ...(native ? [act(T('Partager…'), async () => phoneApp ? phoneApp.share(name, blob.type, await toBase64(blob), text) : navigator.share({files: [file], title: 'TriCam', text}).catch(e => { if (e.name !== 'AbortError') throw e }), 'send', T('Messagerie, e-mail ou autre application de cet appareil'))] : []),
    ...(isSecureContext && window.ClipboardItem ? [act(T('Copier'), async () => { await navigator.clipboard.write([new ClipboardItem({'image/png': toPng(blob)})]); toast(T('Image copiée.')) }, 'stack', T('Pour la coller dans un message ou un document'))] : []),
    act(T('E-mail'), async () => {
      if (!await saveFile(blob, name)) return
      $('pStatus').textContent = T("L'image est enregistrée. Joignez-la au message qui s'ouvre.")
      location.href = `mailto:?subject=${encodeURIComponent('TriCam : ' + text)}&body=${encodeURIComponent(text)}`
    }, 'mail', T("Enregistre l'image, puis ouvre un message où la joindre")),
    ...phones.map(a => act(T('Téléphone : {name}', {name: a.name}), async () => {
      $('pStatus').textContent = T('Envoi…')
      try {
        const r = await fetch(`api/share/${a.id}/${it.id}`, {method: 'POST', headers: {'X-TriCam': '1', 'Content-Type': 'image/jpeg'}, body: blob.type === 'image/jpeg' ? blob : await convert(blob, 'image/jpeg')})
        if (!r.ok) throw new Error(S((await r.json().catch(() => ({}))).detail || r.statusText))
        $('pStatus').textContent = T('Image envoyée.')
      } catch (e) { $('pStatus').textContent = e.message }
    }, 'bell', T("Envoie l'image par ntfy, à l'adresse {host}", {host: new URL(a.url).host}))))
  $('pNative').hidden = native; $('pPhone').hidden = !!phones.length
  $('share').showModal()
}
async function convert(blob, type) {
  const image = await createImageBitmap(blob), c = el('canvas', {width: image.width, height: image.height})
  c.getContext('2d').drawImage(image, 0, 0)
  return new Promise(done => c.toBlob(done, type, .95))
}
const toPng = blob => convert(blob, 'image/png')
async function shareOriginal(it) {
  const r = await fetch(`api/image/${it.id}`)
  if (!r.ok) throw new Error(S((await r.json().catch(() => ({}))).detail || r.statusText))
  const blob = await r.blob()
  await openShare(it, blob, it.media === 'video' ? `${baseName(it)}.jpg` : it.path.split('/').pop())
}
$('pClose').onclick = () => $('share').close()
$('share').onclose = () => { $('pImg').removeAttribute('src'); URL.revokeObjectURL(shareUrl) }
$('editBtn').onclick = guard(() => openEditor(items[current]))
$('improveBtn').onclick = guard(() => openEditor(items[current], true))
$('shareBtn').onclick = guard(() => shareOriginal(items[current]))
