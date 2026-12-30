[English](GUIDE.md) · **Français** · [Accueil du projet](https://github.com/abarthau/TriCam/blob/main/README.fr.md)

# Guide d'utilisation

*Les scènes sont dessinées et les résultats fictifs.*

## Langue

TriCam existe en français et en anglais, et suit la langue de votre navigateur. Le bouton en haut de la page, ou *Réglages > Apparence*, fixe la langue pour tous les appareils. Survolez un bouton ou un réglage pour lire ce qu'il fait.

## Les onglets

| Onglet | Contenu |
|---|---|
| Tableau de bord | Espace libéré, sujets détectés, heures de passage et statistiques par caméra |
| Faux positifs | Aucun sujet détecté |
| À vérifier | Détection incertaine, ou image prise à quelques secondes d'une image à conserver |
| À conserver | Sujet détecté |
| Corbeille | Fichiers écartés, restaurables |
| Journal | Analyses, mises à la corbeille, suppressions, alertes et réglages modifiés |

![Tableau de bord complet](images/tableau-de-bord.png)

## Trier

1. Parcourez **Faux positifs**. Si une image doit être gardée, sélectionnez-la et marquez-la à conserver.
2. Cliquez sur **Tout mettre à la corbeille**.
3. Passez à **À vérifier** et décidez image par image.

![Onglet Faux positifs](images/faux-positifs.png)

Un clic sur une image la sélectionne. Maj + clic sélectionne une série. **Agrandir** ouvre la visionneuse, qui encadre le sujet détecté :

![Visionneuse](images/visionneuse.png)

| Touche | Action dans la visionneuse |
|---|---|
| ← → | Image précédente ou suivante |
| G | À conserver, ou restaurer depuis la corbeille |
| Suppr | Mettre à la corbeille |
| Espace | Lire la vidéo |

## Filtrer par sujet

Dans chaque liste, **Sujet** affiche seulement les images où TriCam voit un humain, un animal, un véhicule, ou rien.

![Filtre par sujet](images/filtre.gif)

- **Rien** : aucun sujet n'atteint 5 %. Dans *Faux positifs* et *À vérifier*, **Tout mettre à la corbeille** n'écarte que les images affichées par le filtre.
- Dans *Faux positifs*, **Humain** et **Animal** montrent les détections faibles : c'est là qu'un sujet manqué a le plus de chances de se trouver.

## La corbeille

La corbeille est le dossier `.tricam-corbeille`, sur le même partage que les images. L'arborescence d'origine y est conservée. **L'espace disque n'est libéré que lorsqu'elle est vidée**, et cette suppression est définitive.

Un bouton « Tout… » ne concerne que la liste affichée : les images arrivées depuis restent en place.

Pour automatiser, ouvrez *Réglages > Nettoyage* :

- mettre à la corbeille les **images où rien n'est détecté** : aucun sujet n'atteint 5 %, ou toutes les détections sont dans une [zone à ignorer](#zones-à-ignorer). Les images déjà analysées partent à l'analyse suivante. Une image très récente, ou dont une voisine reste à analyser, attend un peu ;
- **après chaque analyse**, mettre à la corbeille tous les faux positifs, détections faibles comprises ;
- **supprimer** le contenu de la corbeille après un certain nombre de jours.

 Les images à vérifier et à conserver ne sont jamais mises à la corbeille automatiquement.

## Régler la détection

*Réglages > Détection* choisit les sujets à conserver et deux seuils :

- sous le premier (20 % par défaut), l'image est un faux positif ;
- entre les deux, elle est à vérifier ;
- à partir du second (50 % par défaut), elle est à conserver.

Trop de sujets manqués ? Baissez le premier seuil.

### Seuils ajustés selon vos corrections

![Réglages, onglet Détection](images/reglages-detection.png)

TriCam retient vos corrections :

- mettre à la corbeille une image *à conserver* ou *à vérifier* la compte comme un faux positif ;
- la marquer *à conserver* confirme le sujet ;
- la restaurer depuis la corbeille annule la correction.

À partir de dix corrections pour un même sujet, TriCam cherche les seuils qui auraient fait le moins d'erreurs, séparément pour les personnes, les véhicules et les animaux. Les images que vous laissez dans *À conserver* comptent comme justes. Le premier seuil ne dépasse jamais un sujet que vous avez confirmé, ni le second seuil choisi dans les réglages.

Chaque changement est annoncé et noté dans le **Journal**. Les alertes suivent les nouveaux seuils.

**Pour faire de la place, n'écartez pas en masse de vraies détections** : elles passeraient pour des faux positifs. Décochez d'abord **Ajuster ces seuils selon mes corrections**, ou cliquez ensuite sur **Oublier mes corrections**.

## Régler l'analyse

![Réglages, onglet Analyse](images/reglages-analyse.png)

- **Plages horaires** : hors de ces heures, l'analyse automatique se met en pause, puis reprend où elle en était.
- **Photos quasi identiques** : dans une rafale, seule la zone qui change est analysée. Au moindre doute, toute la photo l'est.
- **Vidéos** : une image par seconde environ est analysée, jusqu'à la première détection certaine.
- **Analyse approfondie** : elle zoome sur les images sans détection sûre. Elle retrouve des personnes en partie cachées, mais prend jusqu'à trois fois plus de temps.
- **Modèle** : le modèle rapide est environ deux fois plus rapide, mais moins précis.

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

## Suivre ce qui se passe

![Journal](images/journal.png)
