**English** · [Français](GUIDE.fr.md) · [Project home](https://github.com/abarthau/TriCam)

# User guide

## Language

TriCam is available in English and French. It follows your browser's language. The button at the top of the page, or *Settings > Appearance*, sets one language for all devices. Hover over a button or a setting to read what it does.

*The scenes are drawn and the results are made up.*

## Tabs

| Tab | Content |
|---|---|
| Dashboard | Analysis progress, space used, space freed, detected subjects, busy hours and statistics per camera |
| False positives | No subject detected |
| To review | Uncertain detection, or image taken within seconds of one to keep |
| To keep | Subject detected |
| Favourites | Images marked with a star |
| Archive | Images to keep that you have filed away |
| Trash | Discarded files, which can be restored |
| Live | Your network cameras, in real time |
| Timeline | Number of files per day, analysed or waiting |
| Log | Analyses, moves to the trash, deletions, alerts and changed settings |

![Full dashboard](images/en/tableau-de-bord.png)

**Customise** lets you hide, move or widen each block of the dashboard. The layout is the same on all devices.

## Sort

In every list, images are separated by day, newest first. A group of similar images stays together under the day of its latest photo.

- Click a date to fold or unfold the day. **Fold all** applies to every day shown.
- Tick the box next to a date to select its images, even if the day is folded. You can tick several days, then archive them or move them to the trash together.
- Only images already shown are selected. If the list is long, click **Show more** first, or **Show all** to load all of it. With tens of thousands of images this takes about a minute and can be stopped.
- **Group by moment** gathers photos and videos taken less than a minute apart, all cameras together, under a heading that gives their time. This choice and **Group similar images** exclude each other.
- The order follows the capture time written in the file name or, failing that, the file date. Two cameras whose clocks disagree will therefore not appear together.
- For a continuous list, turn off **Separate images by day** in *Settings > Appearance*.

1. Look through **False positives**. If an image should be kept, select it and mark it as to keep.
2. Click **Move all to trash**.
3. Go to **To review** and decide image by image.

![False positives tab](images/en/faux-positifs.png)

Clicking an image selects it. For a range, hold the mouse button down and drag to the last image, or use Shift + click. Near the bottom of the screen, the page scrolls. Starting from an image already selected clears the range. **Select all** takes every image shown. **Enlarge** opens the viewer, which frames the detected subject:

![Viewer](images/en/visionneuse.png)

| Key | Action in the viewer |
|---|---|
| ← → | Previous or next image |
| G | Keep, restore from the trash or take out of the archive |
| F | Add to favourites, or remove |
| A | Archive, from *To keep* |
| Delete | Move to the trash |
| Space | Pause or resume the video: it starts by itself when opened |
| C | Hide or show the frames |
| + − 0 | Zoom in, zoom out, see the whole image |
| E | Edit |
| P | Share |

In a list, the keys act on the **selected** images: Delete, A, G and F as above, X to classify as false positive. Ctrl + A selects all the images shown, Esc clears the selection. A key does nothing if the tab does not offer the matching button.

The `?` key opens the help, with these shortcuts and other tips.

Images leave the list as soon as you click, and the files are moved just after. A message tells you when it is done. If a move fails, the image comes back to the list. If TriCam stops before the end, the remaining images stay where they are.

## Zoom, edit, share

In the viewer, turn the wheel, double-click or spread two fingers to zoom in. Then drag the image to move it.

**Edit** lets you crop and rotate the image, and adjust its light and colours:

![Editing an image](images/en/retouche.png)

- **Enhance**, in the viewer, opens the editor with **Automatic enhancement** already applied: light, contrast, colour cast and dull colours. **Before** compares with the original, and a second click on **Automatic enhancement** undoes it. You can still move the sliders.
- **Save a copy** downloads the edited image. The original on the share never changes. To choose the folder each time, turn on the option in your browser that asks where to save files.
- While a video is playing, **Edit** uses the frame on screen.

**Share** offers several ways:

| Way | What happens |
|---|---|
| Save | Downloads the image, or the video as MP4 |
| Email | Downloads the image, then opens a message to attach it to |
| Phone | Sends the image through an ntfy alert you have already set up. On a public server such as ntfy.sh, the image goes through that server and anyone who knows the topic name can see it |
| Share…, Copy | The device's apps and clipboard. Browsers only allow them if TriCam is opened over HTTPS |

Over HTTP, pressing and holding the image on a phone, or right-clicking on a computer, also lets you share or copy it.

## Archive and favourites

**Archive** files images away from *To keep*, so that only new ones remain there. The files do not move on the share, and statistics still count these images. **Move back to "To keep"**, in the *Archive* tab, does the reverse.

**The star** on an image adds it to your favourites, whatever its list. A favourite is never moved to the trash automatically, nor by **Move all to trash**. If you select one yourself, TriCam asks for confirmation.

### Favourite suggestions

In *Favourites*, **Suggestions** shows up to 60 good images of a person or an animal, best first. Give a star to those you like; the cross, or the N key in the viewer, removes an image from the suggestions without moving it.

- TriCam prefers a subject that is sharp, large enough, whole and well lit. It does not judge expression or gaze: a person seen from behind can be suggested.
- An image where a vehicle is visible is never suggested, and a scene appears only once.
- A video is judged on its most telling frame.
- The first time, images already analysed are rated from their thumbnail: a few minutes for several thousand images.

### Clean-up: free up space

In *To keep* or *Archive*, **Clean-up** shows the images of little interest in that list. Each one says why it is suggested:

| Reason | Images |
|---|---|
| Almost the same | Copies of one scene. The best image of the group always stays |
| Distant subject | All visible people and animals are small in the image |
| In the street | All of them have their feet in the street you drew |
| Old | Older than the chosen age, except those TriCam finds good |

- Tick several reasons to see only the images that meet all of them, for example *Distant subject* and *Old*. The camera, folder, type and subject filters apply too.
- **Draw the street**: choose a camera, then cover the street with one or more rectangles. They are only used by the clean-up, not for sorting. Only an administrator can change them.
- Nothing leaves without you. Select images, or tick a reason to get **Move all to trash**. They stay recoverable in the trash.
- **Keep** (G key) removes an image from the suggestions. Your favourites are never there.
- **TriCam learns nothing from this clean-up.** By contrast, moving an image to the trash from the *To keep* list tells it that the detection was wrong. For an image that is right but useless, use the clean-up instead.
- A restored image goes back to where it was and is no longer suggested.
- A video is judged on a single moment. If TriCam saw more people in it at another moment, it is suggested neither as distant nor as in the street.

## Group similar images

In each list, **Group similar images** shows a single thumbnail per scene, with the number of images:

![Grouped images, with one group unfolded](images/en/groupes.png)

- Click that number to unfold the group, and **Fold** to close it.
- Selecting the thumbnail selects the whole group.
- In the viewer, an action only applies to the image on screen. The next image in the group takes its place.

A group holds images from one camera, taken within a few days, with the same light and look, where TriCam sees the same subject in the same place, or nothing. A small detail may differ between two images in a group: unfold it if in doubt. After the update, images already analysed are grouped the first time you use this, which can take several minutes.

## Filter by subject

In each list, **Subject** shows only the images where TriCam sees a person, an animal, a vehicle or nothing.

![Filter by subject](images/en/filtre.gif)

- **Nothing**: no subject reaches 5%. In *False positives* and *To review*, **Move all to trash** only discards the images shown by the filter.
- **Several people**: at least two people are clearly visible at the same time. For a video, TriCam stops reading as soon as a subject is certain: a second person who arrives later can be missed.
- In *False positives*, **Human** and **Animal** show the weak detections: this is where a missed subject is most likely to be.

## See what has been analysed

The **Timeline** tab shows how many files the cameras recorded each day, and which are analysed, waiting or in the trash:

![Timeline of recordings](images/en/frise.png)

1. Click a day, or drag across several. **View by hour** details the period.
2. **Analyse what is waiting** handles this period first.
3. **Analyse the period again** also rereads images already analysed, for example after changing the model.

A requested period goes ahead of the other files, even outside the time slots. Images you classified and those in the trash do not change. A waiting file is not yet assigned to a camera. Permanently deleted files are no longer counted.

The analysed percentage also appears at the top of the page during an analysis, and on the dashboard.

## The trash

The trash is the `.tricam-corbeille` folder, on the same share as the images. The original folder tree is kept inside. **Disk space is only freed when it is emptied**, and that deletion is permanent.

An "all" button only applies to the list on screen: images that arrived since stay in place.

To automate, open *Settings > Clean-up*:

- move **images where nothing is detected** to the trash: no subject reaches 5%, or every detection is too small or in an [ignored zone](#ignored-zones). Images already analysed are moved too, shortly after you save the setting. A very recent image, or one with a nearby photo still to analyse, waits a little. A line on each image still in *False positives* says what is holding it back;
- **after each analysis**, move all false positives to the trash, weak detections included;
- move **unreadable files** to the trash, one hour after they were saved;
- **delete** the content of the trash after a number of days.

Images to review or to keep are never moved to the trash automatically.

### Unreadable files

The **Unreadable** tab appears when TriCam could not read some files. They are usually empty, filled with zeros or cut short: the recording or the camera's upload was interrupted, and the picture does not exist. No tool can rebuild it.

Put them in the trash by selection, or with **Move all to trash**. To let TriCam do it by itself, turn on **Unreadable files** in *Settings > Clean-up*. It leaves the camera one hour to finish its upload, and does not take back a file you restored. To delete only the videos, first choose **Videos** in the filter.

When only part of a `.264` or `.265` video is lost, TriCam reads the rest without modifying the file. If many recent files are unreadable, check the camera's connection and the state of the disk.

## Tune the detection

*Settings > Detection* sets the subjects to keep and two thresholds:

- below the first (20% by default), the image is a false positive;
- between the two, it is to review;
- from the second (50% by default), it is to keep.

Too many missed subjects? Lower the first threshold.

**Ignore subjects smaller than…** discards tiny detections, which are often wrong. The size is that of the longest side, compared with the image: 8% by default, 0% to keep everything. In the viewer, a grey frame marks a detection that is too small, with its size. If a camera watches a distant area, lower this setting: a real subject that is too small makes the image a false positive, and the automatic trash may take it.

### Learning from your corrections

![Settings, detection tab](images/en/reglages-detection.png)

TriCam remembers your corrections:

- moving an image from *to keep* or *to review* to the trash counts it as a false positive;
- marking it as *to keep* confirms the subject;
- restoring it from the trash cancels the correction.

It uses them in two ways, **camera by camera**.

**Mistakes that repeat.** Once you have rejected two similar detections in the same place, about ten minutes apart or more, the next ones drop one level: *to review* instead of *to keep*, or *false positive* instead of *to review*. Both the look and the place must match. A similar image you confirmed cancels this effect. Conversely, a weak detection that looks like two confirmed ones becomes *to review*.

**The thresholds.** From ten corrections for the same subject on one camera, TriCam looks for the thresholds that would have made the fewest mistakes, separately for people, vehicles and animals. Cameras with fewer corrections share the same thresholds. Images you leave in *To keep* count as correct. The first threshold never goes above a subject you confirmed, nor above the second threshold chosen in the settings.

Each change is announced and recorded in the **Log**. Alerts take this into account: a detection lowered to *to review* does not trigger one.

**Do not discard real detections in bulk to free space**: they would count as false positives. First untick **Learn from my corrections, camera by camera**, or afterwards click **Forget my corrections**.

## Tune the analysis

![Settings, analysis tab](images/en/reglages-analyse.png)

- **Time slots**: outside these hours, the automatic analysis pauses, then resumes where it stopped.
- **Nearly identical photos**: in a burst, only the area that changes is analysed. If in doubt, the whole photo is.
- **Videos**: about one frame per second is analysed, up to the first certain detection.
- **Deep analysis**: zooms in on images without a certain detection. It finds partly hidden people, but takes up to three times longer. It also takes a close look at each uncertain detection: if the subject is not found again, its score drops. A detection of at least 50% always stays *to review*, and is never dismissed outright.
- **Model**: the fast model is about twice as fast, but less accurate.

While you use TriCam, the analysis slows down to keep the interface fast. It returns to full speed a few seconds after your last action.

Supported formats: `.jpg`, `.jpeg`, `.png`, `.264`, `.265`, `.avi`, `.mp4`, `.mkv` and `.mov`.

## Name the cameras

![Settings, cameras tab](images/en/reglages-cameras.png)

TriCam recognises cameras by file name and image size. If several cameras share both, it separates them by the name printed at the top left of the image. Two rows with the same name are merged.

## Ignored zones

A flag, a tree or a parked car is sometimes detected again and again in the same place. In *Settings > Cameras*, **Ignored zones** lets you outline that place for one camera:

![Drawing ignored zones](images/en/zones.png)

- Draw a rectangle on the image. You can move it, resize it by its corner, or adjust it with the keyboard.
- A detection with at least half its area in a zone no longer counts. A subject elsewhere in the image still counts.
- TriCam **suggests zones** with dashed lines: where you rejected at least three detections, and where the same object stayed still for several days. Nothing is added without your consent.
- From an enlarged photo, **Ignore this spot…** outlines the detection directly.

When you save, the camera's images are reclassified. Some are read again at the next analysis, to look for a subject the ignored object may have hidden. Deleting a zone restores the classification. Alerts take zones into account.

A person walking through a zone is ignored too: draw tightly, and avoid places where people pass.

## Watch the cameras live

![Live tab](images/en/direct.png)

The **Live** tab shows your network cameras. Click one to view it full size, save a picture or go full screen.

In *Settings > Live*, add each camera with its address, then click **Test**. The address is in the camera's manual or app, where the RTSP stream sometimes has to be turned on. Here are common forms, which vary between models:

| Brand | Address |
|---|---|
| Hikvision | `rtsp://ADDRESS/Streaming/Channels/102` (`101`: full quality) |
| Dahua, Amcrest | `rtsp://ADDRESS/cam/realmonitor?channel=1&subtype=1` (`subtype=0`: full quality) |
| Reolink | `rtsp://ADDRESS/h264Preview_01_sub` (`_main`: full quality) |
| TP-Link Tapo | `rtsp://ADDRESS/stream2` (`stream1`: full quality), with the camera account created in the app |
| Axis | `rtsp://ADDRESS/axis-media/media.amp` |
| D-Link | `rtsp://ADDRESS/live1.sdp`, or `http://ADDRESS/video.cgi` |

- Prefer the secondary, lighter stream: TriCam decodes every camera on screen, which uses the server's processor.
- The grid shows up to 5 images per second, a single camera 12. Beyond four cameras, the grid switches to light mode: one image every few seconds. The **Smoothness** setting lets you decide otherwise.
- A camera is only read while someone is watching it. Analysis is suspended meanwhile to leave it the network, and alerts wait too. It resumes a few seconds after the tab is closed.
- The switch to the right of each camera, in *Settings > Live*, turns it off without losing its settings. It disappears from the **Live** tab and TriCam no longer contacts it, even for live detection. The files it sends over FTP are still analysed.
- TriCam does not carry sound and records nothing.
- The user name and password stay on the server. If the camera's address changes, you have to enter them again.

### Steer a camera

- **ONVIF**: enter the camera's IP address in **ONVIF address**, with its user name, then click **Query with ONVIF**. TriCam fills in the stream addresses and says whether the camera can be steered. ONVIF sometimes has to be turned on in the camera's app, with a separate account. The port may differ from 80: add it in that case, for example `192.168.1.20:8000`.
- **D-Link without ONVIF** (DCS-5020L and similar): enter the stream address, for example `http://ADDRESS/mjpeg.cgi`, and choose **D-Link** under **Steering**. The camera moves in small steps and has no zoom.

Then open the camera full size: the arrows move it for as long as you hold them. The **Go to…** list recalls the positions saved in the camera.

### Detect live

Tick **Monitor this camera all the time** in *Settings > Live*. TriCam looks at about one image per second and, if a subject appears, triggers the alerts in *Settings > Alerts*, with their hours and cameras. For Jeedom, there is nothing else to set up.

- **Zones and thresholds from**: choose the same camera from your files. Live detection then uses its zones to ignore, thresholds and alerts, and the file of the same scene does not alert a second time during the alert's pause.
- **Light stream**: fill it in if the camera has one, about 640 pixels wide. That is the one analysed.
- **Look when the camera reports motion**: the stream is only read during motion announced over ONVIF. It is the lightest setting, but it depends on the camera's own detection. If the signal is lost, TriCam goes back to reading all the time.

To limit false alerts, an unclear subject must be seen twice, a vehicle that is already parked is ignored, and the same subject is only reported again after a minute without seeing it.

The latest subjects appear below the video, under **Seen live**: a hundred images at most, kept for seven days. **Erase all** deletes them.

**Good to know**: a monitored camera is read day and night. Start with one and check the load on the NAS. It is a help, not an alarm system. If the camera's view goes beyond your property, video surveillance rules apply.

## Receive alerts

![Settings, alerts tab](images/en/reglages-alertes.png)

*Settings > Alerts* notifies a service when a subject is detected, for the cameras and hours you choose. **Send a test** checks what you entered.

| Service | What to fill in |
|---|---|
| Jeedom, scenario | Address, API key, scenario number. The scenario receives the tags `camera`, `sujet`, `date` and `heure`, always in French. |
| Jeedom, command | Address, API key, command number. An action command receives `title` and `message`, an info command receives the text. |
| ntfy | Topic address, for example `https://ntfy.sh/a-name-that-is-hard-to-guess`. On a public server, anyone who knows this name can read the alerts. |
| Other | Address that receives JSON: `camera`, `subjects`, `text`, `taken`, `media` |

Alert texts are in English if you choose English in *Settings > Appearance*, otherwise in French. Only files less than one hour old trigger an alert, so the camera clocks must be right. TriCam looks for new files every two minutes by default, and the analysis takes a few seconds. Do not use it as an alarm system.

## Control analysis from Jeedom

In *Settings > Analysis > Control from Jeedom*, click **Create the addresses** and copy them right away: they are shown only once. They contain a separate key, which only allows these actions:

| Address | Effect |
|---|---|
| `…/api/remote/start?key=…` | Starts analysis, even outside the scheduled hours |
| `…/api/remote/stop?key=…` | Stops analysis. Automatic analysis and the search for new files then wait for a start, even if TriCam restarts. |
| `…/api/remote/state?key=…` | Answers `1` if an analysis is running, otherwise `0` |
| `…/api/remote/backup?key=…` | Starts a [backup](#back-up-and-restore) |
| `…/api/remote/backup-date?key=…` | Answers the date of the last successful backup, for example `2026-12-30 03:00:05`. Empty if there is none. |
| `…/api/remote/backup-state?key=…` | Answers `1` during a backup, `2` if the last one failed, otherwise `0` |

In Jeedom, with the **Script** plugin, create a device and HTTP commands: an action to start, stop or back up, a binary info for the state of the analysis, an *other* info for the date, and a numeric info for the state of the backup. Paste the matching address into each, then use them in your scenarios. Any tool that can call an address works too.

- After a stop, alerts are no longer sent, since new files are not analysed. **Analyse now** also restarts automatic analysis.
- If a key has leaked, **New addresses** replaces it and **Turn off** deletes it. TriCam only keeps a fingerprint of it.

If your addresses come from an earlier version, the same key works: just replace `start` with `backup`, `backup-date` or `backup-state`.

**Be notified when a backup ends**: in *Settings > Alerts*, open or create a Jeedom alert and tick **Also notify at the end of a TriCam backup**. With no subject ticked, it is used only for that. A scenario receives the tags `sujet="sauvegarde"` and `etat`, which is `ok` or `echec`, with `date` and `heure`. A command receives a sentence, for example "TriCam: backup of 30/12/2026 at 03:00:05 completed, 42.0 MB".

## Back up and restore

Open *Settings > System > Backups*. A backup is a single `.tricam` file holding the sorting, your corrections, the settings, the accounts, the alert and camera keys, and the log. Your photos and videos are not part of it.

1. Choose a **backup password**. It encrypts the files: write it down somewhere other than TriCam, nobody can recover it.
2. Click **Back up now**, or choose a period: every day, every week or every 30 days, at the time you want.
3. **Download** keeps a copy on your device.

TriCam keeps the latest backups, five by default, and erases the oldest. It never erases those of another installation. By default they go to the `.tricam-sauvegardes` folder of the share, to survive the loss of the TriCam volume. Each file is read back in full before it counts as completed. After a failure, TriCam tries again six hours later.

### Copy backups to a Samba server

In the backup settings, turn on **Also copy to a Samba server**:

1. Enter the share address, for example `//192.168.1.10/backups/tricam`. The share must exist; TriCam creates any missing folders.
2. Enter an account allowed to write there. Preferably create an account just for this: its password is stored in the TriCam volume.
3. Click **Test**, choose the number of **copies kept on the server**, then save.

The backup is always made in the usual place first, then sent to the server and read back. If the server does not respond, only the copy is tried again, six hours later. The server must accept SMB 2 or 3 with an account: guest access and SMB 1 will not work.

### Import a backup

**Import** replaces everything in TriCam with the content of the backup, accounts included. The analysis stops, then everyone signs in again. Thumbnails are rebuilt as you browse the images. On a new installation:

1. Install the same version of TriCam or a newer one, with the same folders.
2. Sign in with the details from the stack, then open the backups: those on the share are already listed. Otherwise, click **Import a file**.
3. Enter the backup password. The account from the new stack stays an administrator.

The replaced data stays in `tricam-avant-import.db`, in the volume, until the next import.

## Restart TriCam

*Settings > System > Restart* shows the memory used and offers two ways to start afresh:

- **Restart TriCam**: the interface comes back by itself after a few moments. A running analysis resumes. If you had stopped it, it waits for its usual time.
- **Automatic restart**: every N days at the chosen time, or when memory exceeds a limit. TriCam waits until nobody is using it and no backup is in progress.

The container does not stop: only the program starts again. To change version, still update the image in Docker. These settings are for administrators only.

## Accounts and profile

The button with your name, at the top of the page, opens **My profile**: display name, user name, photo and password. The photo is cropped to a square on your device and stays on your server. Changing your password signs out your other devices.

An administrator also finds **Manage users** there, to add, edit or delete an account:

| Role | Can |
|---|---|
| User | View, sort, move to trash and restore, start or stop the analysis, steer the cameras, manage their profile |
| Administrator | All of the above, and change the settings, delete permanently, manage accounts |

Everyone shares the same images, sorting and favourites. Only a user's language is their own.

The first account is the one in the stack (`TRICAM_USER` and `TRICAM_PASSWORD`). Once changed in the interface, its password is no longer the one in the stack. If you forget it, see [Installation](INSTALL.md#troubleshooting).

## Android app

The [app](https://github.com/abarthau/TriCam/blob/main/android/README.md) shows your TriCam server on a phone, with Android 10 or later. Enter TriCam's address, your user name and your password. Saved images go to the gallery, and **Share** opens the phone's menu. If you change your user name or password, the app asks for the new ones. To change server: *Settings > System*, or a long press on the icon.

## Diagnostics

*Settings > Diagnostics* answers "why is it slow?":

- The list at the top shows what to watch: memory of the machine and of TriCam, waiting for disks, folders that do not respond, space left, last backup.
- **Waiting for disks**: above 40%, the whole machine slows down. The chart of reads shows whether this comes from TriCam or from another program.
- **Copy** puts a report on the clipboard. It contains no camera name, address or path.

These measurements stay in TriCam. They need Linux, as in the Docker image.

## Follow what happens

![Log](images/en/journal.png)
