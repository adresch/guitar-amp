"""
Brain rev B: our own DSP module (STM32H723 + PSRAM) that plugs into Proto 1's two 1x20 Daisy Seed sockets.

Not a Daisy copy: it tries the hardware we would put on the next main board, on today's carrier.
  - STM32H723ZGT6 (LQFP-144, 550 MHz, 1 MB flash, 564 KB RAM), 16 MHz HSE crystal.
    The firmware runs from internal flash: no Daisy bootloader. Flash over USB with the ST ROM DFU
    (hold BOOT, tap RESET) or over SWD.
  - 8 MB APS6404L PSRAM on OCTOSPI2 (PF0-PF4, PG12), memory-mapped read AND write (the H750's QUADSPI
    can only read in memory-mapped mode, which is why rev A had to use SDRAM).
  - 8 MB IS25LP064A QSPI flash on OCTOSPI1, on the Daisy's QSPI pins (PF6-PF10, PG6): presets and IRs.
  - PCM3060 codec on SAI1 (PE2-PE6) in hardware mode, exactly as on rev A / the Daisy Seed 2 DFM.
  - Header pinout = Daisy Seed (seed::D0..D30). The H723 has no SAI2: the ESP32 audio pins
    (PA0, PA2, PG9, PD11) are SAI4 there, on the same pins, so the carrier is unchanged.
  - USB-C on PA11/PA12 (USB OTG HS with its internal full-speed PHY).
Firmware work this needs (not done): libDaisy port to the H723 (clocks, linker map, OCTOSPI drivers,
SAI4 for the Bluetooth audio, internal-flash boot), and a smaller effect-buffer pool (8 MB PSRAM).

Run from the repo root:  AMP_DESIGN_DIR=kicad/brain/rev_b python tools/gen_sch.py ; ... tools/verify.py
"""
import os, re
from kicad_paths import KLIB

OUT = os.path.dirname(os.path.abspath(__file__))
PROJECT = "brain"
TITLE = "Brain rev B - top"
CUSTOM_SYMBOLS = ("DaisySeed", "+5VA", "+3V3A")
DAISY_SYMBOL_AS_CONNECTOR = True   # J1 is a pin header here: its 3V3A/3V3D pins are driven by U1/U2
BLURB = ["BRAIN REV B - STM32H723 + PSRAM DSP module for the Proto 1 carrier",
         "STM32H723ZGT6 (LQFP-144) + 8 MB APS6404L PSRAM (OCTOSPI2) + 8 MB QSPI flash (OCTOSPI1) + PCM3060 codec",
         "Plugs into Proto 1's 2x20 Daisy sockets with the Daisy Seed pinout; needs the libDaisy port to the H723",
         "Power: VIN 5 V from the carrier (or this board's USB-C through a Schottky) -> AP7361C 3.3 V digital, LP5907 3.3 V analog",
         "See kicad/brain/rev_b/README.md"]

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

# ---------- MCU pin numbers by name, read from KiCad's STM32H723ZGTx symbol ----------------
def _mcu_pins():
    s = open(KLIB + "MCU_ST_STM32H7.kicad_sym", encoding="utf-8").read()
    i = s.index('(symbol "STM32H723ZGTx"'); j = s.find('\n\t(symbol "', i + 10)
    out = {}
    for name, num in re.findall(r'\(pin \w+ \w+.*?\(name "([^"]*)".*?\(number "([^"]*)"', s[i:j], re.S):
        out.setdefault(name.split("(")[0], []).append(num)       # "PA13(JTMS..." -> "PA13"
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
P("J2", "Connector:USB_C_Receptacle_USB2.0_16P", "USB-C", "Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal",
  {"A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "SH": "GND", "A4": "VBUS", "A9": "VBUS", "B4": "VBUS", "B9": "VBUS",
   "A5": "USB_CC1", "B5": "USB_CC2", "A6": "USB_DP", "B6": "USB_DP", "A7": "USB_DM", "B7": "USB_DM"}, S,
  mpn="USB4105-GF-A-120", mfr="GCT", desc="USB-C receptacle, USB 2.0 (16 contacts), SMD",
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
  desc="LDO 3.3 V 1 A, 0.36 V dropout, SOT-223: MCU, PSRAM, flash, codec digital",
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
# SHEET: mcu  (STM32H723, crystal, reset/boot, SWD, LED, the Seed header)
# ========================================================================================
S = "mcu"
mcu = {}
for n in MCU["VDD"]: mcu[n] = "+3V3"
for n in MCU["VSS"]: mcu[n] = "GND"
mcu[pin("VBAT")] = "+3V3"; mcu[pin("VDD33USB")] = "+3V3"; mcu[pin("PDR_ON")] = "+3V3"
mcu[pin("VDDA")] = "+3V3A"; mcu[pin("VREF+")] = "+3V3A"; mcu[pin("VSSA")] = "GND"
vcap = MCU["VCAP"]; mcu[vcap[0]] = "VCAP1"; mcu[vcap[1]] = "VCAP2"
mcu[pin("NRST")] = "NRST"; mcu[pin("BOOT0")] = "BOOT0"
mcu[pin("PH0")] = "OSC_IN"; mcu[pin("PH1")] = "OSC_OUT"
mcu[pin("PA11")] = "USB_DM"; mcu[pin("PA12")] = "USB_DP"
mcu[pin("PA13")] = "SWDIO"; mcu[pin("PA14")] = "SWCLK"   # no SWO: optional trace pin, and it costs a long route
mcu[pin("PC7")] = "LED_USER"
mcu[pin("PD4")] = "BOARD_ID"          # low = "Daisy Seed 2 DFM" (PCM3060) in libDaisy CheckBoardVersion(): the port keeps that path
# Seed header GPIOs (libDaisy seed::D0..D30)
SEED_D = ["PB12", "PC11", "PC10", "PC9", "PC8", "PD2", "PC12", "PG10", "PG11", "PB4", "PB5", "PB8", "PB9", "PB6", "PB7",
          "PC0", "PA3", "PB1", "PA7", "PA6", "PC1", "PC4", "PA5", "PA4", "PA1", "PA0", "PD11", "PG9", "PA2", "PB14", "PB15"]
# Seed GPIOs that Proto 1 leaves unconnected (checked against its netlist): not wired on this board, which saves
# about 15 long routes. Their header pins stay, unconnected. Wire them on a board for another carrier.
SEED_UNUSED = {0, 1, 2, 3, 4, 5, 6, 11, 12, 16, 20, 21, 24, 29, 30}
for i, pn in enumerate(SEED_D):
    if i not in SEED_UNUSED:
        mcu[pin(pn)] = f"D{i}"
# Codec (SAI1) and its de-emphasis pin
for pn, net in {"PE2": "SAI1_MCLK", "PE5": "SAI1_SCK", "PE4": "SAI1_FS", "PE6": "SAI1_SD_A", "PE3": "SAI1_SD_B",
                "PB11": "CODEC_DEMP"}.items():
    mcu[pin(pn)] = net
# QSPI flash on OCTOSPIM port 1 (the Daisy's QSPI pins)
for pn, net in {"PF8": "QSPI_IO0", "PF9": "QSPI_IO1", "PF7": "QSPI_IO2", "PF6": "QSPI_IO3", "PF10": "QSPI_CLK",
                "PG6": "QSPI_NCS"}.items():
    mcu[pin(pn)] = net
# PSRAM on OCTOSPIM port 2 (pins nothing else uses; on the Daisy these were SDRAM address lines)
for pn, net in {"PF0": "PSRAM_IO0", "PF1": "PSRAM_IO1", "PF2": "PSRAM_IO2", "PF3": "PSRAM_IO3", "PF4": "OSPI2_CLK",
                "PG12": "PSRAM_NCS"}.items():
    mcu[pin(pn)] = net
P("U3", "MCU_ST_STM32H7:STM32H723ZGTx", "STM32H723ZGT6", "Package_QFP:LQFP-144_20x20mm_P0.5mm", mcu, S,
  mpn="STM32H723ZGT6", mfr="STMicroelectronics",
  desc="Cortex-M7 550 MHz, 1 MB flash, 564 KB RAM, 2x OCTOSPI, LQFP-144",
  note="Alternate: STM32H725ZGT6 (adds an SMPS, needs a power change). Not pin-compatible with the H750")
decouple("+3V3", ["100n"] * len(MCU["VDD"]) + ["4.7u", "4.7u"], S, note="one 100 nF at each VDD pin")
decouple("+3V3", ["100n", "100n", "100n"], S, note="VBAT, VDD33_USB, PDR_ON")
decouple("+3V3A", ["1u", "100n", "1u", "100n"], S, note="VDDA and VREF+, at the pins")
Cn("2.2u", "VCAP1", "GND", S, note="core LDO (LDO supply mode), ST AN5419: 2.2 uF per VCAP pin, low ESR")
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
  mpn="TL3342F160QG/TR", mfr="E-Switch", desc="Tactile switch: hold during reset for the ST ROM DFU (USB flashing: there is no Daisy bootloader on this board)")
Rn("1k", "LED_USER", "LED_USER_A", S)
P("D2", "Device:LED", "LED", "LED_SMD:LED_0603_1608Metric", {2: "LED_USER_A", 1: "GND"}, S,
  mpn="150060GS75000", mfr="Wurth", desc="LED green 0603: libDaisy's seed LED (PC7)")
Rn("0", "BOARD_ID", "GND", S, note="PD4 low: libDaisy uses the PCM3060 (Seed 2 DFM) setup. Remove for other codecs")
P("J3", "Connector:Conn_ARM_JTAG_SWD_10", "SWD", "Connector_PinHeader_1.27mm:PinHeader_2x05_P1.27mm_Vertical_SMD",
  {1: "+3V3", 2: "SWDIO", 3: "GND", 4: "SWCLK", 5: "GND", 9: "GND", 10: "NRST"}, S,
  mpn="", desc="Cortex debug 2x5 1.27 mm (ST-Link / J-Link)",
  note="Fit it on the first boards: bringing up the libDaisy port without a debugger is painful")
# The Seed header (same numbering as Proto 1's DaisySeed symbol)
hdr = {i + 1: f"D{i}" for i in range(15)}
hdr.update({16: "AUDIO_IN_L", 17: "AUDIO_IN_R", 18: "AUDIO_OUT_L", 19: "AUDIO_OUT_R", 20: "GND", 21: "+3V3A",
            38: "+3V3", 39: "+5V", 40: "GND"})
for i, d in enumerate(range(15, 31)):
    hdr[22 + i] = f"D{d}"
for d in SEED_UNUSED:
    hdr.pop(d + 1 if d < 15 else d + 7)
P("J1", "guitar_amp:DaisySeed", "Seed header", "brain:Brain_Header", hdr, S,
  mpn="", desc="2 x 1x20 male pin headers 2.54 mm, rows 15.24 mm apart: plugs into Proto 1's Daisy sockets",
  note="Pin 38 (3V3D) and 21 (3V3A) are outputs, as on the Daisy; pin 39 (VIN) is the 5 V input")

# ========================================================================================
# SHEET: memory  (8 MB PSRAM on OCTOSPI2, 8 MB QSPI NOR on OCTOSPI1)
# ========================================================================================
S = "memory"
P("U4", "Memory_RAM:APS6404L-3SQRx-SN", "APS6404L-3SQR-SN", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
  {1: "PSRAM_NCS", 2: "PSRAM_IO1", 3: "PSRAM_IO2", 4: "GND", 5: "PSRAM_IO0", 6: "PSRAM_CLK", 7: "PSRAM_IO3", 8: "+3V3"}, S,
  mpn="APS6404L-3SQR-SN", mfr="AP Memory", desc="PSRAM 64 Mbit (8 MB), QSPI 133 MHz, 3.3 V, SOIC-8: delay lines, reverbs, IRs",
  note="Memory-mapped read/write through OCTOSPI2. CE low must not exceed 8 us: set OCTOSPI DCR4.REFRESH. Alternate: ESP-PSRAM64H")
Rn("22", "OSPI2_CLK", "PSRAM_CLK", S, note="series termination at the MCU")
Rn("10k", "PSRAM_NCS", "+3V3", S, note="PSRAM deselected while the MCU is in reset")
decouple("+3V3", ["100n", "1u"], S, note="U4, at the VDD pin")
P("U7", "Memory_Flash:W25Q128JVS", "IS25LP064A-JBLE", "Package_SO:SOIC-8_5.3x5.3mm_P1.27mm",
  {1: "QSPI_NCS", 2: "QSPI_IO1", 3: "QSPI_IO2", 4: "GND", 5: "QSPI_IO0", 6: "QSPI_CLK", 7: "QSPI_IO3", 8: "+3V3"}, S,
  mpn="IS25LP064A-JBLE", mfr="ISSI", desc="QSPI NOR flash 64 Mbit, SOIC-8 208 mil: presets, IRs (firmware is in the MCU's flash)",
  note="Symbol is the pin-compatible W25Q128JVS; the ISSI part matches libDaisy's QSPI driver")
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

SHEETS = [("power", "Power: VIN / USB-C, 3.3 V digital + analog, 5 V analog"), ("mcu", "MCU: STM32H723, clock, boot, Seed header"),
          ("memory", "Memory: 8 MB PSRAM, 8 MB QSPI flash"), ("codec", "Codec: PCM3060 (hardware mode)")]

NOTES = {
 "power": ["VIN (header pin 39) comes from the carrier's +5V (about 4.6 V after its Schottky). USB-C alone also powers",
           "the module through D1, like the Daisy's micro-USB. PCM3060 VCC needs 4.5 V minimum: measure +5VA on Proto 1.",
           "U1 (1 A) feeds everything digital and the header 3V3D (pin 38); U2 (low noise) feeds VDDA/VREF+ and 3V3A (pin 21)."],
 "mcu": ["Header pinout = Daisy Seed (seed::D0..D30). PD4 low keeps libDaisy's PCM3060 codec path in the port.",
         "ESP32 audio: SAI4 on PA0/PA2/PG9/PD11 (the H750 used SAI2 on the same pins). USART1, TIM3, ADC, USB: same pins.",
         "Firmware lives in internal flash. USB flashing: hold BOOT, tap RESET -> ST ROM DFU. Or SWD on J3.",
         "16 MHz crystal. One 100 nF per VDD pin, placed at the pin; 2.2 uF on each VCAP (LDO supply mode)."],
 "memory": ["OCTOSPI1 (port 1, Daisy QSPI pins PF6-PF10, PG6) -> U7 flash. OCTOSPI2 (port 2, PF0-PF4, PG12) -> U4 PSRAM.",
            "PSRAM memory-mapped at 0x70000000 (OCTOSPI2), read and write. Keep its 6 traces short and equal-ish,",
            "series 22 R at the MCU's clock pin. Both chips' CS pulled up so they stay quiet during reset."],
 "codec": ["PCM3060 hardware mode: MODE pulled up = parallel control + single-ended outputs; FMT low = 24-bit I2S;",
           "IFMD low = ADC and DAC both slaves of SAI1 (MCLK 256 fs, BCK 64 fs). DEMP = PB11, driven low by libDaisy.",
           "ADC and DAC clock pins are tied together (one SAI). Audio is AC-coupled both ways, as the carrier expects."],
}
