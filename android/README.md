# TriCam pour Android

*English below.*

L'application affiche l'interface de votre serveur TriCam sur le téléphone : caméras en direct, tri, retouche, réglages. Elle ajoute la connexion mémorisée, l'enregistrement des images dans la galerie (dossier `Pictures/TriCam`), le menu de partage, le plein écran et la touche retour. Il faut Android 10 ou plus récent, et TriCam 1.11.0 ou plus récent sur le serveur.

- L'application ne contacte que le serveur que vous indiquez. Les autres liens s'ouvrent dans le navigateur.
- Le mot de passe est chiffré par une clé gardée par le téléphone, et exclu des sauvegardes.
- Hors de la maison, passez par un VPN ou une adresse HTTPS. Une adresse publique en HTTP déclenche un avertissement.
- Pas de notification par l'application : utilisez une alerte ntfy.

## Compiler

Avec Java 17, Gradle 8.9 et le SDK Android 35 : `gradle -p android testDebugUnitTest assembleDebug`.

## Publier une version signée

Android n'accepte une mise à jour que si elle porte la même signature. Créez la clé une seule fois, et gardez-en une copie sûre : sa perte oblige à désinstaller l'application.

```
keytool -genkeypair -keystore tricam.jks -alias tricam -keyalg RSA -keysize 4096 -validity 10000
```

Dans *Settings > Secrets and variables > Actions* du dépôt, ajoutez `ANDROID_KEYSTORE` (le fichier en base64) et `ANDROID_KEYSTORE_PASSWORD`. Chaque nouveau `versionName` poussé sur `main` est alors publié.

---

The app shows your TriCam server's interface on your phone: live cameras, sorting, editing, settings. It adds a saved connection, saving images to the gallery, the share menu, full screen and the back button. It needs Android 10 or later, and TriCam 1.11.0 or later on the server.

It only contacts the server you enter. The password is encrypted with a key kept by the phone and excluded from backups. Away from home, use a VPN or an HTTPS address.
