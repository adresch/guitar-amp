# Full board rev B: battery full board with the brain rev B parts on board (schematic)

This is the [rev A full board](../README.md) (battery, charger, microSD, line out, ESP32) without the Daisy Seed. The [brain rev B](../../brain/rev_b/README.md) parts are put down directly on the board in its place: STM32H723, PSRAM, QSPI flash, PCM3060 codec.

Status:
- **Schematic:** first generated from [design.py](design.py), then edited in KiCad (battery protection, charger settings, battery connector; see *Battery and power*). The KiCad files are now the source of truth: design.py, placement.py and `verify.py` describe the generated version and are not kept in sync. ERC: 0 errors, 1 warning (U8 ESP32 symbol differs from the newer KiCad library copy; cosmetic). PDF: [guitar_amp_schematic.pdf](guitar_amp_schematic.pdf) (from the generated version).
- **PCB:** parts placed, not routed ([placement.py](placement.py), [render](board_top.png)). 98 × 80 mm, 4 layers, **all parts on the top side** (single-sided load). DRC: 0 violations and 0 schematic-parity issues; the 499 open connections are the routing still to do.
- Part stock not checked. The passives the brain already chose parts for reuse those parts. The others keep rev A's generic descriptions.

## What changed from rev A

| | Rev A | Rev B |
|---|---|---|
| DSP | Daisy Seed in 2×20 sockets (A1) | STM32H723ZGT6 (U9), 16 MHz crystal, RESET/BOOT buttons (SW6/SW7), SWD header (J9), user LED (D5) |
| Memory | Daisy's 64 MB SDRAM + 8 MB QSPI | 8 MB APS6404L PSRAM on OCTOSPI2 (U10) + 8 MB IS25LP064A on OCTOSPI1 (U11) |
| Codec | Daisy's codec | PCM3060 in hardware mode on SAI1 (U12), same circuit as the brain |
| 3.3 V digital | Daisy's LDO from 5 V | TPS63001 buck-boost (U2), shared with the ESP32, SD card and phones amp |
| 3.3 V analog | Daisy pin 21 | LP5907 (U13) from the 5 V boost: MCU VDDA/VREF+ and the volume pot |
| 5 V boost (U3) | Daisy VIN + guitar buffer | Analog only: PCM3060 VCC (needs 4.5–5.5 V), guitar buffer, LP5907 |
| USB data | Daisy pins 36/37 (PB14/PB15) | PA11/PA12, the H723's only USB port (OTG HS, internal FS PHY) |

Everything else is rev A unchanged, with the same refs and values: charger, converters, USB-C + FUSB302B, microSD, guitar buffer, TPA6132A2, line out, ESP32, buttons, pot and RGB LED.

All the other signals that went to a Daisy pin now go to the MCU pin the Daisy used (libDaisy `seed::D0..D30`), so rev A's firmware pin map carries over. The one exception is the ESP32 audio: it moves from SAI2 to SAI4 on the same pins, because the H723 has no SAI2 (see the brain README).

The 5 V boost stays because the PCM3060 needs 4.5 V or more on VCC. Without the Daisy's 5 V → 3.3 V LDO (about 0.3 W at full load), battery life should improve a lot. The README's phase-2 note estimated about +30 %. Not measured.

**3.3 V budget (TPS63001):** H723 about 0.15 A, ESP32 up to 0.35 A peaks, SD card 0.1 A, memories, codec and phones amp about 0.1 A: around 0.7 A peak. The TPS63001 gives 1.2 A in buck mode and 0.8 A in boost mode (VIN > 2.4 V). That is enough, with little margin when the cell is low. If the bring-up shows brown-outs, move to the TPS63020.

## Battery and power

**Pack:** two bare 21700 cells in a holder behind the board, in parallel (1S2P, about 10 Ah), on two leads to **J1**, a JST XH side-entry header (S2B-XH-A, 3 A per pin). The cells have no protection PCB, so the board protects them.

**Protection (U14, Q3, Q4):** DW01A with two AO3400A N-FETs back to back in the negative lead. The cell's minus is `BATT_N`; the board's GND is the pack minus after the FETs. Q3 (gate = OD) opens on over-discharge (2.4 V) and over-current; Q4 (gate = OC) opens on over-charge (4.3 V). R62 100 Ω + C85 100 nF filter the DW01A supply; R63 1 kΩ is its current-sense input. Over-current trips at 150 mV across Q3 + Q4 (about 60–80 mΩ), so about 2–2.5 A, with short-circuit cut-off at about 1.35 V. The board draws at most about 1.2 A charging and about 1 A playing at a low cell. 2.4 V is below what a 21700 should see: the firmware should switch off at about 3.2 V on the PA3 sense (below).

**Reverse polarity:** Q2 (AO3401A P-FET in the plus lead, gate to GND) stays. In the minus lead, the body diode of Q4 also blocks.

**Charger (U1, BQ24074):** set for the 10 Ah pack.
- R2 `ISET` 750 Ω: 1.19 A fast charge (was 1 kΩ, 0.89 A).
- R3 `ILIM` 1.1 kΩ: 1.41 A input limit (the part's maximum is 1.5 A). The system load takes its share first (power path), so charging slows while playing.
- R4 `TMR` 0 Ω to VSS: **safety timers off**. The longest timer (72 kΩ, 9.6 h nominal, 7.2 h worst case) is shorter than a full charge of 10 Ah at 1.2 A (about 9–10 h), so it would fault mid-charge. Termination (ITERM), the DW01A's 4.3 V over-charge cut-off and the charger's thermal regulation stay in place. Fit 72 kΩ to get the timer back.
- R1 `TS`: fixed 10 kΩ to GND. The pack has no thermistor lead, so the resistor stands in for a 10 kΩ NTC at 25 °C, as the datasheet allows. The charger does not see the cell temperature: keep the pack away from heat while charging.
- Full charge from empty takes about 9–10 h. Charging at 1.2 A from 5 V dissipates about 1.7 W in the BQ24074 at 3.6 V, so it will fold back under thermal regulation. A faster charge needs a switching charger (see open question in HANDOFF.md).

**Battery sense:** R11/R12 1 MΩ/1 MΩ from VBAT to PA3 with C15 100 nF: 4.2 V reads as 2.1 V, well inside the 3.3 V ADC range.

## Floor plan

![top](board_top.png)

It's rev A's layout, 18 mm taller (98 × 80 mm instead of 98 × 62), with every connector on the same edge as rev A:

- **Top band, unchanged from rev A:** guitar buffer, line out, microSD, phones amp and jack.
- **Left edge:** J5 guitar jack, as in rev A.
- **Middle band, where the Daisy was:** the STM32H723 in the middle, with one 100 nF cap at each supply pin in a ring (same scheme as the brain rev B). Every part sits in front of the MCU pins it uses:
  - **Left:** codec (SAI1, pins 1–5), PSRAM (10–14), flash (18–22), crystal (23–24), then the NRST cap, VDDA caps and the LP5907 (25, 32–33). The codec's digital pins face the MCU and its analog pins face the guitar jack. Its passives are lined up next to the pins they serve. The output parts sit at the top, on the way to the phones amp and line out.
  - **Top-right corner:** SWD header next to SWDIO/SWCLK, user LED next to PC7, RESET/BOOT standing along the right edge.
  - **Right:** the 3.3 V buck-boost, the 5 V boost under it, then the I2C and USB_INT pull-ups next to the port controller.
  - **Below:** battery-sense divider at its ADC pin (PA3). PGOOD and CHG_HI resistors between the MCU and the charger. BOOT0 and BOARD_ID resistors right at their pins.
- **Bottom band:** rev A's bottom band moved down 18 mm, nothing changed inside it. Controls, ESP32 (antenna over the bottom edge), charger, battery, power switch, USB-C on the right edge.

The corner under the guitar jack holds only the button pull-ups. It stays free for routing.

Rev A's hand-made USB-C escape (`PREROUTES`) moved down with the connector, so the router can use it.

## Firmware work it needs

The same as the brain rev B: libDaisy port to the H723, OCTOSPI drivers, SAI4 for the Bluetooth audio, and firmware in internal flash. One more change: USB moves to PA11/PA12, on OTG HS with the internal FS PHY.

## Regenerate

From the repo root:

```bash
AMP_DESIGN_DIR=kicad/full_board/rev_b python3 tools/gen_sch.py && AMP_DESIGN_DIR=kicad/full_board/rev_b python3 tools/verify.py
```

PCB (`KPY` = KiCad's bundled python, `/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3`):

```bash
AMP_DESIGN_DIR=kicad/full_board/rev_b $KPY tools/pcb_place.py      # unrouted PCB from placement.py
```

`pcb_place.py` rebuilds the board from scratch, so don't re-run it after hand edits. Once you hand-edit the schematic in KiCad, stop regenerating.
