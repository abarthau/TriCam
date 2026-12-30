[English](ANSSI-GRID.md) · **Français** · [Sécurité](https://github.com/abarthau/TriCam/blob/main/SECURITY.fr.md)

# Grille ANSSI

L'ANSSI publie un guide pour les développeurs web : [*Recommandations pour la mise en œuvre d'un site web : maîtriser les standards de sécurité côté navigateur*](https://cyber.gouv.fr/uploads/2013/05/anssi-guide-recommandations_mise_en_oeuvre_site_web_maitriser_standards_securite_cote_navigateur-v2.0.pdf) (version 2.0, avril 2021). Il compte 63 recommandations, numérotées R1 à R63.

**Cette grille est tenue par le projet. Ce n'est ni une certification ni un audit** par l'ANSSI ou par un organisme indépendant. Les résumés et leur interprétation sont ceux du projet ; le guide fait foi.

« Testée » signifie que [`tests/test_security.py`](https://github.com/abarthau/TriCam/blob/main/tests/test_security.py) vérifie tout ou partie de ce point à chaque envoi sur GitHub.

| N° | Recommandation, en résumé | Pour TriCam | Testée |
|---|---|---|---|
| R1 à R3 | HTTPS, HSTS, certificats | **À votre charge** : TriCam sert du HTTP. Placez-le derrière un proxy HTTPS, qui ajoutera aussi l'en-tête HSTS |  |
| R4 | Construire la page par le DOM | **Partielle** : les textes sont insérés comme du texte. Une seule fonction insère du HTML, pour des dessins fixes et des nombres calculés | Oui |
| R5 | Séparer données, structure, style et code | **Appliquée** : le HTML ne contient ni code ni style | Oui |
| R6 | Annoncer le type de chaque ressource | **Appliquée** : type annoncé et `X-Content-Type-Options: nosniff` | Oui |
| R7, R8 | Contrôler les données venues d'ailleurs | **Appliquée** : le serveur valide chaque requête, et les noms de fichiers sont affichés comme du texte |  |
| R9, R10 | Interdire l'évaluation de code | **Appliquée** | Oui |
| R11, R12 | Intégrité des scripts et des styles | Sans objet : aucune ressource ne vient d'un autre site | Oui |
| R13 à R16 | Politique de sécurité (CSP) stricte, dans un en-tête | **Appliquée** : `default-src 'none'`, puis seulement les fichiers de TriCam, sans mot-clé « unsafe » | Oui |
| R17, R18 | Empêcher l'affichage dans un cadre | **Appliquée** : `frame-ancestors 'none'` et `X-Frame-Options: DENY` | Oui |
| R19 | Rapports de violation | **Non appliquée** : aucun rapport n'est collecté |  |
| R20 | Limiter les requêtes silencieuses | **Appliquée** : la page ne contacte que TriCam | Oui |
| R21, R22 | Provenance (Referer) | **Appliquée** : jamais envoyée | Oui |
| R23, R24 | Pas de données sensibles dans le stockage du navigateur | **Appliquée** : seule l'apparence choisie y est gardée | Oui |
| R25 | Interdire Web SQL | **Appliquée** | Oui |
| R26 à R33 | Cookies | **Appliquée** : un seul cookie, celui de la session, avec `HttpOnly` et `SameSite=Lax`. `Secure` est ajouté quand TriCam est servi en HTTPS | Oui |
| R34 à R44 | Appels réseau, CORS, requêtes forgées | **Appliquée** : aucun autre site n'est autorisé, et toute action exige l'en-tête `X-TriCam` | Oui |
| R45 | Liens externes | **Appliquée** : `rel="noopener noreferrer"` | Oui |
| R46 | Isoler la page des autres fenêtres (COOP) | **Appliquée**. Les navigateurs ignorent cet en-tête sans HTTPS |  |
| R47 | Mode strict | **Appliquée** dans tous les scripts | Oui |
| R48 à R56 | Travailleurs, cadres, messages entre fenêtres | Sans objet : aucun n'est utilisé |  |
| R57, R58 | `document.domain`, JSON-P | **Appliquée** : absents |  |
| R59, R60 | Profils de déploiement | Sans objet : la même image pour tous |  |
| R61 à R63 | Composants tiers limités, à jour, non modifiés | **Appliquée** : aucun composant tiers dans la page. Dependabot surveille ceux du serveur |  |
