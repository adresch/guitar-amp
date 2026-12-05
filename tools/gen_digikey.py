"""DigiKey order list: groups design.py parts by MPN (the manufacturer part number DigiKey sells under).
Status column says how each part was checked on 2026-11-13:
  IN STOCK   = DigiKey's own product listing showed stock (search-indexed snapshot; DigiKey blocks automated reads,
               so re-check quantities on digikey.com before ordering)
  UNCHECKED  = not confirmed at DigiKey
DigiKey's own part numbers ("-ND") are filled in only where they were seen on a DigiKey page.
The LCSC column comes from design.py (looked up on lcsc.com the same day).
"""
import csv, os, sys, urllib.parse
from collections import OrderedDict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import design as D

S, U = "IN STOCK", "UNCHECKED"
CHECKED = "Checked 2026-11-13"
STATUS = {   # MPN -> (status, DigiKey part number, note)
    "TPA6138A2PWR": (S, "296-28248-1-ND", "~7,000 in stock (US)"),
    "AP2112K-3.3TRG1": (S, "AP2112K-3.3TRG1DICT-ND", "~420,000"),
    "MCP6022-I/SN": (S, "MCP6022-I/SN-ND", "~8,000-10,000"),
    "ESP32-WROOM-32E-N4": (S, "", "~6,000-14,000"),
    "USB4135-GF-A": (S, "", "~6,200"),
    "NMJ4HCD2": (S, "", "~516: low, order early. Not stocked at LCSC"),
    "SJ1-3525N": (S, "CP1-3525N-ND", "~4,500-6,000"),
    "RK09K1130A5R": (S, "4809-RK09K1130A5R-ND", "~470: lowest stock on the board, order early"),
    "B3F-1000": (S, "SW400-ND", "~21,000"),
    "61300511121": (S, "732-5318-ND", "~43,000. Not stocked at LCSC"),
    "TL3342F160QG/TR": (S, "", "~72,000"),
    "WP154A4SEJ3VBDZGW/CA": (S, "754-2029-ND", "~17,000. Pin order 1 red / 2 anode / 3 blue / 4 green, matches the schematic"),
    "SS14": (S, "", "~116,000 (onsemi)"),
    "SMAJ5.0CA": (S, "", "~86,000 (Littelfuse; UK listing)"),
    "BAV99LT1G": (S, "", "~400,000"),
    "BLM18KG601SN1D": (S, "", "~1,150,000"),
    "PPTC201LFBN-RC": (S, "S7018-ND", "~19,000. Sockets for the Daisy Seed"),
    "C0805C223J5GACTU": (S, "399-C0805C223J5GACTUCT-ND", "~5,000"),
    "GRM188R61E105KAADD": (S, "", "~40,000-80,000. Replaces Samsung CL10A105KA8NNNC (out of stock at DigiKey)"),
    "CL10A225KO8NNNC": (S, "", "~580,000"),
    "C0603C104K5RACTU": (S, "399-5089-1-ND", "~2.5-5 million. Replaces Samsung CL10B104KB8NNNC (out of stock at DigiKey)"),
    "CL10C101JB8NNNC": (S, "", "~600,000"),
    "C2012X5R1V106K125AC": (S, "", "~34,000 (35 V part). Replaces Samsung CL21A106KOQNNNE (out of stock); "
                                  "most 10 uF 0805 parts were out of stock at DigiKey"),
    "C0805C226M8PACTU": (S, "", "~40,000. 10 V part: replaces Samsung CL21A226MAQNNNE (obsolete); "
                               "no 16-25 V 22 uF 0805 was in stock"),
    "CL21B225KAFNNNE": (S, "1276-2954-1-ND", "~400,000"),
    "RC0603FR-07100KL": (S, "", "~408,000 (US)"),
    "RC0603FR-071KL": (S, "", "~4.8 million"),
    "RC0603FR-072M2L": (S, "", "~180,000"),
    "RC0603FR-075K1L": (S, "311-5.10KHRCT-ND", "~930,000 (US)"),
    "ERJ-3EKF1002V": (S, "P10.0KHCT-ND", "~1.9 million. Replaces Yageo RC0603FR-0710KL (out of stock at DigiKey US)"),
    "ERJ-3EKF1000V": (S, "P100HCT-ND", "~1.6 million. Replaces Yageo RC0603FR-07100RL (out of stock)"),
    "ERJ-3EKF2200V": (S, "P220HCT-ND", "~130,000. Replaces Yageo RC0603FR-07220RL (conflicting stock)"),
    "ERJ-3EKF47R0V": (S, "P47.0HCT-ND", "~150,000. Replaces Yageo RC0603FR-0747RL (conflicting stock)"),
    "Daisy Seed 65MB": ("NOT AT DIGIKEY", "", "Buy from electro-smith.com or a synth-DIY shop"),
}

rows = OrderedDict()
for p in D.PARTS:
    ref = p["ref"]
    if ref.startswith("TP"):
        continue
    st, dk, note = STATUS.get(p["mpn"], (U, "", ""))
    key = (p["mpn"], p["dnp"])
    r = rows.setdefault(key, dict(refs=[], value=p["value"], mfr=p["mfr"], lcsc=p.get("lcsc", ""), st=st, dk=dk,
                                  note=f"{p['desc']}. {note}" if note else p["desc"], dnp=p["dnp"]))
    r["refs"].append(ref)
st, dk, note = STATUS["PPTC201LFBN-RC"]
rows[("PPTC201LFBN-RC", False)] = dict(refs=["A1 sockets"], value="1x20 socket 2.54 mm", mfr="Sullins",
                                       lcsc=D.LCSC.get("PPTC201LFBN-RC", ""), st=st, dk=dk, note=note, dnp=False, qty=2)

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bom", "guitar_amp_DigiKey.csv")
with open(out, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Refs", "Qty/board", "Value", "Manufacturer", "MPN", "DigiKey part number", CHECKED, "LCSC Part #", "Fitted",
                "Description / notes", "DigiKey search"])
    for (mpn, dnp), r in sorted(rows.items(), key=lambda kv: (kv[1]["dnp"], kv[1]["refs"][0].rstrip("0123456789"), kv[0][0])):
        w.writerow([", ".join(r["refs"]), r.get("qty", len(r["refs"])), r["value"], r["mfr"], mpn, r["dk"], r["st"], r["lcsc"],
                    "DNP" if dnp else "yes", r["note"],
                    "" if r["st"] == "NOT AT DIGIKEY" else "https://www.digikey.com/en/products/result?keywords=" + urllib.parse.quote(mpn)])
import collections
c = collections.Counter(r["st"] for r in rows.values())
missing = [k[0] for k, r in rows.items() if r["st"] != "NOT AT DIGIKEY" and not r["lcsc"]]
print(f"{len(rows)} lines -> {os.path.normpath(out)}  {dict(c)}; no LCSC number: {missing}")
