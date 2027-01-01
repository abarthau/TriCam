[English](GUIDE.md) · **Français** · [Accueil du projet](https://github.com/abarthau/TriCam/blob/main/README.fr.md)

# Guide d'utilisation

*Les scènes sont dessinées et les résultats fictifs.*

## Langue

TriCam existe en français et en anglais, et suit la langue de votre navigateur. Le bouton en haut de la page, ou *Réglages > Apparence*, fixe la langue pour tous les appareils. Survolez un bouton ou un réglage pour lire ce qu'il fait.

## Les onglets

| Onglet | Contenu |
|---|---|
| Tableau de bord | Avancement de l'analyse, place occupée, espace libéré, sujets détectés, heures de passage et statistiques par caméra |
| Faux positifs | Aucun sujet détecté |
| À vérifier | Détection incertaine, ou image prise à quelques secondes d'une image à conserver |
| À conserver | Sujet détecté |
| Favoris | Images marquées d'une étoile |
| Archives | Images à conserver que vous avez rangées |
| Corbeille | Fichiers écartés, restaurables |
| Direct | Vos caméras réseau, en temps réel |
| Frise | Nombre de fichiers par jour, analysés ou en attente |
| Journal | Analyses, mises à la corbeille, suppressions, alertes et réglages modifiés |

![Tableau de bord complet](images/tableau-de-bord.png)

**Personnaliser** permet de masquer, déplacer ou élargir chaque bloc du tableau de bord. La disposition est la même sur tous les appareils.

## Trier

Dans chaque liste, les images sont séparées par jour, de la plus récente à la plus ancienne. Un groupe d'images semblables reste entier sous le jour de sa photo la plus récente.

- Cliquez sur une date pour replier ou déplier le jour. **Tout replier** agit sur tous les jours affichés.
- Cochez la case d'une date pour sélectionner ses images, même si le jour est replié. Vous pouvez cocher plusieurs jours, puis les archiver ou les mettre à la corbeille ensemble.
- Seules les images déjà affichées sont prises. Si la liste est longue, cliquez d'abord sur **Afficher la suite**, ou sur **Tout afficher** pour la charger en entier. Avec des dizaines de milliers d'images, cela prend une minute environ et peut être arrêté.
- **Regrouper par moment** réunit les photos et vidéos prises à moins d'une minute les unes des autres, toutes caméras confondues, sous un titre qui donne leur heure. Ce choix et **Regrouper les semblables** s'excluent.
- L'ordre suit l'heure de prise de vue écrite dans le nom du fichier ; à défaut, la date du fichier. Deux caméras dont l'heure est mal réglée ne se retrouvent donc pas ensemble.
- Pour une liste continue, désactivez **Séparer les images par jour** dans *Réglages > Apparence*.

1. Parcourez **Faux positifs**. Si une image doit être gardée, sélectionnez-la et marquez-la à conserver.
2. Cliquez sur **Tout mettre à la corbeille**.
3. Passez à **À vérifier** et décidez image par image.

![Onglet Faux positifs](images/faux-positifs.png)

Un clic sur une image la sélectionne. Pour une série, gardez le bouton de la souris enfoncé et glissez jusqu'à la dernière image, ou utilisez Maj + clic. Près du bas de l'écran, la page défile. Partir d'une image déjà sélectionnée désélectionne la série. **Tout sélectionner** prend toutes les images affichées. **Agrandir** ouvre la visionneuse, qui encadre le sujet détecté :

![Visionneuse](images/visionneuse.png)

| Touche | Action dans la visionneuse |
|---|---|
| ← → | Image précédente ou suivante |
| G | À conserver, restaurer depuis la corbeille ou sortir des archives |
| F | Ajouter aux favoris, ou retirer |
| A | Archiver, depuis *À conserver* |
| Suppr | Mettre à la corbeille |
| Espace | Mettre la vidéo en pause ou la reprendre : elle démarre toute seule à l'ouverture |
| C | Masquer ou afficher les cadres |
| + − 0 | Zoomer, dézoomer, revoir l'image entière |
| E | Retoucher |
| P | Partager |

Dans une liste, les touches agissent sur les images **sélectionnées** : Suppr, A, G et F comme ci-dessus, X pour classer en faux positif. Ctrl + A sélectionne toutes les images affichées, Échap annule la sélection. Une touche ne fait rien si l'onglet ne propose pas le bouton correspondant.

La touche `?` ouvre l'aide, avec ces raccourcis et d'autres astuces.

Les images quittent la liste dès le clic, et les fichiers sont déplacés juste après. Un message annonce la fin. Si un déplacement échoue, l'image revient dans la liste. Si TriCam s'arrête avant la fin, les images restantes ne bougent pas.

## Zoomer, retoucher, partager

Dans la visionneuse, tournez la molette, double-cliquez ou écartez deux doigts pour zoomer. Glissez ensuite l'image pour la déplacer.

**Retoucher** permet de rogner l'image, de la tourner et de régler la lumière et les couleurs :

![Retouche d'une image](images/retouche.png)

- **Améliorer**, dans la visionneuse, ouvre la retouche avec l'**Amélioration automatique** déjà appliquée : lumière, contraste, dominante et couleurs ternes. **Avant** compare avec l'original, un second clic sur **Amélioration automatique** l'annule. Les curseurs restent réglables.
- **Enregistrer une copie** télécharge l'image retouchée. L'original sur le partage ne change jamais. Pour choisir le dossier à chaque fois, activez dans votre navigateur l'option qui demande où enregistrer les fichiers.
- Pendant la lecture d'une vidéo, **Retoucher** reprend l'image affichée.

**Partager** propose plusieurs moyens :

| Moyen | Ce qui se passe |
|---|---|
| Enregistrer | Télécharge l'image, ou la vidéo en MP4 |
| E-mail | Télécharge l'image, puis ouvre un message où la joindre |
| Téléphone | Envoie l'image par une alerte ntfy déjà réglée. Sur un serveur public comme ntfy.sh, l'image passe par ce serveur et toute personne qui connaît le nom du sujet peut la voir |
| Partager…, Copier | Applications de l'appareil et presse-papiers. Les navigateurs ne les autorisent que si TriCam est ouvert en HTTPS |

En HTTP, un appui long sur l'image depuis un téléphone, ou un clic droit sur un ordinateur, permet aussi de la partager ou de la copier.

## Archives et favoris

**Archiver** range des images hors de *À conserver*, pour n'y laisser que les nouvelles. Les fichiers ne bougent pas sur le partage, et les statistiques comptent toujours ces images. **Remettre dans « À conserver »**, dans l'onglet *Archives*, fait l'inverse.

**L'étoile** d'une image l'ajoute aux favoris, où qu'elle soit classée. Un favori ne part jamais à la corbeille automatiquement, ni avec **Tout mettre à la corbeille**. Si vous le sélectionnez vous-même, TriCam demande confirmation.

### Suggestions de favoris

Dans *Favoris*, **Suggestions** montre jusqu'à 60 belles images d'une personne ou d'un animal, les meilleures d'abord. Mettez une étoile à celles qui vous plaisent ; la croix, ou la touche N dans la visionneuse, écarte une image des suggestions sans la déplacer.

- TriCam préfère un sujet net, assez grand, entier et bien éclairé. Il ne juge ni l'expression ni le regard : une personne de dos peut être proposée.
- Une image où un véhicule est visible n'est jamais proposée, et une scène n'apparaît qu'une fois.
- Une vidéo est jugée sur son image la plus parlante.
- La première fois, les images déjà analysées sont notées d'après leur vignette : quelques minutes pour plusieurs milliers d'images.

### Ménage : faire de la place

Dans *À conserver* ou *Archives*, **Ménage** montre les images de peu d'intérêt de cette liste. Chacune indique pourquoi elle est proposée :

| Motif | Images concernées |
|---|---|
| Presque identiques | Les copies d'une même scène. La meilleure image du groupe reste toujours |
| Sujet loin | Toutes les personnes et tous les animaux visibles sont petits dans l'image |
| Dans la rue | Tous ont les pieds dans la rue que vous avez dessinée |
| Anciennes | Plus vieilles que la durée choisie, sauf celles que TriCam trouve belles |

- Cochez plusieurs motifs pour ne voir que les images qui les cumulent, par exemple *Sujet loin* et *Anciennes*. Les filtres de caméra, de dossier, de type et de sujet s'appliquent aussi.
- **Dessiner la rue** : choisissez une caméra, puis couvrez la rue avec un ou plusieurs rectangles. Ils ne servent qu'au ménage, pas au classement. Seul un administrateur peut les modifier.
- Rien ne part sans vous. Sélectionnez des images, ou cochez un motif pour voir apparaître **Tout mettre à la corbeille**. Elles restent récupérables dans la corbeille.
- **Garder** (touche G) retire une image des propositions. Vos favoris n'y sont jamais.
- **TriCam n'apprend rien de ce tri.** En revanche, mettre une image à la corbeille depuis la liste *À conserver* lui indique une erreur de détection. Pour une image juste mais inutile, passez donc par le ménage.
- Une image restaurée retourne à sa place d'origine et n'est plus proposée.
- Une vidéo est jugée sur un seul instant. Si TriCam y a vu plus de personnes à un autre moment, il ne la propose ni comme lointaine, ni comme prise dans la rue.

## Regrouper les images semblables

Dans chaque liste, **Regrouper les semblables** affiche une seule vignette par scène, avec le nombre d'images :

![Images regroupées, un groupe déplié](images/groupes.png)

- Cliquez sur ce nombre pour déplier le groupe, et sur **Replier** pour le refermer.
- Sélectionner la vignette sélectionne tout le groupe.
- Dans la visionneuse, une action ne porte que sur l'image affichée. L'image suivante du groupe prend sa place.

Un groupe réunit des images d'une même caméra, prises à quelques jours d'intervalle, de même lumière et de même aspect, où TriCam voit le même sujet au même endroit, ou rien. Un petit détail peut distinguer deux images d'un groupe : dépliez-le en cas de doute. Après la mise à jour, les images déjà analysées sont regroupées à la première utilisation, ce qui peut prendre plusieurs minutes.

## Filtrer par sujet

Dans chaque liste, **Sujet** affiche seulement les images où TriCam voit un humain, un animal, un véhicule, ou rien.

![Filtre par sujet](images/filtre.gif)

- **Rien** : aucun sujet n'atteint 5 %. Dans *Faux positifs* et *À vérifier*, **Tout mettre à la corbeille** n'écarte que les images affichées par le filtre.
- **Plusieurs personnes** : au moins deux personnes sont nettement visibles en même temps. Pour une vidéo, TriCam s'arrête de lire dès qu'un sujet est certain : une deuxième personne qui arrive plus tard peut lui échapper.
- Dans *Faux positifs*, **Humain** et **Animal** montrent les détections faibles : c'est là qu'un sujet manqué a le plus de chances de se trouver.

## Voir ce qui est analysé

L'onglet **Frise** montre combien de fichiers les caméras ont enregistrés chaque jour, et lesquels sont analysés, en attente ou à la corbeille :

![Frise des enregistrements](images/frise.png)

1. Cliquez sur un jour, ou glissez sur plusieurs. **Voir par heure** détaille la période.
2. **Analyser ce qui attend** traite d'abord cette période.
3. **Réanalyser la période** relit aussi les images déjà analysées, par exemple après un changement de modèle.

Une période demandée passe devant les autres fichiers, même hors des plages horaires. Les images que vous avez classées et celles de la corbeille ne changent pas. Un fichier en attente n'est pas encore attribué à une caméra. Les fichiers supprimés définitivement ne sont plus comptés.

Le pourcentage analysé s'affiche aussi en haut de la page pendant une analyse, et dans le tableau de bord.

## La corbeille

La corbeille est le dossier `.tricam-corbeille`, sur le même partage que les images. L'arborescence d'origine y est conservée. **L'espace disque n'est libéré que lorsqu'elle est vidée**, et cette suppression est définitive.

Un bouton « Tout… » ne concerne que la liste affichée : les images arrivées depuis restent en place.

Pour automatiser, ouvrez *Réglages > Nettoyage* :

- mettre à la corbeille les **images où rien n'est détecté** : aucun sujet n'atteint 5 %, ou toutes les détections sont trop petites ou dans une [zone à ignorer](#zones-à-ignorer). Les images déjà analysées partent aussi, peu après l'enregistrement du réglage. Une image très récente, ou dont une photo voisine reste à analyser, attend un peu. Sur chaque image encore présente dans *Faux positifs*, une ligne indique ce qui la retient ;
- **après chaque analyse**, mettre à la corbeille tous les faux positifs, détections faibles comprises ;
- mettre à la corbeille les **fichiers illisibles**, une heure après leur enregistrement ;
- **supprimer** le contenu de la corbeille après un certain nombre de jours.

Les images à vérifier et à conserver ne sont jamais mises à la corbeille automatiquement.

### Fichiers illisibles

L'onglet **Illisibles** apparaît quand TriCam n'a pas pu lire certains fichiers. Ils sont en général vides, remplis de zéros ou coupés : l'enregistrement ou l'envoi par la caméra s'est interrompu, et l'image n'existe pas. Aucun outil ne peut la reconstituer.

Mettez-les à la corbeille par sélection, ou avec **Tout mettre à la corbeille**. Pour que TriCam le fasse de lui-même, activez **Fichiers illisibles** dans *Réglages > Nettoyage*. Il laisse une heure à la caméra pour finir son envoi, et ne reprend pas un fichier que vous avez restauré. Pour ne supprimer que les vidéos, choisissez d'abord **Vidéos** dans le filtre.

Quand seule une partie d'une vidéo `.264` ou `.265` est perdue, TriCam lit le reste sans modifier le fichier. Si beaucoup de fichiers récents sont illisibles, vérifiez la connexion de la caméra et l'état du disque.

## Régler la détection

*Réglages > Détection* choisit les sujets à conserver et deux seuils :

- sous le premier (20 % par défaut), l'image est un faux positif ;
- entre les deux, elle est à vérifier ;
- à partir du second (50 % par défaut), elle est à conserver.

Trop de sujets manqués ? Baissez le premier seuil.

**Ignorer les sujets plus petits que…** écarte les détections minuscules, souvent fausses. La taille est celle du plus grand côté, comparé à celui de l'image : 8 % par défaut, 0 % pour tout garder. Dans la visionneuse, un cadre gris indique une détection trop petite et sa taille. Si une caméra surveille un endroit éloigné, baissez ce réglage : un vrai sujet trop petit classe l'image en faux positif, et la corbeille automatique peut l'emporter.

### Apprentissage selon vos corrections

![Réglages, onglet Détection](images/reglages-detection.png)

TriCam retient vos corrections :

- mettre à la corbeille une image *à conserver* ou *à vérifier* la compte comme un faux positif ;
- la marquer *à conserver* confirme le sujet ;
- la restaurer depuis la corbeille annule la correction.

Il s'en sert de deux façons, **caméra par caméra**.

**Les erreurs qui se répètent.** Quand vous avez écarté deux détections semblables au même endroit, à une dizaine de minutes d'intervalle ou plus, les suivantes baissent d'un cran : *à vérifier* au lieu de *à conserver*, ou *faux positif* au lieu de *à vérifier*. L'aspect et l'endroit doivent tous deux correspondre. Une image semblable que vous avez confirmée annule cet effet. À l'inverse, une détection faible qui ressemble à deux autres confirmées passe *à vérifier*.

**Les seuils.** À partir de dix corrections pour un même sujet sur une caméra, TriCam cherche les seuils qui auraient fait le moins d'erreurs, séparément pour les personnes, les véhicules et les animaux. Les caméras moins corrigées partagent les mêmes seuils. Les images que vous laissez dans *À conserver* comptent comme justes. Le premier seuil ne dépasse jamais un sujet que vous avez confirmé, ni le second seuil choisi dans les réglages.

Chaque changement est annoncé et noté dans le **Journal**. Les alertes en tiennent compte : une détection qui baisse à *à vérifier* n'en déclenche pas.

**Pour faire de la place, n'écartez pas en masse de vraies détections** : elles passeraient pour des faux positifs. Décochez d'abord **Apprendre de mes corrections, caméra par caméra**, ou cliquez ensuite sur **Oublier mes corrections**.

## Régler l'analyse

![Réglages, onglet Analyse](images/reglages-analyse.png)

- **Plages horaires** : hors de ces heures, l'analyse automatique se met en pause, puis reprend où elle en était.
- **Photos quasi identiques** : dans une rafale, seule la zone qui change est analysée. Au moindre doute, toute la photo l'est.
- **Vidéos** : une image par seconde environ est analysée, jusqu'à la première détection certaine.
- **Analyse approfondie** : elle zoome sur les images sans détection sûre. Elle retrouve des personnes en partie cachées, mais prend jusqu'à trois fois plus de temps. Elle regarde aussi de près chaque détection incertaine : si le sujet ne s'y retrouve pas, son score baisse. Une détection d'au moins 50 % reste toujours *à vérifier*, jamais écartée d'office.
- **Modèle** : le modèle rapide est environ deux fois plus rapide, mais moins précis.

Pendant que vous utilisez TriCam, l'analyse ralentit pour garder l'interface rapide. Elle reprend son rythme quelques secondes après votre dernière action.

Formats lus : `.jpg`, `.jpeg`, `.png`, `.264`, `.265`, `.avi`, `.mp4`, `.mkv` et `.mov`.

## Nommer les caméras

![Réglages, onglet Caméras](images/reglages-cameras.png)

TriCam reconnaît les caméras au nom des fichiers et à la taille des images. Si plusieurs caméras partagent les deux, il les sépare d'après le nom incrusté en haut à gauche de l'image. Deux lignes de même nom sont réunies.

## Zones à ignorer

Un drapeau, un arbre ou une voiture garée est parfois détecté sans cesse au même endroit. Dans *Réglages > Caméras*, **Zones à ignorer** permet d'entourer cet endroit pour une caméra :

![Dessin des zones à ignorer](images/zones.png)

- Tracez un rectangle sur l'image. Il se déplace, s'agrandit par son coin et se règle aussi au clavier.
- Une détection dont au moins la moitié est dans une zone ne compte plus. Un sujet ailleurs sur l'image compte toujours.
- TriCam **propose des zones** en pointillés : là où vous avez écarté au moins trois détections, et là où un même objet est resté immobile plusieurs jours. Rien n'est ajouté sans votre accord.
- Depuis une photo agrandie, **Ignorer cet endroit…** entoure directement la détection.

À l'enregistrement, les images de la caméra sont reclassées. Certaines sont relues à l'analyse suivante, pour chercher un sujet que l'objet ignoré aurait masqué. Supprimer une zone rétablit le classement. Les alertes tiennent compte des zones.

Une personne qui passe dans une zone est ignorée aussi : dessinez au plus juste, et évitez les lieux de passage.

## Regarder les caméras en direct

![Onglet Direct](images/direct.png)

L'onglet **Direct** affiche vos caméras réseau. Cliquez sur l'une d'elles pour la voir en grand, l'enregistrer en photo ou passer en plein écran.

Dans *Réglages > Direct*, ajoutez chaque caméra avec son adresse, puis cliquez sur **Tester**. L'adresse figure dans la notice ou l'application de la caméra, et le flux RTSP doit parfois y être activé. Voici des formes courantes, qui varient selon les modèles :

| Marque | Adresse |
|---|---|
| Hikvision | `rtsp://ADRESSE/Streaming/Channels/102` (`101` : pleine qualité) |
| Dahua, Amcrest | `rtsp://ADRESSE/cam/realmonitor?channel=1&subtype=1` (`subtype=0` : pleine qualité) |
| Reolink | `rtsp://ADRESSE/h264Preview_01_sub` (`_main` : pleine qualité) |
| TP-Link Tapo | `rtsp://ADRESSE/stream2` (`stream1` : pleine qualité), avec le compte caméra créé dans l'application |
| Axis | `rtsp://ADRESSE/axis-media/media.amp` |
| D-Link | `rtsp://ADRESSE/live1.sdp`, ou `http://ADRESSE/video.cgi` |

- Choisissez de préférence le flux secondaire, plus léger : TriCam décode chaque caméra affichée, ce qui occupe le processeur du serveur.
- La mosaïque montre 5 images par seconde au plus, une caméra seule 12. Au-delà de quatre caméras, la mosaïque passe en mode économe : une image toutes les quelques secondes. Le réglage **Fluidité** permet d'en décider autrement.
- Une caméra n'est lue que pendant qu'on la regarde. L'analyse est alors suspendue pour lui laisser le réseau, et les alertes attendent aussi. Elle reprend quelques secondes après la fermeture de l'onglet.
- L'interrupteur à droite de chaque caméra, dans *Réglages > Direct*, la désactive sans perdre ses réglages. Elle disparaît de l'onglet **Direct** et TriCam ne la contacte plus, même pour la détection en direct. Les fichiers qu'elle envoie par FTP restent analysés.
- TriCam ne transmet pas le son et n'enregistre rien.
- L'identifiant et le mot de passe restent sur le serveur. Si la caméra change d'adresse, il faut les saisir de nouveau.

### Orienter une caméra

- **ONVIF** : saisissez l'adresse IP de la caméra dans **Adresse ONVIF**, avec son identifiant, puis cliquez sur **Interroger en ONVIF**. TriCam remplit les adresses du flux et indique si la caméra s'oriente. L'ONVIF s'active parfois dans l'application de la caméra, avec un compte à part. Le port peut être différent de 80 : ajoutez-le alors, par exemple `192.168.1.20:8000`.
- **D-Link sans ONVIF** (DCS-5020L et proches) : saisissez l'adresse du flux, par exemple `http://ADRESSE/mjpeg.cgi`, et choisissez **D-Link** dans **Orientation**. La caméra avance par petits pas et n'a pas de zoom.

Ouvrez ensuite la caméra en grand : les flèches la font bouger tant que vous les tenez. La liste **Aller à…** rappelle les positions enregistrées dans la caméra.

### Détecter en direct

Cochez **Surveiller cette caméra en permanence** dans *Réglages > Direct*. TriCam regarde environ une image par seconde et, si un sujet apparaît, déclenche les alertes de *Réglages > Alertes*, avec leurs heures et leurs caméras. Pour Jeedom, rien d'autre à régler.

- **Zones et seuils de** : choisissez la même caméra dans vos fichiers. Le direct reprend alors ses zones à ignorer, ses seuils et ses alertes, et le fichier de la même scène ne prévient pas une seconde fois pendant la pause de l'alerte.
- **Flux léger** : renseignez-le si la caméra en a un, d'environ 640 points de large. C'est lui qui est analysé.
- **Regarder quand la caméra signale un mouvement** : le flux n'est lu que pendant les mouvements annoncés en ONVIF. C'est le réglage le plus économe, mais il dépend de la détection de la caméra. Si le signal se perd, TriCam repasse en lecture permanente.

Pour limiter les fausses alertes, un sujet peu net doit être vu deux fois, un véhicule déjà garé est ignoré, et un même sujet n'est signalé de nouveau qu'après une minute d'absence.

Les derniers sujets apparaissent sous la vidéo, dans **Vu en direct** : cent images au plus, gardées sept jours. **Tout effacer** les supprime.

**À savoir** : une caméra surveillée est lue jour et nuit. Commencez par une seule et regardez la charge du NAS. C'est une aide, pas un système d'alarme. Si le champ de la caméra dépasse votre propriété, les règles sur la vidéosurveillance s'appliquent.

## Recevoir des alertes

![Réglages, onglet Alertes](images/reglages-alertes.png)

*Réglages > Alertes* prévient un service quand un sujet est détecté, sur les caméras et à l'horaire de votre choix. **Envoyer un essai** vérifie les informations saisies.

| Service | À renseigner |
|---|---|
| Jeedom, scénario | Adresse, clé API, numéro du scénario. Le scénario reçoit les tags `camera`, `sujet`, `date` et `heure`. |
| Jeedom, commande | Adresse, clé API, numéro de la commande. Une commande action reçoit `title` et `message`, une commande info reçoit le texte. |
| ntfy | Adresse du sujet, par exemple `https://ntfy.sh/un-nom-difficile-a-deviner`. Sur un serveur public, toute personne qui connaît ce nom lit les alertes. |
| Autre | Adresse qui reçoit un JSON : `camera`, `subjects`, `text`, `taken`, `media` |

Le texte des alertes est en français, ou en anglais si vous choisissez English dans *Réglages > Apparence*. Seuls les fichiers de moins d'une heure déclenchent une alerte : l'heure des caméras doit donc être juste. TriCam cherche les nouveaux fichiers toutes les deux minutes par défaut, et l'analyse prend quelques secondes. N'en faites pas un système d'alarme.

## Commander l'analyse depuis Jeedom

Dans *Réglages > Analyse > Commande depuis Jeedom*, cliquez sur **Créer les adresses** et copiez-les aussitôt : elles ne s'affichent qu'une fois. Elles contiennent une clé à part, qui ne permet que ces actions :

| Adresse | Effet |
|---|---|
| `…/api/remote/start?key=…` | Démarre l'analyse, même hors des plages horaires |
| `…/api/remote/stop?key=…` | Arrête l'analyse. L'analyse automatique et la recherche des nouveautés attendent ensuite un démarrage, même si TriCam redémarre. |
| `…/api/remote/state?key=…` | Répond `1` si une analyse est en cours, sinon `0` |
| `…/api/remote/backup?key=…` | Lance une [sauvegarde](#sauvegarder-et-restaurer) |
| `…/api/remote/backup-date?key=…` | Répond la date de la dernière sauvegarde réussie, par exemple `2026-12-30 03:00:05`. Vide s'il n'y en a pas. |
| `…/api/remote/backup-state?key=…` | Répond `1` pendant une sauvegarde, `2` si la dernière a échoué, sinon `0` |

Dans Jeedom, avec le plugin **Script**, créez un équipement et des commandes de type HTTP : une action pour démarrer, arrêter ou sauvegarder, une info binaire pour l'état de l'analyse, une info *autre* pour la date, et une info numérique pour l'état de la sauvegarde. Collez l'adresse correspondante dans chacune, puis utilisez-les dans vos scénarios.

- Après un arrêt, les alertes ne partent plus, puisque les nouveaux fichiers ne sont plus analysés. **Analyser maintenant** relance aussi l'analyse automatique.
- Si une clé a fuité, **Nouvelles adresses** la remplace et **Désactiver** la supprime. TriCam n'en garde qu'une empreinte.

Si vos adresses datent d'une version précédente, la même clé convient : remplacez seulement `start` par `backup`, `backup-date` ou `backup-state`.

**Être averti à la fin d'une sauvegarde** : dans *Réglages > Alertes*, ouvrez ou créez une alerte Jeedom et cochez **Prévenir aussi à la fin d'une sauvegarde**. Sans aucun sujet coché, elle ne sert qu'à cela. Un scénario reçoit les tags `sujet="sauvegarde"` et `etat`, qui vaut `ok` ou `echec`, avec `date` et `heure`. Une commande reçoit une phrase, par exemple « TriCam : sauvegarde du 30/12/2026 à 03:00:05 terminée, 42,0 Mo ».

## Sauvegarder et restaurer

Ouvrez *Réglages > Système > Sauvegardes*. Une sauvegarde est un seul fichier `.tricam` qui contient les classements, vos corrections, les réglages, les comptes, les clés des alertes et des caméras, et le journal. Vos photos et vidéos n'en font pas partie.

1. Choisissez un **mot de passe des sauvegardes**. Il chiffre les fichiers : notez-le ailleurs que dans TriCam, personne ne peut le retrouver.
2. Cliquez sur **Sauvegarder maintenant**, ou choisissez une période : chaque jour, chaque semaine ou tous les 30 jours, à l'heure voulue.
3. **Télécharger** garde une copie sur votre appareil.

TriCam garde les dernières sauvegardes, cinq par défaut, et efface les plus anciennes. Il n'efface jamais celles d'une autre installation. Par défaut, elles vont dans le dossier `.tricam-sauvegardes` du partage, pour survivre à la perte du volume de TriCam. Chaque fichier est relu en entier avant d'être déclaré réussi. Après un échec, TriCam réessaie six heures plus tard.

### Copier les sauvegardes sur un serveur Samba

Dans les réglages des sauvegardes, activez **Copier aussi sur un serveur Samba** :

1. Saisissez l'adresse du partage, par exemple `//192.168.1.10/sauvegardes/tricam`. Le partage doit exister ; TriCam crée les dossiers qui manquent.
2. Saisissez un compte autorisé à y écrire. Créez de préférence un compte réservé à cet usage : son mot de passe est enregistré dans le volume de TriCam.
3. Cliquez sur **Tester**, choisissez le nombre de **copies gardées sur le serveur**, puis enregistrez.

La sauvegarde est toujours faite d'abord à l'emplacement habituel, puis envoyée et relue sur le serveur. Si celui-ci ne répond pas, seule la copie est retentée, six heures plus tard. Le serveur doit accepter SMB 2 ou 3 avec un compte : l'accès invité et SMB 1 ne conviennent pas.

### Importer une sauvegarde

**Importer** remplace tout le contenu de TriCam par celui de la sauvegarde, comptes compris. L'analyse s'arrête, puis chacun se reconnecte. Les vignettes sont refaites au fur et à mesure que vous parcourez les images. Sur une nouvelle installation :

1. Installez TriCam dans la même version ou plus récente, avec les mêmes dossiers.
2. Connectez-vous avec les accès de la stack, puis ouvrez les sauvegardes : celles du partage sont déjà proposées. Sinon, cliquez sur **Importer un fichier**.
3. Saisissez le mot de passe des sauvegardes. Le compte de la nouvelle stack reste administrateur.

Les données remplacées restent dans `tricam-avant-import.db`, dans le volume, jusqu'à l'import suivant.

## Redémarrer TriCam

*Réglages > Système > Redémarrage* affiche la mémoire occupée et propose deux façons de repartir à neuf :

- **Redémarrer TriCam** : l'interface revient d'elle-même au bout de quelques instants. Une analyse en cours reprend. Si vous l'aviez arrêtée, elle attend son heure habituelle.
- **Redémarrage automatique** : tous les N jours à l'heure choisie, ou quand la mémoire dépasse une limite. TriCam attend que personne ne l'utilise et qu'aucune sauvegarde ne soit en cours.

Le conteneur ne s'arrête pas : seul le programme repart. Pour changer de version, mettez toujours l'image à jour dans Docker. Ces réglages sont réservés aux administrateurs.

## Comptes et profil

Le bouton à votre nom, en haut de la page, ouvre **Mon profil** : nom affiché, identifiant, photo et mot de passe. La photo est recadrée en carré sur votre appareil et reste sur votre serveur. Changer de mot de passe déconnecte vos autres appareils.

Un administrateur y trouve aussi **Gérer les utilisateurs**, pour ajouter, modifier ou supprimer un compte :

| Rôle | Peut |
|---|---|
| Utilisateur | Regarder, trier, mettre à la corbeille et restaurer, lancer ou arrêter l'analyse, orienter les caméras, gérer son profil |
| Administrateur | Tout cela, et changer les réglages, supprimer définitivement, gérer les comptes |

Tous partagent les mêmes images, le même classement et les mêmes favoris. Seule la langue d'un utilisateur lui est propre.

Le premier compte est celui de la stack (`TRICAM_USER` et `TRICAM_PASSWORD`). Une fois changé dans l'interface, son mot de passe n'est plus celui de la stack. En cas d'oubli, voir [Installation](INSTALL.fr.md#dépannage).

## Application Android

L'[application](https://github.com/abarthau/TriCam/blob/main/android/README.md) affiche votre serveur TriCam sur un téléphone, avec Android 10 ou plus récent. Saisissez l'adresse de TriCam, votre identifiant et votre mot de passe. Les images enregistrées vont dans la galerie, et **Partager** ouvre le menu du téléphone. Si vous changez d'identifiant ou de mot de passe, l'application vous demande les nouveaux. Pour changer de serveur : *Réglages > Système*, ou un appui long sur l'icône.

## Diagnostic

*Réglages > Diagnostic* répond à « pourquoi est-ce lent ? » :

- La liste du haut signale ce qui est à surveiller : mémoire de la machine et de TriCam, attente des disques, répertoires qui ne répondent pas, place restante, dernière sauvegarde.
- **Attente des disques** : au-delà de 40 %, toute la machine ralentit. Le graphique des lectures montre si cela vient de TriCam ou d'un autre programme.
- **Copier** place un rapport dans le presse-papiers. Il ne contient ni nom de caméra, ni adresse, ni chemin.

Ces mesures restent dans TriCam. Elles demandent Linux, comme dans l'image Docker.

## Suivre ce qui se passe

![Journal](images/journal.png)
