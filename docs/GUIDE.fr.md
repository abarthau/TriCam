[English](GUIDE.md) · **Français** · [Accueil du projet](https://github.com/abarthau/TriCam/blob/main/README.fr.md)

# Guide d'utilisation

*Les scènes sont dessinées et les résultats fictifs.*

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

## La corbeille

La corbeille est le dossier `.tricam-corbeille`, sur le même partage que les images. L'arborescence d'origine y est conservée. **L'espace disque n'est libéré que lorsqu'elle est vidée**, et cette suppression est définitive.

Pour automatiser, ouvrez *Réglages > Nettoyage* : mise à la corbeille des faux positifs après chaque analyse, et suppression après un certain nombre de jours. Les images à vérifier et à conserver ne sont jamais mises à la corbeille automatiquement.

## Régler la détection

*Réglages > Détection* choisit les sujets à conserver et deux seuils :

- sous le premier (20 % par défaut), l'image est un faux positif ;
- entre les deux, elle est à vérifier ;
- à partir du second (50 % par défaut), elle est à conserver.

Trop de sujets manqués ? Baissez le premier seuil.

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

## Recevoir des alertes

![Réglages, onglet Alertes](images/reglages-alertes.png)

*Réglages > Alertes* prévient un service quand un sujet est détecté, sur les caméras et à l'horaire de votre choix. **Envoyer un essai** vérifie les informations saisies.

| Service | À renseigner |
|---|---|
| Jeedom, scénario | Adresse, clé API, numéro du scénario. Le scénario reçoit les tags `camera`, `sujet`, `date` et `heure`. |
| Jeedom, commande | Adresse, clé API, numéro de la commande. Une commande action reçoit `title` et `message`, une commande info reçoit le texte. |
| ntfy | Adresse du sujet, par exemple `https://ntfy.sh/un-nom-difficile-a-deviner`. Sur un serveur public, toute personne qui connaît ce nom lit les alertes. |
| Autre | Adresse qui reçoit un JSON : `camera`, `subjects`, `text`, `taken`, `media` |

Seuls les fichiers de moins d'une heure déclenchent une alerte : l'heure des caméras doit donc être juste. TriCam cherche les nouveaux fichiers toutes les deux minutes par défaut, et l'analyse prend quelques secondes. N'en faites pas un système d'alarme.

## Suivre ce qui se passe

![Journal](images/journal.png)
