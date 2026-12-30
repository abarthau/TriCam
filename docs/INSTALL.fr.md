[English](INSTALL.md) · **Français** · [Accueil du projet](https://github.com/abarthau/TriCam/blob/main/README.fr.md)

# Installer TriCam

## Avec Portainer

1. Ouvrez *Stacks*, puis *Add stack*. Donnez un nom, par exemple `tricam`.
2. Choisissez *Web editor* et collez l'un de ces fichiers :
   - [`docker-compose.yml`](https://github.com/abarthau/TriCam/blob/main/docker-compose.yml) si les images sont dans un dossier de la machine Docker ;
   - [`docker-compose.smb.yml`](https://github.com/abarthau/TriCam/blob/main/docker-compose.smb.yml) si elles sont sur un partage réseau.
3. Sous *Environment variables*, ajoutez les variables obligatoires du tableau ci-dessous.
4. Cliquez sur *Deploy the stack*, puis ouvrez `http://<machine>:8080`.
5. Connectez-vous avec `admin` et votre mot de passe, puis cliquez sur **Analyser maintenant**.

La première analyse d'un gros dossier peut durer des heures. Vous pouvez consulter les résultats pendant ce temps.

## Sans Portainer

Placez le fichier choisi dans un dossier, avec un fichier `.env` qui contient les variables, puis lancez :

```sh
docker compose up -d
```

## Variables

| Variable | Rôle | Défaut |
|---|---|---|
| `TRICAM_PASSWORD` | Mot de passe du premier compte | obligatoire |
| `TRICAM_USER` | Identifiant du premier compte | `admin` |
| `PORT` | Port de l'interface, à changer si 8080 est déjà pris | `8080` |
| `PUID`, `PGID` | Compte utilisé pour lire et déplacer les fichiers | `1000` |
| `TRICAM_THREADS` | Cœurs utilisés par l'analyse (`0` : tous), aussi modifiable dans les réglages | `2` |
| `TZ` | Fuseau horaire | `Europe/Paris` |

Pour un dossier local :

| Variable | Rôle | Défaut |
|---|---|---|
| `IMAGES_PATH` | Dossier des images, par exemple `/volume1/cameras` | obligatoire |

Pour un partage réseau :

| Variable | Rôle | Défaut |
|---|---|---|
| `SMB_HOST` | Adresse IP du serveur | obligatoire |
| `SMB_PATH` | Partage et dossier, par exemple `Freebox/Enregistrements/FTP` | obligatoire |
| `SMB_USER`, `SMB_PASSWORD` | Compte du partage. Le mot de passe ne doit pas contenir de virgule. | `guest`, vide |
| `SMB_VERSION` | Version du protocole | `3.0` |

## Ajouter des répertoires

Un conteneur ne voit que les dossiers qu'on lui donne. Montez chaque répertoire sous `/sources` dans la stack :

```yaml
    volumes:
      - /volume1/cameras:/sources/cameras
```

Mettez la stack à jour, puis ajoutez le répertoire dans *Réglages > Répertoires*.

![Réglages, onglet Répertoires](images/reglages-repertoires.png)

## Mettre à jour

TriCam affiche sa version et signale quand une plus récente est publiée.

Dans Portainer, ouvrez la stack, puis *Editor* et *Update the stack*, en demandant de télécharger à nouveau l'image. Sans Portainer : `docker compose pull`, puis `docker compose up -d`.

Vos réglages et votre catalogue sont conservés dans le volume `tricam-data`.

Pour rester sur une version précise, remplacez `latest` par son numéro dans la ligne `image:`.

## Accélération Intel (expérimental)

Le circuit graphique de nombreux processeurs Intel peut accélérer l'analyse. Dans la stack :

1. prenez l'image `ghcr.io/abarthau/tricam:intel` (amd64 seulement) ;
2. retirez les `#` des lignes `devices` et `group_add` ;
3. donnez à `RENDER_GID` le numéro affiché par `stat -c %g /dev/dri/renderD128` sur la machine Docker.

TriCam essaie d'abord le circuit graphique à part. Il revient au processeur si le pilote échoue ou s'il est plus lent. *Réglages > Analyse* indique le moteur utilisé et sa vitesse.

## Accès depuis l'extérieur

L'interface est en HTTP. N'ouvrez pas son port sur votre box. Passez par un VPN, ou par un proxy inverse en HTTPS.

## Dépannage

| Problème | À essayer |
|---|---|
| Le partage SMB ne se monte pas | `SMB_VERSION=2.1`, puis `2.0`. Supprimez le volume `images` de la stack avant chaque essai, car Docker garde ses anciennes options. Les fichiers du partage ne sont pas effacés. |
| Le port est déjà utilisé | Changez `PORT`, par exemple `8095`. |
| Les fichiers ne peuvent pas être mis à la corbeille | Donnez à `PUID` et `PGID` un compte qui peut écrire dans le dossier. |
| Aucune image n'apparaît | Vérifiez `IMAGES_PATH` ou `SMB_PATH`, puis consultez l'onglet **Journal**. |
| Une vidéo `.265` ne se lit pas | Le navigateur n'accepte pas le H.265. Essayez-en un autre ; l'analyse, elle, fonctionne. |
| Le mot de passe est refusé | Un administrateur peut en donner un nouveau dans *Utilisateurs*. Sinon, donnez à `TRICAM_PASSWORD` une valeur **différente** dans la stack et mettez-la à jour : le compte `TRICAM_USER` reprend ce mot de passe et redevient administrateur. |
