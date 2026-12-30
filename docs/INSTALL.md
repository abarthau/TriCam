**English** · [Français](INSTALL.fr.md) · [Project home](https://github.com/abarthau/TriCam)

# Install TriCam

## With Portainer

1. Open *Stacks*, then *Add stack*. Give it a name, for example `tricam`.
2. Choose *Web editor* and paste one of these files:
   - [`docker-compose.yml`](https://github.com/abarthau/TriCam/blob/main/docker-compose.yml) if the images are in a folder on the Docker machine;
   - [`docker-compose.smb.yml`](https://github.com/abarthau/TriCam/blob/main/docker-compose.smb.yml) if they are on a network share.
3. Under *Environment variables*, add the required variables from the table below.
4. Click *Deploy the stack*, then open `http://<machine>:8080`.
5. Sign in with `admin` and your password, then click **Analyse now**.

The first analysis of a large folder can take hours. You can browse the results in the meantime.

## Without Portainer

Put the chosen file in a folder, with a `.env` file that holds the variables, then run:

```sh
docker compose up -d
```

## Variables

| Variable | Purpose | Default |
|---|---|---|
| `TRICAM_PASSWORD` | Password of the first account | required |
| `TRICAM_USER` | User name of the first account | `admin` |
| `PORT` | Port of the interface, to change if 8080 is taken | `8080` |
| `PUID`, `PGID` | Account used to read and move files | `1000` |
| `TRICAM_THREADS` | Cores used by the analysis (`0`: all), can also be changed in the settings | `2` |
| `TZ` | Time zone | `Europe/Paris` |

For a local folder:

| Variable | Purpose | Default |
|---|---|---|
| `IMAGES_PATH` | Image folder, for example `/volume1/cameras` | required |

For a network share:

| Variable | Purpose | Default |
|---|---|---|
| `SMB_HOST` | IP address of the server | required |
| `SMB_PATH` | Share and folder, for example `Freebox/Enregistrements/FTP` | required |
| `SMB_USER`, `SMB_PASSWORD` | Account for the share. The password must not contain a comma. | `guest`, empty |
| `SMB_VERSION` | Protocol version | `3.0` |

## Add folders

A container only sees the folders it is given. Mount each folder under `/sources` in the stack:

```yaml
    volumes:
      - /volume1/cameras:/sources/cameras
```

Update the stack, then add the folder in *Settings > Folders*.

![Settings, folders tab](images/en/reglages-repertoires.png)

## Update

TriCam shows its version and tells you when a newer one is published.

In Portainer, open the stack, then *Editor* and *Update the stack*, with the option to pull the image again. Without Portainer: `docker compose pull`, then `docker compose up -d`.

Your settings and catalogue are kept in the `tricam-data` volume.

To stay on a given version, replace `latest` with its number in the `image:` line.

## Intel acceleration (experimental)

The graphics unit in many Intel processors can speed up the analysis. In the stack:

1. use the image `ghcr.io/abarthau/tricam:intel` (amd64 only);
2. remove the `#` from the `devices` and `group_add` lines;
3. set `RENDER_GID` to the number printed by `stat -c %g /dev/dri/renderD128` on the Docker machine.

TriCam first tries the graphics unit separately. It goes back to the processor if the driver fails or is slower. *Settings > Analysis* shows the engine in use and its speed.

## Access from outside

The interface uses HTTP. Do not open its port on your router. Use a VPN, or an HTTPS reverse proxy.

## Troubleshooting

| Problem | What to try |
|---|---|
| The SMB share does not mount | `SMB_VERSION=2.1`, then `2.0`. Delete the stack's `images` volume before each try, because Docker keeps its old options. The files on the share are not erased. |
| The port is already in use | Change `PORT`, for example to `8095`. |
| Files cannot be moved to the trash | Set `PUID` and `PGID` to an account that can write to the folder. |
| No image shows up | Check `IMAGES_PATH` or `SMB_PATH`, then look at the **Log** tab. |
| A `.265` video does not play | The browser does not support H.265. Try another one; the analysis itself works. |
| The password is refused | An administrator can set a new one in *Users*. Otherwise, give `TRICAM_PASSWORD` a **different** value in the stack and update it: the `TRICAM_USER` account takes this password and becomes an administrator again. |
