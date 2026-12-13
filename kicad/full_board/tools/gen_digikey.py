"""DigiKey order list: maps each BOM line of design.py to a manufacturer part number DigiKey lists.
Status column says how each one was checked on 2026-11-11:
  IN STOCK  = exact match with an in-stock offer on digikey.com
  LISTED    = DigiKey product page found by web search (live stock not read)
  UNCHECKED = well-known part number from memory, not looked up
"""
import csv, os, sys, urllib.parse
from collections import OrderedDict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import design as D

S, L, U = "IN STOCK", "LISTED", "UNCHECKED"
BY_REF = {   # ref -> (manufacturer, MPN, status, note)
    "U1": ("Texas Instruments", "BQ24074RGTR", S, ""),
    "U2": ("Texas Instruments", "TPS63001DRCR", S, ""),
    "U3": ("Texas Instruments", "TPS61092RSAR", L, "Listing showed stock via Rochester marketplace; check lead time"),
    "U4": ("STMicroelectronics", "USBLC6-2SC6", S, ""),
    "U5": ("onsemi", "FUSB302BMPX", U, ""),
    "U6": ("Microchip", "MCP6022-I/SN", U, ""),
    "U7": ("Texas Instruments", "TPA6132A2RTER", U, ""),
    "U8": ("Espressif", "ESP32-WROOM-32E-N4", S, ""),
    "Q1": ("onsemi", "2N7002LT1G", S, ""),
    "Q2": ("Alpha & Omega", "AO3401A", S, ""),
    "D1": ("Lite-On", "LTST-C191KRKT", U, "Any red 0603 LED works"),
    "D2": ("Littelfuse", "SMAJ5.0CA", S, ""),
    "D3": ("Kingbright", "WP154A4SEJ3VBDZGW/CA", L, "DigiKey 754-2029-ND. Pin order is R / anode / B / G: green and blue are swapped vs the "
                                                    "schematic names, fix in firmware. Confirm 4 leads on the datasheet"),
    "D4": ("onsemi", "BAV99LT1G", S, ""),
    "FB1": ("Murata", "BLM18KG601SN1D", L, "600 ohm, 1.3 A (BLM18PG601 was not found at DigiKey)"),
    "L1": ("Taiyo Yuden", "NRS4018T2R2MDGJ", L, "2.2 uH, 2.2 A, 4x4x1.8 mm"),
    "L2": ("Taiyo Yuden", "NRS5040T6R8MMGJ", L, "6.8 uH, 2.4 A, 4.9x4.9x4.1 mm"),
    "J1": ("JST", "S2B-PH-K-S(LF)(SN)", L, "DigiKey 455-1719-ND"),
    "J2": ("GCT", "USB4105-GF-A", L, "HRO TYPE-C-31-M-12 is not sold by DigiKey. USB4105 pegs and shell legs match the HRO footprint "
                                    "within 0.05 mm (compared in the KiCad library); check the signal-lead overlap on the datasheet"),
    "J3": ("Wurth", "61300211121", U, "DNP"),
    "J4": ("Hirose", "DM3D-SF", L, ""),
    "J5": ("Neutrik", "NMJ4HCD2", U, "An aggregator showed a DigiKey listing; not confirmed on DigiKey itself"),
    "J6": ("Same Sky (CUI)", "SJ1-3525N", L, ""),
    "J7": ("Same Sky (CUI)", "SJ1-3523N", L, "DigiKey CP1-3523N-ND"),
    "J8": ("Wurth", "61300511121", U, ""),
    "RV1": ("Alps Alpine", "RK09K1130A5R", L, "10k linear RK09K listed; check on the drawing that this suffix is the vertical-shaft type "
                                             "that fits the RK09K_Single_Vertical footprint"),
    "SW1": ("C&K", "PCM12SMTR", L, "Last-time-buy date has passed: buy while stock lasts. DigiKey suggests Nidec CUS-12TB as similar "
                                   "(different footprint)"),
    "SW2": ("Omron", "B3F-1000", U, ""), "SW3": ("Omron", "B3F-1000", U, ""),
    "SW4": ("E-Switch", "TL3342F160QG/TR", L, ""), "SW5": ("E-Switch", "TL3342F160QG/TR", L, ""),
    "A1": ("Electro-Smith", "Daisy Seed 65MB", "NOT AT DIGIKEY", "Buy from electro-smith.com or a synth-DIY shop"),
}
R_CODE = {"10k": "10K", "1M": "1M", "47k": "47K", "1k": "1K", "4.7k": "4K7", "220": "220R", "100": "100R", "47": "47R",
          "2.2M": "2M2", "1.2k": "1K2", "100k": "100K", "2.2k": "2K2", "5.1k": "5K1", "15k": "15K"}
C_MPN = {("1u", "0603"): "CL10A105KA8NNNC", ("100n", "0603"): "CL10B104KB8NNNC", ("2.2u", "0603"): "CL10A225KO8NNNC",
         ("100p", "0603"): "CL10C101JB8NNNC", ("4.7u", "0805"): "CL21A475KAQNNNE", ("10u", "0805"): "CL21A106KOQNNNE",
         ("22u", "0805"): "CL21A226MAQNNNE", ("22n", "0805"): "GRM2195C1H223JA01D"}

rows = OrderedDict()
for p in D.PARTS:
    ref = p["ref"]
    if ref.startswith("TP"):
        continue
    size = p["fp"].split(":")[1].split("_")[1] if p["lib"] in ("Device:R", "Device:C") else ""
    if p["lib"] == "Device:R":
        m = ("Yageo", f"RC0603FR-07{R_CODE[p['value']]}L", U, "1 % 0603")
    elif p["lib"] == "Device:C":
        mpn = C_MPN[(p["value"], size)]
        m = ("Murata" if mpn.startswith("GRM") else "Samsung", mpn, U, "C0G" if p["value"] in ("100p", "22n") else "X5R/X7R, 16 V or higher")
    else:
        m = BY_REF[ref]
    key = (m[1], p["dnp"])
    r = rows.setdefault(key, dict(refs=[], value=p["value"], m=m, dnp=p["dnp"]))
    r["refs"].append(ref)

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bom", "guitar_amp_DigiKey.csv")
with open(out, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Refs", "Qty/board", "Value", "Manufacturer", "MPN (search this at DigiKey)", "Checked 2026-11-11", "Fitted", "Notes", "DigiKey search"])
    for (mpn, dnp), r in sorted(rows.items(), key=lambda kv: (kv[1]["dnp"], kv[1]["refs"][0].rstrip("0123456789"), kv[0][0])):
        w.writerow([", ".join(r["refs"]), len(r["refs"]), r["value"], r["m"][0], mpn, r["m"][2], "DNP" if dnp else "yes", r["m"][3],
                    "" if r["m"][2] == "NOT AT DIGIKEY" else "https://www.digikey.com/en/products/result?keywords=" + urllib.parse.quote(mpn)])
    w.writerow(["A1 sockets", 2, "1x20 socket 2.54 mm", "Sullins", "PPTC201LFBN-RC", U, "yes", "Sockets for the Daisy Seed", ""])
import collections
c = collections.Counter(r["m"][2] for r in rows.values())
print(f"{len(rows)} lines -> {os.path.normpath(out)}  {dict(c)}")
