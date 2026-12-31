<p align="center"><img src="docs/logo.svg" alt="TriCam logo" width="112" height="112"></p>

<h1 align="center">TriCam</h1>

<p align="center">
  <b>Sorts the photos and videos from your security cameras, at home.</b><br>
  <b>English</b> · <a href="README.fr.md">Français</a> · <a href="docs/INSTALL.md">Installation</a> · <a href="docs/GUIDE.md">Guide</a> · <a href="SECURITY.md">Security</a> · <a href="CHANGELOG.md">Changelog</a>
</p>

<p align="center">
  <a href="LICENSE"><img alt="GPL-3.0 licence" src="https://img.shields.io/badge/licence-GPL--3.0-1f6f5c"></a>
  <a href="https://github.com/abarthau/TriCam/actions/workflows/docker.yml"><img alt="Tests and Docker image" src="https://github.com/abarthau/TriCam/actions/workflows/docker.yml/badge.svg"></a>
  <a href="https://github.com/abarthau/TriCam/pkgs/container/tricam"><img alt="Docker amd64 and arm64" src="https://img.shields.io/badge/docker-amd64%20%7C%20arm64-2496ed"></a>
  <a href="https://paypal.me/ThankYouCaVino"><img alt="Donate" src="https://img.shields.io/badge/donate-PayPal-ffc24b"></a>
</p>

> **Like me, do you have cheap cameras that spam you as soon as it rains or the wind picks up?** And are their images starting to take up a lot of space on your FTP server, your NAS or elsewhere? TriCam is here to help.

Rain and wind are not the only culprits: leaves, insects and reflections also set cameras off. **TriCam** looks for a person, a vehicle or an animal in every file they upload over FTP, and sets aside those that show nothing.

**Your images stay at home.** The analysis runs on your own machine, with no graphics card and no online account.

**In English and French.** The interface follows your browser's language, and a button at the top switches it.

![Moving false positives to the trash](docs/images/en/trier.gif)

## What it does

- **Sort**: each photo or video is filed as a false positive, to review, or to keep.
- **Filter** by camera, folder and subject: person, animal, vehicle or nothing.
- **Learn from your corrections**: TriCam adjusts its thresholds for each camera and recognises mistakes that repeat in the same place.
- **Group** similar images, to sort a whole series at once.
- **Ignore zones**: outline a tree or a flag and its detections no longer count. TriCam suggests zones itself.
- **Go through the days**: every list is separated by date. Fold a day, or select it in one click.
- **Zoom, edit and share**: crop, enhance a night image in one click, save a copy or send it to your phone. The original never changes.
- **Watch live** your network cameras (RTSP, HTTP), as a grid or full screen, and steer them (ONVIF, D-Link).
- **Detect live** and notify Jeedom within seconds, for the cameras you choose.
- **Keep what matters**: favourites and an archive for the images you want to find again.
- **Clean up safely**: discarded files go to a trash folder and can be restored. By default, nothing is moved or deleted unless you ask.
- **Read videos**, including the `.264` and `.265` formats specific to some cameras.
- **Work fast**: near-identical photos from a burst are processed together, and the analysis can be limited to certain hours.
- **Notify** Jeedom, ntfy or another service when a person, an animal or a vehicle is detected.
- **Control from Jeedom**: start or stop analysis in a scenario.
- **Back up** the settings and sorting in an encrypted file, by hand, automatically or from Jeedom, with a copy on a Samba server if you wish.
- **Share access**: one account per person, with a profile photo, and settings reserved for administrators.
- **On Android**: an [app](android/README.md) for live view and sorting.
- **Follow**: timeline of files analysed or waiting, a dashboard you can arrange, space freed, busy hours, statistics per camera and an event log.

![Dashboard](docs/images/en/accueil.png)

### In pictures

**Select** with a click, or a range by dragging the mouse, then enlarge:

![Selecting photos and using the viewer](docs/images/en/selection.gif)

**Filter** the images where nothing is detected and discard them at once:

![Filter by subject](docs/images/en/filtre.gif)

**Play a video** without leaving the page:

![Playing a video](docs/images/en/videos.gif)

**Edit** a copy: crop, light, contrast, colours:

![Editing an image](docs/images/en/retouche.png)

**Choose a look**, light or dark:

![Choosing a skin](docs/images/en/skins.gif)

<p align="center">
  <img src="docs/images/en/mobile-tableau-de-bord.png" alt="Dashboard on a phone" width="240">
  <img src="docs/images/en/mobile-a-conserver.png" alt="Photos to keep on a phone" width="240">
</p>

*The scenes are drawn and the results are made up: these images show the interface, not the accuracy of the detection.*

## Installation

You need Docker on a NAS, a mini PC or a server (amd64 or arm64).

| Your images are… | File to paste into Portainer |
|---|---|
| in a folder on the Docker machine | [`docker-compose.yml`](docker-compose.yml) |
| on a network share (router, NAS…) | [`docker-compose.smb.yml`](docker-compose.smb.yml) |

### Quick start

Are the images in a folder on the Docker machine? Get the file:

```sh
mkdir tricam && cd tricam
curl -O https://raw.githubusercontent.com/abarthau/TriCam/main/docker-compose.yml
```

Next to it, create a `.env` file with your folder, a password, and the account allowed to read and move these files:

```ini
IMAGES_PATH=/volume1/cameras
TRICAM_PASSWORD=choose-a-password
PUID=1000
PGID=1000
```

Run `docker compose up -d`, then open `http://<machine>:8080` and sign in as `admin`. Click **Analyse now**: nothing is moved unless you ask.

Step-by-step instructions, variables and troubleshooting are in the [installation guide](docs/INSTALL.md). <a id="mettre-à-jour"></a>To [update](docs/INSTALL.md#update), just pull the image again.

## Limits

- Detection is not infallible: a blurred, distant or partly hidden person can be missed. Look through the first results before turning on automatic trashing.
- TriCam sorts files that are already recorded. It shows and monitors cameras live, but does not record video: it is neither an alarm system nor a recorder.

## Privacy and security

TriCam contacts the outside world only to look for an update on GitHub, which can be turned off, and to send the alerts you set up. On your network, it reads the cameras you add to the Live tab. An alert contains the camera name, the subject and the time, never the image. An image only leaves TriCam when you share it yourself, for example to your phone through ntfy.

The interface is protected by accounts and passwords but uses HTTP: do not expose it directly to the internet. Its browser protections are compared with the recommendations of ANSSI, the French cybersecurity agency, in a [grid](docs/ANSSI-GRID.md) that also lists the gaps. This is a self-assessment, not a certification. See [Security](SECURITY.md).

If your cameras film anything beyond your own property, check the rules that apply in your country.

## Contribute, support

[Report a problem or suggest an idea](https://github.com/abarthau/TriCam/issues/new/choose) · [Contribute](CONTRIBUTING.md) · [Report a vulnerability](SECURITY.md#report-a-vulnerability)

TriCam is free. A donation is welcome, never required: [paypal.me/ThankYouCaVino](https://paypal.me/ThankYouCaVino).

## Licences

Copyright © 2026 the TriCam contributors.

TriCam is free software, distributed under the [GNU General Public License, version 3](LICENSE) (GPL-3.0), without any warranty. If you distribute a modified version, you must provide its source code under the same licence. Versions 1.5.0 and earlier were published under the MIT licence.

[YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) models under Apache 2.0. Video reading with PyAV (BSD) and FFmpeg.
