# Pocket amp app 0.1 (Flutter)

One codebase for **iOS, Android, macOS and the web** (Chrome or Edge on a laptop). The code is in [app/](../app/).

## Status
| | |
|---|---|
| **Working** | The Amp screen with the skin changing to the selected amp (Ranchero, Albion, Obsidian, Velvet, Bluebird, Regent, Sovereign, Redwood, plus a generic fallback for future amps), presets (search, favorites, rename, reorder, save and save-as), the pedalboard (add, replace, remove, move, bypass and edit every block), cab and mics (drag the mics), tuner, library (built-in amps and cabs) and device (power, meters, outputs, input gain, Bluetooth level, LED, firmware versions). |
| **Tested** | `flutter analyze` is clean, and 5 Dart tests pass: CRC and frames match the firmware, BLE fragmentation at MTU 23/185/247, the 520-byte preset layout, and a full session against the demo amp. I also ran the web build in a browser at phone size, going through every screen against the demo amp. On a window 1000 px or wider the app switches to a desktop layout (side rail, preset list next to the amp); checked on a computer. |
| **Not tested** | Bluetooth (`ble_transport.dart`) works with board 1 from Android; it hasn't been tried from iOS or macOS. The iOS release build compiles (`flutter build ios --no-codesign`), but hasn't been installed on an iPhone yet. Runs on an Android phone (Samsung SM-S948W, Android 17) as a release build, demo amp included; iOS hasn't been run yet. |
| **Written, not yet built** | Cab IR upload: Library → upload button, or Cab screen → Speaker IR. The app converts the WAV to the amp's format (`lib/protocol/ir_file.dart`), uploads it and can select it in the Cab block. Needs amp firmware 0.2. Compiles and its tests pass; not yet tried on a phone. |
| **Working** | Connect over USB (Chrome and Edge on a computer, Web Serial): plug the Daisy's USB-C into the computer, press "Connect over USB" and pick the port. The protocol runs over the amp's USB serial port (`lib/transport/usb_transport_web.dart`, framing in `lib/protocol/cobs.dart`). `test/usb_amp_test.dart` runs the real client against the amp through `firmware/tools/com_tcp.py`. Checked with the board in Chrome on a Mac, port picker included. Only one program can hold the port at a time. |
| **Written, tried over USB** | Amp firmware update: Device → Amp firmware → Update…, then pick `pocket_amp.bin`. The app sends it, the amp checks and installs it, restarts, and the app connects again (`lib/ui/firmware_update.dart`, `AmpClient.updateFirmware`). The same client code updated board 1 over USB (`test/usb_amp_test.dart` with `AMP_FW`, 15 s in all); not yet tried over Bluetooth from the phone. Needs amp firmware 0.3. An ESP32 image is recognised and refused with a message. |
| **Working** | Connect automatically (off by default; a switch on the first screen once an amp has connected over Bluetooth, and under Device). The app remembers the last amp it used over Bluetooth (`lib/client/auto_connect.dart`, stored with shared_preferences). When the first screen shows, at app start or when the amp was switched off, it scans for up to 30 s and connects as soon as that amp shows up. Cancel or Disconnect pauses it until you connect by hand or restart the app, and so does a failed automatic try. Not on the web: Web Bluetooth only finds a device through the browser's picker. Tried on the Android phone with board 1: reconnects at app start and after an amp power cycle, and stays off after Disconnect. |
| **Written, not yet tried on the amp** | Neural captures: Library → upload → Amp capture, or the Capture amp's picker on the Amp screen. The app converts a NAM `.nam` file to the amp's `.namb` format (`lib/protocol/namb.dart`, a port of TONE3000's nam2namb) and uploads it as file kind 1. An A2 capture is converted at its A2-Lite size; A1 and other models are refused with a message before uploading. `test/namb_test.dart` checks the converter against TONE3000's output, and the converted file passes the firmware's own checks and plays through its engine on a computer. Needs amp firmware 0.4 (the Capture block). Checked in the web build against the demo amp, which has no file storage, so the upload itself hasn't run yet. |
| **Written, not yet tried on the amp** | Bluetooth (ESP32) firmware update: Device → Amp firmware → Update…, then pick `pocket_amp_esp32.bin` (the app tells the two images apart). Over Bluetooth the ESP32 takes the frames itself; over USB the Daisy passes them through, as `amp_usb.py esp-flash` does (`AmpClient.updateEspFirmware`). The ESP32 writes its spare slot, checks the SHA-256, reboots and rolls back on its own if the new image fails. `test/esp_update_test.dart` runs it against the demo amp, including a lost chunk (the window is resent) and a damaged image (refused, old firmware kept); `test/usb_amp_test.dart` has a board test with `AMP_ESP_FW`. |
| **Written, not yet tried on the amp** | USB in the native apps (`lib/transport/usb_transport_io.dart`): Android through USB host mode (`usb_serial`; Android asks for USB access the first time), Windows through `serial_port_win32` (the COM port whose hardware ID is VID_0483&PID_5740), and macOS through the POSIX serial calls (`usb_serial_macos.dart`, the first `/dev/cu.usbmodem*`; needs the `com.apple.security.device.serial` entitlement, which is set). No extra native library or build tools. "Connect over USB" opens the amp's port directly; there's no port picker. `test/usb_macos_test.dart` sends frames through a pseudo-terminal and checks they come back unchanged. The Windows code compiles (analyzer) but hasn't been built, since that needs a Windows PC. iOS apps can't open USB serial ports, so iOS stays Bluetooth only. |
| **Not built yet** | Hosting the web app online with offline use: planned in [notes.md](notes.md). |

## The demo amp
"Try the demo amp" on the first screen runs the app against a simulated amp that speaks the real protocol (`lib/transport/simulated_amp.dart`). Its amps, effects, parameters and factory presets come from the Daisy firmware itself: `assets/firmware_catalog.json` is generated by `make export` in `firmware/daisy/host`. Re-run that after changing the firmware catalog so the demo stays identical to the real amp.

## How it fits together
| File | Role |
|---|---|
| `lib/protocol/protocol.dart` | Frames, CRC, BLE fragments, catalog, preset and status decoding (mirrors `firmware/common/pa_protocol.h`) |
| `lib/client/amp_client.dart` | All app state and actions: request/response with sequence numbers, 800 ms timeouts and 2 retries, knob changes sent at most 30 per second (always ending with the final value), and events from the amp |
| `lib/transport/` | `BleTransport` (real amp, flutter_blue_plus) and `SimulatedAmp` (demo) behind one interface |
| `lib/ui/skins.dart` | Amp faceplates. A new amp only needs an entry here, keyed by its catalog key. |
| `lib/ui/knob.dart` | Knob: drag up/down, double-tap to reset, value bubble, a haptic tick at the center |
| `lib/ui/screens/` | One file per screen |

## Run it
Web (Chrome, works with the real amp through Web Bluetooth):
```bash
cd app && flutter run -d chrome
```
macOS desktop:
```bash
cd app && flutter run -d macos
```
iPhone (connected by cable, with signing set up in Xcode once):
```bash
cd app && flutter run -d ios
```
Tests:
```bash
cd app && flutter test
```

## Before a real-device build
- **Permissions:** Android's Bluetooth permissions and the optional USB host feature are in `android/app/src/main/AndroidManifest.xml`. iOS and macOS have `NSBluetoothAlwaysUsageDescription` in their `Info.plist`, and macOS has the `com.apple.security.device.bluetooth` and `com.apple.security.device.serial` entitlements (debug and release).
- **Toolchain:** Flutter 3.41 or newer (`file_picker` 13 needs it), Android Gradle plugin 9.3.1, Gradle 9.5, Kotlin 2.4.20, NDK 28.2.13676358. On Windows the SDK is in `C:\Users\antoi\dev\flutter` and the Android SDK in `%LOCALAPPDATA%\Android\sdk`; its new `android` CLI names packages with slashes (`android sdk install ndk/28.2.13676358`).
- **Install on Android from Windows:** `flutter build apk --release`, then `%LOCALAPPDATA%\Android\sdk\platform-tools\adb.exe install -r build\app\outputs\flutter-apk\app-release.apk`.
- **Install on Android without Android Studio:** run `flutter build apk --release`, then `adb install -r build/app/outputs/flutter-apk/app-release.apk`. Use the Android SDK's `adb` (`~/Library/Android/sdk/platform-tools/adb`), not Homebrew's: running both resets the phone's USB debugging approval.
- **Licensing:** flutter_blue_plus is free for personal and non-profit use. A product sold commercially needs its paid commercial license, and `License.nonprofit` in `ble_transport.dart` must be changed then.
- **Fonts:** the skin fonts (Yellowtail, Cinzel, Michroma, Bebas Neue, Inter; SIL Open Font License) are bundled in `assets/google_fonts/` and runtime downloading is off, so the app looks the same offline.
