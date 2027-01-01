**English** · [Français](CHANGELOG.fr.md)

# Changelog

## 1.17.0

- **Favourite suggestions**: from the *Favourites* tab, TriCam suggests the best images of a person or an animal among *To keep* and *Archive*. It looks at framing, sharpness and light, leaves out images with a vehicle and shows only one image per scene. Everything is computed locally, and nobody is recognised.
- **Clean-up**: from *To keep* or *Archive*, TriCam suggests images of little interest to delete: almost the same, distant subject, in the street, old. Reasons can be combined, and TriCam learns nothing from this clean-up: its thresholds do not change.
- **The street**: draw it once on a camera's image, and TriCam finds the images where everyone is outside.
- **Keyboard shortcuts in lists**: select images, then press Delete, A, G, F or X to move them to the trash, archive them, keep them, add them to favourites or classify them as false positives. Ctrl + A selects all, Esc cancels.
- **Coloured percentages**: the rate of a person, an animal or a vehicle goes from red (low) through orange to green (high), on thumbnails, in the enlarged view and on the frames.
- **Videos**: they start by themselves when you open them full size, or when you move to the next one. The detected image stays on screen in the meantime.

## 1.16.0

- **Backups on a Samba server**: TriCam can copy each backup to a NAS or a Windows PC, with no change to the stack. The address, the account and a *Test* button are in *Settings > System > Backups*. Each copy is read back, and can be imported from this page.
- **Number of copies kept**: set separately for the Samba server, from 1 to 60. TriCam only erases its own files.
- If the server does not respond, the local backup is still made and the copy is tried again six hours later. The failure is reported in the log, to Jeedom and by backup alerts.
- **Dashboard**: two new blocks show the space used by *To keep* and by *Archive*, with the number of images.
- **Restart TriCam**: a button in *Settings > System* starts it afresh without touching the container. An automatic restart can be set in the same place, every N days at the chosen time, or when memory exceeds a limit. The memory used is shown there.
- **Memory**: on Linux, each task kept up to 64 MB for itself, about 800 MB measured on a NAS after a day of analysis. These reserves are now limited, and memory is also given back during the analysis.
- **Disks**: the search for new files, every two minutes, no longer rereads unchanged folders or the details of files from another day. When the system allows it, the analysis reads after other programs.
- **Stopping the analysis**: it no longer waits for the current image or a full reclassification to finish, and the button shows *Stopping…*.
- **"Unhealthy" state**: the Docker check is lighter and more patient. A very busy NAS no longer makes TriCam look faulty.
- **Show all**: in each list and in the log, a button loads everything at once. It can be stopped on the way, and the page stays smooth with tens of thousands of images.
- **Several people**: this new choice in the *Subject* filter keeps only photos and videos where at least two people are visible at the same time. Images already analysed are counted without being read again.
- **Group by moment**: photos and videos taken less than a minute apart are gathered under a heading that gives their time.
- **Diagnostics**: a new settings pane says what is fine and what to watch (memory, disks, folders, database, backups), with the trend over 24 hours or 7 days. It separates TriCam's reads from those of other programs, and can be copied in one click to ask for help.
- **Log**: each finished analysis gives its duration, its peak memory and the amount read from the disks.
- **Publishing**: before it is published, the Docker image is now started, checked, used for an analysis and then restarted. A failure blocks the publication.

## 1.15.0

- **Memory when idle**: five minutes after an analysis ends, TriCam unloads the detection model and gives its memory back to the machine. It reloads it by itself when needed. With live detection, the model stays loaded.
- **Memory during analysis**: four photos are prepared ahead instead of sixteen. The number can be set in *Settings > Analysis > Advanced settings*.
- **Unreadable files**: an option in *Settings > Clean-up* moves them to the trash by itself, one hour after they were saved. A file you restore does not go back there.
- In **To keep**, the coloured button is now *Archive* instead of *Move to trash*.
- Running out of memory no longer makes an intact file look unreadable: it is read again at the next analysis.

## 1.14.2

- **Disks**: TriCam read its whole database again every two minutes, and every five seconds during an analysis with a page open. On a NAS with hard disks, this also slowed down other applications. These reads now go through small indexes: 7 to 37 times less data read depending on the operation.
- On first start, the database is upgraded once. This may take a minute or two on a NAS with many images.

## 1.14.1

- **Memory**: analysing a long video full of motion could take several gigabytes and slow down the whole NAS, with the container reported as "unhealthy". It now needs about a hundred megabytes, whatever the length.
- **Processor**: during an analysis mixing photos and videos with distant dates, TriCam re-sorted months of images every five seconds. It now re-sorts only the moments concerned.
- A damaged video whose format is misidentified no longer keeps the processor busy for many seconds.
- The database is never closed during an analysis any more, which could crash TriCam.

## 1.14.0

- **Live cameras**: a switch for each camera in *Settings > Live*. When off, it keeps its settings, but TriCam no longer contacts it: no picture, no steering, no detection.
- The analysis now really pauses as soon as the live view opens. It used to carry on until the end of a video where nothing moves, of a photo in deep analysis, or of the reading of a large folder.
- **Stop analysis** also acts without waiting for the end of the current video or folder.
- The "Analysis paused during live view" status appears about a second after the tab opens.

## 1.13.0

- **Accounts**: create users from the interface, with two roles. A user sorts and views; an administrator sets up TriCam and manages accounts.
- **My profile**: display name, user name, photo and password can be changed from the button with your name.
- **Sign-in page** instead of the browser's own window, with sign-out. After the update, sign in once with the details from the stack.
- **Forgotten password**: a new value for `TRICAM_PASSWORD` in the stack restores the first account.
- **Android app 1.0.1**: choice of the profile photo and of a backup to import. Version 1.0.0 keeps working.
- **Backups**: export and import TriCam in an encrypted file, on demand or automatically, every day, every week or every 30 days.
- **Jeedom**: start a backup, read the date of the last one and be notified when it is finished.
- **Unreadable files**: the **Unreadable** tab now lets you put them in the trash, one by one, by selection or all at once.
- **Damaged videos**: TriCam skips the lost parts of a `.264` or `.265` file and reads the remaining images. The file is not modified. Those already reported as unreadable are read once more, at the next analysis.

## 1.12.0

- **Videos**: they are now processed throughout the analysis, one after every ten photos. Before, they waited for every photo to finish and were never reached on a large share.
- **Live detection**: a monitored camera triggers your alerts (Jeedom, ntfy, webhook) within seconds, without waiting for its file. Turn it on camera by camera in *Settings > Live*. A parked vehicle does not alert over and over.
- **Seen live**: the Live tab shows the latest subjects seen, and outlines them in the picture.
- **ONVIF**: TriCam asks the camera for its addresses, steers it, zooms, recalls its positions and can follow its motion signal.
- **D-Link**: steering for models without ONVIF, such as the DCS-5020L.

## 1.11.0

- **Live**: a tab to watch your network cameras (RTSP, RTMP, HTTP/MJPEG or HLS), as a grid or one at a time, with full screen and snapshots. Add them in *Settings > Live*. No sound and no recording.
- Analysis is suspended while someone is watching live, then carries on where it was.
- **Enhance**: a button in the viewer fixes light, contrast, a colour cast and dull colours in one click. Compare, adjust, then save a copy.
- Separating images by day can be turned off in *Settings > Appearance*.
- **Jeedom** can start and stop analysis, and read its state. The addresses are created in *Settings > Analysis*, with a separate key.
- **Android app**: live view, sorting and editing on your phone, with the gallery and the share menu. See the `android` folder.
- The logo can be fetched without a password (`favicon.ico`), for example from KeePass. Everything else stays protected.
- Lists display faster: formatting dates took more than half of the time.

## 1.10.0

- In every list, images are separated by day. Click the date to fold the day, tick the box next to it to select it.
- Zoom in the viewer: wheel, double-click, buttons, or two fingers on a touch screen. Then drag the image to move it.
- **Edit**: crop, rotate, adjust brightness, contrast, shadows, colours and sharpness, or use automatic enhancement. You save a copy, the original does not change.
- **Share**: save the image or the video, prepare an email, or send the image to a phone through an ntfy alert. Over HTTPS, the image can also be copied and sent to the device's apps.
- Each false positive says why it was not moved to the trash automatically.
- Automatic trash for empty images: a photo from another camera waiting to be read again no longer delays it. With a delay of 0 s between nearby images, TriCam no longer waits for any of them.
- Clearer settings: sections on the left, one setting per line, advanced options folded.
- **Help**: tips and shortcuts, from the button or the `?` key.
- Fix: on a slow connection, an error message could appear when opening the page.

## 1.9.0

- Archive: images *to keep* can be filed in a separate tab, then moved back to *To keep*. The files do not move.
- Favourites: a star on each image, and a tab that shows only those. A favourite is never moved to the trash automatically.
- **Select all**: one button selects every image shown in a list.
- Mouse selection: hold the button down and drag to select a range of images.
- Opening an image no longer changes the current selection.
- Detection: deep analysis takes a second, closer look at uncertain detections. Fewer pieces of furniture, covers and shadows mistaken for subjects. At the first analysis, TriCam reads again the images already classified on an uncertain detection.
- Faster interface with large catalogues: images leave the list as soon as you click, and files are then moved several at a time. If a move fails, the image comes back with a message. Lists appear without waiting for an action or the analysis to finish.
- While you use TriCam, the analysis slows down to make room.
- Similar images: groups are stricter about light, position and number of subjects. They are rebuilt the first time you use them.

## 1.8.0

- Adjustable minimum subject size: by default, a detection smaller than 8% of the image no longer counts. Images already analysed are reclassified at the first analysis.
- Viewer: a button, or the C key, hides the frames around detections.
- Automatic trash for images where nothing is detected: ticking the box takes effect at once, even with no analysis running. A photo no longer waits for a nearby video or an unreadable file. A failed move is tried again after ten minutes and reported in *False positives*.

## 1.7.0

- English interface, with a button at the top of the page and a choice in *Settings > Appearance*. By default, TriCam follows the browser's language.
- Tooltips on buttons, menus, filters and settings.
- Symbols in buttons and menus.
- Alerts in English when the interface is set to English.
- Ignored zones, per camera: a detection there is a false positive. TriCam suggests some from your corrections and from objects that never move.
- Automatic trash for images where nothing is detected: it now also covers images already analysed, and ticking the box takes effect even during an analysis.
- Timeline of recordings by date: files analysed, waiting or in the trash, with analysis of a period on request.
- Percentage of files analysed, at the top of the page and on the dashboard.
- Customisable dashboard: blocks shown or hidden, order and width.
- Similar images grouped on request, in each list.
- Learning per camera: separate thresholds for each, and mistakes recognised when they repeat in the same place.
- The Enter key confirms a move to the trash. Permanent deletion still requires choosing the button.

## 1.6.0

- "Move all to the trash", "Restore all" and "Empty" apply to the list on screen. New images no longer interrupt the action.
- New setting: move images where nothing is detected to the trash during the analysis. It is off by default.
- Licence: TriCam moves from MIT to GPL-3.0.
- Docker image: `pip` is removed, along with the known vulnerabilities of its components.
- Error messages are in French and no longer show the container's internal paths.
- Each new version is published on GitHub with its notes.

## 1.5.0 - 2026-12-30

- Filter by subject in every list: person, animal, vehicle or nothing.
- Thresholds adjusted from your corrections, separately for each subject. This setting is on by default.
- New documentation, in French and English, with screenshots and GIFs.
- Security: strict security policy and other browser protection headers, slower password attempts, ANSSI grid.
- Videos named with a four-digit year followed by start and end times now get the right date and camera.

## 1.4.0 - 2026-12-30

- Videos: analysis and playback in the interface, including the `.264` and `.265` formats specific to some cameras.
- Near-identical photos from a burst processed together.
- Time slots for the analysis.
- Cameras can be renamed, and are separated by the name printed in the image.
- Extra folders, each with its own trash.
- Alerts to Jeedom, ntfy or another service.
- Experimental `:intel` image for the graphics unit.

## 1.3.0

- Illustrated dashboard, choice of look and tabbed settings.
- Fast display of catalogues with more than 100,000 images.

## 1.2.0

- Log, click selection and space freed.

## 1.1.0 - 2026-12-29

- Dashboard, logo, version number and update check.

## 1.0.0 - 2026-12-29

- First version.
