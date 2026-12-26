# Handoff: full board rev B (battery, floor plan, routing)

Brief: battery for 2 bare 21700 cells (1S2P, 2 leads), redo the floor plan (top side only, 4 layers, about the pack's size), route everything, README + fab.json. See the thread brief for the full list.

## Decisions made
- KiCad files are the source of truth. design.py / placement.py / verify.py describe the generated version and are not kept in sync (README says so).
- Protection: DW01A (U14, the fab's stock C351410) + 2× AO3400A (Q3 discharge, Q4 charge, C20917) in the minus lead. New net `BATT_N` = cell minus (J1.2). GND = pack minus after the FETs. R62 100 Ω / C85 100 nF supply filter, R63 1 kΩ CS. PWR_FLAGs on PROT_VCC and BATT_N.
- J1: JST XH side-entry S2B-XH-A (C157931), footprint `Connector_JST:JST_XH_S2B-XH-A_1x02_P2.50mm_Horizontal`.
- Charger kept (BQ24074) pending the person's answer: R2 750 Ω (1.19 A), R3 1.1 kΩ (1.41 A in), R4 0 Ω (timers off), R1 10 kΩ TS fixed (already there). No NTC footprint added.
- Q2 reverse-polarity P-FET and the R11/R12 divider are kept (4.2 V → 2.1 V at PA3).

## State (2026-12-16)
- Schematic: done for power. ERC 0 errors, 1 warning (U8 ESP32 lib_symbol_mismatch, appeared once the stock libraries loaded; cosmetic).
- Board: updated from the schematic. The 6 new footprints sit at the origin (outside the outline), J1 has its new footprint. Not placed, not routed.
- README: *Battery and power* section written. Floor plan and stackup sections still describe the old 98 × 80 mm plan.
- Environment fix: the Backplane KiCad 10.99 global sym-lib-table pointed at `.kicad_sym` files but that runtime ships `.kicad_symdir` folders, so no stock symbol could be placed. Fixed `~/Library/Preferences/kicad/10.99/sym-lib-table` (backup at /tmp/sym-lib-table.10.99.bak, may be gone after reboot). The headless api-server has to be restarted to reread the table.
- Floor-plan sizing: real part area ≈ 4550 mm² (ESP32 counted as the module + antenna strip, not its keepout courtyard). Single-sided hand assembly needs about 60–65 % fill → ≈ 7000 mm². The 45 × 72 mm pack footprint (3240 mm²) cannot hold it.

## Milestone 1 — charger done (2026-12-16, rev B thread 2)
- U1 = BQ25616RTWR (fab stock C2866447), drawn from the TI app diagram: L3 1 uH PNR4020-1R0M, C86 47 nF BTST, C87 4.7 uF REGN, C88 10 uF PMID, C1 1 uF VBUS (50 V), C2 10 uF SYS, C4 10 uF BAT. VAC tied to VBUS, ACDRV/D+/D-/VSET open (D+/D- open = unknown adapter -> ILIM pin; VSET open = 4.208 V), OTG and CE to GND.
- ICHG R2 240 R = 2.82 A. TS: R64 10k REGN-TS + R1 10k TS-GND (25 C emulation).
- ILIM: R3 1k = 0.48 A default (MCU off); Q1 (CHG_HI, PC4, same pin as before) adds R65 470 R -> 1.5 A; Q5 (new CHG_3A, PB0) adds R66 330 R -> 2.9 A. R67 100k gate pull-down.
- STAT -> D1 charge LED (from VSYS) and, through D6 1N4148WS + R68 10k to 3V3, to PC5 (new global CHG_STAT). PG -> PGOOD_N PC1 unchanged.
- Protection: DW01A has no charge over-current detection (only discharge 150 mV), so 3 A charging cannot trip it. Q3/Q4 -> CJK8804 (19 mOhm max @2.5 V) so the discharge trip is >= 2.7 A worst case (hot, low cell), ~6 A typ. Q2 -> ESS2022A SOIC-8 P-FET (21 mOhm max @2.5 V) for the 3 A path.
- Symbol: SamacSys BQ25616RTWR (lib/BQ25616RTWR.kicad_sym, nick BQ25616) copied with typed pins into guitar_amp.kicad_sym via localsym.
- The sheet's POWER TREE note lost its two charger lines (kicad_edit cannot add text); README has the content.

## Milestone 2 — floor plan done (2026-12-16, rev B thread 2)

- Board stays **98 × 80 mm** (x 60–158, y 50–130), **4 layers** (F/In1/In2/B, 1.6 mm). Every part is on the top side. 90 × 72 mm was too small for the connector set plus the ESP32 antenna overhang; 6 layers aren't needed.
- DRC on placement: **0 violations, 0 parity issues**, 499 unconnected items (no copper yet). ERC: 0 errors (1 pre-existing U8 lib_symbol_mismatch warning).
- Charger cluster (around U1 BQ25616 at 130.5,111.5, rot 270): input/PMID/REGN/BTST caps C1/C88/C87/C86 on the right side; L3 below the SW pins (130.7,116.7); C3 22 µ at (134.8,117.2); ILIM/ISET/TS parts R1/R2/R3/R64/R65/R66/Q5 on the left and top; STAT/PG parts D1/D6/R8/R9/R68/Q1/R6/R67 above.
- Battery: **J1 is now the vertical JST XH B2B-XH-A (C158012, basic)** at (124.1,125.3). The horizontal S2B could not stay inside the edge without hitting L3/J8/C40-42 or the antenna keepout. Protection is next to it: Q3 (131.4,121.3), Q4 (131.4,125.6), U14 DW01A (135.9,121.4), R62/C85 below U14, R63 (139.6,121.2). Reverse-polarity FET Q2 ESS2022A (SOIC-8) at (140.4,116.0), between the charger and J2/U4.
- U1 footprint changed to `Texas_RTW_WQFN-24-1EP_4x4mm_P0.5mm_EP2.7x2.7mm` (no built-in vias): the ThermalVias version has 0.2 mm drills, below the board's 0.3 mm minimum. **Routing must add about 5 GND vias (0.3 mm drill) in the exposed pad.**
- ESP32 buttons: SW4 BOOT (66,93.5) and SW5 RESET (66,100.5) on the left edge, turned to rot 0 to clear J5's TN pad. Their RCs R46/R45/C39 sit at x 72.4–74.4. R23/R24 moved to y 108.3.
- Silkscreen: the reference texts of the parts first placed from the origin (C85, R62, R63, Q2, L3, D6, Q5, C88, R64–R68, U14, Q4 …) are still sitting near (0,0), off the board. Re-seat them to their footprints in the silk cleanup pass (KiCad: select all → "Reset text positions", or IPC).

### What's left (routing thread)
1. Netclasses: add a high-current class (≥1.0 mm, or pours) for VBUS, PMID, CHG_SW, VSYS, VBAT, VBAT_RAW, BATT_N, PROT_MID. Make the USB D+/D- a 90 Ω pair (about 0.25/0.2 mm over In1 GND on the 1.6 mm stackup; check with the stackup calculator).
2. In1 solid GND, In2 power (VSYS/+3V3/+5VA islands), with stitching vias along the edges and around the switchers. Keep the antenna keepout clear on all layers.
3. Route short SAI (U9↔U12) and OCTOSPI (U9↔U10/U11) runs; the charger power loop is VBUS→C1/C88→U1→L3→C3 on the top layer.
4. Reach DRC 0/0/0, then do the kistack:kicad-pcb review, the silk cleanup, the README (charger, firmware CHG_HI/CHG_3A/CHG_STAT on PC4/PB0/PC5, floor plan, stackup) and fab.json.

## Open questions for the person
1. Board size (see report): the pack outline is too small for a single-sided board.
2. Charger: keep BQ24074 at 1.2 A (≈ 9–10 h, hot) or move to a 3 A switching charger with power path (BQ25616-class, ≈ 3.5–4 h).

## Next steps
1. With the size answer: new outline, mounting holes, test points (VBAT, VSYS, 3V3, 5VA, GND, SWD, UART: check which TPs exist, TP1..TP10), floor plan with kistack:layout-placement; render and post it.
2. Route (Sig/GND/PWR/Sig), USB 90 Ω pair, power widths for 1.5 A charge and the FET path.
3. DRC 0/0/0, kistack:kicad-pcb review, README floor plan + stackup, fab.json (backplane:fab-spec).

## Milestone 3: routed — PARTIAL (2026-12-16)

**State: not done.** DRC (CLI, saved board): 2 `items_not_allowed` (antenna keepout, near 125.6,66.1 and 134.7,57.1), 0 parity issues, **~214 unconnected**. No other violations.

- Stackup F.Cu signal / In1 GND / In2 power / B.Cu signal. Zones: GND on In1 and B.Cu (full board), +3V3 on In2 (full board). F.Cu fill still to add; fills not refilled/verified.
- Net classes: `Power` 1.0 mm (VBUS, PMID, CHG_SW, VSYS, VBAT_RAW, BATT_N, PROT_MID, SW_5V, +5V, +5VA, GND, +3V3...), `USB` (USB_DM/DP, 0.25 mm, gap 0.2, not yet routed), Default 0.2/0.15. The Power class still lists GND/+3V3/+3V3A: remove those, a 1 mm width cannot reach fine pads.
- Routed: PROT_MID, CHG_SW (1.0 mm, but via B.Cu, not all on top), BATT_N, VBAT_RAW, VBAT (only 0.3 mm: U1 pads 13/14 too tight for 1 mm; widen away from U1 or pour), CC1/CC2, SBU1/2, CODEC_VCOM, HP_R, SAI1, CODEC clocks, OSC, PSRAM_CLK/IO0-3 (0.15 mm). About 165 via-in-pad vias (0.5/0.3) drop passive GND/+3V3 pads onto In1/In2.
- Still open: IC GND/+3V3 pads (U1 EP needs ~5 GND vias, U9, U10-U12, U2, U7, U8), VSYS/+5V/+3V3A/+5VA/SW_5V distribution, USB D+/D-, charger nets U1 PMID/VBUS/REGN/BTST/ILIM/ISET/TS, PSRAM_NCS, QSPI_NCS, SD_*, BTN_*, I2C, ESP buses, LEDs, AUDIO_OUT_*.
- Why: `route` fails on U9 (0.5 mm LQFP) and U1 (0.5 mm WQFN) pad escapes ("no way ... at 0.15 mm clearance") and multi-net calls time out (use 2–5 nets, budget ≤45). Next: add small manual `add` track stubs/fanout vias at U9/U1 pads, or nudge neighbours, then route again; via-in-pad on 0402 needs filled/plugged vias at the fab — change to offset vias if not accepted.

## Milestone 3 update (2026-12-16, turn 2) — STILL PARTIAL

DRC (CLI): 24 errors (2 antenna items_not_allowed, 7 shorting, 12 clearance, 1 crossing, 2 hole_clearance), ~334 unconnected, 0 parity.
Done: `.kicad_dru` via rules (through vias only, drill/pad minimums); GND/+3V3 moved to a narrow `Plane` class; the old in-pad plane vias were deleted; batch 0 of 4 offset via+stub groups was added (45 vias/tracks).
Problem: offsets computed blind from pad centres land on existing tracks/vias (shorts + clearance, e.g. near 88,82 and 100.6,80.5). Batches b1–b3 (/tmp, may be gone) were NOT applied, so ~130 GND and ~76 +3V3 pads are unconnected.
Next: remove the 7 shorting/12 clearance stubs, then place stubs per part with kicad_edit `place`/`route` (via-aware) or check each candidate for free space before adding. Then USB_DP/DM, charger nets, memory/SD/I2C/ESP, VSYS/+5V/+3V3A. Net names include sheet prefixes (e.g. `/MCU: .../BTN_UP`); USB nets are USB_DP/USB_DM.

## Milestone 3 update (2026-12-17) — STILL PARTIAL, stopped on a blocker

DRC (CLI): 2 errors (`items_not_allowed`, SD_CLK crossing the ESP32 antenna keepout at ~125.6,66.1 and ~134.7,57.1), 12 `via_dangling` warnings, **199 unconnected**, 0 parity.
- Rules: `.kicad_dru` through-vias-only + min via/drill; `Plane` class (GND/+3V3/+3V3A/+5VA, 0.25 mm); `Power` 1.0 mm still also lists GND/+3V3 (patterns cannot be removed via `netclass`).
- All in-pad and blind-offset stub vias removed. GND now plane-connected: GND zones on F.Cu, In1, B.Cu plus ~100 grid stitching vias (8 mm grid, 0.6/0.3). GND unconnected: 9.
- Vias dropped on a grid at a spot that touched another net's copper adopted that net; those were deleted.
- Blockers: (1) `route` re-routes SD_CLK through the antenna keepout (the keepout is not a hard obstacle for it) and later route calls hang 14+ min with no response; (2) `route` never uses planes, so +3V3 (76 pads, In2 zone) needs per-pad offset stubs + vias placed with a free-space check; (3) U9/U1 0.5 mm pitch escapes still fail.
- Open: +3V3 (76), VSYS 11, +5V 10, +3V3A 10, +5VA 4, USB D+/D-, charger nets at U1 (REGN, BTST, PMID, ILIM, ISET, TS, VBUS), memory/SD/I2C/ESP/LED/button/audio-out nets, U1 ground vias.
- Next: reset the router session (restart the document), hand-route SD_CLK around the keepout with `add`, then place +3V3 stubs per part with free-space checks (`check` op before `add`).

## Milestone 4: Freerouting pass — PARTIAL, 9 nets open (2026-12-17)

DRC (CLI, zones refilled): 0 errors, 7 `via_dangling` warnings, **13 unconnected items (9 nets)**, 1 parity warning (J1 MPN field: PCB `S2B-XH-A(LF)(SN)` vs schematic `B2B-XH-A(LF)(SN)`, pre-existing). 403 vias total (all through, 0.6/0.3, none in pad), ~1617 segments.
- Method: Freerouting 2.6.0 (Java 25 JRE, in `~/.backplane/bots/b1797189129-27/tools/`) on a DSN exported from a board copy with SD_CLK removed, In1/In2 declared as GND/+3V3 planes, existing copper protected, Power class 0.5 mm for routing. Result imported via IPC (kipy) in one commit, zones refilled. Scripts were in /tmp/frs (gone after reboot); SES/DSN in `build/freerouting/B/` (untracked, can be deleted).
- Open nets: U1 charger pins (REGN, PMID, ISET, TS; U1 is 0.5 mm pitch WQFN), U9 pins USB_INT_N, I2C_SCL, SD_D0, SD_D1, and +3V3 at U12 pad 7. Backplane `route` also fails on these ("no way at 0.15 mm clearance"); need manual stubs/vias or a small placement nudge.
- Compromises: Power nets routed at 0.5 mm (not 1.0 mm) except the earlier hand-routed 1.0 mm segments. USB_DP/DM are NOT a matched pair (DP 61 mm, DM 79 mm, some 0.15 mm necks). HP_EN routed by `route` (27 mm, 4 vias). SD_CLK was re-routed by Freerouting outside the antenna keepout (DRC clean).
