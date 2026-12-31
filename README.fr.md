<p align="center"><img src="docs/logo.svg" alt="Logo de TriCam" width="112" height="112"></p>

<h1 align="center">TriCam</h1>

<p align="center">
  <b>Le tri des photos et vidéos de vos caméras de surveillance, chez vous.</b><br>
  <a href="README.md">English</a> · <b>Français</b> · <a href="docs/INSTALL.fr.md">Installation</a> · <a href="docs/GUIDE.fr.md">Guide</a> · <a href="SECURITY.fr.md">Sécurité</a> · <a href="CHANGELOG.fr.md">Versions</a>
</p>

<p align="center">
  <a href="LICENSE"><img alt="Licence GPL-3.0" src="https://img.shields.io/badge/licence-GPL--3.0-1f6f5c"></a>
  <a href="https://github.com/abarthau/TriCam/actions/workflows/docker.yml"><img alt="Tests et image Docker" src="https://github.com/abarthau/TriCam/actions/workflows/docker.yml/badge.svg"></a>
  <a href="https://github.com/abarthau/TriCam/pkgs/container/tricam"><img alt="Docker amd64 et arm64" src="https://img.shields.io/badge/docker-amd64%20%7C%20arm64-2496ed"></a>
  <a href="https://paypal.me/ThankYouCaVino"><img alt="Faire un don" src="https://img.shields.io/badge/don-PayPal-ffc24b"></a>
</p>

> **Comme moi, tu as des caméras bas de gamme qui te spamment dès qu'il pleut ou qu'il y a du vent ?** Et leurs images commencent à prendre beaucoup de place sur ton FTP, ton NAS ou ailleurs ? TriCam est là pour t'aider.

La pluie et le vent ne sont pas seuls en cause : les feuilles, les insectes et les reflets déclenchent aussi les caméras. **TriCam** cherche une personne, un véhicule ou un animal dans chaque fichier qu'elles envoient par FTP, et met de côté ceux qui ne montrent rien.

**Vos images restent chez vous.** L'analyse se fait sur votre machine, sans carte graphique ni compte en ligne.

**En français et en anglais.** L'interface suit la langue de votre navigateur, et un bouton en haut permet d'en changer.

![Mettre les faux positifs à la corbeille](docs/images/trier.gif)

## Ce qu'il fait

- **Trier** : chaque photo ou vidéo est classée en faux positif, à vérifier ou à conserver.
- **Filtrer** par caméra, dossier et sujet : humain, animal, véhicule ou rien.
- **Apprendre de vos corrections** : TriCam ajuste ses seuils pour chaque caméra et reconnaît les erreurs qui se répètent au même endroit.
- **Regrouper** les images semblables, pour trier toute une série d'un coup.
- **Ignorer des zones** : entourez un arbre ou un drapeau, ses détections ne comptent plus. TriCam propose lui-même des zones.
- **Parcourir les jours** : chaque liste est séparée par date. Repliez un jour, ou sélectionnez-le d'un clic.
- **Zoomer, retoucher, partager** : rognez, améliorez une image de nuit en un clic, enregistrez une copie ou envoyez-la sur votre téléphone. L'original ne change jamais.
- **Regarder en direct** vos caméras réseau (RTSP, HTTP), en mosaïque ou en plein écran, et les orienter (ONVIF, D-Link).
- **Détecter en direct** et prévenir Jeedom en quelques secondes, pour les caméras que vous choisissez.
- **Garder l'important** : des favoris et des archives pour les images à retrouver.
- **Nettoyer sans risque** : les fichiers écartés vont dans une corbeille, d'où ils peuvent être restaurés. Par défaut, rien n'est déplacé ni supprimé sans votre action.
- **Lire les vidéos**, y compris les `.264` et `.265` propres à certaines caméras.
- **Aller vite** : les photos quasi identiques d'une rafale sont traitées ensemble, et l'analyse peut se limiter à certaines heures.
- **Prévenir** Jeedom, ntfy ou un autre service quand une personne, un animal ou un véhicule est détecté.
- **Commander depuis Jeedom** : démarrer ou arrêter l'analyse dans un scénario.
- **Sauvegarder** les réglages et les classements dans un fichier chiffré, à la main, automatiquement ou depuis Jeedom, avec une copie sur un serveur Samba si vous le souhaitez.
- **Partager l'accès** : un compte par personne, avec photo de profil, et des réglages réservés aux administrateurs.
- **Sur Android** : une [application](android/README.md) pour le direct et le tri.
- **Suivre** : frise des fichiers analysés ou en attente, tableau de bord à composer, espace libéré, heures de passage, statistiques par caméra et journal.

![Tableau de bord](docs/images/accueil.png)

### En images

**Sélectionner** d'un clic, ou une série en glissant la souris, puis agrandir :

![Sélection de photos et visionneuse](docs/images/selection.gif)

**Filtrer** les images où rien n'est détecté et les écarter d'un coup :

![Filtre par sujet](docs/images/filtre.gif)

**Lire une vidéo** sans quitter la page :

![Lecture d'une vidéo](docs/images/videos.gif)

**Retoucher** une copie : cadre, lumière, contraste, couleurs :

![Retouche d'une image](docs/images/retouche.png)

**Choisir une apparence**, claire ou sombre :

![Choix d'un skin](docs/images/skins.gif)

<p align="center">
  <img src="docs/images/mobile-tableau-de-bord.png" alt="Tableau de bord sur téléphone" width="240">
  <img src="docs/images/mobile-a-conserver.png" alt="Photos à conserver sur téléphone" width="240">
</p>

*Les scènes sont dessinées et les résultats fictifs : ces images montrent l'interface, pas la précision de la détection.*

## Installation

Il faut Docker, sur un NAS, un mini-PC ou un serveur (amd64 ou arm64).

| Vos images sont… | Fichier à coller dans Portainer |
|---|---|
| dans un dossier de la machine Docker | [`docker-compose.yml`](docker-compose.yml) |
| sur un partage réseau (box, NAS…) | [`docker-compose.smb.yml`](docker-compose.smb.yml) |

### Essai rapide

Les images sont dans un dossier de la machine Docker ? Récupérez le fichier :

```sh
mkdir tricam && cd tricam
curl -O https://raw.githubusercontent.com/abarthau/TriCam/main/docker-compose.yml
```

Créez à côté un fichier `.env`, avec votre dossier, un mot de passe, et le compte qui a le droit de lire et de déplacer ces fichiers :

```ini
IMAGES_PATH=/volume1/cameras
TRICAM_PASSWORD=choisissez-un-mot-de-passe
PUID=1000
PGID=1000
```

Lancez `docker compose up -d`, puis ouvrez `http://<machine>:8080` et connectez-vous avec `admin`. Cliquez sur **Analyser maintenant** : rien n'est déplacé tant que vous ne le demandez pas.

Le pas à pas, les variables et le dépannage sont dans le [guide d'installation](docs/INSTALL.fr.md). <a id="mettre-à-jour"></a>Pour [mettre à jour](docs/INSTALL.fr.md#mettre-à-jour), il suffit de télécharger à nouveau l'image.

## Limites

- La détection n'est pas infaillible : une personne floue, lointaine ou en partie cachée peut être manquée. Parcourez les premiers résultats avant d'activer la mise à la corbeille automatique.
- TriCam trie des fichiers déjà enregistrés. Il montre et surveille les caméras en direct, mais n'enregistre pas de vidéo : ce n'est ni un système d'alarme ni un enregistreur.

## Vie privée et sécurité

TriCam ne contacte l'extérieur que pour chercher une mise à jour sur GitHub, ce qui se désactive, et pour envoyer les alertes que vous configurez. Sur votre réseau, il lit les caméras que vous ajoutez à l'onglet Direct. Une alerte contient le nom de la caméra, le sujet et l'heure, jamais l'image. Une image ne sort de TriCam que si vous la partagez vous-même, par exemple vers votre téléphone avec ntfy.

L'interface est protégée par des comptes et des mots de passe, mais en HTTP : ne l'exposez pas directement sur Internet. Les protections du navigateur sont comparées aux recommandations de l'ANSSI dans une [grille](docs/GRILLE-ANSSI.md), écarts compris. C'est une auto-évaluation, pas une certification. Voir [Sécurité](SECURITY.fr.md).

Si vos caméras filment autre chose que votre propriété, d'autres règles s'appliquent : voir la [page de la CNIL](https://www.cnil.fr/fr/la-videosurveillance-videoprotection-chez-soi).

## Contribuer, soutenir

[Signaler un problème ou proposer une idée](https://github.com/abarthau/TriCam/issues/new/choose) · [Contribuer](CONTRIBUTING.fr.md) · [Signaler une faille](SECURITY.fr.md#signaler-une-faille)

TriCam est gratuit. Un don est bienvenu, jamais obligatoire : [paypal.me/ThankYouCaVino](https://paypal.me/ThankYouCaVino).

## Licences

Copyright © 2026 les contributeurs de TriCam.

TriCam est un logiciel libre, distribué sous [licence publique générale GNU, version 3](LICENSE) (GPL-3.0), sans aucune garantie. Si vous distribuez une version modifiée, vous devez en fournir le code source sous la même licence. Les versions 1.5.0 et antérieures ont été publiées sous licence MIT.

Modèles [YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) sous licence Apache 2.0. Lecture des vidéos avec PyAV (BSD) et FFmpeg.
