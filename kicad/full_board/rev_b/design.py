"""
Pocket guitar headphone amp - full board rev B: the battery full board (kicad/full_board, rev A) with the
Daisy Seed replaced by the brain rev B parts, put down directly on the board (no module, no sockets).

  - Carrier circuits kept from rev A, same refs and values: BQ24074 charger + power path, TPS63001 3.3 V
    buck-boost, TPS61092 5 V boost, USB-C + FUSB302B, microSD, guitar buffer, TPA6132A2 phones, line out,
    ESP32-WROOM-32E, controls, RGB LED.
  - Brain rev B parts (kicad/brain/rev_b/design.py), new refs: STM32H723ZGT6, 8 MB APS6404L PSRAM on OCTOSPI2,
    8 MB IS25LP064A QSPI flash on OCTOSPI1, PCM3060 codec on SAI1 (hardware mode), 16 MHz crystal,
    RESET/BOOT buttons, SWD header, user LED, LP5907 3.3 V analog LDO.
  - Every signal that went to a Daisy pin now goes to the MCU pin the Daisy used (seed::D0..D30), so the
    firmware pin map is unchanged, except USB: the H723's only USB port is on PA11/PA12 (the Daisy used PB14/PB15).
  - Dropped from the brain: its USB-C, ESD, Schottky, AP7361C LDO and the Seed header. The digital 3.3 V now
    comes from the TPS63001 (no 5 V -> 3.3 V LDO loss). The 5 V boost only feeds the analog side now:
    PCM3060 VCC (needs 4.5-5.5 V), the guitar buffer and the LP5907.

Run from the repo root:
  AMP_DESIGN_DIR=kicad/full_board/rev_b python3 tools/gen_sch.py && AMP_DESIGN_DIR=kicad/full_board/rev_b python3 tools/verify.py

Pin keys are the KiCad symbol pin NUMBERS. Pins not listed get a no-connect flag.
"""
import os, re
from kicad_paths import KLIB

OUT = os.path.dirname(os.path.abspath(__file__))
PROJECT = "guitar_amp"
TITLE = "Pocket guitar amp - full board rev B - top"
REV = "B"
COMPANY = "Pocket guitar amp - full board rev B (STM32H723 chip-down, battery)"
CUSTOM_SYMBOLS = ("VSYS", "VBAT", "+5VA", "+3V3A")
BLURB = ["POCKET GUITAR AMP - FULL BOARD REV B: battery full board with the brain rev B parts on board",
         "STM32H723ZGT6 + 8 MB APS6404L PSRAM (OCTOSPI2) + 8 MB QSPI flash (OCTOSPI1) + PCM3060 codec (SAI1), no Daisy Seed",
         "Guitar 1/4in -> 1.1 MOhm buffer -> PCM3060 -> TPA6132A2 phones + line out; ESP32 A2DP/BLE; microSD; USB-C + FUSB302B",
         "Power: USB-C -> BQ24074 -> VSYS (1S Li-ion) -> TPS63001 +3V3 (all digital) ; TPS61092 +5V -> +5VA (codec, buffer), LP5907 +3V3A",
         "See kicad/full_board/rev_b/README.md"]

PARTS = []

def P(ref, lib, value, fp, pins, sheet, mpn="", ali="", desc="", dnp=False, price=0.0, pack=1, note="", mfr=""):
    PARTS.append(dict(ref=ref, lib=lib, value=value, fp=fp, pins={str(k): v for k, v in pins.items()},
                      sheet=sheet, mpn=mpn, mfr=mfr, ali=ali, desc=desc, dnp=dnp, price=price, pack=pack, note=note,
                      lcsc=""))

# ---------- passives ----------------------------------------------------------------------
# Values the brain rev B already picked a part for use that part; the others keep rev A's generic description.
FP_R = {"0603": "Resistor_SMD:R_0603_1608Metric", "0805": "Resistor_SMD:R_0805_2012Metric"}
FP_C = {"0603": "Capacitor_SMD:C_0603_1608Metric", "0805": "Capacitor_SMD:C_0805_2012Metric",
        "1206": "Capacitor_SMD:C_1206_3216Metric"}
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

def R(ref, val, a, b, sheet, size="0603", dnp=False, note=""):
    if size == "0603" and val in R_MPN:
        mfr, mpn = R_MPN[val]
    else:
        mfr, mpn = "", f"{val} 1% {size}"
    P(ref, "Device:R", val, FP_R[size], {1: a, 2: b}, sheet, mpn=mpn, mfr=mfr, dnp=dnp, note=note,
      desc=f"Resistor {val} {'jumper' if val == '0' else '1%'} {size}")

def C(ref, val, a, b, sheet, size="0603", diel=None, volt=None, dnp=False, note=""):
    """diel / volt, when given, are requirements checked against the chosen part."""
    if (val, size) in CAPS:
        mfr, mpn, v, d = CAPS[(val, size)]
        if diel and diel != d:
            raise SystemExit(f"{ref}: needs {diel}, but {mpn} is {d}")
        if volt and int(v[:-1]) < int(volt[:-1]):
            raise SystemExit(f"{ref}: needs {volt}, but {mpn} is {v}")
    else:
        mfr, v, d = "", volt or "16V", diel or "X5R"
        mpn = f"{val} {v} {d} {size}"
    P(ref, "Device:C", val, FP_C[size], {1: a, 2: b}, sheet, mpn=mpn, mfr=mfr, dnp=dnp, note=note,
      desc=f"Capacitor {val} {v} {d} {size}")

# Rev A ends at R46 / C44; the brain parts are numbered from R47 / C45.
_n = {"R": 46, "C": 44}
def Rn(val, a, b, sheet, note=""):
    _n["R"] += 1
    R(f"R{_n['R']}", val, a, b, sheet, note=note)

def Cn(val, a, b, sheet, size=None, note=""):
    _n["C"] += 1
    size = size or ("0805" if val in ("4.7u", "10u", "22u") else "0603")
    C(f"C{_n['C']}", val, a, b, sheet, size=size, note=note)

def decouple(net, values, sheet, note=""):
    for v in values:
        Cn(v, net, "GND", sheet, note=note)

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
# SHEET: power  (USB VBUS -> BQ24074 power-path charger -> VSYS -> 3V3 buck-boost + 5V boost)
# ========================================================================================
S = "power"
P("U1", "Battery_Management:BQ24074RGT", "BQ24074RGT", "Package_DFN_QFN:VQFN-16-1EP_3x3mm_P0.5mm_EP1.6x1.6mm",
  {1: "TS", 2: "VBAT", 3: "VBAT", 4: "GND", 5: "CHG_HI", 6: "EN1", 7: "PGOOD_N", 8: "GND", 17: "GND",
   9: "CHG_N", 10: "VSYS", 11: "VSYS", 12: "ILIM", 13: "VBUS", 14: "TMR", 15: "ITERM", 16: "ISET"},
  S, mpn="BQ24074RGTR", mfr="Texas Instruments", desc="1S Li-ion charger + power path, VQFN-16", price=1.2)
R("R1", "10k", "TS", "GND", S, note="TS: fixed 10k (no NTC). Use a 10k NTC here if pack has a 3rd wire")
R("R2", "1k", "ISET", "GND", S, note="ICHG = 890/RISET = 0.89 A")
R("R3", "1.2k", "ILIM", "GND", S, note="IIN max = 1610/RILIM = 1.34 A (only when CHG_HI=1)")
R("R4", "47k", "TMR", "GND", S, dnp=True, note="DNP = default 5 h safety timer; fit 18k-72k to change")
R("R5", "15k", "ITERM", "GND", S, dnp=True, note="DNP = default 10% termination")
R("R6", "100k", "CHG_HI", "GND", S, note="default: 500 mA USB-compliant input limit")
R("R7", "100k", "VSYS", "EN1", S)
P("Q1", "Transistor_FET:2N7002", "2N7002", "Package_TO_SOT_SMD:SOT-23", {1: "CHG_HI", 2: "GND", 3: "EN1"},
  S, mpn="2N7002", desc="EN1 = NOT(EN2) inverter", price=0.02)
R("R8", "10k", "PGOOD_N", "+3V3", S)
P("D1", "Device:LED", "RED", "LED_SMD:LED_0603_1608Metric", {1: "CHG_N", 2: "CHG_LED_A"}, S,
  mpn="LED red 0603", desc="Charge LED (on while charging, works with unit off)", price=0.01)
R("R9", "2.2k", "VSYS", "CHG_LED_A", S)
C("C1", "1u", "VBUS", "GND", S, volt="25V", note="BQ24074 IN")
C("C2", "4.7u", "VSYS", "GND", S, size="0805", volt="16V")
C("C3", "22u", "VSYS", "GND", S, size="0805", volt="10V")
C("C4", "4.7u", "VBAT", "GND", S, size="0805", volt="16V")
P("J1", "Connector_Generic:Conn_01x02", "BATT 1S", "Connector_JST:JST_PH_S2B-PH-K_1x02_P2.00mm_Horizontal",
  {1: "VBAT_RAW", 2: "GND"}, S, mpn="JST PH 2.0 2-pin right angle",
  desc="1S Li-ion/LiPo (pack MUST have its own protection PCB)", price=0.05)
P("Q2", "Transistor_FET:AO3401A", "AO3401A", "Package_TO_SOT_SMD:SOT-23", {1: "GND", 2: "VBAT", 3: "VBAT_RAW"},
  S, mpn="AO3401A", price=0.03,
  desc="Battery reverse-polarity protection: P-FET, drain = battery +, source = VBAT, gate = GND (off if pack is reversed)")
P("SW1", "Switch:SW_SPDT", "POWER", "Button_Switch_SMD:SW_SPDT_PCM12", {1: "VSYS", 2: "PWR_EN"}, S,
  mpn="PCM12SMTR", mfr="C&K", desc="Power switch -> regulator enables (charging works when off)", price=0.08)
R("R10", "100k", "PWR_EN", "GND", S)
# 3.3 V buck-boost: now ALL the digital 3.3 V (MCU, PSRAM, flash, codec VDD, ESP32, SD, HP amp)
P("U2", "Regulator_Switching:TPS63001", "TPS63001", "Package_SON:Texas_DRC0010J",
  {1: "+3V3", 2: "L2_3V3", 3: "GND", 11: "GND", 4: "L1_3V3", 5: "VSYS", 6: "PWR_EN", 7: "VSYS", 8: "VSYS",
   9: "GND", 10: "+3V3"}, S, mpn="TPS63001DRCR", mfr="Texas Instruments",
  desc="3.3 V buck-boost (1.2 A buck, 0.8 A boost from VIN > 2.4 V); PS/SYNC high = forced PWM", price=1.0,
  note="Load: H723 ~0.15 A + ESP32 up to 0.35 A peaks + SD 0.1 A + memories/codec/HP ~0.1 A = ~0.7 A peak")
P("L1", "Device:L", "2.2u", "Inductor_SMD:L_APV_ANR4018", {1: "L1_3V3", 2: "L2_3V3"}, S,
  mpn="NR4018 2.2uH (Isat>=2A)", desc="Inductor", price=0.05)
C("C5", "10u", "VSYS", "GND", S, size="0805", volt="16V")
C("C6", "22u", "+3V3", "GND", S, size="0805", volt="10V")
C("C7", "22u", "+3V3", "GND", S, size="0805", volt="10V")
C("C8", "100n", "+3V3", "GND", S)
# 5 V boost: analog only now (PCM3060 VCC, guitar buffer, LP5907) - tens of mA
P("U3", "Regulator_Switching:TPS61092", "TPS61092", "Package_DFN_QFN:Texas_RSA_VQFN-16-1EP_4x4mm_P0.65mm_EP2.7x2.7mm",
  {1: "+5V", 15: "+5V", 16: "+5V", 3: "SW_5V", 4: "SW_5V", 5: "GND", 6: "GND", 7: "GND", 8: "VSYS", 9: "GND",
   10: "VSYS", 11: "PWR_EN", 13: "GND", 14: "+5V", 17: "GND"}, S, mpn="TPS61092RSAR", mfr="Texas Instruments",
  desc="5 V boost; SYNC high = forced PWM; LBI unused -> GND", price=1.3)
P("L2", "Device:L", "6.8u", "Inductor_SMD:L_APV_ANR5040", {1: "VSYS", 2: "SW_5V"}, S,
  mpn="NR5040 6.8uH (Isat>=2A)", desc="Inductor", price=0.05)
C("C9", "10u", "VSYS", "GND", S, size="0805", volt="16V")
C("C10", "22u", "+5V", "GND", S, size="0805", volt="10V")
C("C11", "22u", "+5V", "GND", S, size="0805", volt="10V")
C("C12", "100n", "+5V", "GND", S)
P("FB1", "Device:FerriteBead", "600R@100M", "Inductor_SMD:L_0603_1608Metric", {1: "+5V", 2: "+5VA"}, S,
  mpn="BLM18KG601SN1D", mfr="Murata", desc="Ferrite bead 600 R at 100 MHz, 0603: analog 5 V (codec VCC, guitar buffer)", price=0.01)
C("C13", "10u", "+5VA", "GND", S, size="0805", volt="16V")
C("C14", "100n", "+5VA", "GND", S)
R("R11", "1M", "VBAT", "VBAT_SENSE", S, note="VBAT/2 to ADC (~2 uA drain)")
R("R12", "1M", "VBAT_SENSE", "GND", S)
C("C15", "100n", "VBAT_SENSE", "GND", S)
# 3.3 V analog (was the Daisy's 3V3A output): MCU VDDA/VREF+ and the volume pot reference
P("U13", "Regulator_Linear:LP5907MFX-3.3", "LP5907MFX-3.3", "Package_TO_SOT_SMD:SOT-23-5",
  {1: "+5V", 3: "+5V", 2: "GND", 5: "+3V3A"}, S, mpn="LP5907MFX-3.3/NOPB", mfr="Texas Instruments",
  desc="Ultra-low-noise LDO 3.3 V 250 mA, SOT-23-5: MCU VDDA / VREF+ and the volume pot",
  note="Fed from the 5 V boost: 1.7 V headroom filters the boost ripple")
decouple("+3V3A", ["1u", "1u"], S, note="LP5907 needs at least 1 uF in and out")

# ========================================================================================
# SHEET: usb  (USB-C receptacle, FUSB302B port controller, ESD)
# ========================================================================================
S = "usb"
P("J2", "Connector:USB_C_Receptacle_USB2.0_16P", "USB-C", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
  {"A4": "VBUS", "A9": "VBUS", "B4": "VBUS", "B9": "VBUS", "A5": "CC1", "B5": "CC2", "A6": "USB_DP", "B6": "USB_DP",
   "A7": "USB_DM", "B7": "USB_DM", "A8": "SBU1", "B8": "SBU2", "A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND",
   "SH": "GND"}, S, mpn="TYPE-C-31-M-12", mfr="HRO", desc="USB-C 2.0 receptacle", price=0.15)
P("U4", "Power_Protection:USBLC6-2SC6", "USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6",
  {1: "USB_DP", 6: "USB_DP", 3: "USB_DM", 4: "USB_DM", 2: "GND", 5: "VBUS"}, S,
  mpn="USBLC6-2SC6", mfr="STMicroelectronics", desc="USB ESD", price=0.05)
P("D2", "Device:D_TVS", "SMAJ5.0CA", "Diode_SMD:D_SMA", {1: "VBUS", 2: "GND"}, S,
  mpn="SMAJ5.0CA", desc="VBUS TVS", price=0.03)
C("C16", "100n", "VBUS", "GND", S, volt="25V")
P("U5", "Interface_USB:FUSB302BMPX", "FUSB302BMPX", "Package_DFN_QFN:WQFN-14-1EP_2.5x2.5mm_P0.5mm_EP1.45x1.45mm",
  {1: "CC2", 14: "CC2", 2: "VBUS", 3: "VSYS", 4: "VSYS", 5: "USB_INT_N", 6: "I2C_SCL", 7: "I2C_SDA",
   8: "GND", 9: "GND", 15: "GND", 10: "CC1", 11: "CC1"}, S, mpn="FUSB302BMPX", mfr="onsemi",
  desc="Type-C port controller (I2C 0x22). Powered from VSYS = always on; resets with Rd on CC -> works as sink with MCU off", price=0.6)
C("C17", "1u", "VSYS", "GND", S)
C("C18", "100n", "VSYS", "GND", S)
R("R13", "5.1k", "CC1", "GND", S, dnp=True, note="Fallback Rd only if U5 is not fitted")
R("R14", "5.1k", "CC2", "GND", S, dnp=True, note="Fallback Rd only if U5 is not fitted")
P("J3", "Connector_Generic:Conn_01x02", "SBU", "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
  {1: "SBU1", 2: "SBU2"}, S, mpn="-", desc="Phase 2: SBU pads for FSA4480 analog-audio accessory mode", dnp=True)

# ========================================================================================
# SHEET: mcu  (STM32H723, clock, reset/boot, SWD, LEDs, microSD, controls)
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
mcu[pin("PA13")] = "SWDIO"; mcu[pin("PA14")] = "SWCLK"
mcu[pin("PC7")] = "LED_USER"
mcu[pin("PD4")] = "BOARD_ID"          # low = "Daisy Seed 2 DFM" (PCM3060) in libDaisy CheckBoardVersion()
# USB: the H723's one USB port (OTG HS, internal FS PHY). The Daisy had USB HS on PB14/PB15 (header 36/37).
mcu[pin("PA11")] = "USB_DM"; mcu[pin("PA12")] = "USB_DP"
# Rev A's Daisy connections, on the same MCU pins as on the Daisy Seed (libDaisy seed::Dn)
CARRIER = {  # Daisy pin: (seed::Dn, port pin, net)
    1: (0, "PB12", "USB_INT_N"), 2: (1, "PC11", "SD_D3"), 3: (2, "PC10", "SD_D2"), 4: (3, "PC9", "SD_D1"),
    5: (4, "PC8", "SD_D0"), 6: (5, "PD2", "SD_CMD"), 7: (6, "PC12", "SD_CLK"), 8: (7, "PG10", "BTN_UP"),
    9: (8, "PG11", "BTN_DN"), 10: (9, "PB4", "HP_DET"), 11: (10, "PB5", "HP_EN"), 12: (11, "PB8", "I2C_SCL"),
    13: (12, "PB9", "I2C_SDA"), 14: (13, "PB6", "H7_TX"), 15: (14, "PB7", "H7_RX"), 22: (15, "PC0", "VOL_POT"),
    23: (16, "PA3", "VBAT_SENSE"), 24: (17, "PB1", "LED_R"), 25: (18, "PA7", "LED_G"), 26: (19, "PA6", "LED_B"),
    27: (20, "PC1", "PGOOD_N"), 28: (21, "PC4", "CHG_HI"), 29: (22, "PA5", "ESP_EN"), 30: (23, "PA4", "ESP_IO0"),
    32: (25, "PA0", "I2S_DOUT_ESP"), 33: (26, "PD11", "I2S_DIN_ESP"), 34: (27, "PG9", "I2S_WS"),
    35: (28, "PA2", "I2S_BCLK"),
}
for dpin, (d, pn, net) in CARRIER.items():
    mcu[pin(pn)] = net
# Codec (SAI1) and its de-emphasis pin
for pn, net in {"PE2": "SAI1_MCLK", "PE5": "SAI1_SCK", "PE4": "SAI1_FS", "PE6": "SAI1_SD_A", "PE3": "SAI1_SD_B",
                "PB11": "CODEC_DEMP"}.items():
    mcu[pin(pn)] = net
# QSPI flash on OCTOSPIM port 1 (the Daisy's QSPI pins)
for pn, net in {"PF8": "QSPI_IO0", "PF9": "QSPI_IO1", "PF7": "QSPI_IO2", "PF6": "QSPI_IO3", "PF10": "QSPI_CLK",
                "PG6": "QSPI_NCS"}.items():
    mcu[pin(pn)] = net
# PSRAM on OCTOSPIM port 2
for pn, net in {"PF0": "PSRAM_IO0", "PF1": "PSRAM_IO1", "PF2": "PSRAM_IO2", "PF3": "PSRAM_IO3", "PF4": "OSPI2_CLK",
                "PG12": "PSRAM_NCS"}.items():
    mcu[pin(pn)] = net
_used = [k for k in mcu]
assert len(_used) == len(set(_used))
P("U9", "MCU_ST_STM32H7:STM32H723ZGTx", "STM32H723ZGT6", "Package_QFP:LQFP-144_20x20mm_P0.5mm", mcu, S,
  mpn="STM32H723ZGT6", mfr="STMicroelectronics",
  desc="Cortex-M7 550 MHz, 1 MB flash, 564 KB RAM, 2x OCTOSPI, LQFP-144",
  note="Alternate: STM32H725ZGT6 (adds an SMPS, needs a power change). Not pin-compatible with the H750")
decouple("+3V3", ["100n"] * len(MCU["VDD"]) + ["4.7u", "4.7u"], S, note="one 100 nF at each VDD pin")
decouple("+3V3", ["100n", "100n", "100n"], S, note="VBAT, VDD33_USB, PDR_ON")
decouple("+3V3A", ["1u", "100n", "1u", "100n"], S, note="VDDA and VREF+, at the pins")
Cn("2.2u", "VCAP1", "GND", S, note="core LDO (LDO supply mode), ST AN5419: 2.2 uF per VCAP pin, low ESR")
Cn("2.2u", "VCAP2", "GND", S)
P("Y1", "Device:Crystal_GND24", "16MHz", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", {1: "OSC_IN", 3: "OSC_OUT", 2: "GND", 4: "GND"}, S,
  mpn="", desc="Crystal 16 MHz, 3225, CL 10 pF, +-20 ppm", note="Pick a part with CL = 10 pF; load caps = 2 x (CL - ~3 pF stray)")
Cn("12p", "OSC_IN", "GND", S, note="C0G load cap")
Cn("12p", "OSC_OUT", "GND", S, note="C0G load cap")
Cn("100n", "NRST", "GND", S)
P("SW6", "Switch:SW_Push", "RESET", "Button_Switch_SMD:SW_SPST_TL3342", {1: "NRST", 2: "GND"}, S,
  mpn="TL3342F160QG/TR", mfr="E-Switch", desc="Tactile switch 4.2x3.2 mm SMD: MCU reset")
Rn("10k", "BOOT0", "GND", S, note="BOOT0 low = run from flash")
P("SW7", "Switch:SW_Push", "BOOT", "Button_Switch_SMD:SW_SPST_TL3342", {1: "BOOT0", 2: "+3V3"}, S,
  mpn="TL3342F160QG/TR", mfr="E-Switch", desc="Tactile switch: hold during reset for the ST ROM DFU (USB flashing)")
Rn("1k", "LED_USER", "LED_USER_A", S)
P("D5", "Device:LED", "LED", "LED_SMD:LED_0603_1608Metric", {2: "LED_USER_A", 1: "GND"}, S,
  mpn="150060GS75000", mfr="Wurth", desc="LED green 0603: libDaisy's seed LED (PC7)")
Rn("0", "BOARD_ID", "GND", S, note="PD4 low: libDaisy uses the PCM3060 (Seed 2 DFM) setup")
P("J9", "Connector:Conn_ARM_JTAG_SWD_10", "SWD", "Connector_PinHeader_1.27mm:PinHeader_2x05_P1.27mm_Vertical_SMD",
  {1: "+3V3", 2: "SWDIO", 3: "GND", 4: "SWCLK", 5: "GND", 9: "GND", 10: "NRST"}, S,
  mpn="", desc="Cortex debug 2x5 1.27 mm (ST-Link / J-Link)", note="Fit it on the first boards")
# microSD, I2C pull-ups, controls, RGB LED (rev A)
P("J4", "Connector:Micro_SD_Card", "microSD", "Connector_Card:microSD_HC_Hirose_DM3D-SF",
  {1: "SD_D2", 2: "SD_D3", 3: "SD_CMD", 4: "+3V3", 5: "SD_CLK", 6: "GND", 7: "SD_D0", 8: "SD_D1", "SH": "GND"}, S,
  mpn="DM3D-SF", mfr="Hirose", desc="microSD, SDMMC1 4-bit (check footprint vs. the socket you receive)", price=0.1)
for i, n in enumerate(["SD_D0", "SD_D1", "SD_D2", "SD_D3", "SD_CMD"]):
    R(f"R{15+i}", "47k", n, "+3V3", S)
C("C19", "10u", "+3V3", "GND", S, size="0805", volt="16V")
C("C20", "100n", "+3V3", "GND", S)
R("R20", "4.7k", "I2C_SCL", "+3V3", S)
R("R21", "4.7k", "I2C_SDA", "+3V3", S)
R("R22", "10k", "USB_INT_N", "+3V3", S)
P("SW2", "Switch:SW_Push", "PRESET UP", "Button_Switch_THT:SW_PUSH_6mm", {1: "BTN_UP", 2: "GND"}, S,
  mpn="6x6 tact switch", desc="Preset up", price=0.01)
P("SW3", "Switch:SW_Push", "PRESET DOWN", "Button_Switch_THT:SW_PUSH_6mm", {1: "BTN_DN", 2: "GND"}, S,
  mpn="6x6 tact switch", desc="Preset down", price=0.01)
R("R23", "10k", "BTN_UP", "+3V3", S)
R("R24", "10k", "BTN_DN", "+3V3", S)
C("C43", "100n", "BTN_UP", "GND", S, note="debounce")
C("C44", "100n", "BTN_DN", "GND", S, note="debounce")
P("RV1", "Device:R_Potentiometer_MountingPin", "10k lin", "Potentiometer_THT:Potentiometer_Alps_RK09K_Single_Vertical",
  {1: "+3V3A", 2: "VOL_POT", 3: "GND", "MP": "GND"}, S, mpn="RK09K1130A5R", mfr="Alps",
  desc="Master volume -> ADC (digital volume)", price=0.15)
C("C21", "100n", "VOL_POT", "GND", S)
P("D3", "Device:LED_RAGB", "RGB CA", "LED_THT:LED_D5.0mm-4_RGB_Staggered_Pins", {1: "LED_R_K", 2: "+3V3", 3: "LED_G_K", 4: "LED_B_K"}, S,
  mpn="5mm RGB LED common anode",
  desc="Status LED, pin order R / common anode (long lead) / G / B. If yours is R/A/B/G just swap G and B in firmware", price=0.03)
R("R25", "220", "LED_R_K", "LED_R", S)
R("R26", "100", "LED_G_K", "LED_G", S)
R("R27", "47", "LED_B_K", "LED_B", S)

# ========================================================================================
# SHEET: memory  (8 MB PSRAM on OCTOSPI2, 8 MB QSPI NOR on OCTOSPI1)
# ========================================================================================
S = "memory"
P("U10", "Memory_RAM:APS6404L-3SQRx-SN", "APS6404L-3SQR-SN", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
  {1: "PSRAM_NCS", 2: "PSRAM_IO1", 3: "PSRAM_IO2", 4: "GND", 5: "PSRAM_IO0", 6: "PSRAM_CLK", 7: "PSRAM_IO3", 8: "+3V3"}, S,
  mpn="APS6404L-3SQR-SN", mfr="AP Memory", desc="PSRAM 64 Mbit (8 MB), QSPI 133 MHz, 3.3 V, SOIC-8: delay lines, reverbs, IRs",
  note="Memory-mapped read/write through OCTOSPI2. CE low must not exceed 8 us: set OCTOSPI DCR4.REFRESH. Alternate: ESP-PSRAM64H")
Rn("22", "OSPI2_CLK", "PSRAM_CLK", S, note="series termination at the MCU")
Rn("10k", "PSRAM_NCS", "+3V3", S, note="PSRAM deselected while the MCU is in reset")
decouple("+3V3", ["100n", "1u"], S, note="U10, at the VDD pin")
P("U11", "Memory_Flash:W25Q128JVS", "IS25LP064A-JBLE", "Package_SO:SOIC-8_5.3x5.3mm_P1.27mm",
  {1: "QSPI_NCS", 2: "QSPI_IO1", 3: "QSPI_IO2", 4: "GND", 5: "QSPI_IO0", 6: "QSPI_CLK", 7: "QSPI_IO3", 8: "+3V3"}, S,
  mpn="IS25LP064A-JBLE", mfr="ISSI", desc="QSPI NOR flash 64 Mbit, SOIC-8 208 mil: presets, IRs (firmware is in the MCU's flash)",
  note="Symbol is the pin-compatible W25Q128JVS; the ISSI part matches libDaisy's QSPI driver")
Rn("10k", "QSPI_NCS", "+3V3", S, note="flash deselected while the MCU is in reset")
decouple("+3V3", ["100n"], S, note="U11")

# ========================================================================================
# SHEET: codec  (PCM3060, hardware mode: replaces the Daisy's codec, same AUDIO_IN / AUDIO_OUT nets)
# ========================================================================================
S = "codec"
P("U12", "Audio:PCM3060", "PCM3060PWR", "Package_SO:TSSOP-28_4.4x9.7mm_P0.65mm",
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
Cn("10u", "AUDIO_IN_L", "CODEC_INL", S, size="0805", note="AC coupling: 10 uF into 10k = 1.6 Hz")
Cn("1u", "CODEC_INR", "GND", S, note="right input unused (mono guitar): AC-grounded at its internal VCC/2 bias")
Rn("100", "CODEC_OUTL", "CODEC_OUTL_R", S, note="isolates trace capacitance (PCM3060: 50 pF max load)")
Rn("100", "CODEC_OUTR", "CODEC_OUTR_R", S)
Cn("10u", "CODEC_OUTL_R", "AUDIO_OUT_L", S, size="0805", note="AC coupling (the Daisy's outputs were AC-coupled too)")
Cn("10u", "CODEC_OUTR_R", "AUDIO_OUT_R", S, size="0805")
Rn("100k", "AUDIO_OUT_L", "GND", S, note="keeps AUDIO_OUT at 0 V DC")
Rn("100k", "AUDIO_OUT_R", "GND", S)

# ========================================================================================
# SHEET: audio  (1 MOhm guitar buffer, headphone amp, line out) - rev A unchanged
# ========================================================================================
S = "audio"
P("J5", "Connector_Audio:AudioJack2_SwitchT", "GUITAR IN", "Connector_Audio:Jack_6.35mm_Neutrik_NMJ4HCD2_Horizontal",
  {"S": "GND", "T": "GTR_TIP", "TN": "GND"}, S, mpn="NMJ4HCD2", mfr="Neutrik",
  desc="Tip shorted to GND when unplugged (silent). Footprint = Neutrik NMJ4HCD2, adapt to your jack", price=0.4)
C("C23", "100p", "GTR_TIP", "GND", S, diel="C0G", volt="50V", note="RF filter")
R("R28", "2.2M", "GTR_TIP", "GND", S, note="pop-free plug-in")
C("C24", "22n", "GTR_TIP", "GTR_AC", S, size="0805", diel="C0G", volt="50V", note="DC block, C0G = no microphonics")
R("R29", "2.2M", "GTR_AC", "VREF", S, note="Zin ~ 2.2M || 2.2M = 1.1 MOhm")
P("D4", "Diode:BAV99", "BAV99", "Package_TO_SOT_SMD:SOT-23", {1: "GND", 2: "+5VA", 3: "GTR_AC"}, S,
  mpn="BAV99LT1G", mfr="onsemi", desc="Input clamp (pin1=anode->GND, pin2=cathode->+5VA, pin3=common)", price=0.02)
R("R30", "1k", "GTR_AC", "OPA_INP", S)
P("U6", "Amplifier_Operational:MCP6022", "MCP6022", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
  {3: "OPA_INP", 2: "OPA_FB", 1: "BUF_OUT", 5: "VREF", 6: "VREF_BUF", 7: "VREF_BUF", 8: "+5VA", 4: "GND"}, S,
  mpn="MCP6022-I/SN", mfr="Microchip", desc="CMOS RRIO op-amp, 8.7 nV/rtHz, pA bias -> ideal for 1 MOhm input", price=0.5)
R("R31", "10k", "BUF_OUT", "OPA_FB", S, note="unity gain by default")
R("R32", "10k", "OPA_FB", "VREF_BUF", S, dnp=True, note="fit for x2 (+6 dB) input gain")
R("R33", "100k", "+5VA", "VREF", S)
R("R34", "100k", "VREF", "GND", S)
C("C26", "10u", "VREF", "GND", S, size="0805", volt="16V")
C("C27", "100n", "+5VA", "GND", S)
C("C29", "10u", "BUF_OUT", "BUF_AC", S, size="0805", volt="16V")
R("R35", "100k", "BUF_AC", "GND", S)
R("R36", "100", "BUF_AC", "AUDIO_IN_L", S)
P("U7", "Amplifier_Audio:TPA6132A2RTE", "TPA6132A2", "Package_DFN_QFN:WQFN-16-1EP_3x3mm_P0.5mm_EP1.6x1.6mm",
  {1: "HP_INL", 2: "GND", 3: "GND", 4: "HP_INR", 5: "HP_R", 6: "+3V3", 7: "GND", 8: "HPVSS", 9: "CPN", 10: "GND",
   11: "CPP", 12: "HPVDD", 13: "HP_EN", 14: "+3V3", 15: "GND", 16: "HP_L", 17: "GND"}, S,
  mpn="TPA6132A2RTER", mfr="Texas Instruments", desc="25 mW ground-referenced HP amp; G0=1,G1=0 -> 0 dB", price=0.8)
C("C30", "1u", "AUDIO_OUT_L", "HP_INL", S)
C("C31", "1u", "AUDIO_OUT_R", "HP_INR", S)
C("C32", "1u", "CPP", "CPN", S, note="flying cap")
C("C33", "2.2u", "HPVSS", "GND", S)
C("C34", "2.2u", "HPVDD", "GND", S, note="HPVDD: cap only, do NOT tie to VDD")
C("C35", "1u", "+3V3", "GND", S)
R("R37", "100k", "HP_EN", "GND", S, note="amp off until MCU enables it (pop-free)")
P("J6", "Connector_Audio:AudioJack3_SwitchTR", "PHONES", "guitar_amp:Jack_3.5mm_CUI_SJ1-3525N_Horizontal",
  {"T": "HP_L", "R": "HP_R", "S": "GND", "TN": "HP_DET_SW"}, S, mpn="SJ1-3525N", mfr="CUI",
  desc="Headphones; TN switch = plug detect", price=0.1)
R("R38", "10k", "HP_L", "GND", S, note="pulls HP_DET low when unplugged")
R("R39", "10k", "HP_DET_SW", "HP_DET", S, note="limits current from audio swing into GPIO")
R("R40", "100k", "HP_DET", "+3V3", S)
P("J7", "Connector_Audio:AudioJack3", "LINE OUT", "guitar_amp:Jack_3.5mm_CUI_SJ1-3523N_Horizontal",
  {"T": "LINE_L", "R": "LINE_R", "S": "GND"}, S, mpn="SJ1-3523N", mfr="CUI", desc="Line out", price=0.1)
C("C37", "10u", "AUDIO_OUT_L", "LINE_L_AC", S, size="0805", volt="16V")
C("C38", "10u", "AUDIO_OUT_R", "LINE_R_AC", S, size="0805", volt="16V")
R("R41", "47k", "LINE_L_AC", "GND", S)
R("R42", "47k", "LINE_R_AC", "GND", S)
R("R43", "100", "LINE_L_AC", "LINE_L", S)
R("R44", "100", "LINE_R_AC", "LINE_R", S)

# ========================================================================================
# SHEET: wireless  (ESP32 classic: A2DP sink -> I2S to the H723's SAI4, BLE for the app, UART control)
# ========================================================================================
S = "wireless"
P("U8", "RF_Module:ESP32-WROOM-32E", "ESP32-WROOM-32E", "guitar_amp:ESP32-WROOM-32E_NoVias",
  {1: "GND", 15: "GND", 38: "GND", 39: "GND", 2: "+3V3", 3: "ESP_EN", 25: "ESP_IO0", 35: "ESP_TXD0", 34: "ESP_RXD0",
   27: "H7_TX", 28: "H7_RX", 11: "I2S_BCLK", 10: "I2S_WS", 36: "I2S_DOUT_ESP", 7: "I2S_DIN_ESP"}, S,
  mpn="ESP32-WROOM-32E-N4", mfr="Espressif",
  desc="Classic BT A2DP sink + BLE. IO16=RX from H7, IO17=TX to H7, I2S BCK=IO26 WS=IO25 DOUT=IO22", price=2.5)
R("R45", "10k", "ESP_EN", "+3V3", S)
C("C39", "1u", "ESP_EN", "GND", S, note="EN power-on delay")
R("R46", "10k", "ESP_IO0", "+3V3", S)
P("SW4", "Switch:SW_Push", "BOOT", "Button_Switch_SMD:SW_SPST_TL3342", {1: "ESP_IO0", 2: "GND"}, S,
  mpn="TL3342F160QG/TR", mfr="E-Switch", desc="ESP32 boot", price=0.02)
P("SW5", "Switch:SW_Push", "RESET", "Button_Switch_SMD:SW_SPST_TL3342", {1: "ESP_EN", 2: "GND"}, S,
  mpn="TL3342F160QG/TR", mfr="E-Switch", desc="ESP32 reset", price=0.02)
C("C40", "22u", "+3V3", "GND", S, size="0805", volt="10V")
C("C41", "10u", "+3V3", "GND", S, size="0805", volt="16V")
C("C42", "100n", "+3V3", "GND", S)
P("J8", "Connector_Generic:Conn_01x05", "ESP PROG", "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical",
  {1: "GND", 2: "ESP_TXD0", 3: "ESP_RXD0", 4: "ESP_EN", 5: "ESP_IO0"}, S, mpn="1x5 2.54 header",
  desc="ESP32 UART flashing: GND, TX, RX, EN, IO0 (no 3V3: board powers itself)", price=0.02)

# ---------- test points (1.5 mm bare pads) ------------------------------------------------
for _i, (_net, _sheet) in enumerate([("GND", "power"), ("VBUS", "power"), ("VBAT", "power"), ("VSYS", "power"),
                                     ("+3V3", "power"), ("+5V", "power"), ("+5VA", "audio"), ("BUF_OUT", "audio"),
                                     ("GND", "audio"), ("+3V3A", "power")], 1):
    P(f"TP{_i}", "Connector:TestPoint", _net, "TestPoint:TestPoint_Pad_D1.5mm", {1: _net}, _sheet,
      mpn="PCB pad (nothing to buy)", desc=f"Test point {_net} (bare pad, nothing to buy)", note="PCB pad only")

# ---------- power nets that get KiCad power symbols, and PWR_FLAG locations --------------
POWER_NETS = {"GND": "power:GND", "+3V3": "power:+3V3", "+5V": "power:+5V", "VBUS": "power:VBUS",
              "VSYS": "guitar_amp:VSYS", "VBAT": "guitar_amp:VBAT", "+5VA": "guitar_amp:+5VA",
              "+3V3A": "guitar_amp:+3V3A"}
PWR_FLAGS = {"power": ["GND", "+5VA"], "usb": ["VBUS"], "audio": ["HPVSS", "HPVDD"]}

SHEETS = [("power", "Power: charger + regulators"), ("usb", "USB-C"),
          ("mcu", "MCU: STM32H723, clock, boot, SWD, microSD, controls"),
          ("memory", "Memory: 8 MB PSRAM, 8 MB QSPI flash"), ("codec", "Codec: PCM3060 (hardware mode)"),
          ("audio", "Audio: guitar in, phones, line out"), ("wireless", "Wireless: ESP32")]

NOTES = {
 "power": ["POWER TREE", "USB-C VBUS -> BQ24074 (power path) -> VSYS 3.5-4.4 V",
           "VSYS -> TPS63001 buck-boost -> +3V3: ALL digital (H723, PSRAM, flash, codec VDD, ESP32, SD, HP amp), ~0.7 A peak",
           "VSYS -> TPS61092 boost -> +5V -> ferrite -> +5VA (PCM3060 VCC 4.5-5.5 V, guitar buffer); +5V -> LP5907 -> +3V3A",
           "SW1 drives regulator EN pins: battery still charges with unit off.",
           "Input limit: CHG_HI=0 -> 500 mA (USB default), CHG_HI=1 -> 1.34 A (only after FUSB302 sees 1.5/3 A Rp).",
           "Both converters run forced-PWM (PS/SYNC high) to keep switching noise out of the audio band."],
 "usb": ["USB-C: device mode on the H723's OTG HS port with its internal FS PHY, PA11/PA12.",
         "FUSB302B powers up with Rd on CC -> sink works with MCU off. Phase 2 (host / analog headphones):",
         "add FSA4480 on D+/D-/SBU and a VBUS source switch; SBU1/2 are already broken out to J3."],
 "mcu": ["Same MCU pins as the Daisy Seed (seed::D0..D30): the rev A firmware pin map carries over. USB moved to PA11/PA12.",
         "ESP32 audio: SAI4 on PA0/PA2/PG9/PD11 (the H750 used SAI2 on the same pins). SDMMC1, I2C1, USART1, TIM3, ADC: same pins.",
         "Firmware lives in internal flash. USB flashing: hold BOOT (SW7), tap RESET (SW6) -> ST ROM DFU. Or SWD on J9.",
         "16 MHz crystal. One 100 nF per VDD pin, placed at the pin; 2.2 uF on each VCAP (LDO supply mode)."],
 "memory": ["OCTOSPI1 (port 1, PF6-PF10, PG6) -> U11 flash. OCTOSPI2 (port 2, PF0-PF4, PG12) -> U10 PSRAM.",
            "PSRAM memory-mapped at 0x70000000 (OCTOSPI2), read and write. Keep its 6 traces short and equal-ish,",
            "series 22 R at the MCU's clock pin. Both chips' CS pulled up so they stay quiet during reset."],
 "codec": ["PCM3060 hardware mode: MODE pulled up = parallel control + single-ended outputs; FMT low = 24-bit I2S;",
           "IFMD low = ADC and DAC both slaves of SAI1 (MCLK 256 fs, BCK 64 fs). DEMP = PB11, driven low by libDaisy.",
           "AUDIO_IN_L / AUDIO_OUT_L/R are the nets that went to the Daisy's audio pins. Right input unused (mono guitar)."],
 "audio": ["Guitar: 1.1 MOhm input, C0G coupling, BAV99 clamp, MCP6022 unity buffer biased at 2.5 V.",
           "TPA6132A2: inverting, single-ended input on IN- with IN+ grounded. Gain 0 dB (G0=1,G1=0).",
           "Line out taps the codec output through 10 uF + 100 R."],
 "wireless": ["ESP32 classic: A2DP sink (44.1 kHz) -> I2S master -> H723 SAI4 slave; resample to 48 kHz in firmware.",
              "BLE GATT for the phone app. Control/presets to the H723 over UART (USART1).",
              "The H723 can reset/boot-select the ESP32 (ESP_EN, ESP_IO0 as open-drain) for in-system ESP firmware updates."],
}
