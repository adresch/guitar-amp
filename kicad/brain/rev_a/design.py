"""
Seed module SM1: a chip-down replacement for the Daisy Seed that plugs into Proto 1's two 1x20 sockets.

Goal: prove that our own STM32H750 board can replace the Daisy Seed on the existing Proto 1 carrier,
running the SAME firmware binary. So it copies the Daisy Seed's hardware as libDaisy sees it:
  - STM32H750IBT6 (LQFP176: same pin set as the Daisy's UFBGA176), 16 MHz HSE crystal
  - 32 MB SDRAM on the FMC, 16-bit bus, SDNE0/SDCKE0: one AS4C16M16SA (256 Mbit x16). Same column/row/bank
    layout as the Daisy's chip; only the bus width differs, so our firmware switches the FMC to 16 bits
    when it sees the brain ID (PD4 and PH6 both low: no Daisy Seed has that combination)
    (libDaisy: 9 column bits, 13 row bits, 4 banks, CAS 3 = what a 16M x 16 chip has)
  - 8 MB IS25LP064A QSPI flash on the Daisy's pins (libDaisy's driver is written for this chip)
  - PCM3060 codec on SAI1 in hardware mode; PD4 tied low so libDaisy takes its "Seed 2 DFM" path
    (SAI1 A = transmit on PE6 -> DIN, B = receive on PE3 <- DOUT, PB11 = de-emphasis, driven low)
  - USB-C on USB FS (PA11/PA12) for flashing (Daisy bootloader DFU) and the USB log
  - Electro-Smith's bootloader (libDaisy core/dsy_bootloader_v6_4-*.bin, MIT) goes in internal flash
    once, through the ST ROM DFU (hold BOOT, plug USB); after that `make program-dfu` works as today.
Header pinout = Daisy Seed (libDaisy daisy_seed.h, seed::D0..D30).

Run from the repo root:  AMP_DESIGN_DIR=kicad/brain/rev_a python tools/gen_sch.py ; ... tools/verify.py
"""
import os, re
from kicad_paths import KLIB

OUT = os.path.dirname(os.path.abspath(__file__))
PROJECT = "seed_module"
TITLE = "Seed module SM1 - top"
CUSTOM_SYMBOLS = ("DaisySeed", "+5VA", "+3V3A")
DAISY_SYMBOL_AS_CONNECTOR = True   # J1 is a pin header here: its 3V3A/3V3D pins are driven by U1/U2
BLURB = ["SEED MODULE SM1 - chip-down Daisy Seed replacement for the Proto 1 carrier",
         "STM32H750IBT6 (LQFP176) + 256 Mbit SDRAM (16-bit, 32 MB) + 8 MB QSPI + PCM3060 codec",
         "Plugs into Proto 1's 2x20 Daisy sockets; same pinout, same firmware binary (libDaisy 'Seed 2 DFM' codec path)",
         "Power: VIN 5 V from the carrier (or this board's USB-C through a Schottky) -> AP7361C 3.3 V digital, LP5907 3.3 V analog",
         "See kicad/brain/rev_a/README.md"]

PARTS = []
LCSC = {}   # filled in once the parts are checked on lcsc.com (search pages need a browser)

def P(ref, lib, value, fp, pins, sheet, mpn="", ali="", desc="", dnp=False, price=0.0, pack=1, note="", mfr=""):
    PARTS.append(dict(ref=ref, lib=lib, value=value, fp=fp, pins={str(k): v for k, v in pins.items()},
                      sheet=sheet, mpn=mpn, mfr=mfr, ali=ali, desc=desc, dnp=dnp, price=price, pack=pack, note=note,
                      lcsc=LCSC.get(mpn, "")))

# ---------- passives ----------------------------------------------------------------------
FP_R = "Resistor_SMD:R_0603_1608Metric"
FP_C = {"0603": "Capacitor_SMD:C_0603_1608Metric", "0805": "Capacitor_SMD:C_0805_2012Metric"}
R_MPN = {"0": ("Yageo", "RC0603JR-070RL"), "22": ("Yageo", "RC0603FR-0722RL"), "100": ("Panasonic", "ERJ-3EKF1000V"),
         "1k": ("Yageo", "RC0603FR-071KL"), "5.1k": ("Yageo", "RC0603FR-075K1L"), "10k": ("Panasonic", "ERJ-3EKF1002V"),
         "100k": ("Yageo", "RC0603FR-07100KL"), "220k": ("Yageo", "RC0603FR-07220KL")}
CAPS = {  # (value, size): (manufacturer, MPN, voltage, dielectric)
    ("12p", "0603"): ("Samsung", "CL10C120JB8NNNC", "50V", "C0G"),
    ("100n", "0603"): ("KEMET", "C0603C104K5RACTU", "50V", "X7R"),
    ("1u", "0603"): ("Murata", "GRM188R61E105KAADD", "25V", "X5R"),
    ("2.2u", "0603"): ("Samsung", "CL10A225KO8NNNC", "16V", "X5R"),
    ("4.7u", "0805"): ("Samsung", "CL21A475KAQNNNE", "25V", "X5R"),
    ("10u", "0805"): ("TDK", "C2012X5R1V106K125AC", "35V", "X5R"),
    ("22u", "0805"): ("KEMET", "C0805C226M8PACTU", "10V", "X5R"),
}

def R(ref, val, a, b, sheet, note=""):
    mfr, mpn = R_MPN[val]
    P(ref, "Device:R", val, FP_R, {1: a, 2: b}, sheet, mpn=mpn, mfr=mfr,
      desc=f"Resistor {val} {'jumper' if val == '0' else '1%'} 0603", note=note)

def C(ref, val, a, b, sheet, size="0603", note=""):
    mfr, mpn, volt, d = CAPS[(val, size)]
    P(ref, "Device:C", val, FP_C[size], {1: a, 2: b}, sheet, mpn=mpn, mfr=mfr,
      desc=f"Capacitor {val} {volt} {d} {size}", note=note)

_n = {"C": 0}
def decouple(net, values, sheet, note=""):
    """One capacitor per value from net to GND, numbered in order."""
    for v in values:
        _n["C"] += 1
        size = "0805" if v in ("4.7u", "10u", "22u") else "0603"
        C(f"C{_n['C']}", v, net, "GND", sheet, size=size, note=note)

def Cn(val, a, b, sheet, size="0603", note=""):
    _n["C"] += 1
    C(f"C{_n['C']}", val, a, b, sheet, size=size, note=note)

_r = {"R": 0}
def Rn(val, a, b, sheet, note=""):
    _r["R"] += 1
    R(f"R{_r['R']}", val, a, b, sheet, note=note)

# ---------- MCU pin numbers by name, read from KiCad's STM32H750IBTx symbol ----------------
def _mcu_pins():
    s = open(KLIB + "MCU_ST_STM32H7.kicad_sym", encoding="utf-8").read()
    i = s.index('(symbol "STM32H750IBTx"'); j = s.find('\n\t(symbol "', i + 10)
    out = {}
    for name, num in re.findall(r'\(pin \w+ \w+.*?\(name "([^"]*)".*?\(number "([^"]*)"', s[i:j], re.S):
        out.setdefault(name, []).append(num)
    return out
MCU = _mcu_pins()
def pin(name):
    nums = MCU[name]
    assert len(nums) == 1, name
    return nums[0]

# ========================================================================================
# SHEET: power  (VIN from the carrier or USB-C -> 3.3 V digital, 3.3 V analog, 5 V analog)
# ========================================================================================
S = "power"
P("J2", "Connector:USB_C_Receptacle_USB2.0_16P", "USB-C", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
  {"A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "SH": "GND", "A4": "VBUS", "A9": "VBUS", "B4": "VBUS", "B9": "VBUS",
   "A5": "USB_CC1", "B5": "USB_CC2", "A6": "USB_DP", "B6": "USB_DP", "A7": "USB_DM", "B7": "USB_DM"}, S,
  mpn="TYPE-C-31-M-12", mfr="Korean Hroparts", desc="USB-C receptacle, USB 2.0 (16 contacts), SMD",
  note="Flashing (DFU) and the USB log, like the Daisy's micro-USB")
R("R1", "5.1k", "USB_CC1", "GND", S, note="Rd: a USB-C source supplies 5 V")
R("R2", "5.1k", "USB_CC2", "GND", S)
P("U6", "Power_Protection:USBLC6-2SC6", "USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6",
  {1: "USB_DP", 6: "USB_DP", 3: "USB_DM", 4: "USB_DM", 2: "GND", 5: "VBUS"}, S,
  mpn="USBLC6-2SC6", mfr="STMicroelectronics", desc="USB ESD protection, 2 lines + VBUS, SOT-23-6")
P("D1", "Diode:SS14", "SS14", "Diode_SMD:D_SMA", {1: "+5V", 2: "VBUS"}, S, mpn="SS14", mfr="onsemi",
  desc="Schottky 1 A 40 V: USB powers the module alone; stops the carrier's 5 V back-feeding the USB port",
  note="Same arrangement as the Daisy Seed: USB VBUS -> diode -> VIN")
_r["R"] = 2
_n["C"] = 0
decouple("+5V", ["22u", "100n"], S, note="VIN bulk (header pin 39)")
P("U1", "Regulator_Linear:AP7361C-33E", "AP7361C-33E", "Package_TO_SOT_SMD:SOT-223-3_TabPin2",
  {1: "+5V", 2: "GND", 3: "+3V3"}, S, mpn="AP7361C-33E-13", mfr="Diodes Inc.",
  desc="LDO 3.3 V 1 A, 0.36 V dropout, SOT-223: MCU, SDRAM, flash, codec digital",
  note="About 0.3-0.4 A at full load: (4.6-3.3 V) x 0.4 A = 0.5 W, give the tab copper")
decouple("+3V3", ["22u", "10u"], S, note="LDO output")
P("U2", "Regulator_Linear:LP5907MFX-3.3", "LP5907MFX-3.3", "Package_TO_SOT_SMD:SOT-23-5",
  {1: "+5V", 3: "+5V", 2: "GND", 5: "+3V3A"}, S, mpn="LP5907MFX-3.3/NOPB", mfr="Texas Instruments",
  desc="Ultra-low-noise LDO 3.3 V 250 mA, SOT-23-5: MCU analog (VDDA, VREF+) and header 3V3A (pot reference)")
decouple("+3V3A", ["1u", "1u"], S, note="LP5907 needs at least 1 uF in and out")
P("FB1", "Device:FerriteBead_Small", "600R@100M", "Inductor_SMD:L_0603_1608Metric", {1: "+5V", 2: "+5VA"}, S,
  mpn="BLM18KG601SN1D", mfr="Murata", desc="Ferrite bead 600 R at 100 MHz, 1.3 A, 0603: codec analog 5 V")
decouple("+5VA", ["10u", "100n"], S, note="PCM3060 VCC: needs 4.5-5.5 V")

# ========================================================================================
# SHEET: mcu  (STM32H750, crystal, reset/boot, SWD, LED, the Seed header)
# ========================================================================================
S = "mcu"
mcu = {}
for n in MCU["VDD"]: mcu[n] = "+3V3"
for n in MCU["VSS"]: mcu[n] = "GND"
mcu[pin("VBAT")] = "+3V3"; mcu[pin("VDD33_USB")] = "+3V3"; mcu[pin("PDR_ON")] = "+3V3"
mcu[pin("VDDA")] = "+3V3A"; mcu[pin("VREF+")] = "+3V3A"; mcu[pin("VSSA")] = "GND"
vcap = MCU["VCAP"]; mcu[vcap[0]] = "VCAP1"; mcu[vcap[1]] = "VCAP2"
mcu[pin("NRST")] = "NRST"; mcu[pin("BOOT0")] = "BOOT0"
mcu[pin("PH0")] = "OSC_IN"; mcu[pin("PH1")] = "OSC_OUT"
mcu[pin("PA11")] = "USB_DM"; mcu[pin("PA12")] = "USB_DP"
mcu[pin("PA13")] = "SWDIO"; mcu[pin("PA14")] = "SWCLK"   # no SWO: optional trace pin, and it costs a long route
mcu[pin("PC7")] = "LED_USER"
mcu[pin("PD4")] = "BOARD_ID"          # low = "Daisy Seed 2 DFM" (PCM3060) in libDaisy CheckBoardVersion()
mcu[pin("PH6")] = "BRAIN_ID"          # low (with PD4 low) = this board: 16-bit SDRAM. libDaisy stops at PD4, so it's ignored there
# Seed header GPIOs (libDaisy seed::D0..D30)
SEED_D = ["PB12", "PC11", "PC10", "PC9", "PC8", "PD2", "PC12", "PG10", "PG11", "PB4", "PB5", "PB8", "PB9", "PB6", "PB7",
          "PC0", "PA3", "PB1", "PA7", "PA6", "PC1", "PC4", "PA5", "PA4", "PA1", "PA0", "PD11", "PG9", "PA2", "PB14", "PB15"]
SEED_UNUSED = {0, 1, 2, 3, 4, 5, 6, 11, 12, 16, 20, 21, 24, 29, 30}   # header pins Proto 1 leaves unconnected: not wired here
for i, pn in enumerate(SEED_D):
    if i not in SEED_UNUSED:
        mcu[pin(pn)] = f"D{i}"
# Codec (SAI1) and its de-emphasis pin
for pn, net in {"PE2": "SAI1_MCLK", "PE5": "SAI1_SCK", "PE4": "SAI1_FS", "PE6": "SAI1_SD_A", "PE3": "SAI1_SD_B",
                "PB11": "CODEC_DEMP"}.items():
    mcu[pin(pn)] = net
# QSPI flash
for pn, net in {"PF8": "QSPI_IO0", "PF9": "QSPI_IO1", "PF7": "QSPI_IO2", "PF6": "QSPI_IO3", "PF10": "QSPI_CLK",
                "PG6": "QSPI_NCS"}.items():
    mcu[pin(pn)] = net
# SDRAM (libDaisy src/dev/sdram.cpp)
FMC_A = ["PF0", "PF1", "PF2", "PF3", "PF4", "PF5", "PF12", "PF13", "PF14", "PF15", "PG0", "PG1", "PG2"]
FMC_D = ["PD14", "PD15", "PD0", "PD1", "PE7", "PE8", "PE9", "PE10", "PE11", "PE12", "PE13", "PE14", "PE15", "PD8", "PD9",
         "PD10"]   # D16-D31 (PH8-PH15, PI0-PI3, PI6, PI7, PI9, PI10) unused: 16-bit bus
for i, pn in enumerate(FMC_A): mcu[pin(pn)] = f"FMC_A{i}"
for i, pn in enumerate(FMC_D): mcu[pin(pn)] = f"FMC_D{i}"
for pn, net in {"PG4": "FMC_BA0", "PG5": "FMC_BA1", "PG8": "FMC_SDCLK", "PG15": "FMC_SDNCAS", "PF11": "FMC_SDNRAS",
                "PH5": "FMC_SDNWE", "PH2": "FMC_SDCKE0", "PH3": "FMC_SDNE0", "PE0": "FMC_NBL0", "PE1": "FMC_NBL1"}.items():
    mcu[pin(pn)] = net
P("U3", "MCU_ST_STM32H7:STM32H750IBTx", "STM32H750IBT6", "Package_QFP:LQFP-176_24x24mm_P0.5mm", mcu, S,
  mpn="STM32H750IBT6", mfr="STMicroelectronics",
  desc="Cortex-M7 480 MHz, 128 KB flash, 1 MB RAM, LQFP-176 (same die and pin set as the Daisy's STM32H750IBK6)")
decouple("+3V3", ["100n"] * len(MCU["VDD"]) + ["4.7u", "4.7u"], S, note="one 100 nF at each VDD pin")
decouple("+3V3", ["100n", "100n", "100n"], S, note="VBAT, VDD33_USB, PDR_ON")
decouple("+3V3A", ["1u", "100n", "1u", "100n"], S, note="VDDA and VREF+, at the pins")
Cn("2.2u", "VCAP1", "GND", S, note="core LDO, ST: 2.2 uF per VCAP pin, low ESR")
Cn("2.2u", "VCAP2", "GND", S)
# 16 MHz HSE (libDaisy HSE_VALUE)
P("Y1", "Device:Crystal_GND24", "16MHz", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", {1: "OSC_IN", 3: "OSC_OUT", 2: "GND", 4: "GND"}, S,
  mpn="", desc="Crystal 16 MHz, 3225, CL 10 pF, +-20 ppm", note="Pick a part with CL = 10 pF; load caps = 2 x (CL - ~3 pF stray)")
Cn("12p", "OSC_IN", "GND", S, note="C0G load cap")
Cn("12p", "OSC_OUT", "GND", S, note="C0G load cap")
# Reset, BOOT0 (ST ROM DFU for the first bootloader flash), user LED
Cn("100n", "NRST", "GND", S)
P("SW1", "Switch:SW_Push", "RESET", "Button_Switch_SMD:SW_SPST_TL3342", {1: "NRST", 2: "GND"}, S,
  mpn="TL3342F160QG/TR", mfr="E-Switch", desc="Tactile switch 4.2x3.2 mm SMD: reset")
Rn("10k", "BOOT0", "GND", S, note="BOOT0 low = run from flash")
P("SW2", "Switch:SW_Push", "BOOT", "Button_Switch_SMD:SW_SPST_TL3342", {1: "BOOT0", 2: "+3V3"}, S,
  mpn="TL3342F160QG/TR", mfr="E-Switch", desc="Tactile switch: hold during reset for the ST ROM DFU (first flash only)")
Rn("1k", "LED_USER", "LED_USER_A", S)
P("D2", "Device:LED", "LED", "LED_SMD:LED_0603_1608Metric", {2: "LED_USER_A", 1: "GND"}, S,
  mpn="150060GS75000", mfr="Wurth", desc="LED green 0603: libDaisy's seed LED (PC7)")
Rn("0", "BOARD_ID", "GND", S, note="PD4 low: libDaisy uses the PCM3060 (Seed 2 DFM) setup. Remove for other codecs")
Rn("0", "BRAIN_ID", "GND", S, note="PH6 low: our firmware sets the FMC to a 16-bit SDRAM bus (one chip, 32 MB)")
P("J3", "Connector:Conn_ARM_JTAG_SWD_10", "SWD", "Connector_PinHeader_1.27mm:PinHeader_2x05_P1.27mm_Vertical_SMD",
  {1: "+3V3", 2: "SWDIO", 3: "GND", 4: "SWCLK", 5: "GND", 9: "GND", 10: "NRST"}, S,
  mpn="", desc="Cortex debug 2x5 1.27 mm (ST-Link / J-Link): optional, DFU over USB is enough",
  note="Not needed for flashing; for debugging only. Can be left unpopulated")
# The Seed header (same numbering as Proto 1's DaisySeed symbol)
hdr = {i + 1: f"D{i}" for i in range(15)}
hdr.update({16: "AUDIO_IN_L", 17: "AUDIO_IN_R", 18: "AUDIO_OUT_L", 19: "AUDIO_OUT_R", 20: "GND", 21: "+3V3A",
            38: "+3V3", 39: "+5V", 40: "GND"})
for i, d in enumerate(range(15, 31)):
    hdr[22 + i] = f"D{d}"
for d in SEED_UNUSED:
    hdr.pop(d + 1 if d < 15 else d + 7)
P("J1", "guitar_amp:DaisySeed", "Seed header", "seed_module:SeedModule_Header", hdr, S,
  mpn="", desc="2 x 1x20 male pin headers 2.54 mm, rows 15.24 mm apart: plugs into Proto 1's Daisy sockets",
  note="Pin 38 (3V3D) and 21 (3V3A) are outputs, as on the Daisy; pin 39 (VIN) is the 5 V input")

# ========================================================================================
# SHEET: memory  (16M x 16 SDRAM = 16-bit 32 MB, QSPI NOR)
# ========================================================================================
S = "memory"
SD_PINS = {"A": [23, 24, 25, 26, 29, 30, 31, 32, 33, 34, 22, 35, 36], "DQ": [2, 4, 5, 7, 8, 10, 11, 13, 42, 44, 45, 47, 48, 50, 51, 53]}
for ref, half, dqm in (("U4", 0, ("FMC_NBL0", "FMC_NBL1")),):
    p = {n: f"FMC_A{i}" for i, n in enumerate(SD_PINS["A"])}
    p.update({n: f"FMC_D{half + i}" for i, n in enumerate(SD_PINS["DQ"])})
    p.update({20: "FMC_BA0", 21: "FMC_BA1", 38: "SDRAM_CLK", 37: "FMC_SDCKE0", 19: "FMC_SDNE0", 18: "FMC_SDNRAS",
              17: "FMC_SDNCAS", 16: "FMC_SDNWE", 15: dqm[0], 39: dqm[1]})
    for n in (1, 14, 27, 3, 9, 43, 49): p[n] = "+3V3"
    for n in (28, 41, 54, 6, 12, 46, 52): p[n] = "GND"
    P(ref, "Memory_RAM:MT48LC16M16A2TG", "AS4C16M16SA-6TIN", "Package_SO:TSOP-II-54_22.2x10.16mm_P0.8mm", p, S,
      mpn="AS4C16M16SA-6TIN", mfr="Alliance Memory",
      desc="SDRAM 256 Mbit 16M x 16, 166 MHz, TSOP-II-54: 32 MB on a 16-bit bus",
      note="16-bit TSOP version of the Daisy's AS4C16M32MSA (libDaisy sdram.h names it). Alternates: IS42S16160J-6TLI, MT48LC16M16A2P-6A")
    decouple("+3V3", ["100n"] * 7 + ["10u"], S, note=f"{ref}: one 100 nF per VDD/VDDQ pin")
Rn("22", "FMC_SDCLK", "SDRAM_CLK", S, note="series termination at the MCU")
P("U7", "Memory_Flash:W25Q128JVS", "IS25LP064A-JBLE", "Package_SO:SOIC-8_5.3x5.3mm_P1.27mm",
  {1: "QSPI_NCS", 2: "QSPI_IO1", 3: "QSPI_IO2", 4: "GND", 5: "QSPI_IO0", 6: "QSPI_CLK", 7: "QSPI_IO3", 8: "+3V3"}, S,
  mpn="IS25LP064A-JBLE", mfr="ISSI", desc="QSPI NOR flash 64 Mbit, SOIC-8 208 mil: firmware, presets, IRs (as on the Daisy)",
  note="Symbol is the pin-compatible W25Q128JVS; keep the ISSI part: libDaisy's QSPI driver targets it")
Rn("10k", "QSPI_NCS", "+3V3", S, note="flash deselected while the MCU is in reset")
decouple("+3V3", ["100n"], S, note="U7")

# ========================================================================================
# SHEET: codec  (PCM3060, hardware mode, single-ended in and out, AC-coupled to the header)
# ========================================================================================
S = "codec"
P("U8", "Audio:PCM3060", "PCM3060PWR", "Package_SO:TSSOP-28_4.4x9.7mm_P0.65mm",
  {1: "GND", 2: "CODEC_DEMP", 3: "SAI1_SD_B", 4: "SAI1_FS", 11: "SAI1_FS", 5: "CODEC_BCK", 10: "CODEC_BCK",
   6: "CODEC_MCLK", 9: "CODEC_MCLK", 7: "+3V3", 8: "GND", 12: "SAI1_SD_A", 15: "CODEC_RST", 16: "GND",
   18: "CODEC_OUTR", 20: "CODEC_OUTL", 21: "CODEC_VCOM", 22: "GND", 23: "GND", 24: "+5VA",
   25: "CODEC_INL", 26: "CODEC_INR", 27: "GND", 28: "CODEC_MODE"}, S,
  mpn="PCM3060PWR", mfr="Texas Instruments",
  desc="24-bit stereo codec, 99 dB ADC / 105 dB DAC, TSSOP-28. Hardware mode: FMT low = I2S, IFMD low = slave",
  note="Pins 13/14 (ZEROR/L) and 17/19 (VOUT-, open in single-ended mode) unconnected")
Rn("220k", "CODEC_MODE", "+3V3", S, note="MODE pulled up (220k +-5 %): parallel hardware control, single-ended outputs (TI SLAS533B)")
Rn("100k", "CODEC_DEMP", "GND", S, note="de-emphasis off until the firmware drives PB11 (low)")
Rn("1k", "CODEC_RST", "+3V3", S, note="RST has a 50k internal pull-down: hold it high, the internal power-on reset does the rest")
Rn("22", "SAI1_MCLK", "CODEC_MCLK", S, note="series termination, at the MCU")
Rn("22", "SAI1_SCK", "CODEC_BCK", S, note="series termination, at the MCU")
decouple("+3V3", ["10u", "100n"], S, note="PCM3060 VDD")
decouple("+5VA", ["10u", "100n"], S, note="PCM3060 VCC, at the pin")
decouple("CODEC_VCOM", ["10u", "100n"], S, note="VCOM = VCC/2, 12.5k source: decoupling only")
# Inputs: 10k input impedance, 0.6 x VCC full scale (~2.8 Vpp at 4.6 V), biased inside at VCC/2
Cn("10u", "AUDIO_IN_L", "CODEC_INL", S, size="0805", note="AC coupling: 10 uF into 10k = 1.6 Hz")
Cn("10u", "AUDIO_IN_R", "CODEC_INR", S, size="0805")
# Outputs: single-ended VOUT+ at VCC/2, 0.8 x VCC full scale; load >= 5k AC-coupled, <= 50 pF
Rn("100", "CODEC_OUTL", "CODEC_OUTL_R", S, note="isolates cable/carrier capacitance (PCM3060: 50 pF max load)")
Rn("100", "CODEC_OUTR", "CODEC_OUTR_R", S)
Cn("10u", "CODEC_OUTL_R", "AUDIO_OUT_L", S, size="0805", note="AC coupling to the header")
Cn("10u", "CODEC_OUTR_R", "AUDIO_OUT_R", S, size="0805")
Rn("100k", "AUDIO_OUT_L", "GND", S, note="keeps the header side at 0 V DC")
Rn("100k", "AUDIO_OUT_R", "GND", S)

# ========================================================================================
POWER_NETS = {"GND": "power:GND", "+3V3": "power:+3V3", "+5V": "power:+5V", "VBUS": "power:VBUS",
              "+5VA": "guitar_amp:+5VA", "+3V3A": "guitar_amp:+3V3A"}
PWR_FLAGS = {"power": ["GND", "+5V", "VBUS", "+5VA"]}

SHEETS = [("power", "Power: VIN / USB-C, 3.3 V digital + analog, 5 V analog"), ("mcu", "MCU: STM32H750, clock, boot, Seed header"),
          ("memory", "Memory: 32 MB SDRAM (16-bit), 8 MB QSPI"), ("codec", "Codec: PCM3060 (hardware mode)")]

NOTES = {
 "power": ["VIN (header pin 39) comes from the carrier's +5V (about 4.6 V after its Schottky). USB-C alone also powers",
           "the module through D1, like the Daisy's micro-USB. PCM3060 VCC needs 4.5 V minimum: measure +5VA on Proto 1.",
           "U1 (1 A) feeds everything digital and the header 3V3D (pin 38); U2 (low noise) feeds VDDA/VREF+ and 3V3A (pin 21)."],
 "mcu": ["Header pinout = Daisy Seed (libDaisy seed::D0..D30). PD4 low selects libDaisy's PCM3060 codec setup;",
         "PH6 also low marks this board, and our firmware then switches the SDRAM bus to 16 bits.",
         "First flash: hold BOOT, tap RESET -> ST ROM DFU on USB-C. Flash libDaisy's dsy_bootloader_v6_4 to 0x08000000;",
         "after that the Daisy bootloader and `make program-dfu` work exactly as with a Daisy Seed.",
         "16 MHz crystal = libDaisy HSE_VALUE. One 100 nF per VDD pin, placed at the pin."],
 "memory": ["FMC SDRAM bank 1 (SDNE0/SDCKE0), 16-bit: U4 on D0-D15 with NBL0/1. libDaisy starts it as 32-bit; our firmware",
            "re-initialises the FMC as 16-bit when PD4 and PH6 are low. 9 column bits, 13 row bits, 4 banks, CAS 3, ~100 MHz.",
            "Route on 4 layers; keep address/control within ~10 mm of each other. QSPI pins = Daisy's (PF6-PF10, PG6)."],
 "codec": ["PCM3060 hardware mode: MODE pulled up = parallel control + single-ended outputs; FMT low = 24-bit I2S;",
           "IFMD low = ADC and DAC both slaves of SAI1 (MCLK 256 fs, BCK 64 fs). DEMP = PB11, driven low by libDaisy.",
           "ADC and DAC clock pins are tied together (one SAI). Audio is AC-coupled both ways, as the carrier expects."],
}
