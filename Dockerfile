# syntax=docker/dockerfile:1
# Variante « intel » : --build-arg BASE=python:3.13-slim-bookworm --build-arg INTEL=1
# Le pilote de Debian 12 gère aussi les anciens processeurs (Celeron et Pentium des NAS).
ARG BASE=python:3.13-slim
FROM ${BASE}
ARG INTEL=
LABEL org.opencontainers.image.licenses=GPL-3.0
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MALLOC_ARENA_MAX=2
COPY requirements.txt .
# pip ne sert plus une fois l'image construite : le retirer évite ses propres failles.
RUN pip install --no-cache-dir -r requirements.txt \
    && if [ -n "$INTEL" ]; then \
      apt-get update && apt-get install -y --no-install-recommends intel-opencl-icd \
      && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir "openvino>=2025.2,<2027"; \
    fi \
    && pip uninstall -y --root-user-action=ignore pip && rm -rf /usr/local/lib/python3.*/ensurepip
ADD --chmod=644 --checksum=sha256:21ff6cfdeb53b013bac2249599e55f00bff3cfdfdab37ed7a4620818c1d15b3f \
  https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_m.onnx /models/yolox_m.onnx
ADD --chmod=644 --checksum=sha256:c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063 \
  https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx /models/yolox_s.onnx
COPY LICENSE ./
COPY app ./app
# /data doit rester accessible en écriture quel que soit l'utilisateur choisi dans la stack.
RUN chmod 755 /models && mkdir -p /data /images /sources && chmod 777 /data
USER 1000:1000
VOLUME /data
EXPOSE 8080
# Vérification la plus légère possible : sur un NAS chargé, lancer Python et lire ses modules prend parfois plus de dix secondes.
HEALTHCHECK --interval=60s --timeout=45s --start-period=120s --retries=5 CMD ["python", "-I", "-S", "-c", "import _socket as s; c = s.socket(); c.settimeout(20); c.connect(('127.0.0.1', 8080)); c.sendall(b'GET /health HTTP/1.0\\r\\n\\r\\n'); raise SystemExit(b' 200 ' not in c.recv(64))"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--timeout-graceful-shutdown", "3"]
