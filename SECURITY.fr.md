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
| Votre serveur Samba | À chaque sauvegarde, si vous avez activé cette copie, et quand vous ouvrez les sauvegardes | Le fichier de sauvegarde, déjà chiffré, et l'identifiant du compte. Le mot de passe sert à prouver l'accès sans être envoyé tel quel ; il est enregistré en clair dans le volume de TriCam. |

Il n'y a ni statistique d'utilisation, ni compte en ligne, ni ressource chargée depuis un autre site.

## Recommandations de l'ANSSI (auto-évaluation)

**TriCam n'a été ni audité, ni certifié, ni qualifié par l'ANSSI.** Ce tableau est tenu par le projet et indique aussi les écarts. La [grille ANSSI](docs/GRILLE-ANSSI.md) détaille les protections côté navigateur.

| Sujet | État | Ce que fait TriCam |
|---|---|---|
| Mot de passe obligatoire | Fait avec les fichiers fournis | La stack refuse de démarrer sans `TRICAM_PASSWORD`. Lancé autrement et sans mot de passe, TriCam est ouvert à tous. |
| Robustesse du mot de passe | **Partiel** | 10 caractères au moins pour un mot de passe choisi dans l'interface. Celui de la stack n'est pas contrôlé : choisissez une longue phrase. |
| Stockage des mots de passe | **Partiel** | Seule une empreinte scrypt est enregistrée. Celui du premier compte figure aussi en clair dans la configuration de la stack : changez-le ensuite dans votre profil. |
| Limitation des essais | Fait | Chaque mauvais mot de passe attend une seconde. Après dix échecs, le compte est bloqué cinq minutes pour cette adresse. |
| Authentification multifacteur | **Non disponible** | Pour l'avoir, placez TriCam derrière un proxy ou un VPN qui l'apporte. |
| Sessions | Fait | Trente jours sans visite les ferment. Le cookie est invisible pour les scripts, et seule son empreinte est enregistrée. Changer de mot de passe déconnecte les autres appareils. |
| Droits | Fait | Un compte *utilisateur* n'accède ni aux réglages, ni aux comptes, ni à la suppression définitive. Le serveur le vérifie à chaque demande. |
| HTTPS | **À votre charge** | TriCam sert du HTTP. Sans proxy HTTPS, le mot de passe circule sans chiffrement sur votre réseau. |
| Requêtes venant d'un autre site | Fait | Toute action exige un en-tête qu'un autre site ne peut pas ajouter. |
| Protections du navigateur | Fait | Politique de sécurité stricte, aucune ressource externe, affichage dans un cadre interdit. |
| Clés des alertes et mots de passe des caméras | **Partiel** | Jamais renvoyés à l'interface ni écrits dans le journal, mais enregistrés en clair dans le volume `tricam-data`. |
| Commande à distance | Fait | Désactivée par défaut. Clé aléatoire à part, limitée à l'analyse (démarrage, arrêt, état) et aux sauvegardes (lancement, date, état), sans accès à leur contenu. Seule son empreinte est enregistrée, et elle est retirée des journaux. |
| Sauvegardes | Fait | Chiffrées par AES-256-GCM avec une clé tirée de votre mot de passe (scrypt), et réservées aux administrateurs. Un fichier modifié ou coupé est refusé. Pour les sauvegardes automatiques, la clé est enregistrée dans le volume `tricam-data`. |
| Moindre privilège | Fait | Le conteneur ne tourne pas en administrateur. Il ne voit que les dossiers que vous lui donnez. |
| Suppression | Fait | Par défaut, rien n'est supprimé sans action. La corbeille permet de revenir en arrière jusqu'à ce qu'elle soit vidée. |
| Journalisation | Fait | Analyses, suppressions, réglages et alertes sont dans l'onglet **Journal**. |
| Composants | Fait | Modèles vérifiés par empreinte SHA-256. Dependabot, CodeQL et Trivy surveillent les dépendances, le code et l'image. |

## Protéger votre installation

1. Choisissez un mot de passe long, utilisé nulle part ailleurs, et donnez un compte à chaque personne plutôt que de partager le vôtre.
2. N'ouvrez pas le port de TriCam sur votre box.
3. Donnez à `SMB_USER` un compte limité au dossier des caméras.
4. Limitez l'accès au volume `tricam-data` : il contient des vignettes de vos images, les clés de vos alertes, les mots de passe de vos caméras, et les noms et photos de profil des utilisateurs.
