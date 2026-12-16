"""Brain rev B ordering BOM: MPN, LCSC and DigiKey part numbers for every line. No prices.

Run from the repo root:  python kicad/brain/rev_b/gen_bom.py
Writes kicad/brain/rev_b/bom/:
  brain_revB_BOM.csv      one line per MPN: refs, qty, MPN, LCSC #, LCSC alternative, DigiKey #
  brain_revB_JLC_BOM.csv  JLCPCB assembly format (Designator, Footprint, Quantity, Value, LCSC Part #),
                          using the LCSC alternative where the exact part is out of stock or not sold there.
Not in production/: KiCad's Fabrication Toolkit rewrites that folder on every run.

LCSC numbers and stock were checked on lcsc.com on 2026-12-14.
DigiKey part numbers and stock come from DigiKey's Product Information v4 API (2026-12-14). The API key lives
outside the repo and this script doesn't call DigiKey: re-run the lookup by hand and update DIGIKEY below.
"""
import csv, os, sys, urllib.parse
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "..", "tools")]   # rev B's design.py first, tools/ for kicad_paths
import design as D
assert os.path.dirname(os.path.abspath(D.__file__)) == HERE, D.__file__

CHECKED = "2026-12-14"

# Parts design.py leaves without an MPN: proposed here, not yet in design.py.  ref -> (manufacturer, MPN, qty per board, note)
FILL = {
    "Y1": ("Abracon", "ABM8-16.000MHZ-10-1-U-T", 1, "Proposed: 16 MHz, CL 10 pF, +-10 ppm, 3225 (design.py has no MPN). Matches the 12 pF load caps"),
    "J1": ("Wurth", "61302011121", 2, "Proposed: 1x20 male header 2.54 mm, 2 per board (the two Seed rows). Must mate Proto 1's Daisy sockets"),
    "J3": ("Samtec", "FTSH-105-01-L-DV-K", 1, "Proposed: Cortex debug 2x5 1.27 mm SMD (design.py has no MPN). Check the pads against PinHeader_2x05_P1.27mm_Vertical_SMD"),
}

# MPN -> (LCSC #, stock note on the check date)
LCSC = {
    "STM32H723ZGT6": ("C730146", "31 in stock"),
    "PCM3060PWR": ("C2651841", "630 in stock"),
    "APS6404L-3SQR-SN": ("C5333729", "1,186 in stock"),
    "IS25LP064A-JBLE": ("C2841348", "5,382 in stock (listed as IS25LP064A-JBLE-TR, same part on reel)"),
    "AP7361C-33E-13": ("C500795", "2,280 in stock"),
    "LP5907MFX-3.3/NOPB": ("C80670", "27,750 in stock"),
    "USBLC6-2SC6": ("C7519", "38,800 in stock (ST)"),
    "USB4105-GF-A-120": ("C5184243", "1,925 in stock"),
    "SS14": ("C83852", "onsemi part: no stock shown"),
    "BLM18KG601SN1D": ("C85833", "1.4 M in stock"),
    "TL3342F160QG/TR": ("C2886898", "ONLY 2 in stock (listed as TL3342F160QG; the /TR listing C2918453 has 0)"),
    "150060GS75000": ("", "not sold at LCSC"),
    "C0603C104K5RACTU": ("C127833", "OUT OF STOCK"),
    "C2012X5R1V106K125AC": ("C2168250", "OUT OF STOCK"),
    "C0805C226M8PACTU": ("C22442507", "OUT OF STOCK"),
    "GRM188R61E105KAADD": ("C3902541", "only 10 in stock"),
    "CL10A225KO8NNNC": ("C23630", "810,000 in stock"),
    "CL21A475KAQNNNE": ("C1779", "233,000 in stock"),
    "CL10C120JB8NNNC": ("C38523", "22,300 in stock"),
    "RC0603JR-070RL": ("C95177", "2.6 M in stock"),
    "RC0603FR-0722RL": ("C107701", "907,000 in stock"),
    "ERJ-3EKF1000V": ("C193336", "71,000 in stock"),
    "RC0603FR-071KL": ("C22548", "9.5 M in stock"),
    "RC0603FR-075K1L": ("C105580", "4.4 M in stock"),
    "ERJ-3EKF1002V": ("C191124", "67,900 in stock"),
    "RC0603FR-07100KL": ("C14675", "10 M in stock"),
    "RC0603FR-07220KL": ("C123420", "666,000 in stock"),
    "ABM8-16.000MHZ-10-1-U-T": ("C1986553", "328 in stock"),
    "61302011121": ("", "Wurth part not sold at LCSC"),
    "FTSH-105-01-L-DV-K": ("C5155080", "5,104 in stock"),
}

# MPN -> (alternative MPN, LCSC #, note): in stock at LCSC, for when the exact part is not
LCSC_ALT = {
    "C0603C104K5RACTU": ("Samsung CL10B104KB8NNNC", "C1591", "100 nF 50 V X7R 0603, 527,000 in stock"),
    "C2012X5R1V106K125AC": ("Samsung CL21A106KAYNNNE", "C15850", "10 uF 25 V X5R 0805, 1.4 M in stock"),
    "C0805C226M8PACTU": ("Samsung CL21A226MOQNNNE", "C98190", "22 uF 16 V X5R 0805, 2.3 M in stock: also fine on the +5V input"),
    "150060GS75000": ("KENTO KT-0603G", "C12624", "green 0603 LED, 419,800 in stock. Check the brightness with the 1k resistor"),
    "TL3342F160QG/TR": ("", "", "no alternative checked: buy at DigiKey, or order early"),
    "61302011121": ("hanxia HX PZ2.54-1x20P ZZ", "C42372512", "1x20 male 2.54 mm, 2,660 in stock: check the pin length"),
    "SS14": ("", "", "no in-stock alternative checked: any SS14 in SMA fits"),
}

# MPN -> (DigiKey part number, stock), from DigiKey's Product Information v4 API on 2026-12-14.
# Cut tape (CT) where DigiKey offers it; tray, tube or bag where that is the only small-quantity packaging.
DIGIKEY = {
    "C0805C226M8PACTU": ("399-C0805C226M8PACTUCT-ND", "9,667"),
    "C0603C104K5RACTU": ("399-C0603C104K5RACTUCT-ND", "687,798"),
    "C2012X5R1V106K125AC": ("445-14418-1-ND", "0"),
    "GRM188R61E105KAADD": ("490-16608-1-ND", "78,294 (Murata: not for new designs)"),
    "CL21A475KAQNNNE": ("1276-CL21A475KAQNNNECT-ND", "70"),
    "CL10A225KO8NNNC": ("1276-1040-1-ND", "0"),
    "CL10C120JB8NNNC": ("1276-1254-1-ND", "112,168"),
    "SS14": ("SS14CT-ND", "131,197 (onsemi)"),
    "150060GS75000": ("732-4971-1-ND", "467,015"),
    "BLM18KG601SN1D": ("490-5258-1-ND", "1,020,284"),
    "61302011121": ("732-5329-ND", "4,634 (bag)"),
    "USB4105-GF-A-120": ("2073-USB4105-GF-A-120CT-ND", "79,644"),
    "FTSH-105-01-L-DV-K": ("SAM8799-ND", "93,573 (tube)"),
    "RC0603FR-075K1L": ("311-5.10KHRCT-ND", "1,132,031"),
    "ERJ-3EKF1002V": ("P10.0KHCT-ND", "0"),
    "RC0603FR-071KL": ("311-1.00KHRCT-ND", "806"),
    "RC0603JR-070RL": ("311-0.0GRCT-ND", "6.1 M"),
    "RC0603FR-0722RL": ("311-22.0HRCT-ND", "470,063"),
    "RC0603FR-07220KL": ("311-220KHRCT-ND", "250,902"),
    "RC0603FR-07100KL": ("311-100KHRCT-ND", "0"),
    "ERJ-3EKF1000V": ("P100HCT-ND", "2,035,645"),
    "TL3342F160QG/TR": ("EG2531CT-ND", "117,727"),
    "AP7361C-33E-13": ("AP7361C-33E-13DICT-ND", "0"),
    "LP5907MFX-3.3/NOPB": ("296-38557-1-ND", "210,605"),
    "STM32H723ZGT6": ("497-STM32H723ZGT6-ND", "0 (tray)"),
    "APS6404L-3SQR-SN": ("", "not sold at DigiKey"),
    "USBLC6-2SC6": ("497-5235-1-ND", "102,902 (ST)"),
    "IS25LP064A-JBLE": ("706-1440-5-ND", "1,414 (tube)"),
    "PCM3060PWR": ("296-38201-1-ND", "9,551"),
    "ABM8-16.000MHZ-10-1-U-T": ("535-9675-1-ND", "97,870"),
}

def refkey(r):
    return (r.rstrip("0123456789"), int("".join(c for c in r if c.isdigit()) or 0))

rows = OrderedDict()
for p in D.PARTS:
    if p["dnp"]:
        continue
    mfr, mpn, qty, note = p["mfr"], p["mpn"], 1, p.get("note") or ""
    if p["ref"] in FILL:
        assert not mpn, f"{p['ref']} has an MPN in design.py now: drop it from FILL"
        mfr, mpn, qty, note = FILL[p["ref"]]
    assert mpn, f"{p['ref']} has no MPN"
    r = rows.setdefault(mpn, dict(refs=[], qty=0, value=p["value"], mfr=mfr, fp=p["fp"].split(":")[1], desc=p["desc"], note=note))
    r["refs"].append(p["ref"]); r["qty"] += qty

missing = [m for m in rows if m not in LCSC or m not in DIGIKEY]
assert not missing, f"no LCSC or DigiKey entry for {missing}"

out_dir = os.path.join(HERE, "bom")
os.makedirs(out_dir, exist_ok=True)
lines = sorted(rows.items(), key=lambda kv: refkey(sorted(kv[1]["refs"], key=refkey)[0]))

with open(os.path.join(out_dir, "brain_revB_BOM.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Refs", "Qty/board", "Value", "Manufacturer", "MPN", "LCSC #", f"LCSC stock {CHECKED}",
                "LCSC alternative", "LCSC alternative #", "DigiKey #", f"DigiKey stock {CHECKED}", "DigiKey search", "Description", "Notes"])
    for mpn, r in lines:
        lc, stock = LCSC[mpn]
        alt, alt_lc, alt_note = LCSC_ALT.get(mpn, ("", "", ""))
        w.writerow([", ".join(sorted(r["refs"], key=refkey)), r["qty"], r["value"], r["mfr"], mpn, lc, stock,
                    f"{alt} ({alt_note})" if alt else alt_note, alt_lc, *DIGIKEY[mpn],
                    "https://www.digikey.com/en/products/result?keywords=" + urllib.parse.quote(mpn, safe=""),
                    r["desc"], r["note"]])

with open(os.path.join(out_dir, "brain_revB_JLC_BOM.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Designator", "Footprint", "Quantity", "Value", "LCSC Part #"])
    for mpn, r in lines:
        lc, stock = LCSC[mpn]
        use_alt = mpn in LCSC_ALT and (not lc or "OUT OF STOCK" in stock) and LCSC_ALT[mpn][1]
        w.writerow([", ".join(sorted(r["refs"], key=refkey)), r["fp"], len(r["refs"]), r["value"],
                    LCSC_ALT[mpn][1] if use_alt else lc])

n_parts = sum(len(r["refs"]) for r in rows.values())
fitted = sum(1 for p in D.PARTS if not p["dnp"])
assert n_parts == fitted, (n_parts, fitted)
print(f"{len(rows)} lines, {n_parts} parts (all {fitted} fitted parts), "
      f"{sum(1 for m in rows if DIGIKEY[m][0])} with a DigiKey number, "
      f"{sum(1 for m in rows if LCSC[m][0])} with an exact LCSC number -> {out_dir}")
