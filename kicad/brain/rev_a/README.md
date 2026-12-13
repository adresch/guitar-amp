# Seed module SM1: chip-down Daisy Seed replacement (schematic stage)

A small board that plugs into Proto 1's two 1×20 Daisy Seed sockets in place of the Daisy Seed. It exists to prove that our own STM32H750 board can replace the Daisy **with the same firmware binary**, before the next full revision puts the chips directly on the main board.

Status: **schematic only.** Generated from [design.py](design.py), connectivity verified, ERC clean. No PCB layout, no part stock check yet.

## What's on it

| Block | Part | Why this one |
|---|---|---|
| MCU | STM32H750IBT6, LQFP-176 | Same die and pin set as the Daisy's STM32H750IBK6 (BGA), so libDaisy's pin assignments all exist. No BGA to assemble. |
| SDRAM | 2 × IS42S16160J-6TLI (256 Mbit, 16M×16, TSOP-II-54) | Side by side they make the Daisy's 32-bit, 64 MB bus. libDaisy's config (9 column bits, 13 row bits, 4 banks, CAS 3) is exactly a 16M×16 chip. Any JEDEC 16M×16 TSOP-54 part fits (MT48LC16M16A2P, W9825G6KH). |
| QSPI flash | IS25LP064A-JBLE, SOIC-8 | The Daisy's chip; libDaisy's QSPI driver is written for it. Holds the firmware, presets and IRs. |
| Codec | PCM3060PWR, TSSOP-28 | Hardware mode, no I2C. PD4 is tied low so libDaisy picks its "Seed 2 DFM" (PCM3060) setup. |
| Clock | 16 MHz crystal, 3225 | libDaisy's `HSE_VALUE`. |
| Power | AP7361C-33E (1 A) for 3.3 V digital, LP5907-3.3 (low noise) for 3.3 V analog | VIN comes from the carrier's +5V. The codec's 5 V analog supply is VIN through a ferrite. |
| USB | USB-C on USB FS (PA11/PA12), USBLC6 ESD, SS14 from VBUS to VIN | Flashing and the USB log, like the Daisy's micro-USB. |
| Debug | 2×5 1.27 mm SWD header (optional) | Not needed for flashing. |

The header pinout is the Daisy Seed's (libDaisy `seed::D0`–`D30`). 3V3D (pin 38) and 3V3A (pin 21) are outputs, and VIN (pin 39) is the 5 V input, as on the Daisy.

## Choices that follow from "same firmware"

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
  - Keep the two chips next to the MCU with a short T on the shared address and control lines.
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
