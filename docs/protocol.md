# Pocket amp control protocol — v1.0 (draft)

This is the contract between the three pieces of software:

```
 Phone / laptop app ──BLE──► ESP32 ──UART 921600──► Daisy (STM32H7)   ← owns all state
 Laptop app ─────────USB (vendor HID, phase 2)────► Daisy's own USB-C
```

Written for **Proto 1** (USB-powered, no battery, no microSD, one headphone/line jack). Fields for the battery and the microSD stay in the protocol so the full board ([kicad/full_board/](../kicad/full_board/README.md)) needs no protocol change; Proto 1 reports them as "not present" (§4.7).

- **The Daisy owns all the state:** presets, the edit buffer, global settings and files. The app and the ESP32 never keep their own copy as the truth.
- **The ESP32 relays frames without reading them.** It only handles the few `0xE*` messages that concern itself (Bluetooth status, its own firmware).
- **The app is generic.** It learns which blocks and parameters exist from the **catalog** the Daisy sends. A new amp model needs a firmware update plus a skin in the app, but no protocol change.
- **The same frames travel on every transport** (Bluetooth Low Energy, UART, and later USB), so a laptop web app (Chrome Web Bluetooth now, WebHID over USB later) speaks the same protocol.

All multi-byte values are **little-endian**, floats are IEEE-754 `float32`, and strings are UTF-8 with no terminator, stored in fixed-size fields padded with `0x00`.

---

## 1. Framing

### 1.1 Frame (the same on every transport)
| Offset | Size | Field | Notes |
|---|---|---|---|
| 0 | 1 | `type` | Message type (§4) |
| 1 | 1 | `seq` | Request: 1–255, wrapping (0 is never used for requests). Response: echoes the request's `seq`. Event: 0. |
| 2 | 2 | `len` | Payload length, 0–1024 |
| 4 | `len` | `payload` | |
| 4+len | 2 | `crc` | CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF) over bytes 0…3+len |

The maximum frame is 1030 bytes.

### 1.2 UART (ESP32 ↔ Daisy)
- 921600 baud, 8N1, no flow control. The Daisy's receive buffer is DMA-driven with an idle-line interrupt.
- Each frame is **COBS-encoded and followed by a single `0x00` delimiter**. A frame that fails COBS decoding or the CRC check is dropped silently, and the sender recovers through its timeout.

### 1.3 Bluetooth Low Energy (phone ↔ ESP32)
GATT service `6E400001-B5A3-F393-E0A9-E50E24DCCA9E`. These are the Nordic UART UUIDs, so generic BLE tools can talk to it during development.

| Characteristic | UUID | Properties | Direction |
|---|---|---|---|
| RX | `6E400002-…` | Write Without Response | App → amp |
| TX | `6E400003-…` | Notify | Amp → app |

- The app requests MTU 247 and the 2M PHY. iOS usually settles on 185, so every size limit allows for the smallest MTU.
- **Fragmentation:** each BLE write or notification starts with a 1-byte header: bit 7 = first fragment, bit 6 = last fragment, bits 0–5 = fragment counter (mod 64). A frame is the concatenation of its fragments; an unexpected counter value drops the partial frame.
- The ESP32 strips the BLE fragmentation and re-wraps each frame in COBS toward the Daisy, and does the reverse in the other direction. It forwards every type except `0xE0–0xEF`.
- Security: "just works" bonding (LE Secure Connections). Pairing is only accepted while the amp is in pairing mode (hold both preset buttons for 3 s), which also starts A2DP pairing.

### 1.4 USB (phase 2)
On Proto 1 this is the Daisy's own USB-C port (the carrier's USB-C only supplies power). A vendor-defined HID interface alongside the USB audio class, with 64-byte reports carrying the same frames with the BLE fragmentation header. Laptops reach it through WebHID in Chrome or Edge, and no driver is needed.

---

## 2. Request / response rules
- Every request gets exactly one response with the same `seq`: either its specific response or `ACK` (status `OK` or an error). The exception is `SET_PARAM`, which gets no response (§4.4).
- Timeout is 500 ms (3 s for `SAVE_PRESET`, `FILE_*` and `FW_*`), with up to 2 retries. A request is safe to repeat (`LOAD_PRESET 5` twice gives the same result). File chunks carry an offset, so a repeated chunk does no harm.
- Requests run one at a time per transport. The Daisy keeps up to 4 pending requests per transport, and beyond that it returns `ACK BUSY`.
- **Events** (`seq = 0`) can arrive at any time and are sent to every connected transport.

### Status codes (`ACK.status`)
`0 OK · 1 BAD_FRAME · 2 UNKNOWN_TYPE · 3 BAD_ARG · 4 BUSY · 5 NOT_FOUND · 6 CPU_LIMIT · 7 STORAGE_FULL · 8 STORAGE_ERROR · 9 CRC_MISMATCH · 10 WRONG_STATE · 11 VERSION_MISMATCH`

---

## 3. Data model

### 3.1 Blocks and the catalog
A **block type** is one processing algorithm: an amp model, a delay, and so on. Each has:
- A numeric `type_id` (u16). The top byte is the category, so `0x03xx` = amp.
- A **stable string key** used for skins and preset sharing, such as `amp.ranchero57`.
- A `cpu_cost` in tenths of a percent of the DSP budget, measured on the hardware.
- Up to **10 parameters**.

| Category (high byte) | Category | v1 block types (key → display name) |
|---|---|---|
| `0x01` | Dynamics | `dyn.gate` Gate · `dyn.comp` Squeeze |
| `0x02` | Drive | `drv.boost` Clean boost · `drv.ember` Ember OD · `drv.fuzz` Hornet Fuzz · `drv.dist` Grinder DS |
| `0x03` | Amp | `amp.ranchero57` · `amp.albion` Albion JTM · `amp.obsidian` Obsidian HG · `amp.velvet` Velvet ODS · `amp.bluebird` Bluebird 65 · `amp.regent` Regent 30 · `amp.sovereign` Sovereign 83 · `amp.redwood` Redwood Lead · `amp.titan` Titan 300B (bass) · `amp.capture` Neural capture (file) |
| `0x04` | Cab | `cab.ir` Cab with dual-mic IR set (file) |
| `0x05` | EQ | `eq.5band` |
| `0x06` | Modulation | `mod.chorus` · `mod.phaser` · `mod.trem` · `mod.wah` Wah · `mod.flanger` |
| `0x07` | Delay | `dly.digital` · `dly.tape` Tape echo |
| `0x08` | Reverb | `rev.spring` · `rev.plate` · `rev.hall` · `rev.shimmer` |
| `0x09` | Utility | `utl.volume` |

The catalog only lists what the running firmware implements. Daisy firmware 0.1 has all of the above except `rev.shimmer` (not implemented yet), `amp.capture` (added in 0.4), and the five newer amps, four newer cab models and five pedals (added after 0.4); their parameters are listed in [daisy-firmware.md](daisy-firmware.md#block-catalog).

### 3.2 Parameter descriptor (from the catalog)
| Field | Type | Notes |
|---|---|---|
| `key` | char[16] | Stable, e.g. `gain`, `time_ms` |
| `name` | char[16] | Display name, e.g. `Gain` |
| `unit` | u8 | 0 none · 1 dB · 2 ms · 3 Hz · 4 % · 5 BPM-synced note · 6 enum · 7 file reference · 8 0–10 knob |
| `curve` | u8 | 0 linear · 1 logarithmic · 2 stepped/enum |
| `flags` | u8 | bit 0: tempo-syncable · bit 1: hidden (advanced) · bit 2: shown as main knob |
| `min`, `max`, `def` | float32 ×3 | In display units |
| `enum_count` | u8 | For `unit = 6`: the labels follow as `char[12] × enum_count` |

A **file reference** parameter (`unit 7`) holds a file ID (§3.6) as a float. File IDs are 24-bit, so a float holds them exactly. The app shows a file picker for it.

### 3.3 Chain (free order, fixed count)
- **8 slots**, processed in order from slot 0 to slot 7. A slot is either empty (`type_id 0`) or holds one block, which can be moved to any position.
- **Limits:** at most **1 amp** and **1 cab** per chain, and the sum of `cpu_cost` across enabled **and** bypassed blocks must stay ≤ **900** (90 %). Bypassed blocks count so that turning one on can never overload the CPU mid-song. A change that breaks a limit is refused with `ACK CPU_LIMIT` or `BAD_ARG`, and the chain stays as it was.
- **Bypass** is a 5 ms crossfade, so it doesn't click. Moving or replacing a block applies a 20 ms mute.
- The audio path is mono until the first stereo block (modulation, delay, reverb), then stereo.

### 3.4 Preset (binary, 520 bytes, `PRESET_FORMAT = 1`)
| Field | Type | Notes |
|---|---|---|
| `format` | u8 | 1 |
| `flags` | u8 | bit 0: favorite (mirrored for the app; the app owns setlists) |
| `tempo_bpm_x10` | u16 | 300–3000 |
| `name` | char[24] | |
| `level_db` | float32 | Preset output trim, −20 to +6 dB |
| `reserved` | u8[8] | 0 |
| `slots[8]` | 60 B each | `type_id u16 · enabled u8 · reserved u8 · values float32[10] · reserved u8[16]` |

Each slot is 60 bytes. Any `values` beyond the block's parameter count are 0.

### 3.5 Presets on the device
- **64 presets**, numbered 0–63 (displayed as 01–64), stored in QSPI flash. An empty slot holds the "Init" preset.
- **Edit buffer:** the sound you are playing. Loading a preset copies it into the edit buffer, and edits only change the buffer until `SAVE_PRESET`. The `dirty` flag is set as soon as the buffer differs from the stored preset.
- **Hardware buttons:** up/down load the next or previous preset (wrapping 64 → 1), and **unsaved edits are discarded**. The app warns before it switches away from a dirty preset itself.
- The current preset number and the global settings are restored at power-on.

### 3.6 Files
**Where they live:** on Proto 1, in a littlefs file system in the Daisy's 8 MB QSPI flash, which it shares with the firmware, its update copy and the presets. Plan on **about 4 MB for files**, for example 8 cab IR sets plus 20 captures. `STATUS.storage_free_mb` and `ACK STORAGE_FULL` tell the app when it's full. On the full board, the same folders are on the microSD card.

| `kind` | Folder | Content |
|---|---|---|
| 1 | `/captures` | Neural amp captures: NAM A2-Lite in TONE3000's `.namb` binary format v1 (1,871 weights, 48 kHz, about 8 KB). The app converts `.nam` files before uploading. The amp refuses other models (A1, A2-Full) at load time |
| 2 | `/irs` | Cab IRs: one impulse response per file, 48 kHz mono float, up to 2048 samples (format "PAIR" v1, see `firmware/daisy/core/ir.h`). The app converts WAV files before uploading. Multi-mic IR sets may come later |
| 3 | `/backups` | Full preset banks exported by the app |

**Proto 1 storage (Daisy firmware 0.2):** a simple file table in QSPI, not littlefs: 32 files of up to 64 KB each (2 MB). `storage_free_mb` is the free slots × 64 KB, rounded up.

A file is identified by a **24-bit file ID** (sent as u32, top byte 0): the low 24 bits of the CRC32 (zlib/IEEE) of its contents (never 0), so it fits exactly in a float parameter. Presets therefore keep pointing at the right file even if it is renamed. When a referenced file is missing, the block falls back to its built-in model (the Cab: the cab model selected by its `cab` parameter), and `PRESET_DATA.missing_files` counts the file parameters of that preset that point at a missing file. The app also checks each ID against its `FILE_LIST`, which stays current after a delete.

**Cab mic placement (cab screen):** the cab block exposes `mic_a_pos`, `mic_a_dist`, `mic_b_pos`, `mic_b_dist` (0–100 %, cap → edge and close → far) and `blend`. The firmware picks the closest positions in the IR set and crossfades between the two nearest, so dragging a mic sounds smooth.

### 3.7 Global settings (key → value, all float32)
| Key ID | Name | Range |
|---|---|---|
| 1 | Input gain | 0 = ×1, 1 = ×2 (sets the optional R32 gain mode in the DSP; the hardware stays ×1 unless R32 is fitted) |
| 2 | Bluetooth music level | −40 to 0 dB |
| 3 | USB playback level | −40 to 0 dB |
| 4 | Headphone/line master | from the volume knob; read-only here |
| 5 | Line out enabled | 0/1 (full board only; Proto 1 answers `BAD_ARG`) |
| 6 | Tuner reference | 425–455 Hz |
| 7 | LED brightness | 0–100 % |
| 8 | Auto power-off | 0 (off) or minutes |
| 9 | USB monitoring (direct guitar in USB recording) | 0 = processed, 1 = dry + processed |

---

## 4. Messages

`→` app to amp · `←` amp to app · `⇠` event (`seq = 0`).

### 4.1 Session
| Type | Name | Payload |
|---|---|---|
| `0x01` → | `HELLO` | `proto_major u8 · proto_minor u8 · client_kind u8 (1 phone, 2 laptop, 3 dev tool)` |
| `0x02` ← | `HELLO_RESP` | `proto_major u8 · proto_minor u8 · fw_daisy u8[3] · fw_esp u8[3] · hw_rev u8 · serial char[12] · catalog_hash u32 · preset_count u8 · slot_count u8` |
| `0x03` → | `PING` | — |
| `0x7F` ← | `ACK` | `status u8 · detail u16` |

A different `proto_major` → the app shows "Update the amp" or "Update the app" and offers only the firmware update. `catalog_hash` lets the app cache the catalog and skip re-downloading it.

### 4.2 Catalog
| Type | Name | Payload |
|---|---|---|
| `0x10` → | `GET_CATALOG` | `index u16` (0 … count−1) |
| `0x11` ← | `CATALOG_ENTRY` | `count u16 · index u16 · type_id u16 · key char[24] · name char[20] · cpu_cost u16 · stereo u8 · param_count u8 · params[param_count]` (descriptors §3.2) |

### 4.3 Presets
| Type | Name | Payload |
|---|---|---|
| `0x20` → | `GET_PRESET_LIST` | `first u8 · count u8` (count ≤ 16) |
| `0x21` ← | `PRESET_LIST` | `first u8 · count u8 · entries[count]: { name char[24] · amp_type u16 · flags u8 }` |
| `0x22` → | `GET_PRESET` | `index u8` (255 = edit buffer) |
| `0x23` ← | `PRESET_DATA` | `index u8 · dirty u8 · missing_files u8 · preset (520 B)` |
| `0x24` → | `LOAD_PRESET` | `index u8` → `ACK` + `PRESET_CHANGED` event |
| `0x25` → | `SAVE_PRESET` | `index u8 · has_data u8 · preset (520 B if has_data)` — no data = store the edit buffer at `index` |
| `0x26` → | `RENAME_PRESET` | `index u8 · name char[24]` |
| `0x27` → | `MOVE_PRESET` | `from u8 · to u8` (moves it, shifting the presets in between) |
| `0x28` → | `CLEAR_PRESET` | `index u8` (resets to Init) |

### 4.4 Editing (edit buffer)
| Type | Name | Payload |
|---|---|---|
| `0x30` → | `SET_PARAM` | `slot u8 · param u8 · value float32` — **no response.** The app sends at most 30 per second per knob, always sending the final value when the finger lifts. The Daisy smooths every change over 10–20 ms. |
| `0x31` → | `SET_BLOCK` | `slot u8 · type_id u16` (0 = empty; parameters reset to defaults) → `ACK` |
| `0x32` → | `SET_BLOCK_ENABLED` | `slot u8 · enabled u8` → `ACK` |
| `0x33` → | `MOVE_BLOCK` | `from u8 · to u8` → `ACK` |
| `0x34` → | `SET_PRESET_FIELD` | `field u8 (1 tempo, 2 level, 3 name, 4 favorite) · value (float32, or char[24] for name)` → `ACK` |
| `0x35` ⇠ | `PARAM_CHANGED` | `slot u8 · param u8 · value float32 · source u8` — sent to the *other* transports when a client changes a value, and to all of them for hardware changes. |
| `0x36` ⇠ | `CHAIN_CHANGED` | `PRESET_DATA` payload of the edit buffer — after a block is added, moved or replaced from another client |

### 4.5 Global settings
| Type | Name | Payload |
|---|---|---|
| `0x40` → | `GET_GLOBALS` | — |
| `0x41` ← | `GLOBALS` | `count u8 · { key u8 · value float32 } × count` |
| `0x42` → | `SET_GLOBAL` | `key u8 · value float32` → `ACK` |

### 4.6 Tuner
| Type | Name | Payload |
|---|---|---|
| `0x50` → | `TUNER` | `on u8` — while on, the outputs are muted (unless global "Tuner monitoring" is added later) |
| `0x51` ⇠ | `TUNER_DATA` | `note u8 (0 = C … 11 = B, 255 = no signal) · octave i8 · cents i8 · hz float32` at 20 Hz |

### 4.7 Status events
| Type | Name | Payload |
|---|---|---|
| `0x60` ⇠ | `STATUS` | `battery_pct u8 · charging u8 (0 no, 1 charging, 2 full) · minutes_left u16 · hp_plugged u8 · usb_audio u8 · cpu_pct u8 · a2dp u8 (0 off, 1 connected, 2 streaming) · storage_free_mb u32` — on change, and every 5 s at most. **No battery (Proto 1):** `battery_pct = 255`, `charging = 0`, `minutes_left = 0xFFFF`; the app then shows "USB powered" instead of the battery ring. `a2dp` comes from the ESP32's `BT_INFO` events. |
| `0x61` ⇠ | `PRESET_CHANGED` | `index u8 · dirty u8` |
| `0x62` ⇠ | `LEVEL_METER` | `in_peak_db i8 · out_peak_db i8 · clip u8` — 10 Hz, only while the app has the Device screen open (request with `SET_GLOBAL` key 100 = 1) |

### 4.8 File transfer
| Type | Name | Payload |
|---|---|---|
| `0x70` → | `FILE_LIST` | `kind u8 · first u16` |
| `0x71` ← | `FILE_LIST_RESP` | `kind u8 · total u16 · first u16 · count u8 · { id u32 · size u32 · name char[32] } × count` |
| `0x72` → | `FILE_BEGIN` | `kind u8 · size u32 · crc32 u32 · name char[32]` → `ACK` (`detail` = max chunk size the amp accepts: 256 on Proto 1). `STORAGE_FULL` if no slot is free or the file is over 64 KB |
| `0x73` → | `FILE_CHUNK` | `offset u32 · data[]`, offsets multiples of the chunk size → `ACK` for the chunk that ends each 8-chunk window (`(offset / chunk) % 8 == 7`), for the file's last chunk, and for any chunk that fails. The app sends a window of 8 and waits for the ACK of its last chunk; on a timeout it resends the window |
| `0x74` → | `FILE_END` | — → `ACK` (`CRC_MISMATCH` if the whole file's CRC32 fails or a part is missing) · then `FILE_ADDED` event. Uploading a file the amp already has keeps the stored copy |
| `0x75` → | `FILE_DELETE` | `id u32` |
| `0x76` ⇠ | `FILE_ADDED` | `kind u8 · id u32 · name char[32]` |

Over Bluetooth Low Energy this gives roughly 5–20 KB/s, so a 40 KB capture takes 2–8 s and a cab IR set (≈ 256 KB) up to about a minute. On the full board, large libraries are better copied straight onto the microSD card; Proto 1 has only the QSPI flash, so everything goes over Bluetooth (or USB later).

### 4.9 Firmware update
| Type | Name | Payload |
|---|---|---|
| `0x80` → | `FW_BEGIN` | `target u8 (1 Daisy; other values reserved) · size u32 · sha256 u8[32]` |
| `0x81` → | `FW_CHUNK` | Same as `FILE_CHUNK` |
| `0x82` → | `FW_END` | → `ACK`, then the amp verifies the SHA-256 and installs the update |
| `0x83` ⇠ | `FW_PROGRESS` | `target u8 · stage u8 (1 receiving, 2 verifying, 3 installing, 4 done, 255 failed) · pct u8` |

- **Daisy (firmware 0.3+):** `FW_BEGIN`'s `ACK` detail is the chunk size (512). Chunks must arrive in order; one that is already stored is accepted again, and one after a gap gets `ACK WRONG_STATE`, so the sender resends that window. The image goes to a staging area (QSPI 0x100000) while the old firmware keeps running. `FW_END` checks the size, the SHA-256 and that the image is a Daisy app (stack pointer and reset vector in SRAM): `ACK CRC_MISMATCH` or `BAD_ARG` leave everything as it was. After `ACK OK` the Daisy mutes the output, copies the image over its app area (QSPI 0x40000, which the Electro-Smith bootloader loads into SRAM at boot), checks the SHA-256 again, sends `FW_PROGRESS` done (or failed, keeping the running firmware), and restarts. The ESP32 forwards these frames like any other, so the app uses the same flow over Bluetooth. Only one transport can update at a time (`BUSY`). A power cut in the 3 s copy leaves a Daisy that needs the USB DFU recovery (`make program-dfu`); [core/fw_update.h](../firmware/daisy/core/fw_update.h).
- **ESP32:** updated by the ESP32 itself (§4.10). On this board the ESP32's ROM bootloader listens only on UART0, which goes to the J4 header rather than the Daisy, so the Daisy can't flash a blank ESP32. It can pass an update through to the running ESP32 firmware, though: `0xE*` frames that reach the Daisy over USB go to the ESP32 unchanged, and the ESP32's replies (`ACK`, `BT_INFO` with a seq, `ESP_FW_PROGRESS`) come back to USB (`firmware/tools/amp_usb.py esp-flash`). The ESP32 firmware therefore uses the standard ESP-IDF OTA scheme: two app partitions in its 4 MB flash, the new image written to the inactive one, then a reboot. Bluetooth drops during the reboot, so the app shows "Reconnecting…" and waits for the ESP32 to come back. A failed image rolls back automatically.

### 4.10 ESP32-local messages (handled by the ESP32, not forwarded)
| Type | Name | Payload |
|---|---|---|
| `0xE0` → | `BT_GET_INFO` | — |
| `0xE1` ← | `BT_INFO` | `name char[24] · a2dp u8 · codec u8 (1 SBC) · rssi i8 · fw u8[3] · pairing u8 (1 = pairing window open)` — 31 bytes; ESP32 firmware before this field sends 30 |
| `0xE2` → | `BT_SET_NAME` | `name char[24]` (applied after reboot) |
| `0xE3` → | `BT_FORGET_ALL` | — |
| `0xE4` → | `ESP_FW_BEGIN` | `size u32 · sha256 u8[32]` |
| `0xE5` → | `ESP_FW_CHUNK` | Same as `FILE_CHUNK`; ACKed on the chunk ending each window of 8 and on the last chunk; after a lost chunk, `ACK WRONG_STATE` and the window is resent |
| `0xE6` → | `ESP_FW_END` | → `ACK`, then the ESP32 verifies, switches partitions and reboots |
| `0xE7` ⇠ | `ESP_FW_PROGRESS` | Same as `FW_PROGRESS` (`target = 2`) |
| `0xE8` → | `BT_PAIRING` | `on u8` — sent by the **Daisy** when both preset buttons are held for 3 s; the ESP32 opens pairing for 60 s, or until a phone pairs or connects |

The ESP32 consumes every `0xE*` frame, whichever side it comes from, and answers it on that side. It also sends `BT_INFO` as an event (`seq = 0`) **to both sides** whenever the Bluetooth state changes, which is how the Daisy fills `STATUS.a2dp`.

---

## 5. App behavior expected by the firmware
1. **On connect:** `HELLO` → (cached or fetched) catalog → `GET_PRESET_LIST` ×4 → `GET_PRESET 255` → `GET_GLOBALS`. The status and preset-change events then keep the app in sync.
2. **Skins:** the app picks the amp skin from the amp block's string `key`. An unknown key falls back to a generic skin built from the catalog, so new firmware never breaks an old app.
3. **Knob drag:** send `SET_PARAM` at most every 33 ms, plus the final value on release. Show the amp's `PARAM_CHANGED` value only when no finger is on that knob.
4. **Setlists and favorites** are lists of preset numbers stored in the app. Sharing a preset exports JSON: the `key`-based blocks plus the parameter values *by key*, so a shared preset still loads correctly after the catalog's numbering changes.

## 6. Open points (decide before v1.0 is final)
- Firmware update (§4.9) works for the Daisy from firmware 0.3; older firmware answers `ACK UNKNOWN_TYPE` and needs one USB DFU flash. File transfer (§4.8) works from Daisy firmware 0.2 (cab IRs).
- Neural captures: decided. NAM A2-Lite in `.namb` (§3.6). A2-Full would need about 190 % of one Cortex-M7; A1 isn't supported by the engine.
- Whether "Tuner monitoring" (hear yourself while tuning) is needed.
