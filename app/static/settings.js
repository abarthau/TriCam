'use strict'
// Réglages, répartis en onglets.
const form = $('form'), panes = [...form.querySelectorAll('.pane')], TEXT_FIELDS = ['model', 'theme', 'thumb_size', 'engine']
const sTabs = panes.map((p, i) => {
  p.id = `pane${i}`; p.setAttribute('role', 'tabpanel'); p.setAttribute('aria-label', p.dataset.name)
  const b = el('button', {type: 'button', textContent: p.dataset.name, onclick: () => openPane(i)})
  b.setAttribute('role', 'tab'); b.setAttribute('aria-controls', p.id)
  b.onkeydown = e => {
    const d = {ArrowRight: 1, ArrowLeft: -1}[e.key]
    if (d) { const n = (i + d + panes.length) % panes.length; openPane(n); sTabs[n].focus() }
  }
  return b
})
$('sTabs').append(...sTabs)
function openPane(n) {
  panes.forEach((p, i) => { p.hidden = i !== n; sTabs[i].setAttribute('aria-selected', i === n); sTabs[i].tabIndex = i === n ? 0 : -1 })
}
// Aperçu de chaque skin, dessiné avec ses propres couleurs.
$('skins').append(...Object.entries(SKINS).map(([k, [name]]) => {
  const input = el('input', {type: 'radio', name: 'theme', value: k})
  const mini = svg(`<rect width="130" height="62" class="p-bg"/><rect x="10" y="9" width="46" height="6" rx="3" class="p-accent"/><rect x="10" y="22" width="70" height="31" rx="5" class="p-card"/><rect x="17" y="29" width="38" height="4" rx="2" class="p-ink"/><rect x="17" y="38" width="52" height="4" rx="2" class="p-dim"/><rect x="90" y="36" width="8" height="17" rx="2" class="p-false"/><rect x="101" y="28" width="8" height="25" rx="2" class="p-review"/><rect x="112" y="22" width="8" height="31" rx="2" class="p-keep"/>`, '0 0 130 62', '')
  mini.dataset.skin = k; mini.dataset.mode = skinMode(k)
  return el('label', {className: 'skin'}, input, mini, el('span', {textContent: name}))
}))
const showLevels = () => { for (const k of ['low', 'high']) $(k + 'Out').textContent = Math.round(form[k].value * 100) + ' %' }
form.low.oninput = () => { if (+form.high.value < +form.low.value) form.high.value = form.low.value; showLevels() }
form.high.oninput = () => { if (+form.low.value > +form.high.value) form.low.value = form.high.value; showLevels() }
const GROUPS = {person: 'Personne', vehicle: 'Véhicule', animal: 'Animal'}
function showLearned(c) {
  const pc = v => `${Math.round(v * 100)} %`, n = c.rejected + c.confirmed
  const changed = Object.keys(GROUPS).filter(g => c.limits[g].join() !== c.base.join())
  $('learned').replaceChildren(
    el('p', {className: 'help', textContent: n ? `Corrections retenues : ${nf.format(c.rejected)} faux positif${c.rejected > 1 ? 's' : ''}, ${nf.format(c.confirmed)} sujet${c.confirmed > 1 ? 's' : ''} confirmé${c.confirmed > 1 ? 's' : ''}.${changed.length ? '' : ` Un seuil change à partir de ${c.minimum} corrections pour un même sujet, si cela réduit les erreurs.`}` : `Aucune correction pour l'instant. Il en faut ${c.minimum} pour un même sujet.`}),
    ...changed.map(g => el('div', {className: 'line'}, el('b', {textContent: GROUPS[g]}), el('span', {textContent: `à vérifier dès ${pc(c.limits[g][0])}, à conserver dès ${pc(c.limits[g][1])}`}))),
    ...(n ? [smallButton('Oublier mes corrections', async () => {
      if (!await ask('Oublier vos corrections ?', 'Les seuils des réglages seront rétablis et les images reclassées.', 'Oublier', true)) return
      showLearned(await api('corrections', 'DELETE')); await refresh(); await load()
    })] : []))
}
// Aperçu immédiat de l'apparence ; Annuler ou Échap revient au choix enregistré.
const previewLook = () => showLook({theme: form.theme.value, thumb_size: form.thumb_size.value})
$('skins').onchange = form.thumb_size.onchange = previewLook
$('sCancel').onclick = () => { showLook(currentLook); $('settings').close() }
$('settings').oncancel = () => showLook(currentLook)
$('settingsBtn').onclick = guard(async () => {
  const [cfg, cams] = await Promise.all([api('settings'), api('cameras')])
  showLearned(await api('corrections'))
  for (const [k, v] of Object.entries(cfg)) if (form[k]) form[k].type === 'checkbox' ? form[k].checked = v : form[k].value = v
  draft = {scan_hours: cfg.scan_hours, folders: cfg.folders, alerts: cfg.alerts}
  $('engineInfo').textContent = stats.scan.engine ? `Utilisé en ce moment : ${stats.scan.engine}.` : "Le moteur choisi s'affichera ici après la prochaine analyse."
  $('videoInfo').hidden = stats.video_support
  showHours(); showCameras(cams); showFolders(); showAlerts(); await browse('')
  $('formError').textContent = ''; showLevels(); openPane(0); $('settings').showModal()
})
form.onsubmit = async e => {
  e.preventDefault()
  const wrong = form.querySelector('input:invalid')
  if (wrong) { wrong.closest('details')?.setAttribute('open', ''); openPane(panes.indexOf(wrong.closest('.pane'))); return wrong.reportValidity() }
  const body = {theme: form.theme.value, ...draft}
  for (const f of form.elements) if (f.name && f.type !== 'radio') body[f.name] = f.type === 'checkbox' ? f.checked : TEXT_FIELDS.includes(f.name) ? f.value : +f.value
  const names = {}
  for (const i of $('cams').querySelectorAll('input')) if (i.value.trim() !== i.defaultValue) names[i.dataset.source] = i.value
  try {
    saveLook(await api('settings', 'PUT', body))
    if (Object.keys(names).length) await api('cameras', 'PUT', names)
    $('settings').close(); toast('Réglages enregistrés.'); await refresh(); await load()
  } catch (err) { $('formError').textContent = err.message }
}

// ---------- listes : plages, caméras, répertoires, alertes ----------
// Copie de travail des réglages en liste ; envoyée seulement à l'enregistrement.
let draft = {scan_hours: [], folders: [], alerts: []}
const field = (type, value, set, props = {}) => {
  const i = el('input', {type, value, ...props}); i.oninput = () => set(i.value); return i
}
const smallButton = (text, onclick, label) => {
  const b = el('button', {type: 'button', textContent: text, onclick: guard(onclick)}); if (label) b.setAttribute('aria-label', label); return b
}
const timeRange = o => [' de ', field('time', o.from, v => { o.from = v }, {required: true, ariaLabel: 'Début'}), ' à ', field('time', o.to, v => { o.to = v }, {required: true, ariaLabel: 'Fin'})]

function showHours() {
  $('hours').replaceChildren(...draft.scan_hours.map((h, i) => el('div', {className: 'line'}, el('span', {}, ...timeRange(h)),
    smallButton('Retirer', () => { draft.scan_hours.splice(i, 1); showHours() }, `Retirer la plage ${i + 1}`))))
  $('addHours').hidden = draft.scan_hours.length >= 6
  $('hoursHelp').textContent = draft.scan_hours.length
    ? "Hors de ces plages, l'analyse se met en pause puis reprend où elle en était. « Analyser maintenant » fonctionne toujours."
    : "Aucune plage : l'analyse a lieu à toute heure."
}
$('addHours').onclick = () => { draft.scan_hours.push({from: '22:00', to: '06:00'}); showHours() }

function showCameras(cams) {
  $('cams').replaceChildren(...cams.map(c => {
    const input = el('input', {type: 'text', maxLength: 60, placeholder: c.source, defaultValue: c.name, value: c.name})
    input.dataset.source = c.source
    return el('label', {className: 'cam'}, c.sample ? el('img', {src: `api/thumb/${c.sample.id}?v=${c.sample.taken}-${c.sample.id}`, alt: ''}) : el('span'),
      el('span', {}, input, el('small', {textContent: `${c.source} · ${nf.format(c.count)} fichier${c.count > 1 ? 's' : ''}`})))
  }))
  if (!cams.length) $('cams').append(el('p', {textContent: 'Les caméras apparaîtront après la première analyse.'}))
}

function showFolders() {
  $('folderList').replaceChildren(el('div', {className: 'line'}, el('b', {textContent: 'Répertoire principal'})), ...draft.folders.map((f, i) => el('div', {className: 'line'}, el('b', {textContent: f}),
    smallButton('Retirer', async () => { draft.folders.splice(i, 1); showFolders(); await browse('') }, `Retirer ${f}`))))
}
async function browse(path) {
  const r = await api('folders?' + new URLSearchParams({path})), box = $('browser')
  if (!r.available) return box.replaceChildren(el('p', {className: 'help', textContent: "Pour ajouter un répertoire, montez-le d'abord dans la stack sous /sources, par exemple « /volume1/cameras:/sources/cameras ». La marche à suivre est dans le guide d'installation."}))
  const up = path.split('/').slice(0, -1).join('/'), join = n => path ? `${path}/${n}` : n
  const covered = p => draft.folders.some(f => `${p}/`.startsWith(`${f}/`) || `${f}/`.startsWith(`${p}/`))
  box.replaceChildren(el('fieldset', {}, el('legend', {textContent: `Répertoires disponibles${path ? ` dans ${path}` : ''}`}),
    ...(path ? [smallButton('← Remonter', () => browse(up))] : []),
    ...r.folders.map(n => el('div', {className: 'line'}, el('span', {textContent: n}), el('span', {},
      smallButton('Ouvrir', () => browse(join(n)), `Ouvrir ${n}`), ' ',
      ...(covered(join(n)) ? [] : [smallButton('Ajouter', async () => { draft.folders.push(join(n)); showFolders(); await browse(path) }, `Ajouter ${n}`)])))),
    ...(r.folders.length ? [] : [el('p', {className: 'help', textContent: 'Aucun sous-répertoire.'})])))
}

const ALERT_KINDS = {
  jeedom_scenario: ['Jeedom : lancer un scénario', 'Adresse de Jeedom', 'http://192.168.1.10', 'Clé API', 'Numéro du scénario'],
  jeedom_cmd: ['Jeedom : exécuter une commande', 'Adresse de Jeedom', 'http://192.168.1.10', 'Clé API', 'Numéro de la commande'],
  ntfy: ['ntfy : notification sur téléphone', 'Adresse du sujet', 'https://ntfy.sh/mon-sujet-secret', 'Jeton (facultatif)'],
  webhook: ['Autre service (webhook JSON)', 'Adresse', 'http://192.168.1.10:1880/tricam', 'Jeton (facultatif)'],
}
function showAlerts(openId) {
  $('addAlert').hidden = draft.alerts.length >= 20
  $('alertList').replaceChildren(...draft.alerts.map((a, i) => {
    const [, urlLabel, urlHint, keyLabel, targetLabel] = ALERT_KINDS[a.kind]
    const head = el('summary', {textContent: `${a.name || 'Sans nom'}${a.enabled ? '' : ' (désactivée)'}`})
    const check = (text, on, set) => { const c = el('input', {type: 'checkbox', checked: on}); c.onchange = () => set(c.checked); return el('label', {className: 'inline'}, c, ` ${text}`) }
    const toggle = (list, v) => on => { on ? a[list].push(v) : a[list] = a[list].filter(x => x !== v) }
    const kind = el('select', {}, ...Object.entries(ALERT_KINDS).map(([k, v]) => el('option', {value: k, textContent: v[0], selected: k === a.kind})))
    kind.onchange = () => { a.kind = kind.value; showAlerts(a.id) }
    const row = (text, ...x) => el('label', {className: 'row2'}, el('span', {textContent: text}), ...x)
    const result = el('span', {role: 'status'})
    const box = el('details', {className: 'alert', open: a.id === openId}, head,
      check('Active', a.enabled, v => { a.enabled = v }),
      row('Nom', field('text', a.name, v => { a.name = v; head.textContent = v || 'Sans nom' }, {required: true, maxLength: 40})),
      row('Service', kind),
      row(urlLabel, field('url', a.url, v => { a.url = v }, {required: true, placeholder: urlHint, pattern: 'https?://.+'})),
      row(keyLabel, field('password', a.key, v => { a.key = v }, {autocomplete: 'new-password', placeholder: a.keep_key ? 'Clé enregistrée' : '', required: a.kind.startsWith('jeedom') && !a.keep_key})),
      ...(targetLabel ? [row(targetLabel, field('text', a.target, v => { a.target = v }, {required: true, inputMode: 'numeric', pattern: '\\d+'}))] : []),
      el('fieldset', {}, el('legend', {textContent: 'Prévenir pour'}), ...Object.entries({person: 'Une personne', animal: 'Un animal', vehicle: 'Un véhicule'}).map(([k, t]) => check(t, a.subjects.includes(k), toggle('subjects', k)))),
      el('fieldset', {}, el('legend', {textContent: 'Caméras (aucune cochée : toutes)'}), ...[...new Set([...stats.cameras, ...a.cameras])].map(c => check(c, a.cameras.includes(c), toggle('cameras', c)))),
      el('p', {}, 'Chaque jour', ...timeRange(a), ' (deux heures égales : toute la journée)'),
      el('p', {}, 'Au plus une alerte toutes les ', field('number', a.pause, v => { a.pause = +v }, {min: 0, max: 1440, required: true}), ' min par caméra'),
      el('div', {className: 'line'}, el('span', {}, smallButton('Envoyer un essai', async () => {
        result.textContent = ' Envoi…'
        try { await api('alerts/test', 'POST', a); result.textContent = ' Essai envoyé.' } catch (e) { result.textContent = ` ${e.message}` }
      }), result), smallButton('Supprimer', () => { draft.alerts.splice(i, 1); showAlerts() }, `Supprimer l'alerte ${a.name}`)))
    return box
  }))
}
$('addAlert').onclick = () => {
  const id = `a${Date.now().toString(36)}`
  draft.alerts.push({id, name: `Alerte ${draft.alerts.length + 1}`, enabled: true, kind: 'jeedom_scenario', url: '', key: '', keep_key: false, target: '', subjects: ['person', 'animal'], cameras: [], from: '22:00', to: '06:00', pause: 5})
  showAlerts(id)
}
