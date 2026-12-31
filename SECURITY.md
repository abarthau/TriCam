**English** · [Français](SECURITY.fr.md)

# Security

TriCam is designed for a trusted home network. Do not expose it directly to the internet: use a VPN, or an HTTPS reverse proxy.

## Report a vulnerability

Do not open a public issue. In the repository's **Security** tab, choose **Report a vulnerability**: the report stays private.

Only the latest published version receives fixes.

## What leaves your home

| Destination | When | Content |
|---|---|---|
| GitHub | Twice a day, unless you turn it off | Reads the latest version number. GitHub sees your IP address. |
| Your alert service | When an alert you created is triggered | Camera name, subject, date and time. Never the image. |
| Your ntfy server | When you send an image yourself with **Share** | The chosen image, the camera name, the date and time. On a public server, anyone who knows the topic name can see it. |
| Your network cameras | While someone is watching the **Live** tab or steering a camera, when you click **Test** or **Query with ONVIF**, and all the time for a monitored camera | The user name and password entered for that camera, unencrypted if its address starts with `rtsp://` or `http://` |
| Your Samba server | At each backup, if you turned this copy on, and when you open the backups | The backup file, already encrypted, and the account's user name. The password proves access without being sent as is; it is stored in clear text in the TriCam volume. |

There are no usage statistics, no online account and no resource loaded from another site.

## ANSSI recommendations (self-assessment)

ANSSI is the French national cybersecurity agency. **TriCam has not been audited, certified or qualified by ANSSI.** This table is maintained by the project and also lists the gaps. The [ANSSI grid](docs/ANSSI-GRID.md) covers browser-side protections in detail.

| Topic | Status | What TriCam does |
|---|---|---|
| Mandatory password | Done with the files provided | The stack refuses to start without `TRICAM_PASSWORD`. Started another way without a password, TriCam is open to everyone. |
| Password strength | **Partial** | At least 10 characters for a password chosen in the interface. The one in the stack is not checked: choose a long phrase. |
| Password storage | **Partial** | Only a scrypt fingerprint is stored. The first account's password also appears in clear text in the stack configuration: change it afterwards in your profile. |
| Limiting attempts | Done | Each wrong password waits one second. After ten failures, the account is blocked for five minutes for that address. |
| Multi-factor authentication | **Not available** | To get it, put TriCam behind a proxy or VPN that provides it. |
| Sessions | Done | They close after thirty days without a visit. The cookie is invisible to scripts, and only its fingerprint is stored. Changing your password signs out your other devices. |
| Rights | Done | A *user* account cannot reach the settings, the accounts or permanent deletion. The server checks this on every request. |
| HTTPS | **Up to you** | TriCam serves HTTP. Without an HTTPS proxy, the password travels unencrypted on your network. |
| Requests from another site | Done | Every action requires a header that another site cannot add. |
| Browser protections | Done | Strict security policy, no external resource, display in a frame forbidden. |
| Alert keys and camera passwords | **Partial** | Never sent back to the interface or written to the log, but stored in clear text in the `tricam-data` volume. |
| Remote control | Done | Off by default. Separate random key, limited to the analysis (start, stop, state) and to backups (start, date, state), with no access to their content. Only its fingerprint is stored, and it is removed from the logs. |
| Backups | Done | Encrypted with AES-256-GCM using a key derived from your password (scrypt), and reserved for administrators. A modified or truncated file is refused. For automatic backups, the key is stored in the `tricam-data` volume. |
| Least privilege | Done | The container does not run as administrator. It only sees the folders you give it. |
| Deletion | Done | By default, nothing is deleted without an action. The trash lets you go back until it is emptied. |
| Logging | Done | Analyses, deletions, settings and alerts are in the **Log** tab. |
| Components | Done | Models checked by SHA-256 fingerprint. Dependabot, CodeQL and Trivy watch the dependencies, the code and the image. |

## Protect your installation

1. Choose a long password that you use nowhere else, and give each person an account rather than sharing yours.
2. Do not open TriCam's port on your router.
3. Give `SMB_USER` an account limited to the camera folder.
4. Restrict access to the `tricam-data` volume: it holds thumbnails of your images, your alert keys, your camera passwords, and the users' names and profile photos.
