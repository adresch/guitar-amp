# Seed module SM1: chip-down Daisy Seed replacement (placed and routed, bench-only)

A small board that plugs into Proto 1's two 1×20 Daisy Seed sockets in place of the Daisy Seed. It exists to prove that our own STM32H750 board can replace the Daisy **with the same firmware binary** (one binary runs on both; it detects this board at boot), before the next full revision puts the chips directly on the main board.

Status: **parked; PCB placed and auto-routed, 16 connections left to route by hand.** Superseded by [rev B](../rev_b/README.md) (STM32H723 + PSRAM). Kept as the fallback "known to work" option. Generated from [design.py](design.py), connectivity verified, ERC clean. No part stock check yet.

- **PCB:** [placement.py](placement.py), 4 layers (F.Cu / GND plane / +3V3 plane / B.Cu), [top](seed_module_top.png) / [bottom](seed_module_bottom.png) renders. Bench-only: the LQFP-176 and the SDRAM above it make the board overhang Proto 1's top edge by 38.8 mm. The Daisy pinout spreads the FMC bus over all four sides of the MCU, so the SDRAM lines are the hard part on two signal layers. DRC: 0 violations; unrouted (best of 32 net orders, seed 2): CODEC_VCOM, QSPI_IO2, D22, FMC_A1, FMC_A7, FMC_D0, FMC_SDNWE, FMC_A0, BOOT0, D9, FMC_A6, FMC_A12, FMC_A4, +3V3A, FMC_D9, FMC_SDCKE0.
- **Header signals Proto 1 doesn't use** (D0-D6, D11, D12, D16, D20, D21, D24, D29, D30) are not wired on this board; their header pins stay. SWO is not wired either (optional trace pin).
- Rebuild: `AMP_DESIGN_DIR=kicad/brain/rev_a` + KiCad python: `tools/pcb_place.py`, `SEED=2 tools/pcb_route.py`, `tools/pcb_finish.py`. `pcb_place.py` rebuilds the board from scratch, so don't re-run it after hand routing.

## What's on it

| Block | Part | Why this one |
|---|---|---|
| MCU | STM32H750IBT6, LQFP-176 | Same die and pin set as the Daisy's STM32H750IBK6 (BGA), so libDaisy's pin assignments all exist. No BGA to assemble. |
| SDRAM | 1 × AS4C16M16SA-6TIN (Alliance, 256 Mbit, 16M×16, TSOP-II-54): 32 MB on a 16-bit bus | The 16-bit TSOP version of the Daisy's AS4C16M32MSA (512 Mbit ×32, BGA), and the part libDaisy's `sdram.h` is written for. Same layout (9 column bits, 13 row bits, 4 banks, CAS 3); only the bus width differs. The firmware uses 8.75 MB. Plain 3.3 V SDR SDRAM, as on the Daisy (the H7 can't drive DDR/LPDDR). Alternates: IS42S16160J-6TLI, MT48LC16M16A2P-6A, W9825G6KH-6. |
| QSPI flash | IS25LP064A-JBLE, SOIC-8 | The Daisy's chip; libDaisy's QSPI driver is written for it. Holds the firmware, presets and IRs. |
| Codec | PCM3060PWR, TSSOP-28 | Hardware mode, no I2C. PD4 is tied low so libDaisy picks its "Seed 2 DFM" (PCM3060) setup. |
| Clock | 16 MHz crystal, 3225 | libDaisy's `HSE_VALUE`. |
| Power | AP7361C-33E (1 A) for 3.3 V digital, LP5907-3.3 (low noise) for 3.3 V analog | VIN comes from the carrier's +5V. The codec's 5 V analog supply is VIN through a ferrite. |
| USB | USB-C on USB FS (PA11/PA12), USBLC6 ESD, SS14 from VBUS to VIN | Flashing and the USB log, like the Daisy's micro-USB. |
| Debug | 2×5 1.27 mm SWD header (optional) | Not needed for flashing. |

The header pinout is the Daisy Seed's (libDaisy `seed::D0`–`D30`). 3V3D (pin 38) and 3V3A (pin 21) are outputs, and VIN (pin 39) is the 5 V input, as on the Daisy.

## Choices that follow from "same firmware"

- **SDRAM bus width (firmware change, not done yet).** libDaisy always starts the SDRAM as 32-bit (`src/dev/sdram.cpp`). This board ties **PD4 and PH6 low**: libDaisy only reads PD4 (it stops there and picks the PCM3060 setup), and no Daisy Seed grounds both. Our `main.cpp` will check both pins after `hw.Init()`. If both are low, it re-initialises the FMC for a 16-bit bus and clears the SDRAM variables again, before anything uses them. libDaisy stays unmodified, and the same binary still runs on a Daisy Seed.

- **Codec selection.** libDaisy reads PD3/PD4/PD5/PH6 at boot to pick the codec setup. Tying PD4 low (R through a 0 Ω jumper) gives the PCM3060 path:
  - SAI1 A transmits on PE6 to DIN; B receives on PE3 from DOUT; MCLK PE2, BCK PE5, LRCK PE4.
  - PB11 drives the PCM3060's de-emphasis pin low.
- **PCM3060 hardware mode** (TI SLAS533B):
  - MODE pulled up with 220 kΩ: parallel control and single-ended outputs.
  - FMT low: 24-bit I2S. IFMD low: ADC and DAC are both slaves.
  - RST held high; its internal power-on reset does the rest.
  - The ADC and DAC clock pins are tied together, since one SAI drives both.
- **Audio levels.** These follow from the PCM3060 running at about 4.6 V:
  - Inputs: about 2.8 Vpp full scale, 10 kΩ input impedance, AC-coupled.
  - Outputs: single-ended, about 3.7 Vpp full scale, AC-coupled through 100 Ω.
- **Bootloader.** The H750's 128 KB of internal flash holds Electrosmith's bootloader (`firmware/third_party/libDaisy/core/dsy_bootloader_v6_4-*.bin`, MIT). The firmware runs from QSPI-loaded RAM, as on the Daisy.

## Flashing a new module

1. Hold **BOOT**, plug in USB-C (or tap **RESET**), then release BOOT. The ST ROM DFU appears.
2. Flash the Daisy bootloader to `0x08000000` with libDaisy's `make program-boot` (or `dfu-util -a 0 -s 0x08000000:leave -D dsy_bootloader_v6_4-intdfu-2000ms.bin`).
3. From then on it behaves like a Daisy Seed: `make program-dfu`, `tools/remote_flash.sh`, the `dfu` USB command, COM-port logging.

## Check before layout

- **Codec supply margin.** The PCM3060 needs VCC ≥ 4.5 V. The carrier's +5V is USB minus its SS14 Schottky drop, about 4.6 V. Measure it on Proto 1 under load. If it's too tight, feed the codec from a 5 V boost or swap the carrier's Schottky for an ideal diode.
- **Crystal part number.** Pick a 16 MHz, CL 10 pF, 3225 crystal; the 12 pF load capacitors assume CL 10 pF.
- **Stock and LCSC numbers** for every part, especially the STM32H750IBT6 and the SDRAM. LCSC's search pages need a browser.
- **Mechanical fit.** The module will be larger than the Daisy (about 35 × 60 mm, to be confirmed in layout). Check the clearance over Proto 1's parts near the sockets and inside the enclosure.

## Layout notes (next step)

- 4-layer board: signal / GND / 3.3 V / signal.
- The SDRAM bus runs at about 100 MHz:
  - Keep the chip next to the MCU, on the same side.
  - Match address/control lengths within about 10 mm.
  - Put the 22 Ω series resistor on SDCLK at the MCU.
- One 100 nF capacitor right at every MCU VDD pin and every SDRAM VDD/VDDQ pin.
- Keep the codec's analog side (VIN/VOUT, VCOM, +5VA) away from the SDRAM and the USB lines, over unbroken ground.

## Regenerate

From the repository root (any Python 3; KiCad 10 on macOS or Windows):

```
AMP_DESIGN_DIR=kicad/brain/rev_a python tools/gen_sch.py
AMP_DESIGN_DIR=kicad/brain/rev_a python tools/verify.py
kicad-cli sch erc kicad/brain/rev_a/seed_module.kicad_sch
```
