# Brain rev B: STM32H723 + PSRAM module for Proto 1 (schematic + placement)

A DSP module that plugs into Proto 1's two 1×20 Daisy Seed sockets, with the Daisy Seed pinout. Unlike [rev A](../rev_a/README.md) (a chip-down Daisy copy, parked), it tries the hardware we'd want on the next main board: a newer MCU and an 8 MB PSRAM in place of the SDRAM.

Status:
- **Schematic:** generated from [design.py](design.py), connectivity verified, ERC clean ([brain_schematic.pdf](brain_schematic.pdf)).
- **PCB:** placed ([placement.py](placement.py)) and auto-routed on 4 layers (F.Cu / GND plane / +3V3 plane / B.Cu), [render](brain_top.png). **2 connections left to route by hand:** QSPI_IO2 (U3 pin 19 to U7 pin 3) and CODEC_INR (U8 pin 26 to C44; Proto 1 doesn't use that input). DRC also flags 14 tiny dangling track ends: KiCad's Edit > Cleanup Tracks & Vias removes them.
- **Header signals Proto 1 doesn't use** (D0–D6, D11, D12, D16, D20, D21, D24, D29, D30) are not wired on this board; their header pins stay. SWO is not wired either (optional trace pin).
- Part stock not checked yet.

![top](brain_top.png)

## What's on it

| Block | Part | Notes |
|---|---|---|
| MCU | STM32H723ZGT6, LQFP-144 | 550 MHz, 1 MB flash, 564 KB RAM, two OCTOSPI ports. LDO core supply (2.2 µF on each VCAP). The firmware runs from internal flash. |
| PSRAM | APS6404L-3SQR-SN, 8 MB, SOIC-8 | On OCTOSPI2 (PF0–PF4, PG12), memory-mapped for read **and** write. The H750's QUADSPI can only read in memory-mapped mode, which is why rev A needed SDRAM. Alternate: ESP-PSRAM64H. |
| QSPI flash | IS25LP064A-JBLE, 8 MB, SOIC-8 | On OCTOSPI1, on the Daisy's QSPI pins (PF6–PF10, PG6). Presets and IRs. |
| Codec | PCM3060PWR, hardware mode | Same circuit as rev A and the Daisy Seed 2 DFM, on SAI1 (PE2–PE6). |
| Clock | 16 MHz crystal, 3225 | |
| Power | AP7361C-33E 3.3 V digital, LP5907-3.3 analog, ferrite to the codec's 5 V | VIN from the carrier's +5V or this board's USB-C through an SS14. |
| USB | USB-C on PA11/PA12 (OTG HS, internal full-speed PHY), USBLC6 ESD | Flashing through the ST ROM DFU (hold BOOT, tap RESET) and the USB log. |
| Debug | 2×5 1.27 mm SWD header | Fit it: the firmware port will need a debugger. |

## Carrier compatibility

Every carrier signal lands on the same pin as with the Daisy:

| Proto 1 uses | H750 (Daisy) | H723 (this board) |
|---|---|---|
| ESP32 UART, PB6/PB7 | USART1 | USART1 |
| LED PWM, PB1/PA7/PA6 | TIM3 | TIM3 |
| Volume pot, PC0 | ADC | ADC |
| Buttons, headphone detect/enable | GPIO | GPIO |
| ESP32 Bluetooth audio, PA0/PA2/PG9/PD11 | SAI2 | **SAI4** (no SAI2 on the H723), same pins |
| USB, PA11/PA12 | OTG FS | OTG HS with its built-in FS PHY |

## Firmware work this board needs (not started)

1. Port libDaisy to the H723: clock tree (550 MHz), linker map (firmware in internal flash, no Daisy bootloader), OCTOSPI drivers for the flash and the PSRAM (set `DCR4.REFRESH` so the PSRAM's chip select never stays low over 8 µs), USB on OTG HS.
2. Move the Bluetooth audio receiver from SAI2 to SAI4. SAI4 sits in the D3 domain and uses BDMA, so its buffers must live in SRAM4.
3. Fit the memory: the effect-buffer pool shrinks from 8 MB to what 8 MB of PSRAM allows, with the IR library alongside. A worst-case preset needs about 2 MB. Internal RAM is 564 KB instead of 1 MB, so the convolution buffers move too.

## Floor plan

All SMD parts are on the top side (single-sided load). The header rows are the only through-hole parts, with their plastic under the board ([Brain_Header](brain.pretty/Brain_Header.kicad_mod)). The coordinates are Proto 1's own, so J1 sits exactly on A1's socket holes.

- **Above the top header row:** the MCU with a decoupling cap at each supply pin. On its left: the PSRAM, flash and crystal, next to the MCU pins they use. On its right: the SWD header, RESET and BOOT buttons, and the LED.
- **Between the rows, left:** the codec and its analog parts, right under the header's audio pins (16–19).
- **Between the rows, middle:** both LDOs and the USB Schottky.
- **Between the rows, right end:** the USB-C, facing right like the Daisy's micro-USB, with its ESD part.

**Bench-only.** The LQFP-144 with its caps needs about 26 mm above the top row. That's more than the case leaves, so the board overhangs Proto 1's top edge by 13.4 mm and the lid won't close with this module plugged in. Next to the rows the left edge steps in, so the carrier's ESP32 BOOT/RESET buttons (SW3/SW4) stay reachable.

Routing: 4 layers (signal / ground / power / signal). Keep the PSRAM's 6 traces short, with a 22 Ω series resistor at the MCU's clock pin. Keep the codec's analog side over unbroken ground, away from the USB and the PSRAM.

## Regenerate

From the repo root:

```
AMP_DESIGN_DIR=kicad/brain/rev_b python tools/gen_sch.py      # schematic
AMP_DESIGN_DIR=kicad/brain/rev_b python tools/verify.py       # netlist == design.py
AMP_DESIGN_DIR=kicad/brain/rev_b <KiCad python> tools/pcb_place.py   # unrouted PCB from placement.py
AMP_DESIGN_DIR=kicad/brain/rev_b SEED=16 <KiCad python> tools/pcb_route.py  # router (net order seed 16 was the best of 24)
AMP_DESIGN_DIR=kicad/brain/rev_b <KiCad python> tools/pcb_finish.py      # tracks, planes, silkscreen
```

`pcb_place.py` rebuilds the board from scratch, so don't re-run it after hand routing.
