'use strict'
// Page de connexion. Le serveur l'affiche à la place de TriCam tant que personne n'est connecté.
$('login').onsubmit = async e => {
  e.preventDefault()
  $('lGo').disabled = true; $('lError').textContent = ''
  try {
    const r = await fetch('api/login', {method: 'POST', headers: {'X-TriCam': '1', 'Content-Type': 'application/json'}, body: JSON.stringify({login: $('lUser').value, password: $('lPass').value})})
    if (r.ok) return location.reload()
    const detail = (await r.json().catch(() => ({}))).detail
    $('lError').textContent = typeof detail === 'string' ? S(detail) : T('Erreur {n}', {n: r.status})
    $('lPass').select()
  } catch { $('lError').textContent = T('TriCam ne répond pas. Vérifiez la connexion, puis réessayez.') }
  $('lGo').disabled = false
}
