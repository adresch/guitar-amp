# Pocket amp server: the web app + the song-preset API (Claude) over self-signed HTTPS.
#
#   docker build -t pocket-amp .
#   docker run -p 8443:8443 -v ./certs:/certs \
#     -e ANTHROPIC_API_KEY=... -e DATABASE_URL=postgresql://... -e TLS_HOSTS=192.168.1.20 pocket-amp
#
# See server/README.md for the Unraid setup.

# ---- 1. Flutter web build ---------------------------------------------------------------------
ARG FLUTTER_IMAGE=ghcr.io/cirruslabs/flutter:stable
FROM ${FLUTTER_IMAGE} AS web
WORKDIR /src/app
COPY app/pubspec.yaml app/pubspec.lock ./
RUN flutter pub get
COPY app/ ./
RUN flutter build web --release

# ---- 2. Python server -------------------------------------------------------------------------
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    WEB_DIR=/srv/web CERT_DIR=/certs CATALOG_PATH=/srv/firmware_catalog.json PORT=8443
WORKDIR /srv
COPY server/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY server/app ./app
COPY app/assets/firmware_catalog.json ./firmware_catalog.json
COPY --from=web /src/app/build/web ./web
RUN useradd --uid 99 --gid 100 --no-create-home --shell /usr/sbin/nologin amp 2>/dev/null || true \
 && mkdir -p /certs && chown 99:100 /certs
# Unraid's usual nobody:users; override with --user if your appdata share needs another owner.
USER 99:100
VOLUME ["/certs"]
EXPOSE 8443
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import ssl,urllib.request,os; urllib.request.urlopen('https://127.0.0.1:'+os.environ.get('PORT','8443')+'/api/health', context=ssl._create_unverified_context(), timeout=4)"
CMD ["python", "-m", "app"]
