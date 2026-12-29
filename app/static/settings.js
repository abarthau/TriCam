// Réglages, répartis en onglets.
const form = $('form'), panes = [...form.querySelectorAll('.pane')], TEXT_FIELDS = ['model', 'theme', 'thumb_size']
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
  const mini = svg(`<rect width="130" height="62" style="fill:var(--bg)"/><rect x="10" y="9" width="46" height="6" rx="3" style="fill:var(--accent)"/><rect x="10" y="22" width="70" height="31" rx="5" style="fill:var(--card);stroke:var(--line)"/><rect x="17" y="29" width="38" height="4" rx="2" style="fill:var(--ink)"/><rect x="17" y="38" width="52" height="4" rx="2" style="fill:var(--dim)"/><rect x="90" y="36" width="8" height="17" rx="2" style="fill:var(--c-false)"/><rect x="101" y="28" width="8" height="25" rx="2" style="fill:var(--c-review)"/><rect x="112" y="22" width="8" height="31" rx="2" style="fill:var(--c-keep)"/>`, '0 0 130 62', '')
  mini.dataset.skin = k; mini.dataset.mode = skinMode(k)
  return el('label', {className: 'skin'}, input, mini, el('span', {textContent: name}))
}))
const showLevels = () => { for (const k of ['low', 'high']) $(k + 'Out').textContent = Math.round(form[k].value * 100) + ' %' }
form.low.oninput = () => { if (+form.high.value < +form.low.value) form.high.value = form.low.value; showLevels() }
form.high.oninput = () => { if (+form.low.value > +form.high.value) form.low.value = form.high.value; showLevels() }
// Aperçu immédiat de l'apparence ; Annuler ou Échap revient au choix enregistré.
const previewLook = () => showLook({theme: form.theme.value, thumb_size: form.thumb_size.value})
$('skins').onchange = form.thumb_size.onchange = previewLook
$('sCancel').onclick = () => { showLook(currentLook); $('settings').close() }
$('settings').oncancel = () => showLook(currentLook)
$('settingsBtn').onclick = guard(async () => {
  for (const [k, v] of Object.entries(await api('settings'))) form[k].type === 'checkbox' ? form[k].checked = v : form[k].value = v
  $('formError').textContent = ''; showLevels(); openPane(0); $('settings').showModal()
})
form.onsubmit = async e => {
  e.preventDefault()
  const wrong = form.querySelector('input:invalid')
  if (wrong) { openPane(panes.indexOf(wrong.closest('.pane'))); return wrong.reportValidity() }
  const body = {theme: form.theme.value}
  for (const f of form.elements) if (f.name && f.type !== 'radio') body[f.name] = f.type === 'checkbox' ? f.checked : TEXT_FIELDS.includes(f.name) ? f.value : +f.value
  try {
    saveLook(await api('settings', 'PUT', body))
    $('settings').close(); toast('Réglages enregistrés.'); await refresh(); await load()
  } catch (err) { $('formError').textContent = err.message }
}
