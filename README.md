<img src="app/static/logo.svg" alt="" width="96">

# TriCam

[Faire un don](https://paypal.me/ThankYouCaVino)

Trie les photos et vidéos envoyées par FTP par des caméras de surveillance, et écarte les faux positifs : pluie, feuillage, insectes, reflets.

Un modèle de détection d'objets (YOLOX) cherche une personne, un véhicule ou un animal dans chaque image. Tout se passe sur votre machine : aucune image n'est envoyée sur Internet, et aucune carte graphique n'est nécessaire. Seules les alertes que vous configurez et la recherche de mises à jour communiquent avec l'extérieur.

## Fonctionnement

| Onglet | Contenu |
|---|---|
| Tableau de bord | Espace libéré, sujets détectés, heures de passage et statistiques par caméra |
| Faux positifs | Aucun sujet détecté |
| À vérifier | Détection incertaine, ou image prise à quelques secondes d'une image à conserver |
| À conserver | Sujet détecté |
| Corbeille | Images écartées, restaurables |
| Journal | Analyses, mises à la corbeille, suppressions, réglages modifiés… |

- Par défaut, rien n'est déplacé ni supprimé sans action de votre part.
- La corbeille est le dossier `.tricam-corbeille` du partage. L'arborescence d'origine y est conservée. **L'espace disque n'est libéré que lorsqu'elle est vidée.**
- La mise en corbeille et la suppression automatiques s'activent dans les réglages.
- L'apparence se choisit dans les réglages, parmi plusieurs skins clairs et sombres.
- Photos : `.jpg`, `.jpeg`, `.png`. Vidéos : `.264`, `.265` (y compris le format propre à certaines caméras), `.avi`, `.mp4`, `.mkv`, `.mov`.
- Les photos quasi identiques prises en rafale sont traitées ensemble : seule la zone qui change est analysée.
- Une vidéo est analysée à raison d'une image par seconde environ, jusqu'à la première détection certaine. Elle se lit ensuite dans l'interface, si le navigateur accepte son format (H.265 ne l'est pas partout).
- L'analyse peut être limitée à certaines plages horaires.

L'analyse approfondie, activée par défaut, zoome sur les images sans détection sûre. Elle retrouve des personnes en partie cachées, mais prend jusqu'à trois fois plus de temps.

La détection n'est pas infaillible : une personne floue, lointaine ou en partie cachée peut être manquée. Parcourez les premiers résultats avant d'activer l'automatisation.

## Installer avec Portainer

*Stacks*, *Add stack*, puis collez l'un de ces fichiers et renseignez ses variables :

- `docker-compose.yml` si les images sont dans un dossier de la machine Docker ;
- `docker-compose.smb.yml` si elles sont sur un partage réseau (Freebox, NAS…).

L'interface est ensuite disponible sur `http://<machine>:8080`.

| Variable | Rôle | Défaut |
|---|---|---|
| `TRICAM_PASSWORD` | Mot de passe de l'interface | obligatoire |
| `TRICAM_USER` | Utilisateur de l'interface | `admin` |
| `PORT` | Port de l'interface | `8080` |
| `PUID`, `PGID` | Compte utilisé pour lire et déplacer les fichiers | `1000` |
| `TRICAM_THREADS` | Cœurs utilisés par l'analyse (`0` : tous) ; aussi modifiable dans les réglages | `2` |
| `TZ` | Fuseau horaire | `Europe/Paris` |
| `IMAGES_PATH` | Dossier des images (version locale) | obligatoire |
| `SMB_HOST` | Adresse IP du serveur (version SMB) | obligatoire |
| `SMB_PATH` | Partage et dossier, par exemple `Freebox/Enregistrements/FTP` | obligatoire |
| `SMB_USER`, `SMB_PASSWORD` | Compte du partage | `guest`, vide |
| `SMB_VERSION` | Version du protocole | `3.0` |

Si le montage SMB échoue, essayez `SMB_VERSION=2.1`, puis `2.0`. Docker garde les options d'un volume déjà créé : supprimez le volume `images` de la stack avant de réessayer (cela n'efface pas les fichiers du partage). Le mot de passe SMB ne doit pas contenir de virgule.

L'interface est en HTTP. Ne l'exposez pas sur Internet sans proxy HTTPS.

## Caméras

TriCam reconnaît les caméras au nom des fichiers et à la taille des images. Si plusieurs caméras utilisent le même préfixe et la même taille, il les sépare d'après le nom incrusté en haut à gauche de l'image. Renommez-les dans *Réglages > Caméras* ; deux lignes de même nom sont réunies.

## Ajouter des répertoires

Un conteneur ne voit que les dossiers qu'on lui donne. Montez chaque répertoire sous `/sources` dans la stack :

```yaml
    volumes:
      - /volume1/cameras:/sources/cameras
```

Mettez la stack à jour, puis ajoutez-le dans *Réglages > Répertoires*. Chaque répertoire a sa propre corbeille.

## Alertes

*Réglages > Alertes* prévient un service quand une personne, un animal ou un véhicule est détecté, sur les caméras et à l'horaire de votre choix. Seuls les fichiers de moins d'une heure déclenchent une alerte ; l'heure des caméras doit donc être juste.

| Service | À renseigner |
|---|---|
| Jeedom, scénario | Adresse, clé API, numéro du scénario. Le scénario reçoit les tags `camera`, `sujet`, `date` et `heure`. |
| Jeedom, commande | Adresse, clé API, numéro de la commande. Une commande action reçoit `title` et `message`, une commande info reçoit le texte. |
| ntfy | Adresse du sujet, par exemple `https://ntfy.sh/un-nom-difficile-a-deviner` |
| Autre | Adresse qui reçoit un JSON : `camera`, `subjects`, `text`, `taken`, `media` |

## Accélération Intel (expérimental)

Le circuit graphique de nombreux processeurs Intel peut accélérer l'analyse. Dans la stack, prenez l'image `ghcr.io/abarthau/tricam:intel` et activez les lignes `devices` et `group_add`. `RENDER_GID` est le numéro affiché par `stat -c %g /dev/dri/renderD128` sur la machine Docker.

TriCam essaie d'abord le circuit graphique à part, et revient au processeur si le pilote échoue ou s'il est plus lent. *Réglages > Analyse* indique le moteur utilisé et sa vitesse.

## Mettre à jour

TriCam affiche sa version et signale quand une version plus récente est publiée. Il lit pour cela un fichier de ce dépôt sur GitHub, deux fois par jour ; vous pouvez le désactiver dans les réglages.

Dans Portainer, ouvrez la stack, puis *Editor*, *Update the stack*, en demandant de télécharger à nouveau l'image. Vos réglages et votre catalogue sont conservés.

## Publication de l'image

À chaque envoi sur `main`, le workflow « Image Docker » lance les tests puis publie `ghcr.io/abarthau/tricam:latest` (amd64 et arm64) et `:intel` (amd64). L'image porte aussi le numéro de version inscrit dans `app/__init__.py`. Augmentez ce numéro à chaque publication : c'est lui qui déclenche l'annonce de mise à jour.

Dans une copie (*fork*) du dépôt, l'image est publiée sous le nom du propriétaire de la copie : adaptez la ligne `image:` des fichiers `docker-compose`.

## Développer

```sh
pip install -r requirements.txt pytest httpx
python -m pytest
```

Pour lancer l'application hors Docker, placez `yolox_m.onnx` et `yolox_s.onnx` (adresses dans le `Dockerfile`) dans un dossier, puis définissez `TRICAM_IMAGES`, `TRICAM_DATA` et `TRICAM_MODELS` avant `uvicorn app.main:app --port 8080`.

## Licences

Code sous licence MIT. Lecture des vidéos avec PyAV (BSD) et FFmpeg. Modèles [YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) sous licence Apache 2.0.
