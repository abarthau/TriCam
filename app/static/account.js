'use strict'
// Profil de la personne connectée, et comptes gérés par les administrateurs. Le serveur vérifie chaque droit.
let me = null, bySession = false, accountEdited = null
const isAdmin = () => !me || me.role === 'admin' // sans compte, TriCam est ouvert à tous

// Photo, ou initiales à défaut.
function avatar(a) {
  const box = el('span', {className: 'avatar'}); box.setAttribute('aria-hidden', 'true')
  if (a?.photo) box.append(el('img', {src: `api/photo/${a.id}?v=${a.photo}`, alt: ''}))
  else if (a) box.textContent = a.name.split(/\s+/).slice(0, 2).map(w => [...w][0]).join('').toUpperCase()
  else box.append(icon('person'))
  return box
}
async function loadMe() {
  const r = await api('me'); me = r.account; bySession = r.session
  document.documentElement.dataset.role = isAdmin() ? 'admin' : 'user'
  $('meBtn').replaceChildren(avatar(me), el('span', {textContent: me ? me.name : T('Comptes')}))
  $('meBtn').setAttribute('aria-label', me ? me.name : T('Comptes'))
  tipped($('meBtn'), me ? T('Votre profil, photo et mot de passe') : T('Protéger TriCam par un compte'))
  $('settingsBtn').hidden = !isAdmin()
}

// ---------- profil ----------
$('meBtn').onclick = guard(() => me ? openProfile() : openAccounts())
function showProfile() {
  $('mPhoto').replaceChildren(avatar(me)); $('mForget').hidden = !me.photo
  $('mRole').textContent = me.role === 'admin' ? T('Administrateur') : T('Utilisateur')
  $('mName').value = me.name; $('mLogin').value = me.login
}
function openProfile() {
  showProfile(); $('mError').textContent = $('wError').textContent = ''; $('mPassword').reset(); $('mChange').open = false
  $('mAccounts').hidden = !isAdmin(); $('mOut').hidden = !bySession
  $('profile').showModal()
}
// L'application Android garde l'identifiant et le mot de passe : elle doit connaître les nouveaux.
function tellPhone() { if (phoneApp && !bySession) { toast(T("Saisissez vos nouveaux accès dans l'application.")); phoneApp.server() } }
const failing = (place, fn) => async e => { e?.preventDefault(); $(place).textContent = ''; try { await fn() } catch (x) { $(place).textContent = x.message } }
$('mForm').onsubmit = failing('mError', async () => {
  const before = me.login
  await api('me', 'PUT', {name: $('mName').value, login: $('mLogin').value}); await loadMe(); showProfile(); toast(T('Profil enregistré.'))
  if (me.login !== before) tellPhone()
})
$('mPassword').onsubmit = failing('wError', async () => {
  if ($('wNew').value !== $('wAgain').value) throw new Error(T('Les deux nouveaux mots de passe sont différents.'))
  await api('me/password', 'PUT', {current: $('wOld').value, password: $('wNew').value})
  $('mPassword').reset(); $('mChange').open = false; toast(T('Mot de passe changé. Vos autres appareils sont déconnectés.')); tellPhone()
})
$('mPick').onclick = () => $('mFile').click()
$('mFile').onchange = failing('mError', async () => {
  const file = $('mFile').files[0]; $('mFile').value = ''
  if (!file) return
  const picture = await createImageBitmap(file).catch(() => { throw new Error(T('Cette image ne peut pas être lue. Choisissez un fichier JPEG, PNG ou WebP.')) })
  // Réduite ici : l'original, souvent lourd et localisé, ne quitte pas l'appareil.
  const side = Math.min(picture.width, picture.height), canvas = el('canvas', {width: 512, height: 512}), pen = canvas.getContext('2d')
  pen.fillStyle = '#fff'; pen.fillRect(0, 0, 512, 512)
  pen.drawImage(picture, (picture.width - side) / 2, (picture.height - side) / 2, side, side, 0, 0, 512, 512); picture.close()
  const blob = await new Promise(done => canvas.toBlob(done, 'image/jpeg', .9))
  const r = await fetch('api/me/photo', {method: 'PUT', headers: {'X-TriCam': '1', 'Content-Type': 'image/jpeg'}, body: blob})
  if (!r.ok) throw new Error(S((await r.json().catch(() => ({}))).detail) || T('Erreur {n}', {n: r.status}))
  await loadMe(); showProfile()
})
$('mForget').onclick = failing('mError', async () => { await api('me/photo', 'DELETE'); await loadMe(); showProfile() })
$('mOut').onclick = guard(async () => { await api('logout', 'POST'); location.reload() })
$('mClose').onclick = () => $('profile').close()
$('mAccounts').onclick = guard(async () => { $('profile').close(); await openAccounts() })

// ---------- utilisateurs ----------
async function openAccounts() { await showAccounts(); if (!$('accounts').open) $('accounts').showModal() }
async function showAccounts() {
  const list = await api('accounts')
  $('aForm').hidden = !!list.length; $('aNew').hidden = !list.length; $('aOpen').hidden = !!list.length
  if (!list.length) editAccount(null)
  $('aList').replaceChildren(...list.map(a => el('div', {className: 'account'}, avatar(a),
    el('div', {}, el('b', {textContent: a.name}), el('span', {className: 'help', textContent: `${a.login}, ${a.role === 'admin' ? T('administrateur') : T('utilisateur')}`}),
      el('span', {className: 'help', textContent: a.seen ? T('Dernière connexion : {date}', {date: WHEN.format(a.seen * 1000)}) : T('Jamais connecté')})),
    el('div', {className: 'buttons'}, ...(a.id === me?.id ? [button(T('Mon profil'), () => { $('accounts').close(); openProfile() }, '', 'person')]
      : [button(T('Modifier'), () => editAccount(a), '', 'gear'), button(T('Supprimer'), () => removeAccount(a), '', 'bin')])))))
}
function editAccount(a) {
  accountEdited = a; $('aForm').reset(); $('aForm').hidden = false; $('aNew').hidden = true; $('aError').textContent = ''
  $('aTitle').textContent = a ? T('Modifier {name}', {name: a.name}) : me ? T('Nouvel utilisateur') : T('Premier compte')
  if (a) { $('aName').value = a.name; $('aLogin').value = a.login; $('aRole').value = a.role }
  $('aRoleRow').hidden = !me; $('aPass').required = !a; $('aPassHelp').hidden = !a; $('aCancel').hidden = !me
  if ($('accounts').open) $('aName').focus()
}
const closeForm = () => { $('aForm').hidden = true; $('aNew').hidden = false }
$('aNew').onclick = () => editAccount(null)
$('aCancel').onclick = closeForm
$('aClose').onclick = () => $('accounts').close()
$('aForm').onsubmit = failing('aError', async () => {
  const body = {name: $('aName').value, login: $('aLogin').value, role: $('aRole').value, ...($('aPass').value && {password: $('aPass').value})}
  if (accountEdited) await api(`accounts/${accountEdited.id}`, 'PUT', body); else await api('accounts', 'POST', body)
  toast(accountEdited ? T('Compte enregistré.') : T('Compte créé.'))
  await loadMe(); closeForm(); await showAccounts()
})
async function removeAccount(a) {
  if (!await ask(T('Supprimer le compte de {name} ?', {name: a.name}), T('Cette personne sera déconnectée tout de suite. Les images et les réglages ne changent pas.'), T('Supprimer'), true)) return
  await api(`accounts/${a.id}`, 'DELETE'); await showAccounts()
}
