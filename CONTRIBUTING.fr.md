[English](CONTRIBUTING.md) · **Français**

# Contribuer

Les idées, corrections et signalements sont bienvenus, en français ou en anglais.

**N'envoyez pas d'image de vos caméras** qui montre des personnes, une plaque, une adresse ou votre domicile : les tickets sont publics.

## Tester une modification

```sh
pip install -r requirements.txt pytest httpx
python -m pytest
```

Pour lancer l'application hors Docker, placez `yolox_m.onnx` et `yolox_s.onnx` (adresses dans le [`Dockerfile`](Dockerfile)) dans un dossier. Définissez `TRICAM_IMAGES`, `TRICAM_DATA` et `TRICAM_MODELS`, puis lancez `uvicorn app.main:app --port 8080`.

## Avant d'envoyer

- La page n'utilise aucune bibliothèque ni étape de compilation : du HTML, du CSS et du JavaScript simples.
- Aucune ressource ne doit venir d'un autre site : la politique de sécurité la bloquerait.
- La documentation existe en français (`*.fr.md`) et en anglais (`*.md`). Modifiez les deux.
- Les textes de l'interface s'écrivent en français dans le code, avec leur traduction dans `app/static/en.js`. Un test signale les oublis.
- Respectez le [code de conduite](CODE_OF_CONDUCT.fr.md).
- Votre contribution est publiée sous la [licence du projet](LICENSE).

## Publier une version

À chaque envoi sur `main`, le workflow « Image Docker » lance les tests, puis publie `ghcr.io/abarthau/tricam:latest` (amd64 et arm64) et `:intel` (amd64).

Augmentez le numéro dans `app/__init__.py` et complétez le [journal des versions](CHANGELOG.fr.md) : ce numéro déclenche l'annonce de mise à jour dans TriCam. Une fois les images publiées, le workflow crée la version GitHub avec les notes des deux journaux. Il échoue si l'un d'eux ne décrit pas la version.

Dans une copie (*fork*), l'image est publiée sous le nom du propriétaire de la copie. Adaptez la ligne `image:` des fichiers `docker-compose`.
