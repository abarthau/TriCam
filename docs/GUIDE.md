**English** · [Français](GUIDE.fr.md) · [Project home](https://github.com/abarthau/TriCam)

# User guide

The interface is in French. Its labels are given here with their meaning.

*The scenes are drawn and the results are made up.*

## Tabs

| Tab | Meaning | Content |
|---|---|---|
| Tableau de bord | Dashboard | Space freed, detected subjects, busy hours and statistics per camera |
| Faux positifs | False positives | No subject detected |
| À vérifier | To check | Uncertain detection, or image taken within seconds of one to keep |
| À conserver | To keep | Subject detected |
| Corbeille | Trash | Discarded files, which can be restored |
| Journal | Log | Analyses, moves to the trash, deletions, alerts and changed settings |

![Full dashboard](images/tableau-de-bord.png)

## Sort

1. Look through **Faux positifs**. If an image should be kept, select it and mark it as to keep.
2. Click **Tout mettre à la corbeille** (move all to the trash).
3. Go to **À vérifier** and decide image by image.

![False positives tab](images/faux-positifs.png)

Clicking an image selects it. Shift + click selects a range. **Agrandir** (enlarge) opens the viewer, which frames the detected subject:

![Viewer](images/visionneuse.png)

| Key | Action in the viewer |
|---|---|
| ← → | Previous or next image |
| G | Keep, or restore from the trash |
| Delete | Move to the trash |
| Space | Play the video |

## Filter by subject

In each list, **Sujet** (subject) shows only the images where TriCam sees a person (*Humain*), an animal (*Animal*), a vehicle (*Véhicule*) or nothing (*Rien*).

![Filter by subject](images/filtre.gif)

- **Rien**: no subject reaches 5%. In *Faux positifs* and *À vérifier*, **Tout mettre à la corbeille** only discards the images shown by the filter.
- In *Faux positifs*, **Humain** and **Animal** show the weak detections: this is where a missed subject is most likely to be.

## The trash

The trash is the `.tricam-corbeille` folder, on the same share as the images. The original folder tree is kept inside. **Disk space is only freed when it is emptied**, and that deletion is permanent.

An "all" button only applies to the list on screen: images that arrived since stay in place.

To automate, open *Réglages > Nettoyage* (settings, clean-up):

- **during the analysis**, immediately move images where nothing is detected to the trash (no subject reaches 5%); images analysed earlier are not affected;
- **after each analysis**, move all false positives to the trash, weak detections included;
- **delete** the content of the trash after a number of days.

 Images to check or to keep are never moved to the trash automatically.

## Tune the detection

*Réglages > Détection* sets the subjects to keep and two thresholds:

- below the first (20% by default), the image is a false positive;
- between the two, it is to check;
- from the second (50% by default), it is to keep.

Too many missed subjects? Lower the first threshold.

### Thresholds adjusted from your corrections

![Settings, detection tab](images/reglages-detection.png)

TriCam remembers your corrections:

- moving an image from *to keep* or *to check* to the trash counts it as a false positive;
- marking it as *to keep* confirms the subject;
- restoring it from the trash cancels the correction.

From ten corrections for the same subject, TriCam looks for the thresholds that would have made the fewest mistakes, separately for people, vehicles and animals. Images you leave in *À conserver* count as correct. The first threshold never goes above a subject you confirmed, nor above the second threshold chosen in the settings.

Each change is announced and recorded in the **Journal**. Alerts follow the new thresholds.

**Do not discard real detections in bulk to free space**: they would count as false positives. First untick **Ajuster ces seuils selon mes corrections** (adjust these thresholds from my corrections), or afterwards click **Oublier mes corrections** (forget my corrections).

## Tune the analysis

![Settings, analysis tab](images/reglages-analyse.png)

- **Plages horaires** (time slots): outside these hours, the automatic analysis pauses, then resumes where it stopped.
- **Photos quasi identiques** (near-identical photos): in a burst, only the area that changes is analysed. If in doubt, the whole photo is.
- **Vidéos**: about one frame per second is analysed, up to the first certain detection.
- **Analyse approfondie** (deep analysis): zooms in on images without a certain detection. It finds partly hidden people, but takes up to three times longer.
- **Modèle**: the fast model is about twice as fast, but less accurate.

Supported formats: `.jpg`, `.jpeg`, `.png`, `.264`, `.265`, `.avi`, `.mp4`, `.mkv` and `.mov`.

## Name the cameras

![Settings, cameras tab](images/reglages-cameras.png)

TriCam recognises cameras by file name and image size. If several cameras share both, it separates them by the name printed at the top left of the image. Two rows with the same name are merged.

## Receive alerts

![Settings, alerts tab](images/reglages-alertes.png)

*Réglages > Alertes* notifies a service when a subject is detected, for the cameras and hours you choose. **Envoyer un essai** (send a test) checks what you entered.

| Service | What to fill in |
|---|---|
| Jeedom, scenario | Address, API key, scenario number. The scenario receives the tags `camera`, `sujet`, `date` and `heure`. |
| Jeedom, command | Address, API key, command number. An action command receives `title` and `message`, an info command receives the text. |
| ntfy | Topic address, for example `https://ntfy.sh/a-name-that-is-hard-to-guess`. On a public server, anyone who knows this name can read the alerts. |
| Other | Address that receives JSON: `camera`, `subjects`, `text`, `taken`, `media` |

Alert texts are in French. Only files less than one hour old trigger an alert, so the camera clocks must be right. TriCam looks for new files every two minutes by default, and the analysis takes a few seconds. Do not use it as an alarm system.

## Follow what happens

![Log](images/journal.png)
