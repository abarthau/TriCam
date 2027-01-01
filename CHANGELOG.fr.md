[English](CHANGELOG.md) · **Français**

# Versions

## 1.17.0

- **Suggestions de favoris** : depuis l'onglet *Favoris*, TriCam propose les plus belles images d'une personne ou d'un animal parmi *À conserver* et *Archives*. Il regarde le cadrage, la netteté et la lumière, écarte les images avec un véhicule et ne montre qu'une image par scène. Tout se calcule sur place, sans reconnaître personne.
- **Ménage** : depuis *À conserver* ou *Archives*, TriCam propose les images de peu d'intérêt à supprimer : presque identiques, sujet loin, dans la rue, anciennes. Les motifs se cumulent, et TriCam n'apprend rien de ce tri : ses seuils ne changent pas.
- **La rue** : dessinez-la une fois sur l'image d'une caméra, et TriCam repère les images où tout le monde est dehors.
- **Raccourcis clavier dans les listes** : sélectionnez des images, puis Suppr, A, G, F ou X pour les mettre à la corbeille, les archiver, les garder, les ajouter aux favoris ou les classer en faux positifs. Ctrl + A sélectionne tout, Échap annule.
- **Pourcentages en couleur** : le taux d'une personne, d'un animal ou d'un véhicule passe du rouge (faible) à l'orange, puis au vert (élevé), sur les vignettes, dans la vue agrandie et sur les cadres.
- **Vidéos** : elles démarrent toutes seules quand vous les ouvrez en grand, ou quand vous passez à la suivante. L'image repérée reste affichée en attendant.

## 1.16.0

- **Sauvegardes sur un serveur Samba** : TriCam peut copier chaque sauvegarde sur un NAS ou un PC Windows, sans toucher à la stack. L'adresse, le compte et un bouton *Tester* sont dans *Réglages > Système > Sauvegardes*. Chaque copie est relue, et peut être importée depuis cette page.
- **Nombre de copies gardées** : il se règle séparément pour le serveur Samba, de 1 à 60. TriCam n'efface que ses propres fichiers.
- Si le serveur ne répond pas, la sauvegarde locale est faite quand même et la copie est retentée six heures plus tard. L'échec est signalé dans le journal, à Jeedom et par les alertes de sauvegarde.
- **Tableau de bord** : deux nouveaux blocs donnent la place occupée par *À conserver* et par *Archives*, avec le nombre d'images.
- **Redémarrer TriCam** : un bouton de *Réglages > Système* le relance à neuf sans toucher au conteneur. Un redémarrage automatique se règle au même endroit, tous les N jours à l'heure choisie, ou quand la mémoire dépasse une limite. La mémoire occupée y est affichée.
- **Mémoire** : sous Linux, chaque tâche gardait pour elle jusqu'à 64 Mo, soit environ 800 Mo relevés sur un NAS après une journée d'analyse. Ces réserves sont maintenant limitées, et la mémoire est aussi rendue pendant l'analyse.
- **Disques** : la recherche des nouveautés, toutes les deux minutes, ne relit plus les dossiers inchangés ni les fiches des fichiers d'un autre jour. Quand le système le permet, les lectures de l'analyse passent après celles des autres programmes.
- **Arrêt de l'analyse** : il n'attend plus la fin de l'image en cours ni un reclassement complet, et le bouton indique *Arrêt en cours…*.
- **État « unhealthy »** : la vérification de Docker est plus légère et plus patiente. Un NAS très occupé ne fait plus passer TriCam pour défaillant.
- **Tout afficher** : dans chaque liste et dans le journal, un bouton charge toute la suite d'un coup. Il peut être arrêté en route, et la page reste fluide avec des dizaines de milliers d'images.
- **Plusieurs personnes** : ce nouveau choix du filtre *Sujet* ne garde que les photos et vidéos où au moins deux personnes sont visibles en même temps. Les images déjà analysées sont comptées sans être relues.
- **Regrouper par moment** : les photos et vidéos prises à moins d'une minute les unes des autres sont réunies sous un titre qui donne leur heure.
- **Diagnostic** : un nouveau volet des réglages dit ce qui va et ce qui est à surveiller (mémoire, disques, répertoires, base, sauvegardes), avec l'évolution sur 24 heures ou 7 jours. Il sépare les lectures de TriCam de celles des autres programmes, et se copie en un clic pour demander de l'aide.
- **Journal** : chaque fin d'analyse donne sa durée, la mémoire maximale et la quantité lue sur les disques.
- **Publication** : avant d'être publiée, l'image Docker est maintenant démarrée, vérifiée, utilisée pour une analyse puis redémarrée. Un échec bloque la publication.

## 1.15.0

- **Mémoire au repos** : cinq minutes après la fin d'une analyse, TriCam retire le modèle de détection de la mémoire et la rend à la machine. Il le recharge tout seul au besoin. Avec la détection en direct, le modèle reste chargé.
- **Mémoire pendant l'analyse** : quatre photos sont préparées d'avance au lieu de seize. Le nombre se règle dans *Réglages > Analyse > Réglages avancés*.
- **Fichiers illisibles** : une option de *Réglages > Nettoyage* les met d'elle-même à la corbeille, une heure après leur enregistrement. Un fichier que vous restaurez n'y retourne pas.
- Dans **À conserver**, le bouton mis en couleur est *Archiver*, et non plus *Mettre à la corbeille*.
- Un manque de mémoire ne fait plus passer un fichier intact pour illisible : il est relu à l'analyse suivante.

## 1.14.2

- **Disques** : TriCam relisait toute sa base toutes les deux minutes, et toutes les cinq secondes pendant une analyse avec une page ouverte. Sur un NAS à disques durs, cela ralentissait aussi les autres applications. Ces lectures passent maintenant par de petits index : 7 à 37 fois moins de données lues selon l'opération.
- Au premier démarrage, la base est mise à niveau une seule fois. Cela peut prendre une minute ou deux sur un NAS avec beaucoup d'images.

## 1.14.1

- **Mémoire** : l'analyse d'une longue vidéo agitée pouvait occuper plusieurs gigaoctets et ralentir tout le NAS, avec un conteneur signalé « unhealthy ». Elle se contente maintenant d'une centaine de mégaoctets, quelle que soit la durée.
- **Processeur** : pendant une analyse qui mêle photos et vidéos de dates éloignées, TriCam reclassait des mois d'images toutes les cinq secondes. Il ne reclasse plus que les moments concernés.
- Une vidéo abîmée dont le format est mal reconnu n'occupe plus le processeur pendant de longues secondes.
- La base n'est plus jamais fermée pendant une analyse, ce qui pouvait faire planter TriCam.

## 1.14.0

- **Caméras en direct** : un interrupteur par caméra dans *Réglages > Direct*. Désactivée, elle garde ses réglages, mais TriCam ne la contacte plus : ni image, ni orientation, ni détection.
- L'analyse se suspend vraiment dès l'ouverture du direct. Elle continuait jusqu'à la fin d'une vidéo où rien ne bouge, d'une photo en analyse approfondie ou de la lecture d'un gros dossier.
- **Arrêter l'analyse** agit aussi sans attendre la fin de la vidéo ou du dossier en cours.
- L'état « Analyse suspendue pendant le direct » s'affiche environ une seconde après l'ouverture de l'onglet.

## 1.13.0

- **Comptes** : créez des utilisateurs depuis l'interface, avec deux rôles. Un utilisateur trie et regarde ; un administrateur règle TriCam et gère les comptes.
- **Mon profil** : nom affiché, identifiant, photo et mot de passe se changent depuis le bouton à votre nom.
- **Page de connexion** à la place de la fenêtre du navigateur, avec déconnexion. Après la mise à jour, connectez-vous une fois avec les accès de la stack.
- **Mot de passe oublié** : une nouvelle valeur de `TRICAM_PASSWORD` dans la stack rétablit le premier compte.
- **Application Android 1.0.1** : choix de la photo de profil et d'une sauvegarde à importer. La version 1.0.0 continue de fonctionner.
- **Sauvegardes** : exportez et importez TriCam dans un fichier chiffré, à la demande ou automatiquement, chaque jour, chaque semaine ou tous les 30 jours.
- **Jeedom** : lancez une sauvegarde, lisez la date de la dernière et soyez averti quand elle est terminée.
- **Fichiers illisibles** : l'onglet **Illisibles** permet maintenant de les mettre à la corbeille, un par un, par sélection ou tous à la fois.
- **Vidéos abîmées** : TriCam saute les passages perdus d'un fichier `.264` ou `.265` et lit les images restantes. Le fichier n'est pas modifié. Celles déjà déclarées illisibles sont relues une fois, à la prochaine analyse.

## 1.12.0

- **Vidéos** : elles passent maintenant tout au long de l'analyse, une toutes les dix photos. Avant, elles attendaient la fin de toutes les photos et n'étaient jamais atteintes sur un gros partage.
- **Détection en direct** : une caméra surveillée déclenche vos alertes (Jeedom, ntfy, webhook) en quelques secondes, sans attendre son fichier. À activer caméra par caméra dans *Réglages > Direct*. Un véhicule garé ne prévient pas en boucle.
- **Vu en direct** : l'onglet Direct montre les derniers sujets vus, et les encadre à l'image.
- **ONVIF** : TriCam demande à la caméra ses adresses, l'oriente, zoome, rappelle ses positions et peut suivre son signal de mouvement.
- **D-Link** : orientation des modèles sans ONVIF, comme la DCS-5020L.

## 1.11.0

- **Direct** : un onglet pour regarder vos caméras réseau (RTSP, RTMP, HTTP/MJPEG ou HLS), en mosaïque ou une par une, avec plein écran et photo. Elles s'ajoutent dans *Réglages > Direct*. Sans son ni enregistrement.
- L'analyse se suspend pendant que quelqu'un regarde le direct, puis reprend où elle en était.
- **Améliorer** : un bouton de la visionneuse corrige en un clic la lumière, le contraste, une dominante de couleur et les couleurs ternes. Vous comparez, ajustez, puis enregistrez une copie.
- La séparation des images par jour se désactive dans *Réglages > Apparence*.
- **Jeedom** peut démarrer et arrêter l'analyse, et connaître son état. Les adresses se créent dans *Réglages > Analyse*, avec une clé à part.
- **Application Android** : direct, tri et retouche sur le téléphone, avec la galerie et le menu de partage. Voir le dossier `android`.
- Le logo se récupère sans mot de passe (`favicon.ico`), par exemple depuis KeePass. Le reste demeure protégé.
- Listes plus rapides à afficher : la mise en forme des dates prenait plus de la moitié du temps.

## 1.10.0

- Dans chaque liste, les images sont séparées par jour. Un clic sur la date replie le jour, la case à côté le sélectionne.
- Zoom dans la visionneuse : molette, double-clic, boutons ou deux doigts sur un écran tactile. Glissez ensuite l'image pour la déplacer.
- **Retoucher** : rogner, tourner, régler la luminosité, le contraste, les ombres, les couleurs et la netteté, ou laisser faire l'amélioration automatique. Vous enregistrez une copie, l'original ne change pas.
- **Partager** : enregistrer l'image ou la vidéo, préparer un e-mail, ou envoyer l'image sur un téléphone par une alerte ntfy. En HTTPS, l'image se copie et s'envoie aussi vers les applications de l'appareil.
- Chaque faux positif indique pourquoi il n'est pas parti automatiquement à la corbeille.
- Corbeille automatique des images vides : une photo d'une autre caméra à relire ne la retarde plus. Avec un délai de 0 s entre images voisines, TriCam n'attend plus aucune voisine.
- Réglages plus clairs : rubriques à gauche, un réglage par ligne, options avancées repliées.
- **Aide** : astuces et raccourcis, par le bouton ou la touche `?`.
- Correction : sur une connexion lente, un message d'erreur pouvait s'afficher à l'ouverture.

## 1.9.0

- Archives : les images *à conserver* peuvent être rangées dans un onglet à part, puis remises dans *À conserver*. Les fichiers ne bougent pas.
- Favoris : une étoile sur chaque image, et un onglet qui ne montre qu'elles. Un favori ne part jamais à la corbeille automatiquement.
- **Tout sélectionner** : un bouton sélectionne toutes les images affichées dans une liste.
- Sélection à la souris : gardez le bouton enfoncé et glissez pour sélectionner une série d'images.
- Ouvrir une image en grand ne change plus la sélection en cours.
- Détections : l'analyse approfondie regarde une seconde fois, de près, celles qui sont incertaines. Moins de meubles, de bâches et d'ombres pris pour des sujets. À la première analyse, TriCam relit les images déjà classées sur une détection incertaine.
- Interface plus rapide sur les gros catalogues : les images quittent la liste dès le clic, et les fichiers sont déplacés ensuite, plusieurs à la fois. Si un déplacement échoue, l'image revient avec un message. Les listes s'affichent sans attendre la fin d'une action ou de l'analyse.
- Pendant que vous utilisez TriCam, l'analyse ralentit pour laisser la place.
- Images semblables : les groupes sont plus stricts sur la lumière, la position et le nombre de sujets. Ils sont refaits à la première utilisation.

## 1.8.0

- Taille minimale des sujets, réglable : par défaut, une détection plus petite que 8 % de l'image ne compte plus. Les images déjà analysées sont reclassées à la première analyse.
- Visionneuse : un bouton, ou la touche C, masque les cadres autour des détections.
- Corbeille automatique des images où rien n'est détecté : cocher la case agit tout de suite, même hors analyse. Une photo n'attend plus une vidéo voisine, ni un fichier illisible. Un déplacement raté est retenté au bout de dix minutes et signalé dans *Faux positifs*.

## 1.7.0

- Interface en anglais, avec un bouton en haut de la page et un choix dans *Réglages > Apparence*. Par défaut, TriCam suit la langue du navigateur.
- Infobulles sur les boutons, les menus, les filtres et les réglages.
- Symboles dans les boutons et les menus.
- Alertes en anglais si l'interface est réglée sur English.
- Zones à ignorer, par caméra : une détection à cet endroit est un faux positif. TriCam en propose d'après vos corrections et les objets immobiles.
- Corbeille automatique des images où rien n'est détecté : elle concerne maintenant aussi les images déjà analysées, et cocher la case agit même pendant une analyse.
- Frise des enregistrements par date : fichiers analysés, en attente ou à la corbeille, avec analyse d'une période à la demande.
- Pourcentage de fichiers analysés, en haut de la page et dans le tableau de bord.
- Tableau de bord personnalisable : blocs affichés ou non, ordre et largeur.
- Images semblables regroupées sur demande, dans chaque liste.
- Apprentissage par caméra : seuils propres à chacune, et erreurs reconnues quand elles se répètent au même endroit.
- La touche Entrée confirme la mise à la corbeille. Pour une suppression définitive, il faut toujours choisir le bouton.

## 1.6.0

- Les actions « Tout mettre à la corbeille », « Tout restaurer » et « Vider » portent sur la liste affichée. Les nouvelles images n'interrompent plus l'action.
- Nouveau réglage : mettre à la corbeille, pendant l'analyse, les images où rien n'est détecté. Il est désactivé par défaut.
- Licence : TriCam passe de MIT à GPL-3.0.
- Image Docker : `pip` est retiré, avec les failles connues de ses composants.
- Les messages d'erreur sont en français et ne montrent plus les chemins internes du conteneur.
- Chaque nouvelle version est publiée sur GitHub avec ses notes.

## 1.5.0 - 2026-12-30

- Filtre par sujet dans toutes les listes : humain, animal, véhicule ou rien.
- Seuils ajustés selon vos corrections, séparément pour chaque sujet. Ce réglage est activé par défaut.
- Documentation refaite, en français et en anglais, avec captures et GIF.
- Sécurité : politique de sécurité stricte et autres en-têtes de protection du navigateur, essais de mot de passe ralentis, grille ANSSI.
- Les vidéos nommées avec une année sur quatre chiffres suivie des heures de début et de fin ont maintenant la bonne date et la bonne caméra.

## 1.4.0 - 2026-12-30

- Vidéos : analyse et lecture dans l'interface, y compris les `.264` et `.265` propres à certaines caméras.
- Photos quasi identiques d'une rafale traitées ensemble.
- Plages horaires d'analyse.
- Caméras renommables, et séparées d'après le nom incrusté dans l'image.
- Répertoires supplémentaires, chacun avec sa corbeille.
- Alertes vers Jeedom, ntfy ou un autre service.
- Image `:intel` expérimentale pour le circuit graphique.

## 1.3.0

- Tableau de bord illustré, choix de l'apparence et réglages par onglets.
- Affichage rapide des catalogues de plus de 100 000 images.

## 1.2.0

- Journal, sélection par clic et espace libéré.

## 1.1.0 - 2026-12-29

- Tableau de bord, logo, numéro de version et recherche de mises à jour.

## 1.0.0 - 2026-12-29

- Première version.
