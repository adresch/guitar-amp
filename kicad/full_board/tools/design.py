"""
Pocket guitar headphone amp - Rev A prototype carrier for Electro-Smith Daisy Seed.
Single source of truth: every part, every pin->net assignment, footprint and sourcing info.
gen_sch.py turns this into KiCad schematic sheets; gen_bom.py turns it into the BOM.

Pin keys are the KiCad symbol pin NUMBERS. Pins not listed get a no-connect flag.
"""

PARTS = []

def P(ref, lib, value, fp, pins, sheet, mpn="", ali="", desc="", dnp=False, price=0.0, pack=1, note=""):
    PARTS.append(dict(ref=ref, lib=lib, value=value, fp=fp, pins={str(k): v for k, v in pins.items()},
                      sheet=sheet, mpn=mpn, ali=ali, desc=desc, dnp=dnp, price=price, pack=pack, note=note))

# ---------- passive helpers -------------------------------------------------------------
FP_R = {"0603": "Resistor_SMD:R_0603_1608Metric", "0805": "Resistor_SMD:R_0805_2012Metric"}
FP_C = {"0603": "Capacitor_SMD:C_0603_1608Metric", "0805": "Capacitor_SMD:C_0805_2012Metric",
        "1206": "Capacitor_SMD:C_1206_3216Metric"}

def R(ref, val, a, b, sheet, size="0603", dnp=False, note="", ali=None):
    P(ref, "Device:R", val, FP_R[size], {1: a, 2: b}, sheet, mpn=f"{val} 1% {size}",
      ali=ali or f"{size} SMD resistor 1% kit", desc="Resistor", dnp=dnp, note=note)

def C(ref, val, a, b, sheet, size="0603", diel="X5R", volt="16V", dnp=False, note="", ali=None):
    P(ref, "Device:C", val, FP_C[size], {1: a, 2: b}, sheet, mpn=f"{val} {volt} {diel} {size}",
      ali=ali or f"{size} {diel} capacitor {val}", desc="Capacitor", dnp=dnp, note=note)

# ========================================================================================
# SHEET: power  (USB VBUS -> BQ24074 power-path charger -> VSYS -> 3V3 buck-boost + 5V boost)
# ========================================================================================
S = "power"
P("U1", "Battery_Management:BQ24074RGT", "BQ24074RGT", "Package_DFN_QFN:VQFN-16-1EP_3x3mm_P0.5mm_EP1.6x1.6mm",
  {1: "TS", 2: "VBAT", 3: "VBAT", 4: "GND", 5: "CHG_HI", 6: "EN1", 7: "PGOOD_N", 8: "GND", 17: "GND",
   9: "CHG_N", 10: "VSYS", 11: "VSYS", 12: "ILIM", 13: "VBUS", 14: "TMR", 15: "ITERM", 16: "ISET"},
  S, mpn="BQ24074RGTR", ali="BQ24074RGTR", desc="1S Li-ion charger + power path, VQFN-16", price=1.2)
R("R1", "10k", "TS", "GND", S, note="TS: fixed 10k (no NTC). Use a 10k NTC here if pack has a 3rd wire")
R("R2", "1k", "ISET", "GND", S, note="ICHG = 890/RISET = 0.89 A")
R("R3", "1.2k", "ILIM", "GND", S, note="IIN max = 1610/RILIM = 1.34 A (only when CHG_HI=1)")
R("R4", "47k", "TMR", "GND", S, dnp=True, note="DNP = default 5 h safety timer; fit 18k-72k to change")
R("R5", "15k", "ITERM", "GND", S, dnp=True, note="DNP = default 10% termination")
R("R6", "100k", "CHG_HI", "GND", S, note="default: 500 mA USB-compliant input limit")
R("R7", "100k", "VSYS", "EN1", S)
P("Q1", "Transistor_FET:2N7002", "2N7002", "Package_TO_SOT_SMD:SOT-23", {1: "CHG_HI", 2: "GND", 3: "EN1"},
  S, mpn="2N7002", ali="2N7002 SOT-23 N-MOSFET", desc="EN1 = NOT(EN2) inverter", price=0.02)
R("R8", "10k", "PGOOD_N", "+3V3", S)
P("D1", "Device:LED", "RED", "LED_SMD:LED_0603_1608Metric", {1: "CHG_N", 2: "CHG_LED_A"}, S,
  mpn="LED red 0603", ali="0603 SMD LED red", desc="Charge LED (on while charging, works with unit off)", price=0.01)
R("R9", "2.2k", "VSYS", "CHG_LED_A", S)
C("C1", "1u", "VBUS", "GND", S, volt="25V", note="BQ24074 IN")
C("C2", "4.7u", "VSYS", "GND", S, size="0805", volt="16V")
C("C3", "22u", "VSYS", "GND", S, size="0805", volt="16V")
C("C4", "4.7u", "VBAT", "GND", S, size="0805", volt="16V")
P("J1", "Connector_Generic:Conn_01x02", "BATT 1S", "Connector_JST:JST_PH_S2B-PH-K_1x02_P2.00mm_Horizontal",
  {1: "VBAT_RAW", 2: "GND"}, S, mpn="JST PH 2.0 2-pin right angle", ali="JST PH2.0 2P SMD/THT right angle socket + pigtail",
  desc="1S Li-ion/LiPo (pack MUST have its own protection PCB)", price=0.05)
P("Q2", "Transistor_FET:AO3401A", "AO3401A", "Package_TO_SOT_SMD:SOT-23", {1: "GND", 2: "VBAT", 3: "VBAT_RAW"},
  S, mpn="AO3401A", ali="AO3401A SOT-23 P-MOSFET", price=0.03,
  desc="Battery reverse-polarity protection: P-FET, drain = battery +, source = VBAT, gate = GND (off if pack is reversed)")
P("SW1", "Switch:SW_SPDT", "POWER", "Button_Switch_SMD:SW_SPDT_PCM12", {1: "VSYS", 2: "PWR_EN"}, S,
  mpn="PCM12SMTR", ali="PCM12SMTR slide switch SPDT SMD", desc="Power switch -> regulator enables (charging works when off)", price=0.08)
R("R10", "100k", "PWR_EN", "GND", S)
# 3.3 V buck-boost (ESP32, SD card, headphone amp, pull-ups)
P("U2", "Regulator_Switching:TPS63001", "TPS63001", "Package_SON:Texas_DRC0010J",
  {1: "+3V3", 2: "L2_3V3", 3: "GND", 11: "GND", 4: "L1_3V3", 5: "VSYS", 6: "PWR_EN", 7: "VSYS", 8: "VSYS",
   9: "GND", 10: "+3V3"}, S, mpn="TPS63001DRCR", ali="TPS63001DRCR", desc="3.3 V buck-boost 1.2 A, PS/SYNC high = forced PWM (no audible PFM noise)", price=1.0)
P("L1", "Device:L", "2.2u", "Inductor_SMD:L_APV_ANR4018", {1: "L1_3V3", 2: "L2_3V3"}, S,
  mpn="NR4018 2.2uH (Isat>=2A)", ali="NR4018 2.2uH power inductor", desc="Inductor", price=0.05)
C("C5", "10u", "VSYS", "GND", S, size="0805", volt="16V")
C("C6", "22u", "+3V3", "GND", S, size="0805", volt="16V")
C("C7", "22u", "+3V3", "GND", S, size="0805", volt="16V")
C("C8", "100n", "+3V3", "GND", S)
# 5 V boost (Daisy Seed VIN + analog front end)
P("U3", "Regulator_Switching:TPS61092", "TPS61092", "Package_DFN_QFN:Texas_RSA_VQFN-16-1EP_4x4mm_P0.65mm_EP2.7x2.7mm",
  {1: "+5V", 15: "+5V", 16: "+5V", 3: "SW_5V", 4: "SW_5V", 5: "GND", 6: "GND", 7: "GND", 8: "VSYS", 9: "GND",
   10: "VSYS", 11: "PWR_EN", 13: "GND", 14: "+5V", 17: "GND"}, S,
  mpn="TPS61092RSAR", ali="TPS61092RSAR", desc="5 V boost; SYNC high = forced PWM; LBI unused -> GND", price=1.3)
P("L2", "Device:L", "6.8u", "Inductor_SMD:L_APV_ANR5040", {1: "VSYS", 2: "SW_5V"}, S,
  mpn="NR5040 6.8uH (Isat>=2A)", ali="NR5040 6.8uH power inductor", desc="Inductor", price=0.05)
C("C9", "10u", "VSYS", "GND", S, size="0805", volt="16V")
C("C10", "22u", "+5V", "GND", S, size="0805", volt="16V")
C("C11", "22u", "+5V", "GND", S, size="0805", volt="16V")
C("C12", "100n", "+5V", "GND", S)
P("FB1", "Device:FerriteBead", "600R@100M", "Inductor_SMD:L_0603_1608Metric", {1: "+5V", 2: "+5VA"}, S,
  mpn="BLM18PG601 / 600R 0603", ali="0603 ferrite bead 600R", desc="Analog 5 V filter", price=0.01)
C("C13", "10u", "+5VA", "GND", S, size="0805", volt="16V")
C("C14", "100n", "+5VA", "GND", S)
R("R11", "1M", "VBAT", "VBAT_SENSE", S, note="VBAT/2 to ADC (~2 uA drain)")
R("R12", "1M", "VBAT_SENSE", "GND", S)
C("C15", "100n", "VBAT_SENSE", "GND", S)

# ========================================================================================
# SHEET: usb  (USB-C receptacle, FUSB302B port controller, ESD)
# ========================================================================================
S = "usb"
P("J2", "Connector:USB_C_Receptacle_USB2.0_16P", "USB-C", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
  {"A4": "VBUS", "A9": "VBUS", "B4": "VBUS", "B9": "VBUS", "A5": "CC1", "B5": "CC2", "A6": "USB_DP", "B6": "USB_DP",
   "A7": "USB_DM", "B7": "USB_DM", "A8": "SBU1", "B8": "SBU2", "A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND",
   "SH": "GND"}, S, mpn="HRO TYPE-C-31-M-12", ali="TYPE-C-31-M-12 USB-C 16pin SMD", desc="USB-C 2.0 receptacle", price=0.15)
P("U4", "Power_Protection:USBLC6-2SC6", "USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6",
  {1: "USB_DP", 6: "USB_DP", 3: "USB_DM", 4: "USB_DM", 2: "GND", 5: "VBUS"}, S,
  mpn="USBLC6-2SC6", ali="USBLC6-2SC6 SOT-23-6", desc="USB ESD", price=0.05)
P("D2", "Device:D_TVS", "SMAJ5.0CA", "Diode_SMD:D_SMA", {1: "VBUS", 2: "GND"}, S,
  mpn="SMAJ5.0CA", ali="SMAJ5.0CA TVS SMA", desc="VBUS TVS", price=0.03)
C("C16", "100n", "VBUS", "GND", S, volt="25V")
P("U5", "Interface_USB:FUSB302BMPX", "FUSB302BMPX", "Package_DFN_QFN:WQFN-14-1EP_2.5x2.5mm_P0.5mm_EP1.45x1.45mm",
  {1: "CC2", 14: "CC2", 2: "VBUS", 3: "VSYS", 4: "VSYS", 5: "USB_INT_N", 6: "I2C_SCL", 7: "I2C_SDA",
   8: "GND", 9: "GND", 15: "GND", 10: "CC1", 11: "CC1"}, S, mpn="FUSB302BMPX", ali="FUSB302BMPX",
  desc="Type-C port controller (I2C 0x22). Powered from VSYS = always on; resets with Rd on CC -> works as sink with MCU off", price=0.6)
C("C17", "1u", "VSYS", "GND", S)
C("C18", "100n", "VSYS", "GND", S)
R("R13", "5.1k", "CC1", "GND", S, dnp=True, note="Fallback Rd only if U5 is not fitted")
R("R14", "5.1k", "CC2", "GND", S, dnp=True, note="Fallback Rd only if U5 is not fitted")
P("J3", "Connector_Generic:Conn_01x02", "SBU", "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
  {1: "SBU1", 2: "SBU2"}, S, mpn="-", ali="", desc="Phase 2: SBU pads for FSA4480 analog-audio accessory mode", dnp=True)

# ========================================================================================
# SHEET: mcu  (Daisy Seed, microSD, controls, LED)
# ========================================================================================
S = "mcu"
P("A1", "guitar_amp:DaisySeed", "Daisy Seed (rev7)", "guitar_amp:DaisySeed_Socket",
  {1: "USB_INT_N", 2: "SD_D3", 3: "SD_D2", 4: "SD_D1", 5: "SD_D0", 6: "SD_CMD", 7: "SD_CLK", 8: "BTN_UP",
   9: "BTN_DN", 10: "HP_DET", 11: "HP_EN", 12: "I2C_SCL", 13: "I2C_SDA", 14: "H7_TX", 15: "H7_RX",
   16: "AUDIO_IN_L", 18: "AUDIO_OUT_L", 19: "AUDIO_OUT_R", 20: "GND", 21: "+3V3A", 22: "VOL_POT",
   23: "VBAT_SENSE", 24: "LED_R", 25: "LED_G", 26: "LED_B", 27: "PGOOD_N", 28: "CHG_HI", 29: "ESP_EN",
   30: "ESP_IO0", 32: "I2S_DOUT_ESP", 33: "I2S_DIN_ESP", 34: "I2S_WS", 35: "I2S_BCLK", 36: "USB_DM",
   37: "USB_DP", 39: "+5V", 40: "GND"}, S, mpn="Electro-Smith Daisy Seed 65MB", ali="",
  desc="STM32H750 480 MHz, 64 MB SDRAM, 8 MB QSPI, 24-bit codec. Buy from electro-smith.com", price=33.0)
P("J4", "Connector:Micro_SD_Card", "microSD", "Connector_Card:microSD_HC_Hirose_DM3D-SF",
  {1: "SD_D2", 2: "SD_D3", 3: "SD_CMD", 4: "+3V3", 5: "SD_CLK", 6: "GND", 7: "SD_D0", 8: "SD_D1", "SH": "GND"}, S,
  mpn="microSD push-push", ali="TF micro SD card socket push-push SMD",
  desc="microSD, SDMMC1 4-bit (check footprint vs. the socket you receive)", price=0.1)
for i, n in enumerate(["SD_D0", "SD_D1", "SD_D2", "SD_D3", "SD_CMD"]):
    R(f"R{15+i}", "47k", n, "+3V3", S)
C("C19", "10u", "+3V3", "GND", S, size="0805", volt="16V")
C("C20", "100n", "+3V3", "GND", S)
R("R20", "4.7k", "I2C_SCL", "+3V3", S)
R("R21", "4.7k", "I2C_SDA", "+3V3", S)
R("R22", "10k", "USB_INT_N", "+3V3", S)
P("SW2", "Switch:SW_Push", "PRESET UP", "Button_Switch_THT:SW_PUSH_6mm", {1: "BTN_UP", 2: "GND"}, S,
  mpn="6x6 tact switch", ali="6x6x5 tactile switch THT", desc="Preset up", price=0.01)
P("SW3", "Switch:SW_Push", "PRESET DOWN", "Button_Switch_THT:SW_PUSH_6mm", {1: "BTN_DN", 2: "GND"}, S,
  mpn="6x6 tact switch", ali="6x6x5 tactile switch THT", desc="Preset down", price=0.01)
R("R23", "10k", "BTN_UP", "+3V3", S)
R("R24", "10k", "BTN_DN", "+3V3", S)
C("C43", "100n", "BTN_UP", "GND", S, note="debounce")
C("C44", "100n", "BTN_DN", "GND", S, note="debounce")
P("RV1", "Device:R_Potentiometer_MountingPin", "10k lin", "Potentiometer_THT:Potentiometer_Alps_RK09K_Single_Vertical",
  {1: "+3V3A", 2: "VOL_POT", 3: "GND", "MP": "GND"}, S, mpn="RK09K 10k B", ali="RK09 9mm potentiometer B10K vertical",
  desc="Master volume -> ADC (digital volume)", price=0.15)
C("C21", "100n", "VOL_POT", "GND", S)
P("D3", "Device:LED_RAGB", "RGB CA", "LED_THT:LED_D5.0mm-4_RGB_Staggered_Pins", {1: "LED_R_K", 2: "+3V3", 3: "LED_G_K", 4: "LED_B_K"}, S,
  mpn="5mm RGB LED common anode", ali="5mm RGB LED common anode diffused",
  desc="Status LED, pin order R / common anode (long lead) / G / B. If yours is R/A/B/G just swap G and B in firmware", price=0.03)
R("R25", "220", "LED_R_K", "LED_R", S)
R("R26", "100", "LED_G_K", "LED_G", S)
R("R27", "47", "LED_B_K", "LED_B", S)
C("C22", "22u", "+5V", "GND", S, size="0805", volt="16V", note="Daisy VIN bulk")

# ========================================================================================
# SHEET: audio  (1 MOhm guitar buffer, headphone amp, line out)
# ========================================================================================
S = "audio"
P("J5", "Connector_Audio:AudioJack2_SwitchT", "GUITAR IN", "Connector_Audio:Jack_6.35mm_Neutrik_NMJ4HCD2_Horizontal",
  {"S": "GND", "T": "GTR_TIP", "TN": "GND"}, S, mpn="6.35mm mono switched jack", ali="6.35mm mono jack PCB switched",
  desc="Tip shorted to GND when unplugged (silent). Footprint = Neutrik NMJ4HCD2, adapt to your jack", price=0.4)
C("C23", "100p", "GTR_TIP", "GND", S, diel="C0G", volt="50V", note="RF filter")
R("R28", "2.2M", "GTR_TIP", "GND", S, note="pop-free plug-in")
C("C24", "22n", "GTR_TIP", "GTR_AC", S, size="0805", diel="C0G", volt="50V", note="DC block, C0G = no microphonics")
R("R29", "2.2M", "GTR_AC", "VREF", S, note="Zin ~ 2.2M || 2.2M = 1.1 MOhm")
P("D4", "Diode:BAV99", "BAV99", "Package_TO_SOT_SMD:SOT-23", {1: "GND", 2: "+5VA", 3: "GTR_AC"}, S,
  mpn="BAV99", ali="BAV99 SOT-23", desc="Input clamp (pin1=anode->GND, pin2=cathode->+5VA, pin3=common)", price=0.02)
R("R30", "1k", "GTR_AC", "OPA_INP", S)
P("U6", "Amplifier_Operational:MCP6022", "MCP6022", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
  {3: "OPA_INP", 2: "OPA_FB", 1: "BUF_OUT", 5: "VREF", 6: "VREF_BUF", 7: "VREF_BUF", 8: "+5VA", 4: "GND"}, S,
  mpn="MCP6022-I/SN", ali="MCP6022 SOIC-8", desc="CMOS RRIO op-amp, 8.7 nV/rtHz, pA bias -> ideal for 1 MOhm input", price=0.5)
R("R31", "10k", "BUF_OUT", "OPA_FB", S, note="unity gain by default")
R("R32", "10k", "OPA_FB", "VREF_BUF", S, dnp=True, note="fit for x2 (+6 dB) input gain")
R("R33", "100k", "+5VA", "VREF", S)
R("R34", "100k", "VREF", "GND", S)
C("C26", "10u", "VREF", "GND", S, size="0805", volt="16V")
C("C27", "100n", "+5VA", "GND", S)
C("C29", "10u", "BUF_OUT", "BUF_AC", S, size="0805", volt="16V")
R("R35", "100k", "BUF_AC", "GND", S)
R("R36", "100", "BUF_AC", "AUDIO_IN_L", S)
# Headphone amp: TPA6132A2 DirectPath (no output caps), single-ended input on IN-, IN+ to GND
P("U7", "Amplifier_Audio:TPA6132A2RTE", "TPA6132A2", "Package_DFN_QFN:WQFN-16-1EP_3x3mm_P0.5mm_EP1.6x1.6mm",
  {1: "HP_INL", 2: "GND", 3: "GND", 4: "HP_INR", 5: "HP_R", 6: "+3V3", 7: "GND", 8: "HPVSS", 9: "CPN", 10: "GND",
   11: "CPP", 12: "HPVDD", 13: "HP_EN", 14: "+3V3", 15: "GND", 16: "HP_L", 17: "GND"}, S,
  mpn="TPA6132A2RTER", ali="TPA6132A2RTER", desc="25 mW ground-referenced HP amp; G0=1,G1=0 -> 0 dB", price=0.8)
C("C30", "1u", "AUDIO_OUT_L", "HP_INL", S)
C("C31", "1u", "AUDIO_OUT_R", "HP_INR", S)
C("C32", "1u", "CPP", "CPN", S, note="flying cap")
C("C33", "2.2u", "HPVSS", "GND", S)
C("C34", "2.2u", "HPVDD", "GND", S, note="HPVDD: cap only, do NOT tie to VDD")
C("C35", "1u", "+3V3", "GND", S)
R("R37", "100k", "HP_EN", "GND", S, note="amp off until MCU enables it (pop-free)")
P("J6", "Connector_Audio:AudioJack3_SwitchTR", "PHONES", "guitar_amp:Jack_3.5mm_CUI_SJ1-3525N_Horizontal",
  {"T": "HP_L", "R": "HP_R", "S": "GND", "TN": "HP_DET_SW"}, S, mpn="CUI SJ1-3525N (or PJ-307 equivalent)",
  ali="3.5mm stereo jack 5 pin switched PJ-307", desc="Headphones; TN switch = plug detect", price=0.1)
R("R38", "10k", "HP_L", "GND", S, note="pulls HP_DET low when unplugged")
R("R39", "10k", "HP_DET_SW", "HP_DET", S, note="limits current from audio swing into GPIO")
R("R40", "100k", "HP_DET", "+3V3", S)
# Line out (direct from codec, AC coupled)
P("J7", "Connector_Audio:AudioJack3", "LINE OUT", "guitar_amp:Jack_3.5mm_CUI_SJ1-3523N_Horizontal",
  {"T": "LINE_L", "R": "LINE_R", "S": "GND"}, S, mpn="CUI SJ1-3523N (or PJ-307 equivalent)",
  ali="3.5mm stereo jack PCB", desc="Line out", price=0.1)
C("C37", "10u", "AUDIO_OUT_L", "LINE_L_AC", S, size="0805", volt="16V")
C("C38", "10u", "AUDIO_OUT_R", "LINE_R_AC", S, size="0805", volt="16V")
R("R41", "47k", "LINE_L_AC", "GND", S)
R("R42", "47k", "LINE_R_AC", "GND", S)
R("R43", "100", "LINE_L_AC", "LINE_L", S)
R("R44", "100", "LINE_R_AC", "LINE_R", S)

# ========================================================================================
# SHEET: wireless  (ESP32 classic: A2DP sink -> I2S to H7, BLE for app, UART control)
# ========================================================================================
S = "wireless"
P("U8", "RF_Module:ESP32-WROOM-32E", "ESP32-WROOM-32E", "guitar_amp:ESP32-WROOM-32E_NoVias",
  {1: "GND", 15: "GND", 38: "GND", 39: "GND", 2: "+3V3", 3: "ESP_EN", 25: "ESP_IO0", 35: "ESP_TXD0", 34: "ESP_RXD0",
   27: "H7_TX", 28: "H7_RX", 11: "I2S_BCLK", 10: "I2S_WS", 36: "I2S_DOUT_ESP", 7: "I2S_DIN_ESP"}, S,
  mpn="ESP32-WROOM-32E-N4", ali="ESP32-WROOM-32E N4 module",
  desc="Classic BT A2DP sink + BLE. IO16=RX from H7, IO17=TX to H7, I2S BCK=IO26 WS=IO25 DOUT=IO22", price=2.5)
R("R45", "10k", "ESP_EN", "+3V3", S)
C("C39", "1u", "ESP_EN", "GND", S, note="EN power-on delay")
R("R46", "10k", "ESP_IO0", "+3V3", S)
P("SW4", "Switch:SW_Push", "BOOT", "Button_Switch_SMD:SW_SPST_TL3342", {1: "ESP_IO0", 2: "GND"}, S,
  mpn="4x4 SMD tact", ali="4x4x1.5 SMD tactile switch", desc="ESP32 boot", price=0.02)
P("SW5", "Switch:SW_Push", "RESET", "Button_Switch_SMD:SW_SPST_TL3342", {1: "ESP_EN", 2: "GND"}, S,
  mpn="4x4 SMD tact", ali="4x4x1.5 SMD tactile switch", desc="ESP32 reset", price=0.02)
C("C40", "22u", "+3V3", "GND", S, size="0805", volt="16V")
C("C41", "10u", "+3V3", "GND", S, size="0805", volt="16V")
C("C42", "100n", "+3V3", "GND", S)
P("J8", "Connector_Generic:Conn_01x05", "ESP PROG", "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical",
  {1: "GND", 2: "ESP_TXD0", 3: "ESP_RXD0", 4: "ESP_EN", 5: "ESP_IO0"}, S, mpn="1x5 2.54 header",
  ali="2.54mm pin header 1x40 breakable", desc="ESP32 UART flashing: GND, TX, RX, EN, IO0 (no 3V3: board powers itself)", price=0.02)

# ---------- test points (1.5 mm bare pads) ------------------------------------------------
for _i, (_net, _sheet) in enumerate([("GND", "power"), ("VBUS", "power"), ("VBAT", "power"), ("VSYS", "power"),
                                     ("+3V3", "power"), ("+5V", "power"), ("+5VA", "audio"), ("BUF_OUT", "audio"),
                                     ("GND", "audio")], 1):
    P(f"TP{_i}", "Connector:TestPoint", _net, "TestPoint:TestPoint_Pad_D1.5mm", {1: _net}, _sheet,
      mpn="PCB pad (nothing to buy)", desc=f"Test point {_net} (bare pad, nothing to buy)", note="PCB pad only")

# ---------- power nets that get KiCad power symbols, and PWR_FLAG locations --------------
POWER_NETS = {"GND": "power:GND", "+3V3": "power:+3V3", "+5V": "power:+5V", "VBUS": "power:VBUS",
              "VSYS": "guitar_amp:VSYS", "VBAT": "guitar_amp:VBAT", "+5VA": "guitar_amp:+5VA",
              "+3V3A": "guitar_amp:+3V3A"}
PWR_FLAGS = {"power": ["GND", "+5VA"], "usb": ["VBUS"], "audio": ["HPVSS", "HPVDD"]}

SHEETS = [("power", "Power: charger + regulators"), ("usb", "USB-C"), ("mcu", "MCU: Daisy Seed + controls"),
          ("audio", "Audio: guitar in, phones, line out"), ("wireless", "Wireless: ESP32")]

NOTES = {
 "power": ["POWER TREE", "USB-C VBUS -> BQ24074 (power path) -> VSYS 3.5-4.4 V",
           "VSYS -> TPS63001 buck-boost -> +3V3 (ESP32, SD, HP amp)",
           "VSYS -> TPS61092 boost -> +5V (Daisy VIN) -> ferrite -> +5VA (guitar buffer)",
           "SW1 drives regulator EN pins: battery still charges with unit off.",
           "Input limit: CHG_HI=0 -> 500 mA (USB default), CHG_HI=1 -> 1.34 A (only after FUSB302 sees 1.5/3 A Rp).",
           "Both converters run forced-PWM (PS/SYNC high) to keep switching noise out of the audio band."],
 "usb": ["USB-C: device mode via Daisy USB HS port (internal FS PHY) on pins 36/37.",
         "FUSB302B powers up with Rd on CC -> sink works with MCU off. Phase 2 (host / analog headphones):",
         "add FSA4480 on D+/D-/SBU and a VBUS source switch; SBU1/2 are already broken out to J3."],
 "mcu": ["Daisy Seed plugs into 2x20 female headers (DIP-40, 15.24 mm row spacing).",
         "Do NOT connect Daisy pin 38 (3V3D) to +3V3: both are regulator outputs.",
         "VERIFY every pin against the Daisy Seed datasheet for your board revision before ordering PCBs.",
         "SAI2 block B (slave RX): SCK_B=D28/PA2, FS_B=D27/PG9, SD_B=D25/PA0. USART1: D13 TX, D14 RX."],
 "audio": ["Guitar: 1.1 MOhm input, C0G coupling, BAV99 clamp, MCP6022 unity buffer biased at 2.5 V.",
           "Only Daisy AUDIO_IN_L is used (mono guitar). AUDIO_IN_R left free.",
           "TPA6132A2: inverting, single-ended input on IN- with IN+ grounded. Gain 0 dB (G0=1,G1=0).",
           "Line out taps the codec output directly through 10 uF + 100 R."],
 "wireless": ["ESP32 classic: A2DP sink (44.1 kHz) -> I2S master -> H7 SAI2 slave; resample to 48 kHz in H7 firmware.",
              "BLE GATT for the phone app (Web Bluetooth). Control/presets to H7 over UART 921600 baud.",
              "H7 can reset/boot-select the ESP32 (ESP_EN, ESP_IO0 as open-drain) for in-system ESP firmware updates."],
}
