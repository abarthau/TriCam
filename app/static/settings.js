'use strict'
// Réglages, répartis en onglets.
const form = $('form'), panes = [...form.querySelectorAll('.pane')], TEXT_FIELDS = ['model', 'theme', 'thumb_size', 'engine', 'language', 'live_mode', 'restart_at']
const sTabs = panes.map((p, i) => {
  p.id = `pane${i}`; p.setAttribute('role', 'tabpanel'); p.setAttribute('aria-label', p.dataset.name)
  const b = face(el('button', {type: 'button', onclick: () => openPane(i)}), p.dataset.symbol, p.dataset.name)
  b.setAttribute('role', 'tab'); b.setAttribute('aria-controls', p.id)
  b.onkeydown = e => {
    const d = {ArrowRight: 1, ArrowLeft: -1, ArrowDown: 1, ArrowUp: -1}[e.key]
    if (d) { e.preventDefault(); const n = (i + d + panes.length) % panes.length; openPane(n); sTabs[n].focus() }
  }
  return b
})
$('sTabs').append(...sTabs)
function openPane(n) {
  panes.forEach((p, i) => { p.hidden = i !== n; sTabs[i].setAttribute('aria-selected', i === n); sTabs[i].tabIndex = i === n ? 0 : -1 })
  $('sBody').scrollTop = 0; sTabs[n].scrollIntoView({block: 'nearest', inline: 'nearest'})
}
// Aperçu de chaque skin, dessiné avec ses propres couleurs.
$('skins').append(...Object.entries(SKINS).map(([k, [name]]) => {
  const input = el('input', {type: 'radio', name: 'theme', value: k})
  const mini = svg(`<rect width="130" height="62" class="p-bg"/><rect x="10" y="9" width="46" height="6" rx="3" class="p-accent"/><rect x="10" y="22" width="70" height="31" rx="5" class="p-card"/><rect x="17" y="29" width="38" height="4" rx="2" class="p-ink"/><rect x="17" y="38" width="52" height="4" rx="2" class="p-dim"/><rect x="90" y="36" width="8" height="17" rx="2" class="p-false"/><rect x="101" y="28" width="8" height="25" rx="2" class="p-review"/><rect x="112" y="22" width="8" height="31" rx="2" class="p-keep"/>`, '0 0 130 62', '')
  mini.dataset.skin = k; mini.dataset.mode = skinMode(k)
  return el('label', {className: 'skin'}, input, mini, el('span', {textContent: T(name)}))
}))
form.min_size.oninput = () => showLevels()
const showLevels = () => { $('sizeOut').textContent = pct(Math.round(form.min_size.value * 100)); for (const k of ['low', 'high']) $(k + 'Out').textContent = pct(Math.round(form[k].value * 100)) }
form.low.oninput = () => { if (+form.high.value < +form.low.value) form.high.value = form.low.value; showLevels() }
form.high.oninput = () => { if (+form.low.value > +form.high.value) form.low.value = form.high.value; showLevels() }
const GROUPS = {person: T('Personne'), vehicle: T('Véhicule'), animal: T('Animal')}
function showLearned(c) {
  const pc = v => pct(Math.round(v * 100)), n = c.rejected + c.confirmed
  const changed = Object.keys(GROUPS).filter(g => c.limits[g].join() !== c.base.join())
  $('learned').replaceChildren(
    el('p', {className: 'note', textContent: n ? T('Corrections retenues : {a}, {b}.', {a: P(c.rejected, '{n} faux positif', '{n} faux positifs'), b: P(c.confirmed, '{n} sujet confirmé', '{n} sujets confirmés')}) + (changed.length || c.cameras.length ? '' : ' ' + T('Un seuil change à partir de {n} corrections pour un même sujet, si cela réduit les erreurs.', {n: c.minimum})) : T("Aucune correction pour l'instant. Il en faut {n} pour un même sujet.", {n: c.minimum})}),
    ...(changed.length || c.cameras.length ? [el('details', {className: 'more'}, el('summary', {textContent: T('Voir les seuils ajustés')}),
      ...changed.map(g => el('div', {className: 'line'}, el('b', {textContent: GROUPS[g]}), el('span', {textContent: T('à vérifier dès {a}, à conserver dès {b}', {a: pc(c.limits[g][0]), b: pc(c.limits[g][1])})}))),
      ...c.cameras.flatMap(m => [...Object.entries(m.limits).map(([g, l]) => [`${m.name}, ${GROUPS[g]}`, T('à vérifier dès {a}, à conserver dès {b}', {a: pc(l[0]), b: pc(l[1])})]),
        ...(m.alike ? [[m.name, P(m.alike, '{n} image comparée à vos corrections', '{n} images comparées à vos corrections')]] : [])]).map(([a, b]) => el('div', {className: 'line'}, el('b', {textContent: a}), el('span', {textContent: b}))))] : []),
    ...(n ? [smallButton(T('Oublier mes corrections'), async () => {
      if (!await ask(T('Oublier vos corrections ?'), T('Les seuils des réglages seront rétablis et les images reclassées.'), T('Oublier'), true, 'undo')) return
      showLearned(await api('corrections', 'DELETE')); await refresh(); await load()
    }, '', 'undo', T('Revenir aux seuils choisis ci-dessus'))] : []))
}
// Aperçu immédiat de l'apparence ; Annuler ou Échap revient au choix enregistré.
const previewLook = () => showLook({theme: form.theme.value, thumb_size: form.thumb_size.value})
$('skins').onchange = form.thumb_size.onchange = previewLook
$('sCancel').onclick = () => { showLook(currentLook); $('settings').close() }
$('settings').oncancel = () => showLook(currentLook)
const HELP = panes.length - 1
$('guideLink').href = `https://github.com/abarthau/TriCam/blob/main/docs/GUIDE${LANG === 'en' ? '' : '.fr'}.md`
$('settingsBtn').onclick = guard(() => openSettings(0))
$('helpBtn').onclick = guard(() => openSettings(HELP))
addEventListener('keydown', e => { if (e.key === '?' && !document.querySelector('dialog[open]') && !e.target.matches('input, select, textarea')) guard(openSettings)(HELP) })
async function openSettings(n) {
  const [cfg, cams] = await Promise.all([api('settings'), api('cameras')])
  showLearned(await api('corrections')); showRemote(await api('remote-key')); showMemory(await api('system'))
  for (const [k, v] of Object.entries(cfg)) if (form[k]) form[k].type === 'checkbox' ? form[k].checked = v : form[k].value = v
  draft = {scan_hours: cfg.scan_hours, folders: cfg.folders, alerts: cfg.alerts, live: cfg.live}
  $('engineInfo').textContent = stats.scan.engine ? T('Utilisé en ce moment : {engine}.', {engine: S(stats.scan.engine)}) : T("Le moteur choisi s'affichera ici après la prochaine analyse.")
  $('videoInfo').hidden = stats.video_support
  showHours(); showCameras(cams); showFolders(); showLiveList(); showAlerts(); await browse('')
  $('formError').textContent = ''; showLevels(); $('settings').showModal(); openPane(n); sTabs[n].focus({focusVisible: false})
}
form.onsubmit = async e => {
  e.preventDefault()
  const wrong = form.querySelector('input:invalid')
  if (wrong) { wrong.closest('details')?.setAttribute('open', ''); wrong.closest('.advanced')?.setAttribute('open', ''); openPane(panes.indexOf(wrong.closest('.pane'))); return wrong.reportValidity() }
  const body = {theme: form.theme.value, ...draft}
  for (const f of form.elements) if (f.name && f.type !== 'radio') body[f.name] = f.type === 'checkbox' ? f.checked : TEXT_FIELDS.includes(f.name) ? f.value : +f.value
  const names = {}
  for (const i of $('cams').querySelectorAll('input')) if (i.value.trim() !== i.defaultValue) names[i.dataset.source] = i.value
  try {
    saveLook(await api('settings', 'PUT', body))
    if (Object.keys(names).length) await api('cameras', 'PUT', names)
    $('settings').close(); toast(T('Réglages enregistrés.')); await refresh(); await load(); followLanguage()
  } catch (err) { $('formError').textContent = err.message }
}

// ---------- redémarrage ----------
function showMemory(s) {
  const up = T('En marche depuis {time}.', {time: duration(Math.max(60, Date.now() / 1000 - s.started))})
  $('sMemory').textContent = s.memory === null ? up : up + ' ' + (s.swapped > 1e6 ? T('Mémoire occupée : {n}, dont {m} repoussés sur le disque.', {n: bytes(s.memory), m: bytes(s.swapped)}) : T('Mémoire occupée : {n}.', {n: bytes(s.memory)}))
}
$('restartBtn').onclick = guard(async () => {
  if (!await ask(T('Redémarrer TriCam ?'), T("TriCam sera inaccessible pendant quelques instants. Les réglages modifiés mais pas encore enregistrés seront perdus."), T('Redémarrer'), false, 'refresh')) return
  const {started} = await api('restart', 'POST')
  $('restartBtn').disabled = true; face($('restartBtn'), 'refresh', T('Redémarrage en cours…'))
  for (const end = Date.now() + 120000; Date.now() < end;) {
    await new Promise(r => setTimeout(r, 1000))
    try { if ((await api('system')).started !== started) return location.reload() } catch { /* pas encore revenu */ }
  }
  $('restartBtn').disabled = false; face($('restartBtn'), 'refresh', T('Redémarrer TriCam'))
  throw new Error(T("TriCam n'a pas encore redémarré. Regardez l'état du conteneur dans Portainer."))
})

// ---------- listes : plages, caméras, répertoires, alertes ----------
// Copie de travail des réglages en liste ; envoyée seulement à l'enregistrement.
let draft = {scan_hours: [], folders: [], alerts: [], live: []}
const field = (type, value, set, props = {}) => {
  const i = el('input', {type, value, ...props}); i.oninput = () => set(i.value); return i
}
const smallButton = (text, onclick, label, symbol, tip) => {
  const b = tipped(button(text, onclick, '', symbol), tip || label); b.type = 'button'; if (label) b.setAttribute('aria-label', label); return b
}
const timeRange = o => [T(' de '), field('time', o.from, v => { o.from = v }, {required: true, ariaLabel: T('Début')}), T(' à '), field('time', o.to, v => { o.to = v }, {required: true, ariaLabel: T('Fin')})]

function showHours() {
  $('hours').replaceChildren(...draft.scan_hours.map((h, i) => el('div', {className: 'line'}, el('span', {}, ...timeRange(h)),
    smallButton(T('Retirer'), () => { draft.scan_hours.splice(i, 1); showHours() }, T('Retirer la plage {n}', {n: i + 1}), 'cross'))))
  $('addHours').hidden = draft.scan_hours.length >= 6
  $('hoursHelp').textContent = draft.scan_hours.length
    ? T("Hors de ces plages, l'analyse se met en pause puis reprend où elle en était. « Analyser maintenant » fonctionne toujours.")
    : T("Aucune plage : l'analyse a lieu à toute heure.")
}
$('addHours').onclick = () => { draft.scan_hours.push({from: '22:00', to: '06:00'}); showHours() }

function showCameras(cams) {
  $('cams').replaceChildren(...cams.map(c => {
    const input = el('input', {type: 'text', maxLength: 60, placeholder: c.source, defaultValue: c.name, value: c.name})
    input.dataset.source = c.source
    return tipped(el('label', {className: 'cam'}, c.sample ? el('img', {src: `api/thumb/${c.sample.id}?v=${c.sample.taken}-${c.sample.id}`, alt: ''}) : el('span'),
      el('span', {}, input, el('small', {textContent: `${c.source} · ${P(c.count, '{n} fichier', '{n} fichiers')}`}),
        smallButton(c.zones ? T('Zones à ignorer ({n})', {n: c.zones}) : T('Zones à ignorer'), () => openZones(c.name || c.source), '', 'mask', T("Endroits de l'image où une détection est toujours un faux positif")))), T('Nom affiché dans les listes, les graphiques et les alertes'))
  }))
  if (!cams.length) $('cams').append(el('p', {textContent: T('Les caméras apparaîtront après la première analyse.')}))
}

function showFolders() {
  $('folderList').replaceChildren(el('div', {className: 'line'}, el('b', {textContent: T('Répertoire principal')})), ...draft.folders.map((f, i) => el('div', {className: 'line'}, el('b', {textContent: f}),
    smallButton(T('Retirer'), async () => { draft.folders.splice(i, 1); showFolders(); await browse('') }, T('Retirer {name} de TriCam, sans toucher aux fichiers', {name: f}), 'cross'))))
}
async function browse(path) {
  const r = await api('folders?' + new URLSearchParams({path})), box = $('browser')
  if (!r.available) return box.replaceChildren(el('p', {className: 'help', textContent: T("Pour ajouter un répertoire, montez-le d'abord dans la stack sous /sources, par exemple « /volume1/cameras:/sources/cameras ». La marche à suivre est dans le guide d'installation.")}))
  const up = path.split('/').slice(0, -1).join('/'), join = n => path ? `${path}/${n}` : n
  const covered = p => draft.folders.some(f => `${p}/`.startsWith(`${f}/`) || `${f}/`.startsWith(`${p}/`))
  box.replaceChildren(el('fieldset', {}, el('legend', {textContent: path ? T('Répertoires disponibles dans {path}', {path}) : T('Répertoires disponibles')}),
    ...(path ? [smallButton(T('Remonter'), () => browse(up), '', 'up', T('Revenir au répertoire parent'))] : []),
    ...r.folders.map(n => el('div', {className: 'line'}, el('span', {textContent: n}), el('span', {},
      smallButton(T('Ouvrir'), () => browse(join(n)), T('Ouvrir {name}', {name: n}), 'folder'), ' ',
      ...(covered(join(n)) ? [] : [smallButton(T('Ajouter'), async () => { draft.folders.push(join(n)); showFolders(); await browse(path) }, T('Ajouter {name}', {name: n}), 'plus')])))),
    ...(r.folders.length ? [] : [el('p', {className: 'help', textContent: T('Aucun sous-répertoire.')})])))
}

const ALERT_KINDS = {
  jeedom_scenario: [T('Jeedom : lancer un scénario'), T('Adresse de Jeedom'), 'http://192.168.1.10', T('Clé API'), T('Numéro du scénario')],
  jeedom_cmd: [T('Jeedom : exécuter une commande'), T('Adresse de Jeedom'), 'http://192.168.1.10', T('Clé API'), T('Numéro de la commande')],
  ntfy: [T('ntfy : notification sur téléphone'), T('Adresse du sujet'), 'https://ntfy.sh/mon-sujet-secret', T('Jeton (facultatif)')],
  webhook: [T('Autre service (webhook JSON)'), T('Adresse'), 'http://192.168.1.10:1880/tricam', T('Jeton (facultatif)')],
}
function showAlerts(openId) {
  $('addAlert').hidden = draft.alerts.length >= 20
  $('alertList').replaceChildren(...draft.alerts.map((a, i) => {
    const [, urlLabel, urlHint, keyLabel, targetLabel] = ALERT_KINDS[a.kind]
    const head = el('summary', {textContent: (a.name || T('Sans nom')) + (a.enabled ? '' : ` ${T('(désactivée)')}`)})
    const check = (text, on, set) => { const c = el('input', {type: 'checkbox', checked: on}); c.onchange = () => set(c.checked); return el('label', {className: 'inline'}, c, ` ${text}`) }
    const toggle = (list, v) => on => { on ? a[list].push(v) : a[list] = a[list].filter(x => x !== v) }
    const kind = el('select', {}, ...Object.entries(ALERT_KINDS).map(([k, v]) => el('option', {value: k, textContent: v[0], selected: k === a.kind})))
    kind.onchange = () => { a.kind = kind.value; showAlerts(a.id) }
    const row = (text, ...x) => el('label', {className: 'row2'}, el('span', {textContent: text}), ...x)
    const result = el('span', {role: 'status'})
    const box = el('details', {className: 'alert', open: a.id === openId}, head,
      check(T('Active'), a.enabled, v => { a.enabled = v }),
      row(T('Nom'), field('text', a.name, v => { a.name = v; head.textContent = v || T('Sans nom') }, {required: true, maxLength: 40})),
      row(T('Service'), kind),
      row(urlLabel, field('url', a.url, v => { a.url = v }, {required: true, placeholder: urlHint, pattern: 'https?://.+'})),
      row(keyLabel, field('password', a.key, v => { a.key = v }, {autocomplete: 'new-password', placeholder: a.keep_key ? T('Clé enregistrée') : '', required: a.kind.startsWith('jeedom') && !a.keep_key})),
      ...(targetLabel ? [row(targetLabel, field('text', a.target, v => { a.target = v }, {required: true, inputMode: 'numeric', pattern: '\\d+'}))] : []),
      el('fieldset', {}, el('legend', {textContent: T('Prévenir pour')}), ...Object.entries({person: T('Une personne'), animal: T('Un animal'), vehicle: T('Un véhicule')}).map(([k, t]) => check(t, a.subjects.includes(k), toggle('subjects', k)))),
      check(T("Prévenir aussi à la fin d'une sauvegarde de TriCam, à toute heure"), a.backup, v => { a.backup = v }),
      el('fieldset', {}, el('legend', {textContent: T('Caméras (aucune cochée : toutes)')}), ...[...new Set([...stats.cameras, ...draft.live.filter(c => c.watch).map(c => c.camera || c.name), ...a.cameras])].map(c => check(c, a.cameras.includes(c), toggle('cameras', c)))),
      el('p', {}, T('Chaque jour'), ...timeRange(a), T(' (deux heures égales : toute la journée)')),
      el('p', {}, T('Au plus une alerte toutes les '), field('number', a.pause, v => { a.pause = +v }, {min: 0, max: 1440, required: true}), T(' min par caméra')),
      el('div', {className: 'line'}, el('span', {}, smallButton(T('Envoyer un essai'), async () => {
        result.textContent = ` ${T('Envoi…')}`
        try { await api('alerts/test', 'POST', a); result.textContent = ` ${T('Essai envoyé.')}` } catch (e) { result.textContent = ` ${e.message}` }
      }, '', 'send', T("Envoie tout de suite une alerte d'essai, sans enregistrer")), result), smallButton(T('Supprimer'), () => { draft.alerts.splice(i, 1); showAlerts() }, T("Supprimer l'alerte {name}", {name: a.name}), 'bin')))
    return box
  }))
}
$('addAlert').onclick = () => {
  const id = `a${Date.now().toString(36)}`
  draft.alerts.push({id, name: T('Alerte {n}', {n: draft.alerts.length + 1}), enabled: true, kind: 'jeedom_scenario', url: '', key: '', keep_key: false, target: '', subjects: ['person', 'animal'], backup: false, cameras: [], from: '22:00', to: '06:00', pause: 5})
  showAlerts(id)
}

const choice = (options, value, set) => { const x = el('select', {}, ...options.map(([v, t]) => el('option', {value: v, textContent: t, selected: v === value}))); x.onchange = () => set(x.value); return x }
// Caméras en direct : ni l'identifiant ni le mot de passe ne reviennent du serveur.
function showLiveList(openId) {
  $('addLive').hidden = draft.live.length >= 16
  $('liveList').replaceChildren(...draft.live.map((c, i) => {
    const head = el('summary', {textContent: c.name || T('Sans nom')}), result = el('p', {className: 'note'}), known = c.keep_key ? T('Enregistré') : ''
    result.setAttribute('role', 'status')
    const row = (text, x) => el('label', {className: 'row2'}, el('span', {textContent: text}), x)
    const note = text => el('small', {textContent: text})
    const tick = (text, on, set) => { const x = el('input', {type: 'checkbox', checked: on}); x.onchange = () => set(x.checked); return el('label', {className: 'inline'}, x, ` ${text}`) }
    const swap = by => () => { draft.live.splice(i + by, 0, ...draft.live.splice(i, 1)); showLiveList(c.id) }
    // À côté du titre, et non dedans : le même appui n'ouvre pas les réglages de la caméra.
    const on = el('input', {type: 'checkbox', className: 'switch', checked: c.on, ariaLabel: T('Activer {name}', {name: c.name})}), off = el('small', {textContent: T('Désactivée'), hidden: c.on})
    tipped(on, T('Désactivée, une caméra garde ses réglages mais TriCam ne la contacte plus'))
    const card = el('div', {className: c.on ? 'liveCard' : 'liveCard off'}, el('details', {className: 'alert', open: c.id === openId}, head,
      row(T('Nom'), field('text', c.name, v => { c.name = v; head.textContent = v || T('Sans nom') }, {required: true, maxLength: 40})),
      row(T('Adresse ONVIF (facultatif)'), field('text', c.onvif, v => { c.onvif = v }, {maxLength: 300, inputMode: 'url', autocomplete: 'off', spellcheck: false, placeholder: '192.168.1.20'})),
      row(T('Adresse du flux'), field('text', c.url, v => { c.url = v }, {required: true, maxLength: 500, inputMode: 'url', autocomplete: 'off', spellcheck: false, placeholder: 'rtsp://192.168.1.20:554/stream1', pattern: ' *([Rr][Tt][Ss][Pp][Ss]?|[Hh][Tt][Tt][Pp][Ss]?|[Rr][Tt][Mm][Pp])://.+', title: T('Une adresse qui commence par rtsp, rtmp ou http')})),
      row(T('Identifiant'), field('text', c.user, v => { c.user = v }, {autocomplete: 'off', maxLength: 100, placeholder: known})),
      row(T('Mot de passe'), field('password', c.key, v => { c.key = v }, {autocomplete: 'new-password', maxLength: 200, placeholder: known})),
      row(T('Flux léger (facultatif)'), field('text', c.low_url, v => { c.low_url = v }, {maxLength: 500, inputMode: 'url', autocomplete: 'off', spellcheck: false, pattern: ' *([Rr][Tt][Ss][Pp][Ss]?|[Hh][Tt][Tt][Pp][Ss]?|[Rr][Tt][Mm][Pp])://.+', title: T('Une adresse qui commence par rtsp, rtmp ou http')})),
      row(T('Orientation'), choice([['', T('aucune')], ['onvif', 'ONVIF'], ['dlink', T('D-Link (DCS-5020L et proches)')]], c.steer, v => { c.steer = v })),
      el('fieldset', {}, el('legend', {textContent: T('Détection en direct')}),
        tick(T('Surveiller cette caméra en permanence et déclencher mes alertes'), c.watch, v => { c.watch = v; showLiveList(c.id) }),
        ...(c.watch ? [
          row(T('Regarder'), choice([['image', T("dès que l'image change")], ['camera', T('quand la caméra signale un mouvement (ONVIF)')]], c.trigger, v => { c.trigger = v })),
          row(T('Zones et seuils de'), choice([['', T('aucune autre caméra')], ...new Set([...stats.cameras, ...(c.camera ? [c.camera] : [])])].map(x => Array.isArray(x) ? x : [x, x]), c.camera, v => { c.camera = v })),
          note(T('Choisissez ici la même caméra dans vos fichiers : ses zones à ignorer, ses seuils et ses alertes serviront aussi en direct.'))] : [])),
      el('div', {className: 'line'}, el('span', {},
        smallButton(T('Interroger en ONVIF'), async () => {
          if (!c.onvif.trim()) { result.textContent = T("Saisissez d'abord l'adresse ONVIF, souvent l'adresse IP de la caméra."); return }
          result.textContent = T('Connexion…')
          try {
            const r = await api('live/onvif', 'POST', {id: c.id, onvif: c.onvif, user: c.user, key: c.key, keep_key: c.keep_key})
            Object.assign(c, {url: r.url, low_url: r.low_url, steer: r.ptz ? 'onvif' : c.steer === 'onvif' ? '' : c.steer, profile: r.profile}); showLiveList(c.id)
            $('liveList').children[i].querySelector('.note').textContent = [`${r.maker} ${r.model}`.trim(), `${r.width} × ${r.height}`, ...(r.low_width ? [T('flux léger {w} × {h}', {w: r.low_width, h: r.low_height})] : []), r.ptz ? T('orientable') : T('non orientable')].join(', ') + '. ' + T('Vérifiez avec Tester, puis enregistrez.')
          } catch (e) { result.textContent = e.message }
        }, '', 'wand', T('Demande à la caméra ses adresses et ses fonctions, sans rien modifier')), ' ',
        smallButton(T('Tester'), async () => {
          result.textContent = T('Connexion…')
          try { const r = await api('live/test', 'POST', {...c, url: c.url.trim()}); result.textContent = T('Image reçue : {w} × {h}, {codec}.', {w: r.width, h: r.height, codec: r.codec}) } catch (e) { result.textContent = e.message }
        }, '', 'play', T('Se connecte à la caméra, sans enregistrer')), ' ',
        ...(i ? [smallButton('', swap(-1), T('Monter {name}', {name: c.name}), 'up')] : []), ...(i < draft.live.length - 1 ? [smallButton('', swap(1), T('Descendre {name}', {name: c.name}), 'down')] : [])),
      smallButton(T('Supprimer'), () => { draft.live.splice(i, 1); showLiveList() }, T('Supprimer la caméra {name}', {name: c.name}), 'bin')), result), off, on)
    on.onchange = () => { c.on = on.checked; off.hidden = c.on; card.classList.toggle('off', !c.on) }
    return card
  }))
}
$('addLive').onclick = () => {
  const id = `c${Date.now().toString(36)}`
  draft.live.push({id, name: T('Caméra {n}', {n: draft.live.length + 1}), on: true, url: '', user: '', key: '', keep_key: false, onvif: '', profile: '', steer: '', low_url: '', watch: false, trigger: 'image', camera: ''}); showLiveList(id)
}

// Commande à distance : les adresses contiennent la clé, que le serveur ne garde pas. Elles ne s'affichent donc qu'une fois.
function showRemote(r) {
  const change = async method => showRemote(await api('remote-key', method))
  $('remoteButtons').replaceChildren(...(r.active ? [
    smallButton(T('Nouvelles adresses'), guard(async () => { if (await ask(T('Remplacer les adresses ?'), T('Les anciennes cesseront de fonctionner dans Jeedom.'), T('Remplacer'), true, 'refresh')) await change('POST') }), '', 'refresh', T('Les adresses déjà créées ne peuvent plus être affichées')),
    smallButton(T('Désactiver'), guard(async () => { if (await ask(T('Désactiver la commande à distance ?'), T("Jeedom ne pourra plus démarrer ni arrêter l'analyse."), T('Désactiver'), true, 'cross')) await change('DELETE') }), '', 'cross')
  ] : [smallButton(T('Créer les adresses'), guard(() => change('POST')), '', 'plus')]))
  const line = (text, action) => {
    const i = el('input', {type: 'text', readOnly: true, value: new URL(`api/remote/${action}?key=${r.key}`, location.href).href}); i.onfocus = () => i.select()
    return el('label', {className: 'row2'}, el('span', {textContent: text}), i)
  }
  $('remoteUrls').replaceChildren(...(r.key ? [line(T('Démarrer'), 'start'), line(T('Arrêter'), 'stop'), line(T('État (1 ou 0)'), 'state'), line(T('Sauvegarder'), 'backup'), line(T('Date de la dernière sauvegarde'), 'backup-date'), line(T('État de la sauvegarde'), 'backup-state'), el('p', {className: 'note', textContent: T("Copiez ces adresses maintenant : elles ne s'afficheront plus. Après un arrêt, l'analyse automatique attend un nouveau démarrage.")})]
    : r.active ? [el('p', {className: 'note', textContent: T('Active. Les adresses ont été affichées à leur création.')})] : []))
}
