**English** · [Français](GRILLE-ANSSI.md) · [Security](https://github.com/abarthau/TriCam/blob/main/SECURITY.md)

# ANSSI grid

ANSSI, the French national cybersecurity agency, publishes a guide for web developers: [*Recommandations pour la mise en œuvre d'un site web : maîtriser les standards de sécurité côté navigateur*](https://cyber.gouv.fr/uploads/2013/05/anssi-guide-recommandations_mise_en_oeuvre_site_web_maitriser_standards_securite_cote_navigateur-v2.0.pdf) (version 2.0, April 2021, in French). It has 63 recommendations, numbered R1 to R63.

**This grid is maintained by the project. It is neither a certification nor an audit** by ANSSI or by an independent body. The summaries and their interpretation are the project's own; the guide prevails.

"Tested" means that [`tests/test_security.py`](https://github.com/abarthau/TriCam/blob/main/tests/test_security.py) checks all or part of the point on every push to GitHub.

| No. | Recommendation, in short | For TriCam | Tested |
|---|---|---|---|
| R1 to R3 | HTTPS, HSTS, certificates | **Up to you**: TriCam serves HTTP. Put it behind an HTTPS proxy, which will also add the HSTS header |  |
| R4 | Build the page through the DOM | **Partial**: texts are inserted as text. A single function inserts HTML, for fixed drawings and computed numbers | Yes |
| R5 | Separate data, structure, style and code | **Applied**: the HTML contains no code and no style | Yes |
| R6 | Declare the type of each resource | **Applied**: declared type and `X-Content-Type-Options: nosniff` | Yes |
| R7, R8 | Check data from elsewhere | **Applied**: the server validates each request, and file names are shown as text |  |
| R9, R10 | Forbid code evaluation | **Applied** | Yes |
| R11, R12 | Integrity of scripts and styles | Not applicable: no resource comes from another site | Yes |
| R13 to R16 | Strict security policy (CSP), in a header | **Applied**: `default-src 'none'`, then only TriCam's own files, with no "unsafe" keyword | Yes |
| R17, R18 | Prevent display in a frame | **Applied**: `frame-ancestors 'none'` and `X-Frame-Options: DENY` | Yes |
| R19 | Violation reports | **Not applied**: no report is collected |  |
| R20 | Limit silent requests | **Applied**: the page only contacts TriCam | Yes |
| R21, R22 | Referrer | **Applied**: never sent | Yes |
| R23, R24 | No sensitive data in browser storage | **Applied**: only the chosen look is kept there | Yes |
| R25 | Forbid Web SQL | **Applied** | Yes |
| R26 to R33 | Cookies | **Applied**: a single cookie, for the session, with `HttpOnly` and `SameSite=Lax`. `Secure` is added when TriCam is served over HTTPS | Yes |
| R34 to R44 | Network calls, CORS, forged requests | **Applied**: no other site is allowed, and every action requires the `X-TriCam` header | Yes |
| R45 | External links | **Applied**: `rel="noopener noreferrer"` | Yes |
| R46 | Isolate the page from other windows (COOP) | **Applied**. Browsers ignore this header without HTTPS |  |
| R47 | Strict mode | **Applied** in every script | Yes |
| R48 to R56 | Workers, frames, messages between windows | Not applicable: none is used |  |
| R57, R58 | `document.domain`, JSON-P | **Applied**: absent |  |
| R59, R60 | Deployment profiles | Not applicable: same image for everyone |  |
| R61 to R63 | Few, up-to-date, unmodified third-party components | **Applied**: no third-party component in the page. Dependabot watches those of the server |  |
