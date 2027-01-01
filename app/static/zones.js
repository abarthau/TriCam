'use strict'
// Zones à ignorer d'une caméra : dessin à la souris, au doigt ou au clavier. Coordonnées de 0 à 1.
let zoneCamera = '', zoneList = [], zoneIdeas = [], zoneSamples = [], zoneAt = 0, zoneDirty = false, zoneStreet = false // zoneStreet : on dessine la rue, pour le ménage
const MAX_ZONES = 20
const zonePoint = e => {
  const r = $('zFrame').getBoundingClientRect(), unit = v => Math.min(1, Math.max(0, v))
  return [unit((e.clientX - r.left) / r.width), unit((e.clientY - r.top) / r.height)]
}
const place = (node, [x1, y1, x2, y2]) => Object.assign(node.style, {left: x1 * 100 + '%', top: y1 * 100 + '%', width: (x2 - x1) * 100 + '%', height: (y2 - y1) * 100 + '%'})
const shifted = ([x1, y1, x2, y2], dx, dy) => {
  dx = Math.min(1 - x2, Math.max(-x1, dx)); dy = Math.min(1 - y2, Math.max(-y1, dy))
  return [x1 + dx, y1 + dy, x2 + dx, y2 + dy]
}
const resized = ([x1, y1, x2, y2], dx, dy) => [x1, y1, Math.min(1, Math.max(x1 + .02, x2 + dx)), Math.min(1, Math.max(y1 + .02, y2 + dy))]

// Suit le pointeur jusqu'au relâchement.
function drag(e, move, end = () => {}) {
  e.preventDefault(); e.stopPropagation()
  const f = $('zFrame'), id = e.pointerId
  f.setPointerCapture(id)
  f.onpointermove = m => { if (m.pointerId === id) move(zonePoint(m)) }
  f.onpointerup = f.onpointercancel = () => { f.onpointermove = f.onpointerup = f.onpointercancel = null; end() }
}
function zoneNode(z, i) {
  const n = el('div', {className: 'zone', tabIndex: 0}), grip = el('span', {className: 'grip'})
  const change = next => { zoneList[i] = next; zoneDirty = true; place(n, next) }
  n.setAttribute('role', 'group'); n.setAttribute('aria-label', T('Zone {n}', {n: i + 1}))
  tipped(n, T('Glisser pour déplacer, coin pour redimensionner. Au clavier : flèches, Maj + flèches, Suppr'))
  const remove = button('', () => { zoneList.splice(i, 1); zoneDirty = true; drawZones() }, '', 'cross')
  remove.type = 'button'; remove.setAttribute('aria-label', T('Supprimer la zone {n}', {n: i + 1}))
  remove.onpointerdown = e => e.stopPropagation()
  n.append(remove, grip); place(n, z)
  const follow = change_ => e => {
    const from = zonePoint(e), start = zoneList[i]
    n.focus(); drag(e, p => change(change_(start, p[0] - from[0], p[1] - from[1])))
  }
  n.onpointerdown = follow(shifted); grip.onpointerdown = follow(resized)
  n.onkeydown = e => {
    if (e.target !== n) return
    const d = {ArrowLeft: [-.01, 0], ArrowRight: [.01, 0], ArrowUp: [0, -.01], ArrowDown: [0, .01]}[e.key]
    if (d) { e.preventDefault(); change((e.shiftKey ? resized : shifted)(zoneList[i], ...d)) } else if (e.key === 'Delete') { e.preventDefault(); remove.click() }
  }
  return n
}
function addZone(z) {
  if (zoneList.length >= MAX_ZONES) return toast(T('Pas plus de {n} zones par caméra.', {n: MAX_ZONES}))
  zoneList.push(z); zoneDirty = true; drawZones()
  $('zBoxes').querySelectorAll('.zone')[zoneList.length - 1].focus()
}
function drawZones() {
  const take = idea => { zoneIdeas = zoneIdeas.filter(o => o !== idea); addZone(idea.zone) }
  const reason = o => o.reason === 'corrections' ? T('Détections que vous avez écartées ici : {n}', {n: o.count}) : T('Objet qui ne bouge pas, vu {n} fois', {n: o.count})
  const ideas = zoneIdeas.map((o, i) => {
    const n = tipped(el('button', {type: 'button', className: 'idea', textContent: i + 1, onclick: () => take(o), onpointerdown: e => e.stopPropagation()}), reason(o)); place(n, o.zone); return n
  })
  $('zBoxes').replaceChildren(...ideas, ...zoneList.map(zoneNode))
  $('zIdeas').replaceChildren(...(zoneStreet ? [] : zoneIdeas.length ? [el('b', {textContent: T('Zones proposées')}), ...zoneIdeas.map((o, i) => el('div', {className: 'line'}, el('span', {textContent: `${i + 1}. ${reason(o)}`}), smallButton(T('Ajouter'), () => take(o), T('Ajouter la zone proposée {n}', {n: i + 1}), 'plus')))]
    : [el('p', {className: 'help', textContent: T("Aucune proposition pour l'instant. TriCam en fait quand vous écartez plusieurs détections au même endroit, ou quand un objet détecté ne bouge jamais.")})]))
}
function showSample(d) {
  zoneAt = (zoneAt + d + zoneSamples.length) % zoneSamples.length
  $('zImg').src = `api/image/${zoneSamples[zoneAt].id}`
  $('zDate').textContent = when(zoneSamples[zoneAt])
}
// image et box : photo affichée dans la visionneuse et détection à entourer.
async function openZones(camera, image, box, street = false) {
  const info = await api('zones?' + new URLSearchParams({camera}))
  zoneCamera = camera; zoneStreet = street; zoneList = street ? info.street : info.zones; zoneIdeas = street ? [] : info.suggestions; zoneDirty = false
  zoneSamples = [...(image ? [image] : []), ...info.samples.filter(s => s.id !== image?.id)]
  if (!zoneSamples.length) return toast(T('Aucune image ici.'))
  $('zones').classList.toggle('street', street); $('zHelp').hidden = street; $('zStreet').hidden = !street
  tipped($('zSave'), street ? T('Enregistre la rue de cette caméra. Le classement ne change pas') : T('Enregistre et reclasse les images de cette caméra'))
  $('zTitle').textContent = street ? T('La rue : {name}', {name: camera}) : T('Zones à ignorer : {name}', {name: camera}); $('zError').textContent = ''
  zoneAt = 0; showSample(0); drawZones()
  if (!$('zones').open) $('zones').showModal()
  if (box) addZone([Math.max(0, box[2] - .01), Math.max(0, box[3] - .01), Math.min(1, box[4] + .01), Math.min(1, box[5] + .01)])
}
$('zFrame').onpointerdown = e => {
  if (e.button || zoneList.length >= MAX_ZONES) return
  const [x, y] = zonePoint(e), ghost = el('div', {className: 'zone'}); let z = null
  $('zBoxes').append(ghost)
  drag(e, ([a, b]) => { z = [Math.min(x, a), Math.min(y, b), Math.max(x, a), Math.max(y, b)]; place(ghost, z) }, () => {
    if (z && z[2] - z[0] >= .02 && z[3] - z[1] >= .02) addZone(z); else ghost.remove()
  })
}
$('zAdd').onclick = () => addZone([.4, .4, .6, .6])
$('zPrev').onclick = () => showSample(-1)
$('zNext').onclick = () => showSample(1)
async function closeZones() {
  if (zoneDirty && !await ask(T('Abandonner vos changements ?'), T('Les zones dessinées ne sont pas enregistrées.'), T('Abandonner'), false, 'cross')) return
  $('zones').close()
}
$('zCancel').onclick = guard(closeZones)
$('zones').oncancel = e => { e.preventDefault(); guard(closeZones)() }
$('zSave').onclick = guard(async () => {
  $('zSave').disabled = true
  try {
    if (zoneStreet) {
      await api('street', 'PUT', {camera: zoneCamera, zones: zoneList})
      $('zones').close(); toast(T('Rue enregistrée.'))
      return await load()
    }
    const {changed} = await api('zones', 'PUT', {camera: zoneCamera, zones: zoneList})
    $('zones').close()
    toast(T('Zones enregistrées.') + (changed ? ' ' + (changed > 0 ? P(changed, '{n} image devient un faux positif.', '{n} images deviennent des faux positifs.') : P(-changed, "{n} image n'est plus un faux positif.", '{n} images ne sont plus des faux positifs.')) : ''))
    if ($('settings').open) showCameras(await api('cameras'))
    if ($('viewer').open) $('viewer').close()
    await refresh(); await load()
  } catch (e) { $('zError').textContent = e.message } finally { $('zSave').disabled = false }
})
