"""
Pocket guitar headphone amp - Proto 1: simplified Daisy Seed carrier.
  guitar in -> 1.1 MOhm buffer -> Daisy Seed -> TPA6138A2 headphone amp -> 3.5 mm jack
  ESP32-WROOM-32E for Bluetooth LE control (UART to the Daisy; I2S lines wired for later A2DP audio)
  Powered from USB-C 5 V only (no battery). The full battery version is kept in kicad/full_board/.
Single source of truth: every part, every pin->net assignment, footprint and sourcing info.
gen_sch.py turns this into KiCad schematic sheets; gen_bom.py turns it into the BOM.

Pin keys are the KiCad symbol pin NUMBERS. Pins not listed get a no-connect flag.
"""

PARTS = []

# LCSC part numbers, looked up on lcsc.com on 2026-11-13 (exact MPN match; "" = LCSC does not list the part).
# Used for the "LCSC Part #" field that JLCPCB's assembly tools read.
LCSC = {
    "AP2112K-3.3TRG1": "C51118", "MCP6022-I/SN": "C34047", "TPA6138A2PWR": "C183097", "ESP32-WROOM-32E-N4": "C701341",
    "SMAJ5.0CA": "C83324", "SS14": "C83852", "WP154A4SEJ3VBDZGW/CA": "C7151795", "BAV99LT1G": "C82480",
    "BLM18KG601SN1D": "C85833", "USB4135-GF-A": "C5438410", "SJ1-3525N": "C20182915", "RK09K1130A5R": "C209779",
    "B3F-1000": "C93157", "TL3342F160QG/TR": "C2918453", "PPTC201LFBN-RC": "C5845594",
    "C0805C223J5GACTU": "C2167719", "GRM188R61E105KAADD": "C3902541", "CL10A225KO8NNNC": "C23630",
    "C0603C104K5RACTU": "C127833", "CL10C101JB8NNNC": "C14858", "C2012X5R1V106K125AC": "C2168250",
    "C0805C226M8PACTU": "C22442507", "CL21B225KAFNNNE": "C19110",
    "RC0603FR-07100KL": "C14675", "ERJ-3EKF1000V": "C193336", "ERJ-3EKF1002V": "C191124", "RC0603FR-071KL": "C22548",
    "ERJ-3EKF2200V": "C403073", "RC0603FR-072M2L": "C137747", "ERJ-3EKF47R0V": "C403245", "RC0603FR-075K1L": "C105580",
    "NMJ4HCD2": "", "61300511121": "",
}

def P(ref, lib, value, fp, pins, sheet, mpn="", ali="", desc="", dnp=False, price=0.0, pack=1, note="", mfr=""):
    """mpn = manufacturer part number as listed at DigiKey (the orderable part); desc = what it is / its ratings.
    The LCSC part number is looked up from the MPN (LCSC table below)."""
    PARTS.append(dict(ref=ref, lib=lib, value=value, fp=fp, pins={str(k): v for k, v in pins.items()},
                      sheet=sheet, mpn=mpn, mfr=mfr, ali=ali, desc=desc, dnp=dnp, price=price, pack=pack, note=note,
                      lcsc=LCSC.get(mpn, "")))


# ---------- passive helpers -------------------------------------------------------------
FP_R = {"0603": "Resistor_SMD:R_0603_1608Metric", "0805": "Resistor_SMD:R_0805_2012Metric"}
FP_C = {"0603": "Capacitor_SMD:C_0603_1608Metric", "0805": "Capacitor_SMD:C_0805_2012Metric",
        "1206": "Capacitor_SMD:C_1206_3216Metric"}

# Passives: one orderable part per value, chosen for DigiKey stock (checked 2026-11-13).
# Yageo RC0603FR where DigiKey has it; Panasonic ERJ-3EKF (also 1 %) for the values DigiKey US is out of.
# The description is built from the chosen part, so it states that part's real voltage and dielectric.
R_CODE = {"1k": "1K", "5.1k": "5K1", "100k": "100K", "2.2M": "2M2"}
R_PANASONIC = {"10k": "ERJ-3EKF1002V", "100": "ERJ-3EKF1000V", "220": "ERJ-3EKF2200V", "47": "ERJ-3EKF47R0V"}
CAPS = {  # (value, size): (manufacturer, MPN, voltage, dielectric)
    ("100p", "0603"): ("Samsung", "CL10C101JB8NNNC", "50V", "C0G"),
    ("100n", "0603"): ("KEMET", "C0603C104K5RACTU", "50V", "X7R"),
    ("1u", "0603"): ("Murata", "GRM188R61E105KAADD", "25V", "X5R"),
    ("2.2u", "0603"): ("Samsung", "CL10A225KO8NNNC", "16V", "X5R"),
    ("22n", "0805"): ("KEMET", "C0805C223J5GACTU", "50V", "C0G"),
    ("2.2u", "0805"): ("Samsung", "CL21B225KAFNNNE", "25V", "X7R"),
    ("10u", "0805"): ("TDK", "C2012X5R1V106K125AC", "35V", "X5R"),
    ("22u", "0805"): ("KEMET", "C0805C226M8PACTU", "10V", "X5R"),
}

def R(ref, val, a, b, sheet, size="0603", dnp=False, note=""):
    assert size == "0603"
    mpn, mfr = (R_PANASONIC[val], "Panasonic") if val in R_PANASONIC else (f"RC0603FR-07{R_CODE[val]}L", "Yageo")
    P(ref, "Device:R", val, FP_R[size], {1: a, 2: b}, sheet, mpn=mpn, mfr=mfr,
      ali=f"{size} resistor {val} 1% 100pcs", desc=f"Resistor {val} 1% {size}", dnp=dnp, note=note)

def C(ref, val, a, b, sheet, size="0603", diel=None, dnp=False, note=""):
    """diel, when given, is a requirement (e.g. C0G in the audio path) checked against the chosen part."""
    mfr, mpn, volt, d = CAPS[(val, size)]
    if diel and diel != d:
        raise SystemExit(f"{ref}: needs {diel}, but {mpn} is {d}")
    P(ref, "Device:C", val, FP_C[size], {1: a, 2: b}, sheet, mpn=mpn, mfr=mfr,
      ali=f"{size} capacitor {val} {volt} {d} 100pcs", desc=f"Capacitor {val} {volt} {d} {size}", dnp=dnp, note=note)

# ========================================================================================
# SHEET: power  (USB-C 5 V in -> Schottky -> +5V (Daisy VIN, guitar buffer) ; LDO -> +3V3)
# ========================================================================================
S = "power"
P("J1", "Connector:USB_C_Receptacle_PowerOnly_6P", "USB-C", "Connector_USB:USB_C_Receptacle_GCT_USB4135-GF-A_6P_TopMnt_Horizontal",
  {"A9": "VBUS", "B9": "VBUS", "A5": "CC1", "B5": "CC2", "A12": "GND", "B12": "GND", "SH": "GND"}, S,
  mpn="USB4135-GF-A", mfr="GCT", ali="USB-C 6 pin power only SMD receptacle",
  desc="USB-C receptacle, power only (6 contacts), 3 A, fully surface-mount incl. shell tabs", price=0.67)
R("R1", "5.1k", "CC1", "GND", S, note="Rd: tells any USB-C charger to supply 5 V")
R("R2", "5.1k", "CC2", "GND", S, note="Rd: tells any USB-C charger to supply 5 V")
P("D1", "Device:D_TVS", "SMAJ5.0CA", "Diode_SMD:D_SMA", {1: "VBUS", 2: "GND"}, S,
  mpn="SMAJ5.0CA", mfr="Littelfuse", ali="SMAJ5.0CA TVS SMA", desc="TVS diode 5 V bidirectional, SMA: VBUS surge/ESD clamp", price=0.03)
C("C1", "10u", "VBUS", "GND", S, size="0805")
P("D2", "Diode:SS14", "SS14", "Diode_SMD:D_SMA", {1: "+5V", 2: "VBUS"}, S,
  mpn="SS14", mfr="onsemi", ali="SS14 SMA schottky 1A 40V", price=0.02,
  desc="Schottky 1 A 40 V, SMA: stops the board back-feeding the USB-C port (e.g. from the Daisy's own USB)")
C("C2", "22u", "+5V", "GND", S, size="0805", note="Daisy VIN bulk")
C("C3", "100n", "+5V", "GND", S)
P("U1", "Regulator_Linear:AP2112K-3.3", "AP2112K-3.3", "Package_TO_SOT_SMD:SOT-23-5",
  {1: "+5V", 2: "GND", 3: "+5V", 5: "+3V3"}, S, mpn="AP2112K-3.3TRG1", mfr="Diodes Inc", ali="AP2112K-3.3 SOT-23-5",
  desc="3.3 V 600 mA LDO for ESP32, headphone amp and pull-ups", price=0.1)
C("C4", "10u", "+3V3", "GND", S, size="0805")

# ========================================================================================
# SHEET: mcu  (Daisy Seed, controls, LED)
# ========================================================================================
S = "mcu"
P("A1", "guitar_amp:DaisySeed", "Daisy Seed (rev7)", "guitar_amp:DaisySeed_Socket",
  {8: "BTN_UP", 9: "BTN_DN", 10: "HP_DET", 11: "HP_EN", 14: "H7_TX", 15: "H7_RX",
   16: "AUDIO_IN_L", 18: "AUDIO_OUT_L", 19: "AUDIO_OUT_R", 20: "GND", 21: "+3V3A", 22: "VOL_POT",
   24: "LED_R", 25: "LED_B", 26: "LED_G", 29: "ESP_EN", 30: "ESP_IO0", 32: "I2S_DOUT_ESP", 33: "I2S_DIN_ESP",
   34: "I2S_WS", 35: "I2S_BCLK", 39: "+5V", 40: "GND"}, S, mpn="Daisy Seed 65MB", mfr="Electro-Smith", ali="",
  desc="STM32H750 480 MHz, 64 MB SDRAM, 8 MB QSPI, 24-bit codec. Buy from electro-smith.com", price=33.0)
P("RV1", "Device:R_Potentiometer_MountingPin", "10k lin", "guitar_amp:Potentiometer_Alps_RK09K_Single_Vertical",
  {1: "+3V3A", 2: "VOL_POT", 3: "GND", "MP": "GND"}, S, mpn="RK09K1130A5R", mfr="Alps Alpine", ali="RK09 9mm potentiometer B10K vertical",
  desc="Potentiometer 10k linear, 9 mm, vertical: master volume -> ADC (check the suffix is the vertical-shaft type)", price=0.15)
C("C5", "100n", "VOL_POT", "GND", S)
P("D3", "Device:LED_RABG", "RGB CA", "LED_THT:LED_D5.0mm-4_RGB_Staggered_Pins",
  {1: "LED_R_K", 2: "+3V3", 3: "LED_B_K", 4: "LED_G_K"}, S,
  mpn="WP154A4SEJ3VBDZGW/CA", mfr="Kingbright", ali="5mm RGB LED common anode diffused",
  desc="RGB LED 5 mm common anode, diffused. Pin order 1 red / 2 anode / 3 blue / 4 green (Kingbright datasheet)", price=0.03)
R("R3", "220", "LED_R_K", "LED_R", S)
R("R4", "47", "LED_B_K", "LED_B", S)
R("R5", "100", "LED_G_K", "LED_G", S)
P("SW1", "Switch:SW_Push", "PRESET UP", "Button_Switch_THT:SW_PUSH_6mm", {1: "BTN_UP", 2: "GND"}, S,
  mpn="B3F-1000", mfr="Omron", ali="6x6x5 tactile switch THT", desc="Tactile switch 6x6 mm THT: preset up", price=0.01)
P("SW2", "Switch:SW_Push", "PRESET DOWN", "Button_Switch_THT:SW_PUSH_6mm", {1: "BTN_DN", 2: "GND"}, S,
  mpn="B3F-1000", mfr="Omron", ali="6x6x5 tactile switch THT", desc="Tactile switch 6x6 mm THT: preset down", price=0.01)
R("R6", "10k", "BTN_UP", "+3V3", S)
R("R7", "10k", "BTN_DN", "+3V3", S)
C("C6", "100n", "BTN_UP", "GND", S, note="debounce")
C("C7", "100n", "BTN_DN", "GND", S, note="debounce")

# ========================================================================================
# SHEET: audio  (1 MOhm guitar buffer, headphone amp)
# ========================================================================================
S = "audio"
P("J2", "Connector_Audio:AudioJack2_SwitchT", "GUITAR IN", "guitar_amp:Jack_6.35mm_Neutrik_NMJ4HCD2_Horizontal",
  {"S": "GND", "T": "GTR_TIP", "TN": "GND"}, S, mpn="NMJ4HCD2", mfr="Neutrik", ali="6.35mm mono jack PCB switched",
  desc="6.35 mm mono switched jack. Tip shorted to GND when unplugged (silent). Footprint = Neutrik NMJ4HCD2, adapt to your jack", price=0.4)
C("C8", "100p", "GTR_TIP", "GND", S, diel="C0G", note="RF filter")
R("R8", "2.2M", "GTR_TIP", "GND", S, note="pop-free plug-in")
C("C9", "22n", "GTR_TIP", "GTR_AC", S, size="0805", diel="C0G", note="DC block, C0G = no microphonics")
R("R9", "2.2M", "GTR_AC", "VREF", S, note="Zin ~ 2.2M || 2.2M = 1.1 MOhm")
P("D4", "Diode:BAV99", "BAV99", "Package_TO_SOT_SMD:SOT-23", {1: "GND", 2: "+5VA", 3: "GTR_AC"}, S,
  mpn="BAV99LT1G", mfr="onsemi", ali="BAV99 SOT-23", desc="Dual switching diode SOT-23, input clamp (pin1=anode->GND, pin2=cathode->+5VA, pin3=common)", price=0.02)
R("R10", "1k", "GTR_AC", "OPA_INP", S)
P("U2", "Amplifier_Operational:MCP6022", "MCP6022", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
  {3: "OPA_INP", 2: "OPA_FB", 1: "BUF_OUT", 5: "VREF", 6: "VREF_BUF", 7: "VREF_BUF", 8: "+5VA", 4: "GND"}, S,
  mpn="MCP6022-I/SN", mfr="Microchip", ali="MCP6022 SOIC-8", desc="Dual CMOS RRIO op-amp, 8.7 nV/rtHz, pA bias -> ideal for 1 MOhm input", price=0.5)
R("R11", "10k", "BUF_OUT", "OPA_FB", S, note="unity gain by default")
R("R12", "10k", "OPA_FB", "VREF_BUF", S, dnp=True, note="fit for x2 (+6 dB) input gain")
R("R13", "100k", "+5VA", "VREF", S)
R("R14", "100k", "VREF", "GND", S)
C("C10", "10u", "VREF", "GND", S, size="0805")
C("C11", "100n", "+5VA", "GND", S)
P("FB1", "Device:FerriteBead", "600R@100M", "Inductor_SMD:L_0603_1608Metric", {1: "+5V", 2: "+5VA"}, S,
  mpn="BLM18KG601SN1D", mfr="Murata", ali="0603 ferrite bead 600R", desc="Ferrite bead 600 ohm @ 100 MHz 1.3 A 0603: analog 5 V filter", price=0.01)
C("C12", "10u", "+5VA", "GND", S, size="0805")
C("C13", "10u", "BUF_OUT", "BUF_AC", S, size="0805")
R("R15", "100k", "BUF_AC", "GND", S)
R("R16", "1k", "BUF_AC", "AUDIO_IN_L", S, note="limits current into the Daisy input if a hot or active pickup exceeds its +-1.8 V rating")
# Headphone amp: TPA6138A2 (TSSOP-14) DirectPath, inverting gain -1 (Rin = Rfb = 10k, TI table 1), + inputs grounded
P("U3", "guitar_amp:TPA6138A2", "TPA6138A2", "Package_SO:TSSOP-14_4.4x5mm_P0.65mm",
  {1: "GND", 2: "HP_INR_N", 3: "HP_R", 4: "GND", 5: "HP_EN", 6: "HPVSS", 7: "CPN", 8: "CPP", 9: "+3V3_HP",
   10: "GND", 12: "HP_L", 13: "HP_INL_N", 14: "GND"}, S,
  mpn="TPA6138A2PWR", mfr="Texas Instruments", ali="TPA6138A2 TSSOP-14", price=0.9,
  desc="25 mW ground-referenced headphone amp, no output caps; gain -1; UVP pin left open (internal pull-up)")
C("C14", "2.2u", "AUDIO_OUT_L", "HP_INL_AC", S, size="0805", diel="X7R", note="input DC block (7 Hz with 10k)")
R("R17", "10k", "HP_INL_AC", "HP_INL_N", S, note="Rin")
R("R18", "10k", "HP_L", "HP_INL_N", S, note="Rfb")
C("C15", "100p", "HP_L", "HP_INL_N", S, diel="C0G", note="Cfb: 160 kHz roll-off")
C("C16", "2.2u", "AUDIO_OUT_R", "HP_INR_AC", S, size="0805", diel="X7R", note="input DC block (7 Hz with 10k)")
R("R19", "10k", "HP_INR_AC", "HP_INR_N", S, note="Rin")
R("R20", "10k", "HP_R", "HP_INR_N", S, note="Rfb")
C("C17", "100p", "HP_R", "HP_INR_N", S, diel="C0G", note="Cfb: 160 kHz roll-off")
C("C18", "1u", "CPP", "CPN", S, note="charge-pump flying cap")
C("C19", "2.2u", "HPVSS", "GND", S, note="negative rail, must be >= flying cap")
P("FB2", "Device:FerriteBead", "600R@100M", "Inductor_SMD:L_0603_1608Metric", {1: "+3V3", 2: "+3V3_HP"}, S,
  mpn="BLM18KG601SN1D", mfr="Murata", ali="0603 ferrite bead 600R", desc="Ferrite bead 600 ohm @ 100 MHz 1.3 A 0603: keeps ESP32 radio noise off the headphone amp", price=0.01)
C("C20", "2.2u", "+3V3_HP", "GND", S, note="within 5 mm of VDD (TI)")
C("C21", "10u", "+3V3_HP", "GND", S, size="0805")
R("R21", "100k", "HP_EN", "GND", S, note="amp muted until the MCU enables it (pop-free)")
P("J3", "Connector_Audio:AudioJack3_SwitchTR", "PHONES", "guitar_amp:Jack_3.5mm_CUI_SJ1-3525N_Horizontal",
  {"T": "HP_L", "R": "HP_R", "S": "GND", "TN": "HP_DET_SW"}, S, mpn="SJ1-3525N", mfr="Same Sky (CUI)",
  ali="3.5mm stereo jack 5 pin switched PJ-307", desc="3.5 mm stereo jack, switched: headphones / line out; TN switch = plug detect", price=0.1)
R("R22", "10k", "HP_L", "GND", S, note="pulls HP_DET low when unplugged")
R("R23", "10k", "HP_DET_SW", "HP_DET", S, note="limits current from audio swing into GPIO")
R("R24", "100k", "HP_DET", "+3V3", S)

# ========================================================================================
# SHEET: wireless  (ESP32 classic: BLE control over UART; I2S wired for later A2DP audio)
# ========================================================================================
S = "wireless"
P("U4", "RF_Module:ESP32-WROOM-32E", "ESP32-WROOM-32E", "guitar_amp:ESP32-WROOM-32E_NoVias",
  {1: "GND", 15: "GND", 38: "GND", 39: "GND", 2: "+3V3", 3: "ESP_EN", 25: "ESP_IO0", 35: "ESP_TXD0", 34: "ESP_RXD0",
   27: "H7_TX", 28: "H7_RX", 11: "I2S_BCLK", 10: "I2S_WS", 36: "I2S_DOUT_ESP", 7: "I2S_DIN_ESP"}, S,
  mpn="ESP32-WROOM-32E-N4", mfr="Espressif", ali="ESP32-WROOM-32E N4 module",
  desc="ESP32 module 4 MB flash: BLE control link (UART IO16/IO17 to the Daisy). I2S BCK=IO26 WS=IO25 DOUT=IO22 wired for later A2DP", price=2.5)
R("R25", "10k", "ESP_EN", "+3V3", S)
C("C22", "1u", "ESP_EN", "GND", S, note="EN power-on delay")
R("R26", "10k", "ESP_IO0", "+3V3", S)
P("SW3", "Switch:SW_Push", "BOOT", "Button_Switch_SMD:SW_SPST_TL3342", {1: "ESP_IO0", 2: "GND"}, S,
  mpn="TL3342F160QG/TR", mfr="E-Switch", ali="4x4x1.5 SMD tactile switch", desc="Tactile switch SMD: ESP32 boot", price=0.02)
P("SW4", "Switch:SW_Push", "RESET", "Button_Switch_SMD:SW_SPST_TL3342", {1: "ESP_EN", 2: "GND"}, S,
  mpn="TL3342F160QG/TR", mfr="E-Switch", ali="4x4x1.5 SMD tactile switch", desc="Tactile switch SMD: ESP32 reset", price=0.02)
C("C23", "22u", "+3V3", "GND", S, size="0805")
C("C24", "10u", "+3V3", "GND", S, size="0805")
C("C25", "100n", "+3V3", "GND", S)
P("J4", "Connector_Generic:Conn_01x05", "ESP PROG", "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical",
  {1: "GND", 2: "ESP_TXD0", 3: "ESP_RXD0", 4: "ESP_EN", 5: "ESP_IO0"}, S, mpn="61300511121", mfr="Wurth",
  ali="2.54mm pin header 1x40 breakable", desc="Pin header 1x5 2.54 mm: ESP32 UART flashing: GND, TX, RX, EN, IO0 (no 3V3: board powers itself)", price=0.02)

# ---------- test points (1.5 mm bare pads) ------------------------------------------------
for _i, (_net, _sheet) in enumerate([("GND", "power"), ("+5V", "power"), ("+3V3", "power"),
                                     ("+5VA", "audio"), ("BUF_OUT", "audio"), ("GND", "audio")], 1):
    P(f"TP{_i}", "Connector:TestPoint", _net, "TestPoint:TestPoint_Pad_D1.5mm", {1: _net}, _sheet,
      mpn="-", desc=f"Test point {_net} (bare pad, nothing to buy)", note="PCB pad only")

# ---------- power nets that get KiCad power symbols, and PWR_FLAG locations --------------
POWER_NETS = {"GND": "power:GND", "+3V3": "power:+3V3", "+5V": "power:+5V", "VBUS": "power:VBUS",
              "+5VA": "guitar_amp:+5VA", "+3V3A": "guitar_amp:+3V3A"}
PWR_FLAGS = {"power": ["GND", "+5V", "VBUS"], "audio": ["+5VA", "+3V3_HP"]}

SHEETS = [("power", "Power: USB-C 5 V + 3.3 V LDO"), ("mcu", "MCU: Daisy Seed + controls"),
          ("audio", "Audio: guitar in, headphones"), ("wireless", "Wireless: ESP32 BLE control")]

NOTES = {
 "power": ["POWER (Proto 1: USB-C only, no battery)",
           "USB-C VBUS -> SS14 Schottky -> +5V: Daisy VIN and (through FB1) the guitar buffer.",
           "+5V -> AP2112K-3.3 LDO -> +3V3: ESP32, headphone amp (through FB2), LED, pull-ups.",
           "R1/R2 = 5.1k Rd on CC1/CC2: any USB-C charger or port supplies 5 V. Data pins unused.",
           "The Daisy's own micro-USB is still used for flashing; D2 keeps it from back-feeding the USB-C port."],
 "mcu": ["Daisy Seed plugs into 2x20 female headers (DIP-40, 15.24 mm row spacing).",
         "Do NOT connect Daisy pin 38 (3V3D) to +3V3: both are regulator outputs.",
         "VERIFY every pin against the Daisy Seed datasheet for your board revision before ordering PCBs.",
         "Free Daisy pins in Proto 1: D0-D6, D11/D12 (I2C1), A1, A5, A6, D29/D30 (USB HS)."],
 "audio": ["Guitar: 1.1 MOhm input, C0G coupling, BAV99 clamp, MCP6022 unity buffer biased at 2.5 V.",
           "Only Daisy AUDIO_IN_L is used (mono guitar). AUDIO_IN_R left free.",
           "TPA6138A2: inverting gain -1 (Rin = Rfb = 10k), + inputs grounded, outputs ground-referenced (no output caps).",
           "MUTE is active-low and pulled down: the amp stays silent until the Daisy drives HP_EN high."],
 "wireless": ["ESP32 classic: BLE GATT for the phone app (amp model / settings), sent to the Daisy over UART.",
              "I2S BCK/WS/DATA to the Daisy's SAI2 are wired so Bluetooth audio (A2DP) can be added in firmware later.",
              "The Daisy can reset the ESP32 (ESP_EN, open-drain). ESP firmware is flashed through J4 (UART0); updates via the Daisy need OTA code."],
}
