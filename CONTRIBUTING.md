**English** · [Français](CONTRIBUTING.fr.md)

# Contributing

Ideas, fixes and reports are welcome, in French or English.

**Do not post camera images** that show people, a number plate, an address or your home: issues are public.

## Test a change

```sh
pip install -r requirements.txt pytest httpx
python -m pytest
```

To run the application without Docker, put `yolox_m.onnx` and `yolox_s.onnx` (addresses in the [`Dockerfile`](Dockerfile)) in a folder. Set `TRICAM_IMAGES`, `TRICAM_DATA` and `TRICAM_MODELS`, then run `uvicorn app.main:app --port 8080`.

## Before you send

- The page uses no library and no build step: plain HTML, CSS and JavaScript.
- No resource may come from another site: the security policy would block it.
- The documentation exists in French (`*.fr.md`) and English (`*.md`). Change both.
- Interface texts are written in French in the code, with their translation in `app/static/en.js`. A test reports missing ones.
- Follow the [code of conduct](CODE_OF_CONDUCT.md).
- Your contribution is published under the [project licence](LICENSE).

## Publish a version

On each push to `main`, the "Image Docker" workflow runs the tests, then publishes `ghcr.io/abarthau/tricam:latest` (amd64 and arm64) and `:intel` (amd64).

Increase the number in `app/__init__.py` and complete the [changelog](CHANGELOG.md): this number triggers the update notice in TriCam. Once the images are published, the workflow creates the GitHub release with the notes from both changelogs. It fails if either does not describe the version.

In a fork, the image is published under the fork owner's name. Adapt the `image:` line in the `docker-compose` files.
