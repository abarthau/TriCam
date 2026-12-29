'use strict'
// Chargé avant l'affichage : applique le skin enregistré, sans flash de couleurs.
const SKINS = {
  auto: ['Automatique', 'Suit votre appareil'], clair: ['Clair', 'light'], sombre: ['Sombre', 'dark'], sable: ['Sable', 'light'],
  lavande: ['Lavande', 'light'], ocean: ['Océan', 'dark'], braise: ['Braise', 'dark'], contraste: ['Contraste élevé', 'dark'],
}
const systemDark = matchMedia('(prefers-color-scheme: dark)')
let currentLook = {theme: 'auto', thumb_size: 'normal'}
try { currentLook = {...currentLook, ...JSON.parse(localStorage.getItem('tricam-look'))} } catch { /* stockage indisponible */ }
const skinMode = skin => skin === 'auto' ? (systemDark.matches ? 'dark' : 'light') : SKINS[skin][1]
function showLook({theme, thumb_size}) {
  if (!SKINS[theme]) theme = 'auto'
  Object.assign(document.documentElement.dataset, {skin: theme, mode: skinMode(theme), thumb: thumb_size})
}
function saveLook({theme, thumb_size}) {
  currentLook = {theme, thumb_size}; showLook(currentLook)
  try { localStorage.setItem('tricam-look', JSON.stringify(currentLook)) } catch { /* idem */ }
}
systemDark.addEventListener('change', () => showLook(currentLook))
showLook(currentLook)
