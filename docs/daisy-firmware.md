# Daisy Seed firmware 0.1 (Proto 1)

The audio and control firmware for the Daisy Seed. It speaks the protocol in [protocol.md](protocol.md), so this document is also the reference for **what the ESP32 bridge has to carry**.

| Where | What |
|---|---|
| [firmware/daisy/core/](../firmware/daisy/core/) | Everything that doesn't touch hardware: effect blocks, chain, presets, engine, tuner, protocol server. Builds on a computer too. |
| [firmware/daisy/src/main.cpp](../firmware/daisy/src/main.cpp) | Daisy hardware glue: audio callback, UART to the ESP32, buttons, pot, LED, headphone detect, QSPI storage |
| [firmware/daisy/host/](../firmware/daisy/host/) | Computer-side tests and a renderer that writes each factory preset to a WAV file |
| [firmware/common/pa_protocol.h](../firmware/common/pa_protocol.h) | Protocol definitions shared with the ESP32 firmware |

## Status
| | |
|---|---|
| **Tested on a computer** | 601 protocol and engine checks pass (`make test`): every message type the app uses, chain limits, saving and reloading through storage, the UART framing, the firmware update (staging, SHA-256, refusing bad images, install) and the tuner (within 1 cent on 65–330 Hz test tones). All 18 named factory presets render with no NaN or runaway feedback (`make render`), at −10 to −17 dBFS RMS (Sunday clean, the quietest, at −22), all peaking below −1.5 dBFS. |
| **Compiled, not run** | Builds for the STM32H750 with ARM GCC 13.3 and current libDaisy with no warnings from this code: a 131 KB image (run from SRAM through the Daisy bootloader), 108 KB of the 128 KB fast data RAM (DTCM) used, and 8 MB of SDRAM for the effect arenas. It has never run on a Daisy, so the first power-up is still the real test. |
| **Not listened to** | The amp, cab and effect voicings are designed and measured, not tuned by ear. Expect to adjust them once you hear them through the real input stage. |
| **Firmware update from the app** | Daisy firmware 0.3 updates itself over Bluetooth or USB (app: Device → Amp firmware → Update…; computer: `amp_usb.py daisy-flash`). Tried on board 1 over USB: 183 KB sent in 5 s, installed in 3 s, back after a restart, both from `amp_usb.py` and from the app's own code (`app/test/usb_amp_test.dart`). How it works and what happens if it fails: [core/fw_update.h](../firmware/daisy/core/fw_update.h). |
| **Neural captures** | The Capture amp block plays NAM A2-Lite captures with TONE3000's [nam-a2-engine](https://github.com/tone-3000/nam-a2-engine). On a computer its output matches the NAM reference within -134 dB ESR (`make test`, test_capture). Runs on board 1: 44.6 % CPU on average, 45.4 % at peak, 52 % for the whole chain with a Cab, with no blow-ups. Not yet listened to with a guitar. See [Neural captures](#neural-captures). |
| **Not implemented** | USB audio. |

## How it works
```
 guitar ─► AUDIO_IN_L ─► input gain (×1/×2) ─► 8-slot chain ─► preset level ─► master (pot) ─► limiter ─► AUDIO_OUT L/R
                                    └─► tuner (decimated to 12 kHz, analyzed on the main loop)
 ESP32 ◄─ UART 921600, COBS frames ─► protocol server ─► engine (presets, edit buffer, globals)
```
- **Audio:** 48 kHz with 48-sample buffers (1 ms of latency per buffer). The guitar is mono until the first stereo block (chorus, delays, reverbs), then stereo. A mono block placed after a stereo one sums the signal back to mono.
- **Amps:** each amp runs 2–4 asymmetric soft-clipping gain stages at 4× oversampling (192 kHz), then a tone stack, then a power stage that sags (compresses as you play harder) and a presence control. The four models differ in stage count, gain range, filter frequencies, sag and controls, so the app can lay out each skin's own knob set.
- **Changing a block or preset** fades the audio out over 5 ms, rebuilds, and fades back in. Bypass is a 5 ms crossfade. Turning knobs never interrupts the sound: each block recomputes its filters once per 1 ms buffer.
- **Memory:** each chain slot owns a 1 MB area of SDRAM, so a 2-second delay or a long reverb always fits in whichever slot it lands in.
- **Storage:** the 64 presets, the selected preset and the global settings are saved to QSPI flash at offset 0x700000, 1.5 s after the last change. Writing takes a few hundred ms on the main loop: audio keeps playing, but a Bluetooth command sent during that window can time out and is retried (§2 of the protocol).
- **Hardware controls:**
  - **Up/down buttons:** step through the presets, wrapping 64 → 1. Unsaved edits are dropped.
  - **Holding both buttons for 3 s:** sends `BT_PAIRING` to the ESP32.
  - **The pot:** sets the master volume, with an audio taper.
  - **Headphone amp:** unmuted only while the jack switch detects a plug.
- **LED:** green = normal, amber = unsaved edits, blue = tuner, red flash = clipping, red and blue alternating = Bluetooth pairing window open (needs ESP32 firmware that reports it in `BT_INFO`). Brightness follows the LED global setting; the pairing blink stays visible even at 0.

### Measured cost per block (on the Daisy)
The catalog's CPU figures (the table below) were measured on the board: each block in turn in a slot of preset 5, `test 2` noise at -12 dBFS, average cycles per audio buffer as a share of the buffer's time. The USB log prints the same figure for every slot every 5 s (`after slot N ... cpu avg/max permille`). The amps cost 13–18 %, the reverbs 17–19 %, everything else under 6 %. The base load (audio I/O, input and output stages, tuner) is about 15–20 %, so the factory presets run at 40–55 % in all.

The Cab costs 3.3 % with its built-in model and 8.9 % with an IR. The catalog uses the IR figure: picking an IR is a plain parameter change, and the 90 % budget (checked against these numbers when blocks change) must still hold after it.

## What the ESP32 bridge must do
The Daisy side is complete for everything below. This is implemented in the ESP32 firmware ([esp32-firmware.md](esp32-firmware.md)), which has to:
1. **Advertise** the BLE service and characteristics in protocol §1.3 and accept MTU up to 247.
2. **Phone → Daisy:** reassemble BLE fragments into a frame, then COBS-encode it with a trailing `0x00` and write it to UART2 (IO17 → Daisy RX) at 921600 baud. Frames are at most 1030 bytes; a preset save is the largest common one at 529 bytes.
3. **Daisy → phone:** split the UART stream on `0x00`, COBS-decode each frame, then send it as notifications with the 1-byte fragment header. A burst can be 4 frames at once: the response plus events.
4. **Not forward** `0xE0–0xEF`. Answer them itself (`BT_GET_INFO`, `BT_SET_NAME`, `BT_FORGET_ALL`, `ESP_FW_*`), and handle `BT_PAIRING` from the Daisy by opening pairing for 60 s (closed early once a phone pairs or connects).
5. **Send `BT_INFO` as an event (`seq 0`)** to the Daisy at boot and whenever the Bluetooth state changes. Payload: `name[24] · a2dp · codec · rssi · fw[3]`, 30 bytes. The Daisy uses it for `STATUS.a2dp` and the ESP32 version in `HELLO_RESP`.
6. **Never check CRCs or interpret frames.** The Daisy drops corrupt frames, and the app retries on timeout.

Traffic to size the buffers: knob drags send up to 30 `SET_PARAM` frames per second (12 bytes each before encoding). Tuner data comes at 20 Hz and meters at 10 Hz, each under 20 bytes. Status comes every 5 s. Everything else is request/response.

## Build and run on a computer (works now)
```bash
cd firmware/daisy/host && make test
```
```bash
cd firmware/daisy/host && make render
```
`make render` writes `out/00_dry_input.wav` (a synthetic guitar riff) and one WAV per factory preset. Pass your own recording, a mono 48 kHz WAV of a guitar DI, with `make render INPUT=/path/to/di.wav`.

## Build and flash the Daisy (once you have one)
1. Install the toolchain. This computer uses Arm GNU Toolchain 13.3 (unpacked in `~/toolchains`, add its `bin` to `PATH`) and `dfu-util` from Homebrew. Electro-Smith's "Daisy Toolchain" installer also works.
2. Get libDaisy next to the project and build it:
   ```bash
   mkdir -p firmware/third_party && cd firmware/third_party && git clone --recurse-submodules https://github.com/electro-smith/libDaisy && git clone https://github.com/electro-smith/DaisySP && make -C libDaisy && make -C DaisySP
   ```
3. Build the firmware:
   ```bash
   cd firmware/daisy && make
   ```
4. **Once per Daisy:** install the Electro-Smith bootloader. The firmware is too big for the H750's 128 KB of internal flash, so it is stored in QSPI and copied to RAM at boot. Hold BOOT, tap RESET, then:
   ```bash
   cd firmware/daisy && make program-boot
   ```
5. **Flash the firmware:** tap RESET (the bootloader LED pulses for a few seconds), then:
   ```bash
   cd firmware/daisy && make program-dfu
   ```
   From firmware 0.3 on, later updates don't need the buttons: send `pocket_amp.bin` from the app (Device → Amp firmware → Update…) or with `python firmware/tools/amp_usb.py daisy-flash auto firmware/daisy/build/pocket_amp.bin`. A Daisy that won't start any more still recovers with the DFU steps above.
6. **First boot:** the QSPI holds no saved presets yet, so the factory bank loads. Plug in headphones, turn up the pot, and you should hear preset 01.

## Bluetooth music
[bt_audio_rx.h](../firmware/daisy/src/bt_audio_rx.h) receives the ESP32's I2S on SAI2 block B as a clock slave (PA2 SCK, PG9 FS, PA0 SD), set up by register because libDaisy's SAI driver is always the clock master. A circular DMA (DMA2 stream 5, no interrupt) fills a ring in D2 SRAM. The audio callback measures the input rate from the DMA position (16/32/44.1/48 kHz), resamples to 48 kHz with Hermite interpolation, and adjusts its speed to keep the ring about 288 frames full, so the two crystals never drift apart. The music is mixed after the effects chain, before the master volume and limiter, at global 2 (−40 dB = off). The receiver starts 3 s after boot, and restarts itself (at most 10 times a second) if it loses frame sync.

## USB serial commands
With the USB log build, type a line into the Daisy's serial port:

| Command | Effect |
|---|---|
| `dfu` | Reboot into the Daisy bootloader and stay there until flashed (`make program-dfu`) |
| `esp-boot` / `esp-run` | Reset the ESP32 into its download mode / its firmware |
| `bt-off` / `bt-on` | Stop / start the Bluetooth music receiver |
| `preset N` | Load preset N (1-64) |
| `param S I V` | Set parameter I of the block in slot S (1-8) to V, in the edit buffer (not saved) |
| `reboot` | Restart the Daisy (the USB port disappears for about 2 s) |
| `irs` | List the stored cab IRs and whether each is loaded |
| `test N` | Replace the guitar input with a test signal: 0 off, 1 sine 110 Hz, 2 noise -12 dBFS, 3 noise 0 dBFS, 4 strum-like bursts. The outputs are muted while a test signal runs |
| `factory N` | Replace saved preset N with the current factory version (a saved bank overrides factory changes) |

The status log also prints the level after each block (peak, RMS and DC), which shows where noise comes from.

## Cab impulse responses

The Cab block plays an uploaded impulse response when its `ir` parameter holds the file ID of one the amp has; otherwise (0, or a deleted file) it uses its built-in filter model. Low and high cut apply to both; the mic and cab-model controls only shape the model.

- **Files** (`core/file_store.*`): QSPI 0x300000, a 4 KB directory then 32 slots of 64 KB. An upload writes a free slot (each 4 KB sector is erased when the first chunk reaches it) and joins the directory only once its CRC32 matches. The directory survives power-off; IRs are loaded at boot.
- **Format** (`core/ir.h`): "PAIR" v1, 48 kHz mono float32, up to 2048 samples (43 ms). The app and `tools/amp_usb.py` convert WAV files (any rate, 8/16/24/32-bit or float, first channel).
- **Level:** every IR is normalised to unit energy and trimmed by -3 dB, which lands within about 2 dB of the built-in model.
- **Convolution:** uniformly partitioned overlap-save, 64-sample partitions, 128-point FFT: 1.3 ms of extra latency. A preset has at most one Cab, and it keeps its 33 KB of buffers in the ITCM (0x00001000, which holds no code or data in this build). The per-slot 32 KB fast arenas in the D2 SRAM (0x30008000 + 32 KB × slot) remain as the fallback when no pool is set. Measured cost: 8.9 % CPU for a 2048-sample IR. Each 64-sample frame does one forward and one inverse real FFT (each a 64-point complex FFT plus a split/merge pass) and a complex multiply-add over the 32 partitions, two partitions per pass; the multiply-add is about two thirds of the time. (Earlier versions: 33 % with the buffers in SDRAM, 11–17 % in D2 SRAM with 128-point complex FFTs.)
- **Over USB:** the Daisy's USB serial port also speaks the protocol: frames are sent as 0x00, COBS, 0x00, so they mix with the log text. `firmware/tools/amp_usb.py` uses it:

```
python firmware/tools/amp_usb.py ir-upload COM8 my_cab.wav --slot 3   # upload and select in slot 3
python firmware/tools/amp_usb.py capture-upload COM8 my_amp.namb --slot 3   # NAM A2-Lite capture into slot 3
python firmware/tools/amp_usb.py files COM8
python firmware/tools/amp_usb.py delete COM8 2a3906
python firmware/tools/amp_usb.py esp-flash COM8 firmware/esp32/build/pocket_amp_esp32.bin   # update the ESP32 through the Daisy
python firmware/tools/amp_usb.py daisy-flash COM8 firmware/daisy/build/pocket_amp.bin       # update the Daisy itself (0.3+)
```

## Neural captures

The **Capture** amp block (`amp.capture`, `0x0305`) runs a [Neural Amp Modeler](https://github.com/sdatkinson/neural-amp-modeler) A2 capture at its A2-Lite size: a WaveNet of 23 layers × 3 channels, 1,871 weights, receptive field 6,346 samples. The engine is TONE3000's [nam-a2-engine](https://github.com/tone-3000/nam-a2-engine) (MIT), a git submodule in `firmware/third_party/nam-a2-engine`, built with its Cortex-M7 kernels and `-ffast-math`. On a computer the same C code runs in its plain C version.

- **Files** (`core/capture.*`): file kind 1, `.namb` v1 (TONE3000's compact binary). `CaptureParse` checks the CRC, that the model is exactly A2-Lite, and 48 kHz. The app converts `.nam` files (A2 captures hold both sizes; it takes the Lite one). `amp_usb.py capture-upload` sends a `.namb` file.
- **Parameters:** 0 capture (file ID, hidden; the app shows a picker), 1 Input -12 to 12 dB (smoothed), 2 Level -20 to 10 dB. A missing or refused file makes the block pass the guitar through at the Level.
- **Level:** like TONE3000's pedal, the output is normalised to -18 dB using the capture's loudness metadata when it has some. Input calibration by the capture's `input_level_dbu` isn't done, because the Proto 1 input's dBu at full scale hasn't been measured.
- **Memory:** a preset has at most one amp, so one Capture uses a shared pool, like the Cab: the 9.2 KB instance and weights in the ITCM right after the convolver pool, and the 100 KB of layer state in the AXI SRAM just past the image. `main.cpp` logs both addresses at boot and checks they fit. Without a pool (on a computer) they come from the slot's arena.
- **Loading** (`Block::HeavyParam`/`Prepare`): choosing a capture, or a file being uploaded or deleted (`Engine::FilesChanged`), pauses the audio for a moment while the weights load and the model's state is warmed up over one receptive field (6,347 samples). Preset loads do the same as part of building the chain.
- **Precision:** the firmware sets the FPU to flush denormals to zero and to the default NaN, which the engine expects.
- **CPU:** measured on board 1: 44.6 % of the 480 MHz core on average, 45.4 % at peak (TONE3000 quote about 41 %). The catalog says 45 %. With the 90 % budget that leaves room for the gate, cab and a couple of light effects, or one reverb (spring 19 %, plate 17 %) with little else.
- **The log** prints `capture: last load N` every 5 s: 1 loaded, 0 none chosen, -2 file not found, -3 file refused, -4 weights refused (see `CaptureLastLoad` in `core/capture.h`).

## Robustness
- **ESP32 resets:** when the ESP32 resets, its UART line glitches. libDaisy then leaves an interrupt firing forever: the UART IDLE flag is only cleared in listener mode, and a DMA interrupt that arrives while the listener restarts is ignored without being cleared. Audio kept playing, but the main loop, USB and the app link stopped. The firmware puts a guard in front of the USART1 interrupt (a RAM copy of the vector table), restarts the UART listener with its DMA interrupt masked, and logs `uart restarts`.
- **Hang detector:** TIM7, alone at the highest interrupt priority, resets the Daisy if the main loop stops for 5 s. It records what was running (16 PC samples, the interrupt number, audio callback and per-block cycle counts), and the next boot prints this with the crash report.

[remote_flash.sh](../firmware/tools/remote_flash.sh) uses these to flash the Daisy and the ESP32 with no buttons: `firmware/tools/remote_flash.sh both` (ports found automatically, or `both COM8 COM3`), or `remote_flash.sh esp-usb` to update the ESP32 through the Daisy alone. `amp_usb.py` and `dual_log.py` also take `auto` as the port.

## Factory presets
| # | Name | Chain |
|---|---|---|
| 01 | Sunday clean | Squeeze → Ranchero 57 → Cab (1x12 open) → Spring |
| 02 | Edge of breakup | Squeeze → Velvet ODS → Cab (2x12 alnico) → Plate |
| 03 | Plexi crunch | Gate → Clean boost → Albion JTM → Cab (4x12) → Digital delay → Plate (off) |
| 04 | Drop C rhythm | Gate → Ember OD (as a tight boost) → Obsidian HG (Tight) → Cab (4x12) → Delay (off) → Hall (off) |
| 05 | Soaring lead | Gate → Obsidian HG (Lead) → Cab (4x12) → Digital delay → Hall |
| 06 | Ambient swells | Ranchero 57 → Cab → Chorus → Tape echo → Hall |
| 07 | Boulevard | Gate → Clean boost → Albion JTM → Cab (4x12) |
| 08 | Boulevard intro | Same as 07, band-limited to 300 Hz – 3 kHz, plus Tremolo |
| 09 | Bass DI | Squeeze → Titan 300B → Cab (8x10 bass, low cut 30 Hz) |
| 10 | Fuzz and chime | Gate → Hornet Fuzz → Regent 30 → Cab (2x12 alnico) → Spring |
| 11 | Funk wah | Squeeze → Wah (Auto) → Bluebird 65 (Bright) → Cab (2x10 open) → Plate |
| 12 | Cocked wah lead | Gate → Wah (Fixed) → Sovereign 83 → Cab (4x12) → Digital delay → Hall |
| 13 | Garage grind | Gate → Grinder DS → Bluebird 65 → Cab (2x12 alnico) → Spring (off) |
| 14 | Phased plexi | Gate → Phaser → Albion JTM → Cab (4x12) → Plate |
| 15 | Jet flanger | Gate → Flanger → Sovereign 83 → Cab (4x12) → Digital delay (off) |
| 16 | Fuzz wall | Gate → Hornet Fuzz → Bluebird 65 → Cab (2x10 open) → Tape echo → Hall |
| 17 | Bass grind | Squeeze → Grinder DS → Titan 300B → Cab (8x10 bass, low cut 30 Hz) |
| 18 | Swirl blues | Squeeze → Phaser → Ranchero 57 → Cab (4x10 tweed) → Spring |
| 19–64 | Init | Ranchero 57 → Cab |

## Block catalog
This is what the app receives through `GET_CATALOG`. It was generated from [catalog.cpp](../firmware/daisy/core/catalog.cpp). Parameter indexes are what `SET_PARAM` uses. CPU figures were measured on the Daisy (see above), except those marked *est.*: the five newer amps, estimated from the amps with the same number of gain stages, and the five newer pedals, estimated from similar blocks. They will be replaced once measured on the board. The Cab's is with an IR.

| Type | Key | Name | Stereo | CPU | Parameters (index: name, range, default) |
|---|---|---|---|---|---|
| `0x0101` | `dyn.gate` | Gate | no | 0.5 % | 0: Threshold -90 to -20 dB, default -60<br>1: Release 5 to 500 ms, default 80 |
| `0x0102` | `dyn.comp` | Squeeze | no | 4.2 % | 0: Sustain 0–10, default 5<br>1: Attack 1 to 50 ms, default 8<br>2: Level -12 to 12 dB, default 0<br>3: Blend 0 to 100 %, default 100 |
| `0x0201` | `drv.boost` | Clean boost | no | 0.6 % | 0: Gain 0 to 20 dB, default 6<br>1: Tone 0–10, default 5 |
| `0x0202` | `drv.ember` | Ember OD | no | 1.2 % | 0: Drive 0–10, default 5<br>1: Tone 0–10, default 5<br>2: Level -20 to 10 dB, default 0 |
| `0x0203` | `drv.fuzz` | Hornet Fuzz | no | 1.5 % *(est.)* | 0: Fuzz 0–10, default 7<br>1: Tone 0–10, default 5<br>2: Level -20 to 10 dB, default 0 |
| `0x0204` | `drv.dist` | Grinder DS | no | 1.5 % *(est.)* | 0: Distortion 0–10, default 6<br>1: Filter 0–10, default 4 (clockwise is darker)<br>2: Level -20 to 10 dB, default 0 |
| `0x0301` | `amp.ranchero57` | Ranchero 57 | no | 12.8 % | 0: Volume 0–10, default 4<br>1: Tone 0–10, default 6<br>2: Sag 0–10, default 5<br>3: Master 0–10, default 6<br>4: Level -20 to 10 dB, default 0 *(hidden)* |
| `0x0302` | `amp.albion` | Albion JTM | no | 15.3 % | 0: Presence 0–10, default 5<br>1: Bass 0–10, default 5<br>2: Middle 0–10, default 6<br>3: Treble 0–10, default 6<br>4: Drive 0–10, default 6<br>5: Master 0–10, default 5<br>6: Level -20 to 10 dB, default 0 *(hidden)* |
| `0x0303` | `amp.obsidian` | Obsidian HG | no | 17.5 % | 0: Channel (Clean / Crunch / Lead / Tight, default Lead)<br>1: Gain 0–10, default 7<br>2: Low 0–10, default 5<br>3: Mid 0–10, default 4<br>4: High 0–10, default 6<br>5: Master 0–10, default 5<br>6: Level -20 to 10 dB, default 0 *(hidden)* |
| `0x0304` | `amp.velvet` | Velvet ODS | no | 16.0 % | 0: Gain 0–10, default 5<br>1: Bass 0–10, default 5<br>2: Mid 0–10, default 6<br>3: Treble 0–10, default 5<br>4: Presence 0–10, default 5<br>5: Master 0–10, default 5<br>6: Level -20 to 10 dB, default 0 *(hidden)* |
| `0x0305` | `amp.capture` | Capture | no | 45.0 % | 0: Capture (file ID, 0 = none) *(hidden; the app shows a capture picker)*<br>1: Input -12 to 12 dB, default 0<br>2: Level -20 to 10 dB, default 0 |
| `0x0306` | `amp.bluebird` | Bluebird 65 | no | 13.0 % *(est.)* | 0: Volume 0–10, default 4<br>1: Treble 0–10, default 6<br>2: Middle 0–10, default 4<br>3: Bass 0–10, default 5<br>4: Bright (Normal / Bright, default Normal)<br>5: Master 0–10, default 6<br>6: Level -20 to 10 dB, default 0 *(hidden)* |
| `0x0307` | `amp.regent` | Regent 30 | no | 13.0 % *(est.)* | 0: Volume 0–10, default 5<br>1: Treble 0–10, default 6<br>2: Bass 0–10, default 5<br>3: Cut 0–10, default 3<br>4: Master 0–10, default 6<br>5: Level -20 to 10 dB, default 0 *(hidden)* |
| `0x0308` | `amp.sovereign` | Sovereign 83 | no | 15.5 % *(est.)* | 0: Gain 0–10, default 6<br>1: Bass 0–10, default 5<br>2: Middle 0–10, default 7<br>3: Treble 0–10, default 6<br>4: Presence 0–10, default 5<br>5: Master 0–10, default 5<br>6: Level -20 to 10 dB, default 0 *(hidden)* |
| `0x0309` | `amp.redwood` | Redwood Lead | no | 17.5 % *(est.)* | 0: Gain 0–10, default 7<br>1: Bass 0–10, default 5<br>2: Middle 0–10, default 4<br>3: Treble 0–10, default 6<br>4: Presence 0–10, default 5<br>5: Master 0–10, default 5<br>6: Level -20 to 10 dB, default 0 *(hidden)* |
| `0x030A` | `amp.titan` | Titan 300B | no | 15.5 % *(est.)* | 0: Gain 0–10, default 4<br>1: Bass 0–10, default 6<br>2: Mid 0–10, default 5<br>3: Mid freq (220 Hz / 450 Hz / 800 Hz / 1.6 kHz / 3 kHz, default 450 Hz)<br>4: Treble 0–10, default 5<br>5: Master 0–10, default 5<br>6: Level -20 to 10 dB, default 0 *(hidden)* |
| `0x0401` | `cab.ir` | Cab | no | 9.0 % | 0: Cab (1x12 Open / 2x12 Alnico / 4x12 Closed / 4x10 Tweed / 1x10 Small / 2x10 Open / 8x10 Bass / 1x15 Bass, default 1x12 Open)<br>1: IR (file ID, 0 = built-in model) *(hidden; the app shows an IR picker)*<br>2: Mic A position 0 to 100 %, default 20<br>3: Mic A distance 0 to 100 %, default 10<br>4: Mic B position 0 to 100 %, default 60<br>5: Mic B distance 0 to 100 %, default 40<br>6: Mic blend 0 to 100 %, default 65<br>7: Low cut 20 to 300 Hz, default 70<br>8: High cut 3000 to 16000 Hz, default 9000 |
| `0x0501` | `eq.5band` | 5-band EQ | no | 1.6 % | 0: 100 Hz -12 to 12 dB, default 0<br>1: 400 Hz -12 to 12 dB, default 0<br>2: 800 Hz -12 to 12 dB, default 0<br>3: 1.6 kHz -12 to 12 dB, default 0<br>4: 3.2 kHz -12 to 12 dB, default 0<br>5: Level -12 to 12 dB, default 0 |
| `0x0601` | `mod.chorus` | Chorus | yes | 4.2 % | 0: Rate 0.1 to 5 Hz, default 0.8<br>1: Depth 0 to 100 %, default 50<br>2: Mix 0 to 100 %, default 50 |
| `0x0602` | `mod.phaser` | Phaser | no | 3.0 % *(est.)* | 0: Rate 0.05 to 8 Hz, default 0.5<br>1: Depth 0 to 100 %, default 70<br>2: Feedback 0 to 90 %, default 30<br>3: Mix 0 to 100 %, default 50 |
| `0x0603` | `mod.trem` | Tremolo | no | 2.1 % | 0: Rate 1 to 12 Hz, default 5<br>1: Depth 0 to 100 %, default 50<br>2: Shape 0 to 100 %, default 0 |
| `0x0604` | `mod.wah` | Wah | no | 1.5 % *(est.)* | 0: Mode (Auto / Fixed, default Auto)<br>1: Position 0–10, default 2<br>2: Sensitivity 0–10, default 6 (Auto only)<br>3: Resonance 0–10, default 5<br>4: Level -20 to 10 dB, default 0 |
| `0x0605` | `mod.flanger` | Flanger | no | 2.5 % *(est.)* | 0: Rate 0.05 to 5 Hz, default 0.3<br>1: Depth 0 to 100 %, default 60<br>2: Manual 0–10, default 3<br>3: Feedback 0 to 90 %, default 50<br>4: Mix 0 to 100 %, default 50 |
| `0x0701` | `dly.digital` | Digital delay | yes | 1.3 % | 0: Time 20 to 2000 ms, default 380<br>1: Repeats 0 to 95 %, default 30<br>2: Mix 0 to 100 %, default 25<br>3: Tone 0–10, default 7 |
| `0x0702` | `dly.tape` | Tape echo | yes | 5.5 % | 0: Time 50 to 1000 ms, default 420<br>1: Repeats 0 to 100 %, default 38<br>2: Mix 0 to 100 %, default 24<br>3: Wobble 0–10, default 4 |
| `0x0801` | `rev.spring` | Spring | yes | 19.2 % | 0: Decay 0–10, default 5<br>1: Tone 0–10, default 5<br>2: Mix 0 to 100 %, default 25<br>3: Pre-delay 0 to 100 ms, default 0 |
| `0x0802` | `rev.plate` | Plate | yes | 16.7 % | 0: Decay 0–10, default 5<br>1: Tone 0–10, default 6<br>2: Mix 0 to 100 %, default 25<br>3: Pre-delay 0 to 100 ms, default 10 |
| `0x0803` | `rev.hall` | Hall | yes | 16.7 % | 0: Decay 0–10, default 6<br>1: Tone 0–10, default 5<br>2: Mix 0 to 100 %, default 25<br>3: Pre-delay 0 to 100 ms, default 30 |
| `0x0901` | `utl.volume` | Volume | no | 0.2 % | 0: Level -40 to 12 dB, default 0 |
