"""Build the ordering BOM (xlsx + csv) from design.py. Prices are rough AliExpress estimates in USD."""
import csv, os, sys
from collections import OrderedDict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import design as D
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")

# (pack size, est. USD per pack) for passives by kind; other parts use per-part price with pack below
PASSIVE_PACK = {"R": (100, 0.6), "C": (100, 1.0)}
IC_PACK = {"U1": 5, "U2": 5, "U3": 5, "U4": 10, "U5": 5, "U6": 10, "U7": 5, "U8": 2, "Q1": 50, "D1": 100, "D2": 20,
           "D3": 20, "D4": 50, "L1": 10, "L2": 10, "FB1": 100, "J1": 10, "J2": 10, "J4": 10, "J5": 5, "J6": 10,
           "J7": 10, "J8": 10, "SW1": 10, "SW2": 20, "SW3": 20, "SW4": 20, "SW5": 20, "RV1": 10, "A1": 1, "J3": 10}

groups = OrderedDict()
for p in D.PARTS:
    kind = "R" if p["lib"] == "Device:R" else "C" if p["lib"] == "Device:C" else None
    key = (kind or p["mpn"], p["value"] if kind else "", p["fp"] if kind else "", p["mpn"] if kind else "", p["dnp"])
    g = groups.setdefault(key, dict(refs=[], p=p, kind=kind))
    g["refs"].append(p["ref"])

def cat(g):
    k, p = g["kind"], g["p"]
    if k == "R": return "1 Resistors"
    if k == "C": return "2 Capacitors"
    if p["ref"].startswith(("U", "Q", "A")): return "0 ICs & modules"
    if p["ref"].startswith(("D", "L", "FB")): return "3 Diodes, LEDs, inductors"
    return "4 Connectors & switches"

rows = []
for key, g in groups.items():
    p, k = g["p"], g["kind"]
    if k:
        pack, ppack = PASSIVE_PACK[k]
        size = p["fp"].split("_")[1]
        desc = f"{'Resistor' if k == 'R' else 'Capacitor'} {p['value']} {size}" + ("" if k == "R" else " " + " ".join(p["mpn"].split()[1:3]))
        search = p["ali"] if k == "C" else f"{size} resistor {p['value']} 1% 100pcs"
        if k == "C":
            search = f"{size} capacitor {p['value']} {p['mpn'].split()[1]} {p['mpn'].split()[2]} 100pcs"
    else:
        pack = IC_PACK.get(p["ref"], 10)
        ppack = round(p["price"] * pack * (1.0 if pack <= 5 else 0.6), 2)
        desc, search = p["desc"], p["ali"]
    src = "Electro-Smith (electro-smith.com)" if p["ref"] == "A1" else "AliExpress"
    rows.append(dict(cat=cat(g), refs=", ".join(sorted(g["refs"], key=lambda r: (r.rstrip('0123456789'), int(''.join(c for c in r if c.isdigit()) or 0)))),
                     qty=len(g["refs"]), value=p["value"], mpn=p["mpn"], fp=p["fp"].split(":")[1], desc=desc,
                     search=search, pack=pack, ppack=ppack, src=src, dnp=key[-1],
                     note=("DNP / optional - " if key[-1] else "") + (p.get("note") or "")))
rows.sort(key=lambda r: (r["dnp"], r["cat"], r["refs"]))

EXTRA = [  # off-board items & things not on the schematic
    ("5 Off-board", "-", 1, "LiPo 1S 3000-3500 mAh", "e.g. 105060 / 104060 LiPo with PCM", "", "Battery, MUST have protection PCB, JST-PH 2.0 lead (check polarity!)",
     "3.7V 3000mAh lipo 105060 JST PH2.0 protection", 1, 8.0, "AliExpress"),
    ("5 Off-board", "A1 socket", 2, "1x20 female header", "2.54 mm female header 1x20", "", "Sockets for Daisy Seed (15.24 mm apart)",
     "2.54mm female header 1x20 single row", 20, 1.5, "AliExpress"),
    ("5 Off-board", "RV1", 1, "Knob", "6 mm D-shaft knob", "", "Knob for RK09 pot", "6mm D shaft knob small aluminium", 10, 2.0, "AliExpress"),
    ("6 Dev tools", "-", 1, "USB-UART 3.3 V", "CP2102 / CH340 USB-TTL", "", "Flash ESP32 through J8 (set to 3.3 V)",
     "CP2102 USB TTL 3.3V module", 1, 2.0, "AliExpress"),
    ("6 Dev tools", "-", 1, "ESP32 dev board", "ESP32-WROOM-32E DevKitC", "", "Optional: start A2DP->I2S firmware on a breadboard before the PCB arrives",
     "ESP32 DevKitC WROOM-32E", 1, 4.0, "AliExpress"),
    ("6 Dev tools", "-", 1, "BQ24074 breakout", "Adafruit-style BQ24074 USB charger board", "", "Optional: power the breadboard prototype from LiPo",
     "BQ24074 lipo charger module", 1, 3.0, "AliExpress"),
    ("6 Dev tools", "-", 1, "Solder paste + flux", "Sn63/Pb37 or SAC305 T4 paste, flux gel", "", "QFN parts (U1,U2,U3,U5,U7) need paste + hot air or hotplate",
     "solder paste T4 + flux paste", 1, 6.0, "AliExpress"),
    ("6 Dev tools", "-", 1, "PCB + stencil", "4-layer 1.6 mm, 5 pcs", "", "Order from JLCPCB / PCBWay, not AliExpress", "-", 1, 15.0, "JLCPCB / PCBWay"),
]

wb = Workbook(); ws = wb.active; ws.title = "BOM"
hdr = ["Category", "Refs", "Qty/board", "Value", "Part / MPN", "Footprint", "Description", "AliExpress search term",
       "Pack size", "Est. USD/pack", "Qty to buy", "Packs", "Est. USD", "Source", "Notes"]
ws["A1"] = "Pocket guitar amp Rev A - order list"; ws["A1"].font = Font(bold=True, size=14)
ws["A2"] = "Boards to build:"; ws["C2"] = 3; ws["C2"].fill = PatternFill("solid", fgColor="FFF2CC"); ws["C2"].font = Font(bold=True)
ws["D2"] = "<- change this; quantities and cost update. Prices are rough AliExpress estimates (USD), check live listings."
ws["A3"] = "Spare factor:"; ws["C3"] = 0.2; ws["C3"].fill = PatternFill("solid", fgColor="FFF2CC")
ws["D3"] = "extra fraction for small parts you will drop/lose (0402/0603/QFN)"
HR = 5
for i, h in enumerate(hdr, 1):
    c = ws.cell(HR, i, h); c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="305496")
r = HR + 1
def put(vals, dnp=False):
    global r
    cat_, refs, qty, value, mpn, fp, desc, search, pack, ppack, src, note = vals
    for i, v in enumerate([cat_, refs, qty, value, mpn, fp, desc, search, pack, ppack], 1):
        ws.cell(r, i, v)
    if dnp:
        ws.cell(r, 11, 0)
    else:
        ws.cell(r, 11, f"=C{r}*$C$2" if src.startswith("Electro") else f"=CEILING(C{r}*$C$2*(1+$C$3),1)" if not cat_.startswith(("Off", "Dev")) else f"=C{r}*IF(LEFT(A{r},3)=\"Dev\",1,$C$2)")
    ws.cell(r, 12, f"=IF(K{r}=0,0,CEILING(K{r}/I{r},1))")
    ws.cell(r, 13, f"=L{r}*J{r}")
    ws.cell(r, 14, src); ws.cell(r, 15, note)
    if dnp:
        for i in range(1, 16): ws.cell(r, i).font = Font(color="808080", italic=True)
    r += 1
for x in rows:
    put([x["cat"][2:], x["refs"], x["qty"], x["value"], x["mpn"], x["fp"], x["desc"], x["search"], x["pack"],
         x["ppack"], x["src"], x["note"]], dnp=x["dnp"])
for e in EXTRA:
    put([e[0][2:]] + list(e[1:8]) + [e[8], e[9], e[10], ""])
ws.cell(r + 1, 12, "TOTAL").font = Font(bold=True)
ws.cell(r + 1, 13, f"=SUM(M{HR+1}:M{r-1})").font = Font(bold=True)
ws.cell(r + 2, 12, "of which Daisy").font = Font(italic=True)
ws.cell(r + 2, 13, f'=SUMIF(N{HR+1}:N{r-1},"Electro-Smith*",M{HR+1}:M{r-1})')
for col in (10, 13):
    for rr in range(HR + 1, r + 3):
        ws.cell(rr, col).number_format = '"$"#,##0.00'
widths = [20, 26, 9, 16, 30, 34, 50, 44, 9, 12, 10, 7, 10, 22, 60]
for i, w in enumerate(widths, 1):
    ws.column_dimensions[get_column_letter(i)].width = w
ws.freeze_panes = ws.cell(HR + 1, 3)
ws.auto_filter.ref = f"A{HR}:O{r-1}"

# per-reference sheet (for assembly)
ws2 = wb.create_sheet("By reference")
h2 = ["Ref", "Sheet", "Value", "MPN", "Footprint", "Fitted", "Description", "Notes"]
for i, h in enumerate(h2, 1):
    c = ws2.cell(1, i, h); c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="305496")
for j, p in enumerate(sorted(D.PARTS, key=lambda p: (p["ref"].rstrip('0123456789'), int(''.join(c for c in p["ref"] if c.isdigit())))), 2):
    for i, v in enumerate([p["ref"], p["sheet"], p["value"], p["mpn"], p["fp"], "DNP" if p["dnp"] else "yes", p["desc"], p.get("note", "")], 1):
        ws2.cell(j, i, v)
for i, w in enumerate([7, 10, 16, 30, 60, 7, 60, 60], 1):
    ws2.column_dimensions[get_column_letter(i)].width = w
ws2.freeze_panes = "B2"

# buying notes
ws3 = wb.create_sheet("Buying notes")
notes = [
 "AliExpress buying tips for this board",
 "1. TI parts (BQ24074, TPS63001, TPS61092, TPA6132A2) and onsemi FUSB302 are often remarked/recycled on AliExpress. Buy from a store with many sales of that exact part, or get these 5 ICs from LCSC (lcsc.com) - usually same price, genuine.",
 "2. Daisy Seed is NOT sold on AliExpress - order from electro-smith.com (or Thomann/Reverb resellers). Get the 65MB version.",
 "3. ESP32-WROOM-32E: Espressif's own store on AliExpress is fine. Must be the classic ESP32 (not S3/C3) - only it does Bluetooth Classic A2DP.",
 "4. Connectors: footprints are KiCad standard ones (HRO TYPE-C-31-M-12, CUI SJ1-3525N/3523N, Neutrik NMJ4HCD2, Hirose DM3D microSD, C&K PCM12). Ali clones usually have different pinouts -> buy first, measure, then fix footprints before ordering PCBs.",
 "5. Battery: buy a pack with built-in protection PCB. JST PH polarity is NOT standardised - check red wire = pin 1 (VBAT) before plugging in.",
 "6. Capacitors: 10u/22u in 0805 must be X5R/X7R rated >= 10 V (lose a lot of capacitance at 5 V; 16 V parts are better). C24 (22n) and C23 (100p) must be C0G/NP0 (guitar signal path).",
 "7. A 0603 resistor kit + 0603/0805 capacitor kit covers most passives cheaply; check the kit has 2.2M, 1M, 1.2k, 5.1k, 47R.",
 "8. Battery life estimate: ~1.1-1.3 W total (H7 running models ~0.6 W incl. Daisy LDO, ESP32 A2DP ~0.35 W, rest ~0.1 W + converter losses) -> ~300-350 mA from the cell -> 3000 mAh gives ~9-10 h with BT streaming, 12+ h with BT idle/off.",
]
for i, n in enumerate(notes, 1):
    ws3.cell(i, 1, n).alignment = Alignment(wrap_text=True, vertical="top")
ws3["A1"].font = Font(bold=True, size=13)
ws3.column_dimensions["A"].width = 140
os.makedirs(os.path.join(ROOT, "bom"), exist_ok=True)
wb.save(os.path.join(ROOT, "bom", "guitar_amp_BOM.xlsx"))

with open(os.path.join(ROOT, "bom", "guitar_amp_BOM.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["Refs", "Qty/board", "Value", "MPN", "Footprint", "Description", "AliExpress search", "Source", "Fitted", "Notes"])
    for x in rows:
        w.writerow([x["refs"], x["qty"], x["value"], x["mpn"], x["fp"], x["desc"], x["search"], x["src"],
                    "DNP" if x["dnp"] else "yes", x["note"]])
    for e in EXTRA:
        w.writerow([e[1], e[2], e[3], e[4], "", e[6], e[7], e[10], "off-board", ""])
print(len(rows), "BOM lines +", len(EXTRA), "extras")
