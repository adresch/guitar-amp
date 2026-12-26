# Pocket amp

**A pocket-sized guitar headphone amp you build yourself.** Plug in a guitar and headphones, then shape the sound from your phone: amp models, a speaker cab, effects, 64 presets and a tuner, with your phone's music playing alongside the guitar over Bluetooth.

Everything is in this repository: the circuit boards (KiCad), the 3D-printed case, the DSP firmware, the Bluetooth firmware, and the app for iOS, Android, macOS and the web.

| The amp in its 3D-printed case | Proto 1 board (Daisy Seed carrier) |
|---|---|
| ![Case render](renders/case_closed.png) | ![Proto 1 PCB](renders/pcb_iso.png) |

> **Status: working prototype.** Proto 1 boards are built and run the firmware and the app. The hardware is USB-powered, and the amp and effect voicings were designed by measurement rather than tuned by ear. Expect rough edges. See [what's tested](#status).

## Features

- **9 amp models**, from clean to high gain (Bluebird 65, Ranchero 57, Regent 30, Velvet ODS, Albion JTM, Sovereign 83, Redwood Lead, Obsidian HG) plus a bass amp (Titan 300B), each with its own knobs and its own faceplate in the app. Oversampled gain stages, tone stack and power-amp sag.
- **Neural amp captures**: load NAM A2 captures of real amps and pedals (for example from [TONE3000](https://www.tone3000.com)) from the app. The amp runs them at their A2-Lite size, using TONE3000's open-source engine.
- **Speaker cab**: 8 built-in models (six guitar cabs from 1x10 to 4x12, plus 8x10 and 1x15 bass cabs), or load your own impulse response (WAV) from the app.
- **Effects**: noise gate, compressor, clean boost, overdrive, fuzz, distortion, 5-band EQ, wah (auto or fixed), chorus, phaser, flanger, tremolo, digital delay, tape echo, spring, plate and hall reverbs. Up to 8 blocks in any order.
- **64 presets** stored on the amp. Step through them with the two buttons, no phone needed.
- **Tuner** in the app, accurate to about 1 cent.
- **Bluetooth music**: play songs from your phone and jam along. The amp mixes them with the guitar at a level you set.
- **Low latency**: 48 kHz audio with 1 ms buffers.
- **The app** (Flutter) runs on iOS, Android, macOS, and in Chrome or Edge. It connects over Bluetooth LE or USB, and reconnects to your amp automatically if you want it to. Try it with no hardware: the built-in demo amp runs the real protocol.
- **Song presets**: type a song and Claude builds a preset that sounds like it, using your own Claude API key, straight from the app on every platform. Presets go to a library on the device, or on your own server if you run one with a database. See [server/](server/).
- **Share presets**: a QR code, a short code to paste in any message (`pamp1:…`) or a `.pamp` file. Import from the Presets list. Files uploaded to your amp (custom IRs, captures) stay behind.
- **Firmware updates from the app or from a computer**, over USB or Bluetooth, for both chips. A failed update rolls back by itself.

## How it works

```
 Guitar ─► input buffer ─► Daisy Seed (STM32H750 + codec) ─► headphone amp ─► 3.5 mm jack
                            amp models · cab · effects · presets · tuner
                                   ▲  UART           ▲  I2S (Bluetooth music)
                                   │                 │
                            ESP32 ─┴─────────────────┘
                              │ Bluetooth LE (app)   │ Bluetooth Classic A2DP (music)
                              ▼                      ▼
                            Phone / tablet / computer
```

- The **Daisy Seed** does all the audio processing and keeps the presets in its flash.
- The **ESP32** is a Bluetooth bridge: it carries the app's messages to the Daisy without interpreting them, and receives Bluetooth music for the Daisy to mix in.
- The **app** talks to the amp with a small binary protocol ([docs/protocol.md](docs/protocol.md)). The same protocol runs over Bluetooth LE and over the Daisy's USB port.

## Repository layout

| Folder | What's in it | Docs |
|---|---|---|
| [kicad/amp_board/](kicad/amp_board/) | Proto 1: the carrier board for the Daisy Seed (88 × 60 mm, 4 layers) | [docs/hardware.md](docs/hardware.md) |
| [kicad/brain/](kicad/brain/) | Our own DSP module to replace the Daisy Seed (STM32H723 + PSRAM, same pinout) | [rev B](kicad/brain/rev_b/README.md) |
| [kicad/full_board/](kicad/full_board/) | Earlier battery-powered design, kept for the next revision | [README](kicad/full_board/README.md) |
| [enclosure/](enclosure/) | 3D-printable case (STL, STEP) | |
| [bom/](bom/) | Bill of materials and DigiKey order list for Proto 1 | |
| [tools/](tools/) | Python scripts that generate and check the Proto 1 schematic and PCB | [docs/hardware.md](docs/hardware.md) |
| [firmware/daisy/](firmware/daisy/) | DSP firmware for the Daisy Seed (C++, libDaisy) | [docs/daisy-firmware.md](docs/daisy-firmware.md) |
| [firmware/esp32/](firmware/esp32/) | Bluetooth bridge firmware for the ESP32 (C, ESP-IDF) | [docs/esp32-firmware.md](docs/esp32-firmware.md) |
| [firmware/common/](firmware/common/) | Protocol definitions shared by both firmwares | [docs/protocol.md](docs/protocol.md) |
| [firmware/tools/](firmware/tools/) | Command-line tools: flash either chip over USB, upload IRs | |
| [app/](app/) | The Flutter app | [docs/app.md](docs/app.md) |
| [server/](server/) | Optional self-hosted server (Docker): the web app over HTTPS, and a shared preset library if given a PostgreSQL database | [server/README.md](server/README.md) |
| [docs/](docs/) | Design notes, protocol, and plans for the next revisions | [docs/notes.md](docs/notes.md) |

## Getting started

### Try the app without hardware

Install [Flutter](https://docs.flutter.dev/get-started/install), then:

```bash
cd app && flutter run -d chrome
```

On the first screen, tap **Try the demo amp**.

### Build the hardware

1. Order the Proto 1 PCB from the KiCad files in [kicad/amp_board/rev_a/](kicad/amp_board/rev_a/), and the parts from the [BOM](bom/guitar_amp_BOM.csv). You also need a [Daisy Seed](https://electro-smith.com/products/daisy-seed) and an ESP32-WROOM-32E module. Read "Before you order PCBs" in [docs/hardware.md](docs/hardware.md) first.
2. Everything can be hand-soldered: the smallest part is a TSSOP-14.
3. Print the case from [enclosure/](enclosure/): `case_bottom.stl`, `case_lid.stl` and `case_buttons.stl`.

![Case v2: views](renders/case_v2_views.png)

### Build and flash the firmware

Clone with the submodules (libDaisy and DaisySP):

```bash
git clone --recurse-submodules <this repository>
```

- **Daisy:** the Arm GNU Toolchain and `dfu-util`, then `make` and `make program-dfu` in `firmware/daisy`. The first time, install the Daisy bootloader with `make program-boot`. Details in [docs/daisy-firmware.md](docs/daisy-firmware.md).
- **ESP32:** ESP-IDF 6.1, then `idf.py build`. Flash it the first time through the J4 header with a USB-serial adapter. After that, update it through the Daisy's USB port:

  ```bash
  python firmware/tools/amp_usb.py esp-flash <daisy usb port> firmware/esp32/build/pocket_amp_esp32.bin
  ```

  Details in [docs/esp32-firmware.md](docs/esp32-firmware.md).

### Run the tests

Most of the code runs and is tested on a computer, without hardware:

```bash
cd firmware/daisy/host && make test        # DSP engine, presets, protocol, tuner, firmware update
```
```bash
cd firmware/esp32/host && make test && make e2e   # Bluetooth bridge, and app ↔ bridge ↔ Daisy end to end
```
```bash
cd app && flutter test
```
```bash
cd server && python -m pytest tests     # web app server and preset library (no database needed)
```

`make render` in `firmware/daisy/host` renders every factory preset to a WAV file, so you can hear the DSP without a board.

## Using the amp

- **Pair a phone:** hold both preset buttons for 3 seconds. The LED blinks red and blue while pairing is open (60 s). Then connect from the app, and pair for music in your phone's Bluetooth settings.
- **Presets:** the + and − buttons step through the 64 presets. The knob is the master volume.
- **LED:** green = ready, amber = unsaved changes, blue = tuner, red flash = clipping.
- **After a power cycle**, the amp reconnects to the last phone that played music, and the app can reconnect to the amp on its own (Device → Connect automatically).

## Status

| Part | State |
|---|---|
| Proto 1 board | Built and running (USB-powered) |
| Daisy firmware | Running on the board. 315 tests pass on a computer. Voicings not yet tuned by ear |
| ESP32 firmware | Running on the board: app over Bluetooth LE, Bluetooth music, updates through the Daisy |
| App | Used with the real amp over Bluetooth (Android) and USB (Chrome). USB in the Android, macOS and Windows apps and Bluetooth firmware updates are written but not yet tried on the amp. iOS builds, not yet run on an iPhone |
| Case | v2 designed: bottom, lid and button caps (93.5 × 71.3 × 29.7 mm) |
| Brain module rev B | Schematic done, PCB placed and mostly routed |
| Battery version | Planned: two 18650 cells in parallel, USB-C charging ([notes](docs/notes.md)) |

## Roadmap

- Battery-powered main board with the brain module on board
- Host the web app online, installable and usable offline
- USB audio interface mode
- Flash the ESP32 through the Daisy with no adapter, even when it's blank

## Contributing

Issues and pull requests are welcome, especially:

- **Listening and tuning**: the amp and effect voicings need guitar players' ears.
- **Builds**: if you build one, open an issue with photos and what went wrong.
- **iOS testing**: the app hasn't been run on an iPhone yet.

By opening a pull request, you agree that your contribution can be distributed under this project's licences and included in commercial versions by the author.

Before you open a pull request, run the tests above. Each doc in [docs/](docs/) explains its part of the design; please keep it up to date when you change behaviour.

## License

**Source-available, non-commercial.** You're welcome to build one, modify it and share your changes for personal, educational and other non-commercial use. Manufacturing or selling it, or using the code in a commercial product, needs a separate licence from the author: open an issue to ask.

- **Firmware, app and tools:** [PolyForm Noncommercial 1.0.0](LICENSES/PolyForm-Noncommercial-1.0.0.md)
- **Hardware designs, case, docs and images:** [CC BY-NC-SA 4.0](LICENSES/CC-BY-NC-SA-4.0.txt): credit the project and share changes under the same terms

The details of what each licence covers are in [LICENSE](LICENSE).

### Third-party components

| Component | License |
|---|---|
| [libDaisy](https://github.com/electro-smith/libDaisy), [DaisySP](https://github.com/electro-smith/DaisySP) | MIT |
| [ESP-IDF](https://github.com/espressif/esp-idf) | Apache 2.0 |
| [flutter_blue_plus](https://pub.dev/packages/flutter_blue_plus) | Free for personal and non-profit use. A product sold commercially needs its paid license |
| [nam-a2-engine](https://github.com/tone-3000/nam-a2-engine) (TONE3000), which includes code from [NeuralAmpModelerCore](https://github.com/sdatkinson/NeuralAmpModelerCore) | MIT |
| The app's `.nam` → `.namb` converter, ported from TONE3000's [nam-binary-loader](https://github.com/tone-3000/nam-binary-loader) | MIT |
| Bundled fonts (Yellowtail, Cinzel, Michroma, Bebas Neue, Inter) | SIL Open Font License |

## Acknowledgements

Built on the [Daisy Seed](https://electro-smith.com/products/daisy-seed) from Electro-Smith, and Espressif's ESP32.
