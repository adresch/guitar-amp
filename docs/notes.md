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

## Next revision: flash the ESP32 through the Daisy (UART0 pass-through)

**Problem on Proto 1:** the ESP32's ROM bootloader only listens on UART0 (TX0 = IO1, RX0 = IO3), and that goes to the J4 header only. The Daisy is wired to UART2 (IO16/IO17), which only the running ESP32 firmware uses. So the Daisy can update a working ESP32 (`amp_usb.py esp-flash`, through the firmware's own update code), but a blank or broken ESP32 still needs a USB-serial adapter on J4.

**Change for the next carrier:** also wire the ESP32's UART0 to the Daisy, on two free pins with a hardware UART (for example D0–D6, which are unused on Proto 1; pick a pair that maps to a USART/UART on the H750, or on the H723 for the brain module).
- The Daisy already drives `ESP_EN` (open-drain reset) and `ESP_IO0` (boot strap), so it can put the ESP32 into download mode itself.
- Daisy firmware: a "bridge" mode that turns its USB serial port into a plain serial link to UART0 (baud rate set by the computer), so `esptool` / `idf.py flash` work through the Daisy's USB like through any USB-serial adapter.
- Keep J4 (or test pads) as a fallback, with 1 kΩ series resistors on the Daisy's TX0/RX0 lines so an adapter on J4 can override them without fighting the Daisy.
- Result: first flashes, recovery of a broken ESP32 and updates all go through the one USB cable, with no adapter and no buttons.

## Battery for the next revision: two 18650 cells in parallel (1S2P)

**Decision:** two cells in parallel, not in series. The energy is the same either way (about 22–25 Wh with 3.4–3.5 Ah cells), but parallel is simpler, cheaper and safer:

- **Charging:** USB-C 5 V charges a single 4.2 V cell directly with one common charger chip. A series pack (8.4 V) needs a boost charger or USB-PD at 9 V or more.
- **No balancing:** parallel cells stay equal by themselves. Series cells drift apart and need balancing plus per-cell protection.
- **Simpler protection and fuel gauge:** one cell voltage describes the whole pack.
- **Efficiency is a wash:** at about 1.2 W, a buck-boost from 1S and a buck from 2S are both around 90 %.
- **What series would have given:** a 6–8.4 V source for a high-headroom analog rail (guitar buffer, line out). If that's needed, add a small, well-filtered charge pump or boost for the analog rail instead.

**Power tree (with the Daisy Seed):**

```
USB-C 5 V ─► 1-cell charger with power path (e.g. BQ24074, ISET for ~1.5 A charge) ─► VSYS
VSYS (3.0–4.2 V) ─┬─► buck-boost ─► +3V3 (ESP32, headphone amp, pull-ups)
                  └─► boost ─► +5 V ─► Daisy VIN (its own regulator makes the Daisy's 3.3 V)
1S2P pack ─► protection IC (DW01A + dual FET, or BQ2970) ─► reverse-polarity FET ─► charger BAT
```

- **The 5 V boost is needed with the Daisy Seed.** Its VIN wants at least 4 V, and the cell spends most of its discharge between 3.5 and 3.9 V. The Daisy then drops that 5 V back to 3.3 V in a linear regulator, which wastes about a third of the Daisy's share of the power.
- **Without the Daisy module** (STM32H750 and codec placed directly on the board), there is no 5 V rail at all: one buck-boost to 3.3 V feeds everything, and analog parts get a filtered branch of it or a small LDO. Expect roughly 30 % more runtime.
- **Charge current:** about 1.5 A (the BQ24074's maximum) charges 7 Ah in about 5 h, from a USB-C source that advertises 1.5 A or 3 A. From a plain 500 mA port it takes far longer.

**Cells:** high-capacity, low-drain types, for example Samsung 35E, LG MJ1 or Panasonic NCR18650GA (about 3.4–3.5 Ah each). Both cells must be the same model and batch, at the same charge level when they are joined. Spot-weld them with nickel strip (holders are fine for prototypes). The pack is about 37 × 65 × 18 mm and 95 g.

**Expected runtime:** about 18–23 h with Bluetooth music streaming and more with Bluetooth idle, using the Rev A estimate of 1.1–1.3 W. **Measure the real draw first** with a USB power meter on Proto 1 (multiply by about 1.1 for converter losses) before sizing the enclosure around it.

### Option: LDO from the cell instead of a buck-boost

The 3.3 V rail can come from the cell through an LDO instead of a buck-boost converter.

- **Dropout:** a good low-dropout part (e.g. TPS7A20, TLV758P) loses about 0.1–0.2 V at this load, so 3.3 V stays regulated while the cell is above about 3.45 V. Below that, the rail follows the cell down.
- **Capacity:** if everything must stay at exactly 3.3 V, roughly the bottom 10 % of the cell is lost (rough estimate for 35E / MJ1 at low current). If every part tolerates a rail sagging to about 3.0 V, almost nothing is lost. The STM32H750 runs from 1.62 V and the ESP32 from 3.0 V; **check the codec and the input op-amps**. Firmware reads the cell voltage and shuts down cleanly at about 3.3–3.4 V, with the protection IC as the backstop.
- **Efficiency:** 3.3 V / cell voltage, so 79 % full, 89 % at 3.7 V, about 87 % over a discharge. A buck-boost at this light load in forced-PWM mode (needed to keep its noise out of the audio band) is often only 80–88 %, so the two are about even.
- **Gains:** no switching noise near the guitar input, no inductor, a simpler layout, no light-load modes that can make audible noise.
- **With the Daisy Seed** the LDO only replaces the 3.3 V buck-boost for the ESP32 and headphone amp: the Daisy still needs at least 4 V on VIN, so the 5 V boost stays. Feeding the Daisy at 3.3 V through its 3V3 pin isn't clearly supported by Electrosmith's documentation; check before relying on it.
- **Preferred for a chip-down board** (STM32 and codec placed directly): cell → protection → LDOs, ideally a separate quiet LDO for the analog parts and one for the digital parts, with every part chosen to run down to 3.0 V. No converter on the board at all.
