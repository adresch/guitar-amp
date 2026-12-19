# Pocket amp server

One Docker container that serves the web app over HTTPS and adds **song presets**: type a song, and
Claude works out the guitar tone (researching the gear on the web if needed), builds a preset from the
amp's blocks, and saves it in a library in PostgreSQL. From the app's **Songs** page you load library
presets into any of the amp's 64 slots, and save the amp's current sound to the library.

```
Browser / phone app ──HTTPS──> pocket-amp container ──> Claude API (Anthropic)
        │ USB / Bluetooth          │
        ▼                          └──> PostgreSQL (your existing server)
       Amp
```

- `app/catalog.py`: the amp's block catalog (`app/assets/firmware_catalog.json`) and the chain checks
  (1 amp, 1 cab, CPU ≤ 900, value ranges).
- `app/generator.py`: the Claude call. Claude ends by calling a strict `submit_preset` tool; if the
  chain breaks a limit, the server sends the problems back and Claude fixes them.
- `app/db.py`: the `presets` table (created on first start).
- `app/tls.py`: the self-signed certificates.
- `app/main.py`: the API (`/api/...`, docs at `/api/docs`) and the web app.

## What you need

- **An Anthropic API key** from [platform.claude.com](https://platform.claude.com) (a Claude Console
  account, separate from a claude.ai subscription; usage is billed per token). Max, Ultra and Team plans
  include monthly API credits you can claim on claude.ai. With the default model a preset costs a few
  cents, plus $0.01 per web search (at most 4 per preset).
- **A PostgreSQL database.** Create a database and user for it, for example in your Postgres container:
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
| Variable `ANTHROPIC_API_KEY` | your key (mark it as a *mask* variable) |
| Variable `DATABASE_URL` | `postgresql://pocketamp:PASSWORD@UNRAID-IP:5432/pocketamp` |
| Variable `TLS_HOSTS` | every address you'll open the app at, comma-separated: `192.168.1.20,tower.local` |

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

The native apps aren't served by the server: on the **Songs** page tap the server icon and enter
`https://UNRAID-IP:8443` (and the API token if you set one). The apps accept the server's
self-signed certificate for that address only.

## Settings

| Variable | Default | |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | Required for generating presets. The library works without it. |
| `DATABASE_URL` | — | Required. |
| `TLS_HOSTS` | — | Extra names/IPs for the server certificate. |
| `CLAUDE_MODEL` | `claude-opus-5-5` | For example `claude-sonnet-5-5` (cheaper) or `claude-haiku-5-5` (cheapest). |
| `CLAUDE_EFFORT` | `medium` | `low`, `medium`, `high`: how hard Claude thinks; higher costs more. |
| `WEB_SEARCH` | `true` | Let Claude look up the song's gear. `false` answers from its own knowledge. |
| `WEB_SEARCH_MAX_USES` | `4` | Searches per preset. |
| `CLAUDE_FALLBACKS` | `true` | If the model declines a request, the API retries it on another model. |
| `API_TOKEN` | — | If set, the API needs `Authorization: Bearer <token>`; enter it in the app's server settings. Anyone on your network can otherwise generate presets on your API key. |
| `CORS_ORIGINS` | — | Only for running the web app from another address (e.g. `flutter run -d chrome`). |
| `PORT` | `8443` | |
| `TLS_CERT`, `TLS_KEY` | — | Your own certificate instead of the self-signed one. |

## Develop

```sh
cd server
python -m venv .venv && .venv/bin/pip install -r requirements.txt pytest httpx
.venv/bin/python -m pytest tests                 # no API key or database needed
DATABASE_URL=postgresql://... CERT_DIR=certs .venv/bin/python -m app   # serves ../app/build/web too
```
