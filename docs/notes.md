# Notes and plans

Ideas agreed on but not started yet.

## Web app, online and offline (like the Betaflight configurator)

**Goal:** one link opens the app in Chrome or Edge. Users connect to the amp over USB (Web Serial) or Bluetooth (Web Bluetooth) with nothing to install. Chrome's "Install app" gives it its own icon and window, and it works offline. Publishing a new version updates everyone the next time they're online.

**Where it stands:** `flutter build web` already builds the app, Web Bluetooth comes with `flutter_blue_plus`, "Connect over USB" exists (`app/lib/transport/usb_transport_web.dart`), and `app/web/manifest.json` makes the app installable. Missing: offline support and hosting.

**Plan:**
1. **Offline support:** Flutter no longer makes web apps work offline by default. Add a small service worker that caches the built files on the first visit, serves them offline, and checks for a new version when online.
2. **Hosting:** any static HTTPS host. Browsers only allow USB and Bluetooth on HTTPS pages (or localhost).
   - GitHub Pages: simplest, but needs a paid plan if the repo is private.
   - Cloudflare Pages or Netlify: free for private repos.
3. **Automatic publishing:** a GitHub Actions workflow that runs `flutter build web` (with the right `--base-href` for the host) and deploys on every push to `main`.
4. **Check before going public:** test offline mode and installing locally, then try the real port picker in Chrome (not yet tested). Enabling hosting and the first deploy are a deliberate decision, not automatic.

**Limits:**
- **Browsers:** Chrome, Edge and Opera on Windows, macOS, Linux and ChromeOS. Firefox and Safari support neither Web Serial nor Web Bluetooth, so iPhone users still need the native app.
- **Android:** Chrome has Web Bluetooth, but USB to the amp from an Android browser isn't reliable.
- **First connection:** each browser asks the user to pick the port or device once.

**Later:** flash the Daisy firmware from the web page through its DFU bootloader (WebUSB), as Betaflight does, so users can update the amp with no tools installed.
