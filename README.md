# Pocket guitar headphone amp — Proto 1 (simplified Daisy Seed carrier)

Proto 1 is a stripped-down **carrier board for the Daisy Seed**, built to prove the three things that matter first: **guitar in, audio out on a jack, and Bluetooth control** of the amp settings. The Seed plugs into two 1×20 sockets and supplies the STM32H750, the 24-bit codec, 64 MB SDRAM and 8 MB QSPI flash. The carrier adds the guitar input buffer, a headphone amp, an ESP32 for Bluetooth LE, the controls, and 5 V power from USB-C.

The full battery version (charger, two converters, USB-C port controller, microSD, separate line out) is kept unchanged in [kicad/full_board/](kicad/full_board/README.md).

Our own DSP module to replace the Daisy Seed is in [kicad/brain/](kicad/brain/rev_b/README.md): rev B (STM32H723 + 8 MB PSRAM, plugs into Proto 1's Daisy sockets) is placed but not routed; rev A (a chip-down Daisy copy with an H750 and SDRAM) is parked as a fallback.

| What | Where |
|---|---|
| KiCad 10 project (open this) | [kicad/guitar_amp.kicad_pro](kicad/amp_board/rev_a/guitar_amp.kicad_pro) |
| Schematic PDF | [kicad/guitar_amp_schematic.pdf](kicad/amp_board/rev_a/guitar_amp_schematic.pdf) |
| PCB (88 × 60 mm, 4 layers, routed) | [kicad/guitar_amp.kicad_pcb](kicad/amp_board/rev_a/guitar_amp.kicad_pcb) |
| DigiKey part numbers | [bom/guitar_amp_DigiKey.csv](bom/guitar_amp_DigiKey.csv) |
| Order list (Excel, with live qty/cost formulas) | [bom/guitar_amp_BOM.xlsx](bom/guitar_amp_BOM.xlsx) |
| Same as CSV | [bom/guitar_amp_BOM.csv](bom/guitar_amp_BOM.csv) |
| Design source (all parts + pin→net) | [tools/design.py](tools/design.py) |
| Component placement (edit this to move parts) | [tools/placement.py](tools/placement.py) |
| App ↔ ESP32 ↔ Daisy control protocol | [docs/protocol.md](docs/protocol.md), shared C code in [firmware/common/pa_protocol.h](firmware/common/pa_protocol.h) |
| Daisy Seed firmware (amp models, effects, presets, tuner) | [docs/daisy-firmware.md](docs/daisy-firmware.md), code in [firmware/daisy/](firmware/daisy/) |
| ESP32 Bluetooth bridge firmware | [docs/esp32-firmware.md](docs/esp32-firmware.md), code in [firmware/esp32/](firmware/esp32/) |
| Phone / web app (Flutter) | [docs/app.md](docs/app.md), code in [app/](app/) |

## Block diagram

```
 Guitar 1/4" ─► 1.1 MΩ buffer (MCP6022) ─► Daisy AUDIO_IN_L ┐
                                                            │  Daisy Seed (STM32H750 + codec)
 ESP32-WROOM-32E ── BLE (phone app) ── UART ─► USART1 ──────┤   amp models / IRs / FX
                 └─ I2S (BCK/WS/DATA) ─► SAI2 (Bluetooth music, A2DP)
 Vol pot, 2 buttons, RGB LED ──────────────────────────────┘
 Daisy AUDIO_OUT L/R ─► TPA6138A2 (DirectPath, gain −1) ─► 3.5 mm jack: headphones or line input (plug detect)
 USB-C ─ VBUS ─► SS14 Schottky ─► +5V ─┬─► Daisy VIN
                                       ├─► ferrite ─► +5VA (guitar buffer)
                                       └─► AP2112K-3.3 LDO ─► +3V3 (ESP32, ferrite ─► headphone amp)
```

## What was removed from Rev A, and why it doesn't matter yet
| Removed | Effect on Proto 1 |
|---|---|
| Battery, BQ24074 charger, TPS63001 and TPS61092 converters | Runs from any USB-C charger or computer port. No switching converters on the board, so less noise near the guitar input |
| FUSB302B port controller | Two 5.1 kΩ resistors on CC make any USB-C source supply 5 V |
| microSD | Impulse responses / presets live in the Daisy's 8 MB QSPI flash |
| Line out jack | The headphone jack drives line inputs too (turn the volume down) |
| USB data to the Daisy's USB HS pins | The Daisy's own micro-USB is still there for flashing and USB audio |
| Power switch | Unplug USB to turn it off |

There is no QFN left: the smallest package is the TSSOP-14 headphone amp (0.65 mm pitch), so the whole board can be hand-soldered with an iron and flux.

## Key design decisions
- **Power.** USB-C VBUS goes through an SS14 Schottky to +5V, which feeds the Daisy VIN (about 4.6 V after the diode; the Daisy's own regulator makes its 3.3 V). The diode stops the Daisy's micro-USB from back-feeding the USB-C port when both are plugged in. An AP2112K LDO makes +3V3 for the ESP32, the headphone amp and the pull-ups.
- **Guitar input.** About 1.1 MΩ input impedance, a C0G coupling cap (no microphonics), a BAV99 clamp and a CMOS op-amp with picoamp input bias. Gain is ×1; fit R12 for ×2. The tip is shorted to ground when nothing is plugged in.
- **Headphone amp (TPA6138A2).** Wired from TI's datasheet (SLOS704B): inverting gain −1 with 10 kΩ / 10 kΩ, 100 pF across the feedback resistor (roll-off around 160 kHz), + inputs to ground, 2.2 µF input coupling, 1 µF flying cap, 2.2 µF on VSS, 2.2 µF + 10 µF on VDD behind a ferrite (TI recommends an LC filter in noise-sensitive designs). UVP is left open (internal pull-up). MUTE is active-low and pulled down, so the amp stays silent until the Daisy drives `HP_EN` high. The outputs are ground-referenced: no output capacitors and no pop.
- **Plug detect.** The jack's tip switch pulls `HP_DET` low when nothing is plugged in; firmware should keep the amp muted then.
- **Bluetooth.** The ESP32 runs BLE for the phone app and sends settings to the Daisy over UART. The ESP32 also receives Bluetooth music (A2DP) from the phone and sends it over I2S to SAI2: the ESP32 is the I2S master (usually 44.1 kHz) and the H7 resamples to 48 kHz and mixes it with the guitar at the "Bluetooth music level" setting. Pair for music in the phone's own Bluetooth settings while the pairing window is open. The Daisy can reset the ESP32 (`ESP_EN`, open-drain) and hold `ESP_IO0`. The ESP32's built-in bootloader only listens on UART0, which goes to J4, not to the Daisy, so firmware is flashed through J4 (see below). Updating the ESP32 through the Daisy or over Bluetooth later needs an OTA routine in the ESP32 firmware itself.
- **Flashing the ESP32 (J4).** Use a 3.3 V USB-serial adapter (CP2102 / CH340 / FT232 set to 3.3 V) and power the board from USB-C (J4 has no 3.3 V pin). Wire adapter GND → J4-1, adapter RX → J4-2 (ESP TX), adapter TX → J4-3 (ESP RX). Hold BOOT (SW3), tap RESET (SW4), release BOOT, then flash with Arduino / PlatformIO / esptool and press RESET. The Daisy must leave pins 29/30 as inputs while you do this.

### Daisy Seed pin map (checked against Daisy Seed datasheet v1.0.5)
| Pin | Daisy | Use | | Pin | Daisy | Use |
|---|---|---|---|---|---|---|
| 8 / 9 | D7 / D8 | BTN_UP / BTN_DN | | 21 | 3V3A | pot reference |
| 10 | D9 PB4 | HP_DET | | 22 | A0 PC0 | VOL_POT |
| 11 | D10 PB5 | HP_EN (amp mute) | | 24–26 | PB1, PA7, PA6 | LED R / B / G (TIM3 PWM) |
| 14 / 15 | D13 / D14 | USART1 TX→ESP IO16, RX←ESP IO17 | | 29 / 30 | PA5 / PA4 | ESP_EN / ESP_IO0 |
| 16 | AUDIO_IN_L | guitar | | 32 / 34 / 35 | PA0 / PG9 / PA2 | SAI2 SD_B / FS_B / SCK_B ← ESP IO22 / IO25 / IO26 |
| 18 / 19 | AUDIO_OUT L/R | headphone amp | | 33 | PD11 SAI2_SD_A | → ESP IO35 (spare data line) |
| 20, 40 | AGND, DGND | ground | | 39 | VIN | +5V |
| | | | | 38 | 3V3D | **not connected** |

Free for later: D0–D6, D11/D12 (I2C1), A1, A5, A6, D29/D30 (USB HS).

## How the files are made, and how they're checked
The schematic is generated from [tools/design.py](tools/design.py), using the stock KiCad 10 symbols. The custom symbols are the Daisy Seed and the TPA6138A2 (not in the KiCad library; pinout from TI's datasheet).

```bash
cd tools && python3 gen_sch.py && python3 verify.py && python3 gen_bom.py
```

`verify.py` exports the netlist with `kicad-cli` and checks that every one of the 221 pin connections lands on the intended net (51 nets, 77 symbols). On the current files, the netlist matches and KiCad's ERC reports 0 errors and 0 warnings.

Every pin connects through a net label or power symbol rather than drawn wires (a netlist-style layout). This is fully editable in KiCad. Once you start hand-editing in KiCad, stop regenerating, or your edits will be overwritten.

## PCB layout
The board is generated too: footprint positions come from [tools/placement.py](tools/placement.py), a small grid router does the tracks, and KiCad pours the planes and runs the DRC.

```bash
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
python3 tools/make_fps.py        # project footprints (kicad/amp_board/rev_a/guitar_amp.pretty)
$KPY tools/pcb_place.py          # place parts, assign nets (this wipes the routing)
tools/route_all.sh               # route; retries with different net orders until nothing is left open
$KPY tools/pcb_finish.py         # tracks, vias, planes, silkscreen, zone fill (only on a freshly placed board)
python3 tools/gen_digikey.py     # DigiKey order list
```

| | |
|---|---|
| Size / stack-up | 88 × 60 mm, 4 layers: top = signals + GND pour, inner 1 = solid GND, inner 2 = +3V3 plane, bottom = signals + GND pour |
| Rules | 0.2 mm tracks (0.5 mm power), 0.15 mm clearance, vias 0.6 mm with 0.3 mm drill, all parts on top |
| Floor plan | Guitar jack on the left edge with the buffer above it; headphone amp and phones jack on the top edge; Daisy Seed across the middle with the LDO and small parts underneath; pot, LED and preset buttons bottom-left; ESP32 at the bottom with its antenna overhanging the edge by about 6.5 mm; USB-C on the right edge |
| DRC (KiCad 10) | 0 violations, 0 unconnected, 0 schematic-parity issues. The three silkscreen checks are set to "ignore" (dense board) |

Things to know about this layout:
- It is auto-routed. Connectivity and clearances are checked by KiCad, but the audio area around the headphone amp (U3) deserves a look by eye before ordering.
- About a dozen reference designators did not fit on the silkscreen and are on the F.Fab layer only; print F.Fab as the assembly drawing.
- 4 layers is kept for the solid ground plane under the 1 MΩ guitar input and next to the ESP32 radio. For 5 small boards it typically costs only a few dollars more than 2 layers.
- Once you edit the board by hand in KiCad, stop running these scripts on it, or your edits are overwritten.
- **3D models.** `kicad/amp_board/rev_a/guitar_amp.3dshapes/` holds the manufacturer STEP models for the Neutrik NMJ4HCD2 guitar jack and the Alps RK09K1130A5R pot (downloaded through SamacSys: fine to use in your own boards, not to redistribute as a library). The project footprints `guitar_amp:Jack_6.35mm_Neutrik_NMJ4HCD2_Horizontal` and `guitar_amp:Potentiometer_Alps_RK09K_Single_Vertical` are KiCad's footprints with these models attached; pads are unchanged. The pot model's pins line up, but its frame legs don't match Alps's 7 mm slot spacing, so treat the pot model as approximate.

## ⚠️ Before you order PCBs
1. **Buy the connectors first and measure them.** The footprints are standard KiCad ones (GCT USB4135-GF-A surface-mount USB-C, CUI SJ1-3525N, Neutrik NMJ4HCD2, 5 mm RGB LED with staggered pins). Lookalikes often have different pinouts or pad layouts.
2. **Check the BAV99 pinout** against your supplier's datasheet: pin 1 = anode → GND, pin 2 = cathode → +5VA, pin 3 = common. The RGB LED is wired for the Kingbright WP154A4SEJ3VBDZGW/CA pin order: 1 red, 2 common anode, 3 blue, 4 green; check yours if you substitute it. Blue and green need about 3.3 V (typ) to light, so on the 3.3 V rail they will be much dimmer than red: fine as a status light, not a bright one.
3. **Not checked:** whether the Daisy Seed's audio outputs carry a DC offset. The 2.2 µF input capacitors block it either way, but they are X7R ceramics; TI suggests electrolytic or high-voltage parts there to keep low-frequency distortion down, so try 25 V or higher X7R parts or swap in electrolytics if you hear it.
4. **Genuine ICs:** buy the TPA6138A2 from LCSC or DigiKey rather than AliExpress.
