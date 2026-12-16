# ESP32 Bluetooth bridge firmware 0.1 (Proto 1)

The ESP32 connects the phone app to the Daisy. It is a Bluetooth Low Energy (BLE) peripheral that passes [protocol](protocol.md) frames between the phone and the Daisy's UART, and it handles the few messages that concern itself: name, pairing, forgetting phones, and its own firmware update.

| Where | What |
|---|---|
| [firmware/esp32/core/pa_bridge.c](../firmware/esp32/core/pa_bridge.c) | All bridge logic: BLE fragment reassembly and splitting, COBS on the UART, routing, ESP32-local messages, update bookkeeping. Plain C with no ESP-IDF dependency. |
| [firmware/esp32/main/main.c](../firmware/esp32/main/main.c) | ESP-IDF glue: GATT server, advertising, pairing window, UART2, NVS (device name), OTA, rollback |
| [firmware/esp32/host/](../firmware/esp32/host/) | Computer tests: the bridge alone, and phone ↔ bridge ↔ the real Daisy firmware core end to end |
| [firmware/esp32/partitions.csv](../firmware/esp32/partitions.csv), [sdkconfig.defaults](../firmware/esp32/sdkconfig.defaults) | 4 MB flash with two 1.9 MB app slots for updates; Bluedroid in dual mode |

## Status
| | |
|---|---|
| **Tested on a computer** | 104 bridge checks: MTU 23, 185 and 247; frames up to 529 bytes; bursts; a lost BLE fragment; UART garbage and overflow; every local message; the update flow, including a retried chunk, a lost chunk (the window is resent and the update goes on) and a bad hash. 17 end-to-end checks run the app's full connect sequence through the bridge into the real Daisy code (`HELLO`, whole catalog, all 64 preset names, edit buffer, a 30-step knob drag, preset load), plus a pairing request from the Daisy's buttons. |
| **Runs on the board** | Builds with ESP-IDF 6.1.1 with no warnings from this code: a 1.03 MB app (45 % of each update slot free), 54 % of DRAM used. Flashed through J4 on the first assembled board (ESP32 rev v3.1): it boots, starts the dual-mode controller and advertises as `PocketAmp-XXXX`. Checked with an Android phone and the app: it connects, and with the pairing window closed a new phone's pairing is refused (`pairing request refused`) and no bond is stored. Not yet checked: a successful pairing with the window open, notification flow control, the UART link to the Daisy, and Bluetooth updates. |
| **Bluetooth music** | A2DP sink ([bt_audio.c](../firmware/esp32/main/bt_audio.c)): SBC is decoded on the ESP32 and sent as 16-bit stereo I2S (Philips, ESP32 is the clock master; BCK IO26, WS IO25, DOUT IO22) through a 16 KB buffer. The I2S clock never stops (zeros when idle), and its rate follows the stream (usually 44.1 kHz). Classic pairing is accepted only while the pairing window is open, and the amp is discoverable only then. The phone shows a code to confirm. `BT_INFO.a2dp` reports 0 off, 1 connected, 2 streaming. Checked on board 2 with an Android phone: pairs and plays music through the jack. |

## How it works
```
 phone ──BLE write (RX char)──► Bluedroid task ──queue──► bridge task ──COBS + 0x00──► UART2 TX (IO17) ─► Daisy
 phone ◄─BLE notify (TX char)── bridge task ◄──────────────────────── UART2 RX (IO16) ◄─ Daisy
```
- **One task owns the bridge.** Bluedroid callbacks only copy incoming packets into a queue. The bridge task drains that queue, reads the UART every 2 ms, and sends notifications, retrying for up to 200 ms while the BLE link is congested.
- **The bridge reads only the type byte** of each frame. Types `0xE0–0xEF` are handled locally, and everything else is forwarded unchanged. CRCs are checked by the Daisy and the app; the ESP32 checks them only on frames it handles itself.
- **Frames from the Daisy are dropped** while no phone is connected with notifications on. Nothing is queued, because the app re-reads the state when it connects.
- **`BT_INFO` goes to the Daisy** at boot, on every phone connection (before the app's `HELLO` arrives), and every 10 s in case the Daisy restarted. That's how the Daisy reports the ESP32 firmware version in `HELLO_RESP`.

### Pairing and security
- **"Just works" pairing:** the amp has no screen, so there's no PIN to show. LE Secure Connections with bonding are used, and the characteristics require encryption.
- **New phones can only pair** during the 60 s after both preset buttons are held for 3 s. The Daisy sends `BT_PAIRING`, the ESP32 opens the window, and a phone that's already bonded reconnects at any time.
- **The window closes as soon as a phone pairs or connects** while it's open (music, or the app's encrypted BLE link; re-pairing a phone the amp already knows counts too), so the Daisy's LED stops blinking right away. A paired phone that reconnects for music on its own right after the window opens closes it too, so turn Bluetooth off on that phone if you're pairing a second one. Pair for music first: a music-paired phone can then pair the app outside the window, but a phone that paired the app first needs another 3 s button hold to pair for music.
- **At power-on the amp calls the last phone that played music**, so it reconnects without opening the phone's Bluetooth settings. It tries 6 times, 10 s apart (about 1 min), and stops as soon as a phone connects. That covers a phone whose Bluetooth was off or that was out of range at boot. The address is kept in NVS (`pa`/`last_a2dp`) and erased by "forget all devices", or when that phone is no longer bonded. Checked on the board: the phone reconnects for music after a power cycle.
- **The window check needs the phone to start pairing.** Bluedroid raises `ESP_GAP_BLE_SEC_REQ_EVT` (where the window is checked) only for a Pairing Request from the phone, not for pairing the ESP32 starts with `esp_ble_set_encryption()`. So the ESP32 requests security on connect only while the window is open. Otherwise the phone's first write gets "insufficient encryption/authentication": a bonded phone re-encrypts with its stored key, and a new phone starts pairing, which is refused.
- **During development**, switch this off in `idf.py menuconfig` → Pocket amp → "Only accept new phones while pairing mode is open". Any phone can then connect without pairing, which also makes testing with generic BLE apps easier.
- **`BT_FORGET_ALL`** removes every bonded phone.

### Name
The device advertises as `PocketAmp-XXXX`, where the last 4 hex digits come from the Bluetooth MAC address. `BT_SET_NAME` stores a new name in NVS, and it's used from the next reboot.

### Firmware update over Bluetooth
1. The app sends `ESP_FW_BEGIN` with the size and SHA-256 of the image.
2. The app sends `ESP_FW_CHUNK`s in order, 8 at a time. The ESP32 ACKs the chunk that ends each window of 8, and the image's last chunk. A chunk it already has is accepted again; one that comes after a lost chunk gets `ACK WRONG_STATE` and the sender resends the window (the update carries on). Before this, a single lost chunk ended the whole update. The UART interrupt runs from IRAM (`CONFIG_UART_ISR_IN_IRAM`), so the ESP32 keeps receiving while it writes flash; before, a flash erase could overflow its 128-byte receive FIFO and lose bytes.
3. The app sends `ESP_FW_END`. The ESP32 checks the SHA-256, lets ESP-IDF validate the image, switches to the new slot and reboots 0.5 s later.

If the new firmware doesn't reach the end of start-up, the bootloader rolls back to the previous one automatically (`CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE`). Progress is reported with `ESP_FW_PROGRESS` events.

## Run the tests on a computer (works now)
```bash
cd firmware/esp32/host && make test && make e2e
```

## Build and flash the ESP32 (needs ESP-IDF 6.1)
1. Install ESP-IDF 6.1.1 with Espressif's installer (on Windows it goes to `C:\esp\v6.1.1` and `C:\Espressif`). Open the "ESP-IDF 6.1 PowerShell" shortcut, or load it in any terminal with `. C:\Espressif\tools\Microsoft.v6.1.1.PowerShell_profile.ps1`. On macOS/Linux, use `. <idf path>/export.sh`. The OTA hash uses PSA Crypto (Mbed TLS 4), so ESP-IDF 5.x no longer builds this code unchanged.
2. Build:
   ```bash
   cd firmware/esp32 && idf.py set-target esp32 && idf.py build
   ```
3. **First flash, through J4:**
   - Wire a 3.3 V USB-serial adapter to J4 as described in the README, and power the board from USB-C.
   - Hold BOOT (SW3), tap RESET (SW4), release BOOT.
   - Then run (replace the port with your adapter's):
     ```bash
     cd firmware/esp32 && idf.py -p /dev/cu.usbserial-0001 flash monitor
     ```
   - The log shows `PocketAmp-XXXX ready`.
   - J4 has no DTR/RTS, so esptool can't reset the chip itself. If `idf.py flash` says "Wrong boot mode" or "Invalid head of packet", the chip is often already waiting in download mode: flash again from `build/` with `python -m esptool --chip esp32 -p COM3 -b 460800 --before no-reset --after no-reset write-flash @flash_args`, then press RESET to start the firmware.
   - **Without buttons:** once the Daisy runs its current firmware, it can reset the ESP32 into download mode itself (it drives `ESP_EN` and `ESP_IO0`). With the Daisy's USB and the J4 adapter both plugged in, run `firmware/tools/remote_flash.sh esp` (macOS, Linux, or Git Bash on Windows; the ports are found by their USB IDs, or give them: `remote_flash.sh esp COM8 COM3`, Daisy port first). `remote_flash.sh esp-usb` updates a running ESP32 through the Daisy's USB alone (step 4).
4. **Later updates, through the Daisy's USB (no J4 needed):** with only the Daisy's USB cable plugged in, run
   ```
   python firmware/tools/amp_usb.py esp-flash /dev/cu.usbmodemXXXX firmware/esp32/build/pocket_amp_esp32.bin
   ```
   (`pyserial` is in ESP-IDF's Python: `~/.espressif/python_env/idf6.1_py3.12_env/bin/python`). The Daisy passes the `ESP_FW_*` messages through to the ESP32's running firmware, which writes the image to its spare slot, checks the SHA-256 and reboots into it; a new image that fails rolls back on its own. About 26 s for the 1.1 MB image (512-byte chunks, 921600 baud). Tried on board 1, several times in a row, after the lost-chunk fix. This needs a working ESP32 firmware: a blank or broken ESP32 still needs J4 (see the note for the next revision in [notes.md](notes.md)).
5. Updates can also go over Bluetooth from the app (`ESP_FW_*`, not tried on the board yet), or again through J4.

## Testing without the app
- **Turn off the pairing window** in menuconfig (see above).
- **Connect** with a generic BLE app such as nRF Connect. Find `PocketAmp-XXXX`, enable notifications on `6E400003-…`, and write to `6E400002-…`.
- **Example:** writing `C0 03 01 00 00 2C 28` sends a `PING` with seq 1 (header byte `C0` = first and last fragment, counter 0). The Daisy answers with an `ACK` notification. Use the CRC helper in `pa_protocol.h` to build other frames.
