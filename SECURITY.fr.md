[English](SECURITY.md) · **Français**

# Sécurité

TriCam est conçu pour un réseau domestique de confiance. Ne l'exposez pas directement sur Internet : passez par un VPN, ou par un proxy inverse en HTTPS.

## Signaler une faille

N'ouvrez pas de ticket public. Dans l'onglet **Security** du dépôt, choisissez **Report a vulnerability** : le signalement reste privé.

Seule la dernière version publiée est corrigée.

## Ce qui sort de chez vous

| Destination | Quand | Contenu |
|---|---|---|
| GitHub | Deux fois par jour, sauf si vous le désactivez | Lecture du numéro de la dernière version. GitHub voit votre adresse IP. |
| Votre service d'alerte | Quand une alerte que vous avez créée se déclenche | Nom de la caméra, sujet, date et heure. Jamais l'image. |
| Votre serveur ntfy | Quand vous envoyez vous-même une image avec **Partager** | L'image choisie, le nom de la caméra, la date et l'heure. Sur un serveur public, toute personne qui connaît le nom du sujet peut la voir. |
| Vos caméras réseau | Pendant que quelqu'un regarde l'onglet **Direct** ou oriente une caméra, quand vous cliquez sur **Tester** ou **Interroger en ONVIF**, et en permanence pour une caméra surveillée | L'identifiant et le mot de passe saisis pour cette caméra, en clair si son adresse commence par `rtsp://` ou `http://` |

Il n'y a ni statistique d'utilisation, ni compte, ni ressource chargée depuis un autre site.

## Recommandations de l'ANSSI (auto-évaluation)

**TriCam n'a été ni audité, ni certifié, ni qualifié par l'ANSSI.** Ce tableau est tenu par le projet et indique aussi les écarts. La [grille ANSSI](docs/GRILLE-ANSSI.md) détaille les protections côté navigateur.

| Sujet | État | Ce que fait TriCam |
|---|---|---|
| Mot de passe obligatoire | Fait avec les fichiers fournis | La stack refuse de démarrer sans `TRICAM_PASSWORD`. Lancé autrement et sans mot de passe, TriCam est ouvert à tous. |
| Robustesse du mot de passe | **À votre charge** | TriCam ne vérifie pas sa longueur. Choisissez une longue phrase. |
| Stockage du mot de passe | **Partiel** | Il est lu dans la configuration de la stack, où il reste en clair. Il n'est jamais écrit dans le journal. |
| Limitation des essais | **Partiel** | Chaque mauvais mot de passe attend une seconde et est noté dans les journaux du conteneur. Il n'y a pas de blocage après plusieurs échecs. |
| Authentification multifacteur | **Non disponible** | Un seul compte. Pour plus, placez TriCam derrière un proxy ou un VPN qui l'apporte. |
| HTTPS | **À votre charge** | TriCam sert du HTTP. Sans proxy HTTPS, le mot de passe circule sans chiffrement sur votre réseau. |
| Requêtes venant d'un autre site | Fait | Toute action exige un en-tête qu'un autre site ne peut pas ajouter. |
| Protections du navigateur | Fait | Politique de sécurité stricte, aucune ressource externe, affichage dans un cadre interdit. |
| Clés des alertes et mots de passe des caméras | **Partiel** | Jamais renvoyés à l'interface ni écrits dans le journal, mais enregistrés en clair dans le volume `tricam-data`. |
| Commande à distance | Fait | Désactivée par défaut. Clé aléatoire à part, limitée au démarrage, à l'arrêt et à l'état de l'analyse. Seule son empreinte est enregistrée, et elle est retirée des journaux. |
| Moindre privilège | Fait | Le conteneur ne tourne pas en administrateur. Il ne voit que les dossiers que vous lui donnez. |
| Suppression | Fait | Par défaut, rien n'est supprimé sans action. La corbeille permet de revenir en arrière jusqu'à ce qu'elle soit vidée. |
| Journalisation | Fait | Analyses, suppressions, réglages et alertes sont dans l'onglet **Journal**. |
| Composants | Fait | Modèles vérifiés par empreinte SHA-256. Dependabot, CodeQL et Trivy surveillent les dépendances, le code et l'image. |

## Protéger votre installation

1. Choisissez un mot de passe long, utilisé nulle part ailleurs.
2. N'ouvrez pas le port de TriCam sur votre box.
3. Donnez à `SMB_USER` un compte limité au dossier des caméras.
4. Limitez l'accès au volume `tricam-data` : il contient des vignettes de vos images, les clés de vos alertes et les mots de passe de vos caméras.
