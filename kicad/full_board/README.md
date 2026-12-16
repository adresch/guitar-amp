# Pocket guitar headphone amp — Rev A (Daisy Seed carrier)

> **Rev B** ([rev_b/](rev_b/README.md)) is this board with the brain rev B parts (STM32H723 + PSRAM + PCM3060) on board instead of the Daisy Seed. Schematic done, parts placed (not routed).

Rev A is a **carrier board for the Daisy Seed**. The Seed plugs into two 1×20 sockets and supplies the STM32H750, the 24-bit codec, 64 MB SDRAM and 8 MB QSPI flash. The carrier adds everything else: guitar input buffer, headphone amp, line out, USB-C with charging, the ESP32, microSD, and the controls.

| What | Where |
|---|---|
| KiCad 10 project (open this) | [kicad/guitar_amp.kicad_pro](kicad/guitar_amp.kicad_pro) |
| Schematic PDF | [kicad/guitar_amp_schematic.pdf](kicad/guitar_amp_schematic.pdf) |
| PCB (98 × 62 mm, 4 layers, routed) | [kicad/guitar_amp.kicad_pcb](kicad/guitar_amp.kicad_pcb) |
| DigiKey part numbers | [bom/guitar_amp_DigiKey.csv](bom/guitar_amp_DigiKey.csv) |
| Component placement (edit this to move parts) | [tools/placement.py](tools/placement.py) |
| Order list (Excel, with live qty/cost formulas) | [bom/guitar_amp_BOM.xlsx](bom/guitar_amp_BOM.xlsx) |
| Same as CSV | [bom/guitar_amp_BOM.csv](bom/guitar_amp_BOM.csv) |
| Design source (all parts + pin→net) | [tools/design.py](tools/design.py) |

## Block diagram

```
 Guitar 1/4" ─► 1.1 MΩ buffer (MCP6022) ─► Daisy AUDIO_IN_L ┐
                                                            │  Daisy Seed (STM32H750 + codec)
 ESP32-WROOM-32E ── I2S (BCK/WS/DATA) ─► SAI2 block B ──────┤   amp models / IRs / FX / USB audio
   A2DP sink, BLE ── UART 921600 ────► USART1 ─────────────┤
 microSD ── SDMMC1 4-bit ──────────────────────────────────┤
 Vol pot, 2 buttons, RGB LED ──────────────────────────────┘
 Daisy AUDIO_OUT L/R ─┬─► TPA6132A2 (DirectPath) ─► 3.5 mm phones (with plug detect)
                      └─► 10 µF + 100 Ω ───────────► 3.5 mm line out
 USB-C ─┬─ D+/D- (ESD) ─► Daisy USB HS pins 36/37 (USB audio device)
        ├─ CC ─► FUSB302B (I2C)  ── phase 2: host / FSA4480 analog accessory
        └─ VBUS ─► BQ24074 power path ─► VSYS ─┬─► TPS63001 buck-boost ─► +3V3
                      │                        └─► TPS61092 boost ─► +5V (Daisy VIN) ─► ferrite ─► +5VA
                     1S Li-ion 3000+ mAh
```

## Key design decisions
- **Power.** The Daisy Seed's VIN needs 4–17 V, so a 1S cell (3.0–4.2 V) can't feed it directly. A 5 V boost drives it, and the Daisy's own LDO makes its 3.3 V. Separately, a buck-boost supplies 3.3 V to the ESP32, SD card and headphone amp across the whole battery range. Both converters run in forced-PWM mode, so they don't produce audible low-frequency noise at light load.
- **Power switch.** The slide switch drives the converter enable pins instead of disconnecting the battery, so the cell charges while the unit is off. The red charge LED runs straight from the charger, so it works with the MCU off.
- **Charge current.** By default the BQ24074 input limit is USB-default 500 mA. If the FUSB302 detects a 1.5 A or 3 A Type-C source, firmware sets `CHG_HI` (D21) and the limit rises to 1.34 A. Charge current is 0.89 A.
- **FUSB302B is powered from VSYS, so it is always on.** It starts up with Rd pull-downs on CC, so a "dumb" USB-C charger still supplies 5 V even when the MCU is off or the battery is flat.
- **Battery polarity.** Q2 (AO3401A P-FET) sits in series with the battery, so a pack with a reversed JST lead does not destroy the charger.
- **Guitar input.** About 1.1 MΩ input impedance, a C0G coupling cap (no microphonics), a BAV99 clamp and a CMOS op-amp with picoamp input bias. Gain is ×1; fit R32 for ×2. The tip is shorted to ground when nothing is plugged in.
- **Headphones.** The TPA6132A2 has a ground-referenced output, so it needs no big output caps and doesn't pop. It is enabled by `HP_EN` only after the plug-detect switch shows headphones are plugged in.
- **Bluetooth audio path.** The ESP32 is the I2S master at 44.1 kHz and the H7's SAI2 is the slave. **Resample to 48 kHz in H7 firmware.** The H7 can reset the ESP32 and put it into boot mode (`ESP_EN`, `ESP_IO0`, configured open-drain), so the phone app can update the ESP32 firmware through the H7 later.

### Daisy Seed pin map (checked against Daisy Seed datasheet v1.0.5)
| Pin | Daisy | Use | | Pin | Daisy | Use |
|---|---|---|---|---|---|---|
| 1 | D0 PB12 | USB_INT_N (FUSB302) | | 22 | A0 PC0 | VOL_POT |
| 2–7 | D1–D6 | microSD SDMMC1 | | 23 | A1 PA3 | VBAT_SENSE (÷2) |
| 8 / 9 | D7 / D8 | BTN_UP / BTN_DN | | 24–26 | PB1, PA7, PA6 | LED R/G/B (TIM3 PWM) |
| 10 | D9 PB4 | HP_DET | | 27 | A5 PC1 | PGOOD_N |
| 11 | D10 PB5 | HP_EN | | 28 | A6 PC4 | CHG_HI |
| 12 / 13 | D11 / D12 | I2C1 SCL/SDA | | 29 / 30 | PA5 / PA4 | ESP_EN / ESP_IO0 |
| 14 / 15 | D13 / D14 | USART1 TX→ESP IO16, RX←ESP IO17 | | 32 / 34 / 35 | PA0 / PG9 / PA2 | SAI2 SD_B / FS_B / SCK_B ← ESP IO22 / IO25 / IO26 |
| 16 | AUDIO_IN_L | guitar | | 33 | PD11 SAI2_SD_A | → ESP IO35 (spare data line) |
| 18 / 19 | AUDIO_OUT L/R | phones + line out | | 36 / 37 | PB14 / PB15 | USB-C D− / D+ |
| 21 | 3V3A | pot reference | | 38 | 3V3D | **not connected** |

## How the files are made, and how they're checked
The schematic is generated from [tools/design.py](tools/design.py), using the stock KiCad 10 symbols (so IC pinouts come from the KiCad library). The only custom symbol is the Daisy Seed.

```bash
cd tools && python3 gen_sch.py && python3 verify.py && python3 gen_bom.py
```

`verify.py` exports the netlist with `kicad-cli` and checks that every one of the 404 pin connections lands on the intended net (84 nets, 128 symbols). On the current files, the netlist matches and KiCad's ERC reports 0 errors and 0 warnings.

Every pin connects through a net label or power symbol rather than drawn wires (a netlist-style layout). This is fully editable in KiCad. Once you start hand-editing in KiCad, stop regenerating, or your edits will be overwritten.

## PCB layout
The board is generated too: footprint positions come from [tools/placement.py](tools/placement.py), a small grid router does the tracks, and KiCad pours the planes and runs the DRC.

```bash
KPY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3
python3 tools/make_fps.py        # project footprints (kicad/guitar_amp.pretty)
$KPY tools/pcb_place.py          # place parts, assign nets (this wipes the routing)
tools/route_all.sh               # route; retries with different net orders until nothing is left open
$KPY tools/pcb_finish.py         # tracks, vias, planes, silkscreen, zone fill
python3 tools/gen_digikey.py     # DigiKey order list
```

| | |
|---|---|
| Size / stack-up | 98 × 62 mm, 4 layers: top = signals + GND pour, inner 1 = solid GND, inner 2 = +3V3 plane, bottom = signals + GND pour |
| Rules | 0.2 mm tracks (0.5 mm power), 0.15 mm clearance, vias 0.6 mm with 0.3 mm drill, all parts on top |
| Floor plan | Guitar jack and buffer on the left, Daisy Seed across the middle with both converters underneath it, phones and USB-C on the right edge, line out and microSD on the top edge, ESP32 at the bottom with its antenna overhanging the edge by about 6.5 mm |
| DRC (KiCad 10) | 0 violations, 0 unconnected, 0 schematic-parity issues. The three silkscreen checks are set to "ignore" (dense board) |

Things to know about this layout:
- It is auto-routed. Connectivity and clearances are checked by KiCad, but the power paths around U1, U2 and U3 deserve a look by eye before ordering.
- About 30 reference designators did not fit on the silkscreen and are on the F.Fab layer only; print F.Fab as the assembly drawing.
- The USB-C data pins use a hand-made escape (see `PREROUTES` in `placement.py`).
- Once you edit the board by hand in KiCad, stop running these scripts on it, or your edits are overwritten.

## ⚠️ Before you order PCBs
1. **Buy the connectors first and measure them.** The footprints are standard KiCad ones (HRO TYPE-C-31-M-12, CUI SJ1-3525N/3523N, Neutrik NMJ4HCD2, Hirose DM3D microSD, C&K PCM12, 5 mm RGB LED with staggered pins). AliExpress lookalikes often have different pinouts or pad layouts.
2. **Check the BAV99 pinout** against your supplier's datasheet: pin 1 = anode → GND, pin 2 = cathode → +5VA, pin 3 = common. The RGB LED footprint expects R / common anode (long lead) / G / B; if yours is R / A / B / G (the Kingbright part in the DigiKey list is), swap green and blue in firmware. Blue and green run close to their forward voltage on 3.3 V, so expect them to be dimmer than red.
3. **Battery:** use a pack with a protection PCB, and check its JST polarity.
4. **Not yet checked against a datasheet:** the TPA6132A2 non-inverting inputs are tied straight to GND for single-ended use. Its SGND pin goes to the ground plane, not by a dedicated track to the headphone jack sleeve.
5. **Genuine ICs:** TI and onsemi parts on AliExpress may be fake. Buying U1, U2, U3, U5 and U7 from LCSC is safer.

## Phase 2 (not in Rev A)
- **USB-C headphones.** Digital needs USB host mode on the same HS port, which the FUSB302 already supports for role control. It also needs a VBUS source switch plus a way to stop the charger from feeding itself. Analog accessory mode needs an FSA4480 on D+/D−/SBU; SBU1/2 are already brought out to J3.
- **Custom board without the Daisy.** Put the STM32H750 or H7B0 and a codec down directly and power them from the 3.3 V buck-boost. That removes the 5 V boost and the Daisy's LDO loss, worth roughly +30 % battery life.
- **Battery estimate (Rev A):** about 1.1–1.3 W total, so roughly 9–10 h on 3000 mAh with Bluetooth streaming and 12 h or more with Bluetooth idle. If you want a guaranteed 10 h or more with streaming, use a 3500–4000 mAh cell.
