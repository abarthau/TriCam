'use strict'
// Application Android : la page s'y affiche, et le téléphone lui prête sa galerie et son menu de partage.
const phoneApp = window.TriCamApp
const toBase64 = blob => new Promise((done, fail) => { const r = new FileReader(); r.onload = () => done(r.result.split(',')[1]); r.onerror = () => fail(r.error); r.readAsDataURL(blob) })
// Touche retour du téléphone. Renvoie faux s'il n'y a rien à fermer : l'application passe alors en arrière-plan.
window.appBack = () => {
  const box = [...document.querySelectorAll('dialog[open]')].pop()
  if (box) { if (box.dispatchEvent(new Event('cancel', {cancelable: true}))) box.close(); return true }
  if (tab === 'live' && liveOne) { liveOne = null; showLive(); return true }
  return false
}
if (phoneApp) { $('appServer').hidden = false; $('appChange').onclick = () => phoneApp.server() }
