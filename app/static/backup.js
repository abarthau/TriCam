'use strict'
// Sauvegardes : à la demande, automatiques, et import. Tout se passe sur le serveur ; la page ne voit jamais la clé.
const PLACES = {share: T('partage des images'), data: T('volume de TriCam')}
let backupState = null, backupPick = null, backupTimer
$('backupBtn').onclick = guard(async () => { await loadBackup(true); $('backup').showModal() })
$('bClose').onclick = () => $('backup').close()
$('backup').onclose = () => { clearTimeout(backupTimer); $('bImport').hidden = true }
async function loadBackup(fill) {
  const b = backupState = await api('backup'), last = b.last, date = at => WHEN.format(at * 1000)
  $('bNow').disabled = b.running || !b.ready
  $('bLast').className = last && !last.ok && !b.running ? 'bad' : ''
  $('bLast').textContent = b.running ? T('Sauvegarde en cours…') : !b.ready ? T('Choisissez un mot de passe ci-dessous pour commencer.') : !last ? T('Aucune sauvegarde pour le moment.')
    : last.ok ? T('Dernière sauvegarde : {date}, {size}.', {date: date(last.at), size: bytes(last.size)}) : T('Échec le {date} : {reason}', {date: date(last.at), reason: S(last.error)})
  $('bNext').textContent = b.next && !b.running ? b.next * 1000 <= Date.now() ? T('La prochaine part dans un instant.') : T('Prochaine : {date}.', {date: date(b.next)}) : ''
  if (fill) { $('bDays').value = b.days; $('bHour').value = b.hour; $('bKeep').value = b.keep; $('bPlace').value = b.place; $('bPass').value = ''; $('bError').textContent = '' }
  $('bPass').required = !b.ready; $('bPass').placeholder = b.ready ? T('Enregistré : laissez vide pour le garder') : ''
  $('bFiles').replaceChildren(...b.files.map(f => el('div', {className: 'account'}, el('div', {}, el('b', {textContent: date(f.at)}), el('span', {className: 'help', textContent: `${bytes(f.size)}, ${PLACES[f.place]}`})),
    el('div', {className: 'buttons'}, tipped(face(el('a', {href: `api/backup/${f.place}/${f.name}`, download: f.name, className: 'asButton'}), 'down', T('Télécharger')), T('Garder une copie ailleurs, par exemple sur votre ordinateur')),
      button(T('Importer'), () => pickBackup({place: f.place, name: f.name}, f.own, date(f.at)), '', 'undo'), button(T('Supprimer'), () => removeBackup(f, date(f.at)), '', 'bin')))))
  $('bNone').hidden = !!b.files.length
  clearTimeout(backupTimer)
  if (b.running) backupTimer = setTimeout(guard(() => loadBackup()), 1500)
}
$('bForm').onsubmit = failing('bError', async () => {
  await api('backup', 'PUT', {days: +$('bDays').value, hour: $('bHour').value, keep: +$('bKeep').value, place: $('bPlace').value, password: $('bPass').value})
  toast(T('Sauvegardes réglées.')); await loadBackup(true)
})
$('bNow').onclick = guard(async () => { await api('backup', 'POST'); await loadBackup(); if (!backupState.running) setTimeout(guard(() => loadBackup()), 1500) })
async function removeBackup(f, date) {
  if (!await ask(T('Supprimer la sauvegarde du {date} ?', {date}), T('Le fichier est effacé tout de suite. Cette action est irréversible.'), T('Supprimer'), true)) return
  await api(`backup/${f.place}/${f.name}`, 'DELETE'); await loadBackup()
}

// ---------- import ----------
function pickBackup(which, own, title) {
  backupPick = which; $('bImport').reset(); $('bImport').hidden = false; $('iError').textContent = ''
  $('iTitle').textContent = T('Importer « {name} »', {name: title}); $('iPassRow').hidden = own; $('iPass').required = !own
  $('bImport').scrollIntoView({block: 'nearest'}); (own ? $('iGo') : $('iPass')).focus()
}
$('bUpload').onclick = () => $('bFile').click()
$('bFile').onchange = failing('bError', async () => {
  const file = $('bFile').files[0]; $('bFile').value = ''
  if (!file) return
  $('bUpload').disabled = true; toast(T('Envoi de la sauvegarde…'))
  try {
    const r = await fetch('api/backup/file', {method: 'PUT', headers: {'X-TriCam': '1', 'Content-Type': 'application/octet-stream'}, body: file}), d = await r.json().catch(() => ({}))
    if (!r.ok) throw new Error(S(d.detail) || T('Erreur {n}', {n: r.status}))
    pickBackup({}, d.own, file.name)
  } finally { $('bUpload').disabled = false }
})
$('iCancel').onclick = () => { $('bImport').hidden = true }
$('bImport').onsubmit = failing('iError', async () => {
  $('iGo').disabled = true; $('iError').textContent = ''; face($('iGo'), 'undo', T('Import en cours…'))
  try { await api('backup/restore', 'POST', {...backupPick, password: $('iPass').value}) } finally { $('iGo').disabled = false; face($('iGo'), 'undo', T('Tout remplacer')) }
  location.reload()
})
