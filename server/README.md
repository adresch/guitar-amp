# Pocket amp server

One optional Docker container that serves the web app over HTTPS and, if you give it a PostgreSQL
database, keeps one **preset library** shared by all your devices.

Song presets are **not** made here. Every app (Android, iPhone, macOS, Windows and the web app this
server serves) calls Claude itself with the user's own API key, entered on the app's **Songs** page.
The server has no Claude key and never talks to Anthropic.

```
Browser / phone app ──HTTPS──> Claude API (Anthropic), with the user's own key
   │        │
   │        └──HTTPS──> pocket-amp container ──> PostgreSQL (optional)
   ▼ USB / Bluetooth
  Amp
```

Two ways to run it:

- **Web app only** (no `DATABASE_URL`): the web app and its certificate. Each device keeps its own
  library, as the phone and desktop apps do without a server.
- **Web app and library** (with `DATABASE_URL`): presets saved from any device land in the shared library.

Files:

- `app/catalog.py`: the amp's block catalog (`app/assets/firmware_catalog.json`) and the checks done
  on presets saved to the library (known blocks, 1 amp, 1 cab, value ranges).
- `app/db.py`: the `presets` table (created on first start).
- `app/tls.py`: the self-signed certificates.
- `app/main.py`: the API (`/api/...`, docs at `/api/docs`) and the web app.

## The Claude API key (in the apps)

Each user creates their own key at [platform.claude.com](https://platform.claude.com) → API keys (a
Claude Console account, separate from a claude.ai subscription; usage is billed per token to that
account) and enters it in the app: **Songs → settings**. The key is stored on that device only (the
system keychain on phones and computers, the browser's storage in the web app) and is sent only to
Anthropic. With Claude Opus 5.5 a preset costs a few cents, plus $0.01 per web search (at most 4).

In the web app the browser calls the API directly (`anthropic-dangerous-direct-browser-access`), so
scripts on the page could read the key: use it only on devices you trust. Organizations with
zero data retention or HIPAA settings block browser calls; use a phone or desktop app there.

## The database (optional)

Create a database and user for it, for example in your Postgres container:

```sql
CREATE USER pocketamp WITH PASSWORD 'choose-a-password';
CREATE DATABASE pocketamp OWNER pocketamp;
```

## Build the image

The Dockerfile at the repository root builds the Flutter web app and the server in one image:

```sh
docker build -t pocket-amp .
```

Build on the Unraid server itself (from a clone of the repository, in its terminal) or on another
machine and push to a registry. The Unraid server is `linux/amd64`; on an ARM Mac add
`--platform linux/amd64`.

## Run it on Unraid

**Docker → Add container**, *Advanced view*:

| Field | Value |
|---|---|
| Repository | `pocket-amp` (or your registry path) |
| Network type | `bridge` |
| Port | container `8443` → host `8443` |
| Path | container `/certs` → host `/mnt/user/appdata/pocket-amp/certs` |
| Variable `TLS_HOSTS` | every address you'll open the app at, comma-separated: `192.168.1.20,tower.local` |
| Variable `DATABASE_URL` | optional: `postgresql://pocketamp:PASSWORD@UNRAID-IP:5432/pocketamp` |

Or use [`docker-compose.yml`](docker-compose.yml) with the Compose Manager plugin.

The container runs as `99:100` (nobody:users), so the appdata folder needs no special rights. If
Postgres runs in another container on a custom Docker network, put this container on the same
network and use the Postgres container's name as the host in `DATABASE_URL`.

Then open **`https://UNRAID-IP:8443`**.

### The self-signed certificate

The web app talks to the amp over Web Serial (USB) and Web Bluetooth, which browsers allow only on
HTTPS pages. The server always serves HTTPS. On first start it creates a small certificate
authority and a server certificate in `/certs`:

- The first time, the browser warns that the connection isn't private. You can click *Advanced →
  Proceed*, but it's better to trust the certificate once per device so the warning goes away for good:
  download **`https://UNRAID-IP:8443/ca.pem`** and install it as a trusted root certificate.
  - **Windows:** rename it to `pocket-amp-ca.crt`, double-click, *Install Certificate* → *Local
    Machine* → *Place all certificates in the following store* → *Trusted Root Certification
    Authorities*. Restart the browser.
  - **macOS:** double-click it, then in Keychain Access open the *Pocket amp local CA* certificate and
    set *When using this certificate* to *Always Trust*.
  - **Android:** *Settings → Security → More security settings → Encryption & credentials → Install a
    certificate → CA certificate*. Chrome then trusts it.
  - **iPhone/iPad:** open the link in Safari, install the profile in *Settings*, then turn it on in
    *Settings → General → About → Certificate Trust Settings*.
- If you open the app at an address that isn't in `TLS_HOSTS`, the certificate won't match it: add the
  address and restart the container. The server certificate is re-issued; the CA stays the same, so
  devices that trust it keep working.
- Keep `/certs` private: whoever has `ca.key` can make certificates your devices trust. Delete the
  folder to start over with a new CA.
- To use your own certificate (from a reverse proxy, Let's Encrypt, …) set `TLS_CERT` and `TLS_KEY`
  to its files inside the container.

### Phone and desktop apps

The native apps don't need the server. To share its library, open **Songs → settings** and enter
`https://UNRAID-IP:8443` under *Library server* (and the API token if you set one). The apps accept
the server's self-signed certificate for that address only. The web app served here uses the server's
library automatically. If the server has no database, presets stay on each device.

## Settings

| Variable | Default | |
|---|---|---|
| `DATABASE_URL` | — | Optional. Turns on the shared library. |
| `TLS_HOSTS` | — | Extra names/IPs for the server certificate. |
| `API_TOKEN` | — | If set, the API needs `Authorization: Bearer <token>`; enter it in the app's server settings. Without it, anyone on your network can read and change the library. |
| `CORS_ORIGINS` | — | Only for running the web app from another address (e.g. `flutter run -d chrome`). |
| `PORT` | `8443` | |
| `TLS_CERT`, `TLS_KEY` | — | Your own certificate instead of the self-signed one. |

## Develop

```sh
cd server
python -m venv .venv && .venv/bin/pip install -r requirements.txt pytest httpx
.venv/bin/python -m pytest tests                 # no database needed
CERT_DIR=certs .venv/bin/python -m app          # serves ../app/build/web; add DATABASE_URL=... for the library
```
