"""Build the Pocket amp per-unit cost and pricing model (battery full board rev B)."""
import os
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.comments import Comment
from openpyxl.chart import BarChart, Reference
from openpyxl.utils import get_column_letter as L

OUT = "/Users/antoinedresch/Documents/Guitar amp/business/pocket_amp_cost_model.xlsx"
os.makedirs(os.path.dirname(OUT), exist_ok=True)

F = "Arial"
BLUE = Font(name=F, color="0000FF")
BLACK = Font(name=F)
GREEN = Font(name=F, color="008000")
BOLD = Font(name=F, bold=True)
TITLE = Font(name=F, bold=True, size=14)
HDR = Font(name=F, bold=True, color="FFFFFF")
HDR_FILL = PatternFill("solid", fgColor="404040")
SEC_FILL = PatternFill("solid", fgColor="E7E6E6")
KEY_FILL = PatternFill("solid", fgColor="FFFF00")
TOT_BORDER = Border(top=Side(style="thin"))
WRAP = Alignment(wrap_text=True, vertical="top")

USD = '"$"#,##0.00;("$"#,##0.00);-'
EUR = '#,##0.00 "€";(#,##0.00 "€");-'
EUR0 = '#,##0 "€";(#,##0 "€");-'
PCT = '0.0%;(0.0%);-'
UNITS = '#,##0 "units"'
TIERS = 4
TC = ["B", "C", "D", "E"]  # tier columns on Inputs / Unit cost / Pricing

wb = Workbook()

def hdr(ws, row, labels, start=1):
    for i, t in enumerate(labels):
        c = ws.cell(row=row, column=start + i, value=t)
        c.font, c.fill = HDR, HDR_FILL
        c.alignment = Alignment(wrap_text=True, vertical="center")

def section(ws, row, text, ncols):
    for col in range(1, ncols + 1):
        ws.cell(row=row, column=col).fill = SEC_FILL
    ws.cell(row=row, column=1, value=text).font = BOLD

# ---------------------------------------------------------------- Read me
rm = wb.active
rm.title = "Read me"
rm.column_dimensions["A"].width = 110
lines = [
    ("Pocket amp: per-unit cost and pricing model", TITLE),
    ("Product modelled: the battery full board rev B (STM32H723 chip-down, ESP32, 2×18650 1S2P, USB-C charging) in the v2 case, sold assembled.", BLACK),
    ("Built 2026-12-15 from kicad/full_board/rev_b/design.py and kicad/brain/rev_b/price_check_2026-12-14.md.", BLACK),
    ("", BLACK),
    ("How to use it", BOLD),
    ("1. Edit the blue cells on the Inputs and BOM sheets. Yellow cells are the key levers: build volumes, test price, target margin.", BLACK),
    ("2. Unit cost adds up factory, landing and one-off (NRE) costs for each of the four build volumes.", BLACK),
    ("3. Pricing turns that into the price a backer would pay (incl. VAT), and the profit and break-even volume at your test price.", BLACK),
    ("4. Competitors lists rough street prices to compare with.", BLACK),
    ("", BLACK),
    ("Colour code", BOLD),
    ("Blue text = an input you can change. Black = a formula. Green = a link to another sheet. Yellow fill = key assumption.", BLACK),
    ("", BLACK),
    ("How reliable the numbers are", BOLD),
    ("• Single-unit LCSC prices for the brain parts come from the 2026-12-14 price check. Every volume price is an estimate from typical price breaks, not a quote. Get real quotes (LCSC/JLCPCB, a Shenzhen PCBA house, Mouser) before you set a funding goal.", BLACK),
    ("• Passives are priced with the in-stock substitutes from the price check (Samsung CL10B104 / CL21A106 / CL21A226), not the out-of-stock KEMET/TDK parts.", BLACK),
    ("• Certification, Bluetooth SIG and tooling figures are typical small-company figures. Ask a test lab (e.g. Emitech, LCIE, a Shenzhen lab) and the Bluetooth SIG for current fees.", BLACK),
    ("• Competitor prices are approximate and were not checked today.", BLACK),
    ("• Not modelled: your own time, a company salary, income tax, a retail launch after the campaign, currency moves between pledge and payment to suppliers.", BLACK),
    ("• Shipping to backers is assumed to be charged to them on top of the pledge, so it is not in the margin.", BLACK),
]
for i, (t, f) in enumerate(lines, start=1):
    c = rm.cell(row=i, column=1, value=t)
    c.font, c.alignment = f, Alignment(wrap_text=True, vertical="top")

# ---------------------------------------------------------------- Inputs
inp = wb.create_sheet("Inputs")
inp.column_dimensions["A"].width = 58
for col in TC:
    inp.column_dimensions[col].width = 14
inp.column_dimensions["F"].width = 70
inp["A1"] = "Inputs"; inp["A1"].font = TITLE
inp["A2"] = "Blue = edit me. Yellow = key lever. Prices without a currency in the label are in the unit shown."
inp["A2"].font = Font(name=F, italic=True)

A = {}  # name -> address (per-tier: dict col->addr via name+col)
r = 4
hdr(inp, r, ["Per build volume", "Tier 1", "Tier 2", "Tier 3", "Tier 4", "Notes / source"])
r += 1

per_tier = [
    ("units", "Units built", [100, 500, 1000, 3000], UNITS, True,
     "One production run per tier. The campaign has to sell this many."),
    ("molded", "Case injection-moulded? (1 = yes, 0 = 3D-printed)", [0, 0, 1, 1], "0", True,
     "Moulding needs the tooling cost below; it only pays off from about 1,000 units."),
    ("pcb", "PCB, 4 layers, 98 × 80 mm (USD per board)", [3.00, 1.90, 1.60, 1.30], USD, False,
     "Estimate, JLCPCB/PCBWay-class pricing incl. panelisation. Get a quote."),
    ("smt", "SMT assembly, ~150 placements on one side (USD per board)", [9.00, 5.00, 3.80, 2.80], USD, False,
     "Estimate incl. set-up, stencil and extended-part fees spread over the run. LQFP-144 + 3 QFNs need AOI/X-ray."),
    ("tht", "Through-hole and hand work: jacks, pot, RGB LED, battery lead (USD)", [2.00, 1.40, 1.10, 0.80], USD, False,
     "Estimate, selective or hand soldering at the assembler."),
    ("test", "Flashing both chips + functional test (USD per unit)", [2.00, 1.20, 0.90, 0.70], USD, False,
     "Estimate, on the test jig in the one-off costs. Includes an audio loopback test."),
    ("batt", "Battery pack: 2 × 18650 1S2P, protection board, leads (USD)", [12.00, 10.00, 9.00, 8.00], USD, False,
     "Estimate for genuine Samsung 35E / LG MJ1 class cells from an authorised pack maker. Fake cells are a real risk."),
    ("case_print", "Case if 3D-printed, MJF/SLS, 3 parts (USD per set)", [14.00, 11.00, 10.00, 9.50], USD, False,
     "Estimate for nylon MJF of case_bottom, case_lid, case_buttons. FDM is cheaper but looks homemade."),
    ("case_mold", "Case if injection-moulded, piece price (USD per set)", [2.50, 2.50, 2.00, 1.60], USD, False,
     "Estimate, ABS/PC, 3 parts. Only used where the moulded flag is 1."),
    ("hw", "Knob, screws, light pipe, rubber feet (USD)", [1.20, 0.90, 0.80, 0.70], USD, False, "Estimate."),
    ("pack", "Packaging: box, insert, quick-start card, USB-C cable (USD)", [3.50, 2.80, 2.40, 2.00], USD, False,
     "Estimate. The cable is ~$0.6–0.8 of this."),
]
for key, label, vals, fmt, keyfill, note in per_tier:
    inp.cell(row=r, column=1, value=label).font = BLACK
    for i, v in enumerate(vals):
        c = inp.cell(row=r, column=2 + i, value=v)
        c.font, c.number_format = BLUE, fmt
        if keyfill:
            c.fill = KEY_FILL
    inp.cell(row=r, column=6, value=note).alignment = WRAP
    inp.cell(row=r, column=6).font = BLACK
    for i in range(TIERS):
        A[(key, i)] = f"Inputs!${TC[i]}${r}"
    r += 1

r += 1
hdr(inp, r, ["Single values", "Value", "", "", "", "Notes / source"])
r += 1
scalars = [
    ("fx", "Exchange rate (EUR per USD)", 0.86, '0.000', False,
     "Placeholder. Check today's rate; most parts are bought in USD."),
    ("vat", "VAT on pledges (France)", 0.20, PCT, False,
     "Kickstarter collects pledges incl. VAT for EU backers; you pay it to the tax office."),
    ("ks", "Kickstarter platform fee", 0.05, PCT, False, "5% of funds raised."),
    ("pay", "Payment processing fee", 0.04, PCT, False, "Kickstarter quotes about 3–5%."),
    ("drop", "Pledges that fail to collect", 0.03, PCT, False, "Typical 2–5% of pledges."),
    ("yield", "Yield loss: boards scrapped or reworked", 0.03, PCT, False, "First runs are often worse."),
    ("freight", "Inbound freight China → France (USD per unit)", 1.50, USD, False,
     "Estimate, sea/rail LCL. Lithium batteries make it dangerous goods: air freight costs far more."),
    ("duty", "EU import duty", 0.027, PCT, False,
     "Assumes HS 8518.40 (audio amplifiers), 2.7%. Check TARIC for your classification."),
    ("fulfil", "Fulfilment: pick, pack, label (EUR per unit)", 2.00, EUR, False,
     "If you pack at home, this is your time; a fulfilment house charges €1.5–3."),
    ("warranty", "Warranty: share of units replaced", 0.04, PCT, False,
     "Reserve for dead-on-arrival units and returns, at landed cost."),
    ("margin", "Target gross margin on net revenue", 0.35, PCT, True,
     "What is left after fees, VAT, product and one-off costs. 30–40% is a common minimum for hardware campaigns."),
    ("price", "Test price per amp incl. VAT (EUR)", 179, EUR0, True,
     "The pledge level you want to test."),
    ("shop", "Shop/distributor share of retail price (for MSRP)", 0.40, PCT, False,
     "Only used for the 'if sold in shops later' line. Music shops and distributors together often take 40–50%."),
    ("cont", "Contingency on one-off costs", 0.15, PCT, False, "For failed certification tests, re-spins, delays."),
]
for key, label, v, fmt, keyfill, note in scalars:
    inp.cell(row=r, column=1, value=label).font = BLACK
    c = inp.cell(row=r, column=2, value=v)
    c.font, c.number_format = BLUE, fmt
    if keyfill:
        c.fill = KEY_FILL
    inp.cell(row=r, column=6, value=note).alignment = WRAP
    inp.cell(row=r, column=6).font = BLACK
    A[key] = f"Inputs!$B${r}"
    r += 1

r += 1
hdr(inp, r, ["One-off costs (EUR)", "Amount", "", "", "", "Notes / source"])
r += 1
nre_first = r
nre = [
    ("CE: EMC + radio (RED) tests at a lab", 8000,
     "Estimate. The ESP32 module's certificate helps but the finished product still needs RED/EMC testing and a technical file."),
    ("FCC (only if you ship to the US)", 0,
     "Set to about 4,000 to sell in the US (FCC Part 15B plus module integration checks)."),
    ("Bluetooth SIG declaration fee", 8500,
     "About $9,600 for a non-member company. Required to use the Bluetooth name and logo. Check the SIG's current fee."),
    ("Battery pack: UN38.3 + IEC 62133 reports", 3000,
     "Often 0 if the pack maker already holds these for the exact pack. Needed to ship lithium."),
    ("Injection-mould tooling: case, lid, button caps", 12000,
     "Estimate for 3 simple aluminium/P20 tools in China. Only counted where the moulded flag is 1."),
    ("Pre-production runs: EVT/DVT boards and cases", 3000, "Two small runs to catch problems before mass production."),
    ("Campaign video, photos, review units", 2500, ""),
    ("Advertising before and during the campaign", 3000,
     "Many campaigns spend far more. Without an email list, ads are how backers find you."),
    ("Company set-up, WEEE + battery EPR registration, insurance", 1000,
     "France: register with an eco-organisation for electronics and batteries (producer responsibility)."),
    ("Test jig (pogo-pin fixture) and flashing station", 800, ""),
]
for label, v, note in nre:
    inp.cell(row=r, column=1, value=label).font = BLACK
    c = inp.cell(row=r, column=2, value=v)
    c.font, c.number_format = BLUE, EUR0
    inp.cell(row=r, column=6, value=note).alignment = WRAP
    inp.cell(row=r, column=6).font = BLACK
    if label.startswith("Injection-mould"):
        A["tooling"] = f"Inputs!$B${r}"
    r += 1
nre_last = r - 1
inp.cell(row=r, column=1, value="Total one-off costs, before tooling and contingency").font = BOLD
c = inp.cell(row=r, column=2,
             value=f"=SUM(B{nre_first}:B{nre_last})-{A['tooling'].replace('Inputs!', '')}")
c.font, c.number_format, c.border = BOLD, EUR0, TOT_BORDER
A["nre_base"] = f"Inputs!$B${r}"

# ---------------------------------------------------------------- BOM
bom = wb.create_sheet("BOM")
widths = {"A": 36, "B": 26, "C": 7, "D": 24}
for k, v in widths.items():
    bom.column_dimensions[k].width = v
for i in range(8):
    bom.column_dimensions[L(5 + i)].width = 12
bom.column_dimensions["M"].width = 60
bom["A1"] = "Bill of materials: battery full board rev B (USD)"; bom["A1"].font = TITLE
bom["A2"] = ("Unit prices per build volume are estimates (blue). The 1-off LCSC price from the 2026-12-14 check is in the notes where there is one.")
bom["A2"].font = Font(name=F, italic=True)
hdr(bom, 4, ["Part", "Refs", "Qty", "MPN"] + [None] * 8 + ["Notes / source"])
for i in range(TIERS):
    c = bom.cell(row=4, column=5 + i, value=f'={A[("units", i)]}')
    c.font, c.fill, c.number_format = HDR, HDR_FILL, '"Unit @ "#,##0'
    c = bom.cell(row=4, column=9 + i, value=f'={A[("units", i)]}')
    c.font, c.fill, c.number_format = HDR, HDR_FILL, '"Line @ "#,##0'

parts = [
    ("MCU STM32H723ZGT6", "U9", 1, "STM32H723ZGT6", [11.50, 10.00, 9.20, 8.50], "LCSC C730146: $12.99 at 1 pc, only 31 in stock on 2026-12-14."),
    ("Codec PCM3060", "U12", 1, "PCM3060PWR", [4.20, 3.70, 3.40, 3.10], "LCSC C2651841: $4.72 at 1 pc."),
    ("PSRAM 8 MB", "U10", 1, "APS6404L-3SQR-SN", [3.50, 2.60, 2.20, 1.90], "LCSC C5333729: $4.32 at 1 pc."),
    ("QSPI flash 8 MB", "U11", 1, "IS25LP064A-JBLE", [2.20, 1.50, 1.20, 1.00], "LCSC C2841348: $3.03 at 1 pc. A Winbond W25Q64 could be cheaper."),
    ("ESP32 module", "U8", 1, "ESP32-WROOM-32E-N4", [3.20, 2.90, 2.80, 2.60], "Pre-certified radio module."),
    ("Charger with power path", "U1", 1, "BQ24074RGTR", [1.60, 1.30, 1.15, 1.00], ""),
    ("3.3 V buck-boost", "U2", 1, "TPS63001DRCR", [1.80, 1.45, 1.30, 1.15], ""),
    ("5 V boost (analog)", "U3", 1, "TPS61092RSAR", [1.90, 1.55, 1.40, 1.25], ""),
    ("USB-C PD controller", "U5", 1, "FUSB302BMPX", [0.80, 0.65, 0.60, 0.55], ""),
    ("Headphone amp", "U7", 1, "TPA6132A2RTER", [1.10, 0.90, 0.80, 0.72], ""),
    ("Guitar input op-amp", "U6", 1, "MCP6022-I/SN", [0.95, 0.80, 0.72, 0.65], ""),
    ("Small ICs, diodes, FETs", "U13, U4, D2, D4, Q1, Q2", 1, "LP5907, USBLC6, SMAJ5.0CA, BAV99, 2N7002, AO3401A", [0.45, 0.35, 0.30, 0.26], "Priced as one group. LP5907 and USBLC6 ~$0.16 each at LCSC."),
    ("Crystal 16 MHz", "Y1", 1, "X322516MLB4SI (stand-in)", [0.10, 0.08, 0.07, 0.06], "LCSC C13738: $0.092. Check the load capacitance."),
    ("Inductors 2.2 µH + 6.8 µH", "L1, L2", 2, "NR4018 / NR5040 class", [0.20, 0.15, 0.13, 0.11], ""),
    ("Resistors, capacitors, ferrite bead", "56 R + 80 C + FB1", 137, "Samsung/Yageo substitutes", [0.012, 0.008, 0.006, 0.005],
     "Average per part. With the specified TDK 10 µF ($0.615 each, 15 of them) add about $9 per board."),
    ("Guitar jack 6.35 mm", "J5", 1, "Neutrik NMJ4HCD2", [2.60, 2.30, 2.10, 1.90], "A Chinese switched jack costs ~$0.4 but feels cheaper."),
    ("3.5 mm jacks (phones, line out)", "J6, J7", 2, "SJ1-3525N / SJ1-3523N", [0.90, 0.75, 0.65, 0.55], ""),
    ("Volume pot 10k lin", "RV1", 1, "Alps RK09K1130A5R", [1.10, 0.90, 0.80, 0.70], ""),
    ("microSD socket", "J4", 1, "Hirose DM3D-SF", [1.30, 1.10, 1.00, 0.90], "Drop it if the product doesn't need a card slot."),
    ("USB-C receptacle", "J2", 1, "HRO TYPE-C-31-M-12", [0.20, 0.17, 0.15, 0.13], "LCSC: $0.189 at 1 pc."),
    ("Power switch", "SW1", 1, "PCM12SMTR", [0.55, 0.45, 0.40, 0.35], ""),
    ("LEDs: RGB 5 mm + 2 × 0603", "D3, D1, D5", 1, "Kingbright RGB CA + 0603", [0.45, 0.35, 0.30, 0.25], "Priced as one group."),
    ("Preset buttons 6 × 6 mm", "SW2, SW3", 2, "6x6 tact switch", [0.08, 0.06, 0.05, 0.04], ""),
    ("RESET/BOOT buttons", "SW4–SW7", 4, "TL3342F160QG/TR", [0.30, 0.20, 0.17, 0.15], "LCSC had only 2 in stock. Production could use test pads instead."),
    ("Headers and battery connector", "J1, J8, J9", 1, "JST PH 2-pin, 1×5, 2×5 1.27 mm", [0.40, 0.30, 0.25, 0.20], "J8/J9 could be bare pads for the test jig in production."),
]
first = 5
for j, (name, refs, qty, mpn, prices, note) in enumerate(parts):
    row = first + j
    bom.cell(row=row, column=1, value=name).font = BLACK
    bom.cell(row=row, column=2, value=refs).font = BLACK
    c = bom.cell(row=row, column=3, value=qty); c.font = BLUE
    bom.cell(row=row, column=4, value=mpn).font = BLACK
    for i, p in enumerate(prices):
        c = bom.cell(row=row, column=5 + i, value=p)
        c.font, c.number_format = BLUE, '"$"#,##0.000'
        pc = L(5 + i)
        c = bom.cell(row=row, column=9 + i, value=f"=$C{row}*{pc}{row}")
        c.font, c.number_format = BLACK, USD
    bom.cell(row=row, column=13, value=note).alignment = WRAP
    bom.cell(row=row, column=13).font = BLACK
last = first + len(parts) - 1
tot = last + 1
bom.cell(row=tot, column=1, value="Components per board").font = BOLD
bom.cell(row=tot, column=3, value=f"=SUM(C{first}:C{last})").font = BOLD
for i in range(TIERS):
    lc = L(9 + i)
    c = bom.cell(row=tot, column=9 + i, value=f"=SUM({lc}{first}:{lc}{last})")
    c.font, c.number_format = BOLD, USD
for col in range(1, 14):
    bom.cell(row=tot, column=col).border = TOT_BORDER
bom.freeze_panes = "E5"
BOM_TOT = {i: f"BOM!${L(9 + i)}${tot}" for i in range(TIERS)}

# ---------------------------------------------------------------- Unit cost
uc = wb.create_sheet("Unit cost")
uc.column_dimensions["A"].width = 52
for col in TC:
    uc.column_dimensions[col].width = 14
uc.column_dimensions["F"].width = 50
uc["A1"] = "Cost per unit"; uc["A1"].font = TITLE
uc["A2"] = "All formulas. Change the numbers on Inputs and BOM."; uc["A2"].font = Font(name=F, italic=True)
hdr(uc, 4, ["", "Tier 1", "Tier 2", "Tier 3", "Tier 4", "How it's worked out"])
U = {}
row = 5

def ucrow(key, label, fn, fmt, font=BLACK, note="", bold=False, border=False):
    global row
    uc.cell(row=row, column=1, value=label).font = BOLD if bold else BLACK
    for i in range(TIERS):
        c = uc.cell(row=row, column=2 + i, value=fn(i))
        c.font = Font(name=F, bold=bold, color=font.color) if bold else font
        c.number_format = fmt
        if border:
            c.border = TOT_BORDER
    if border:
        uc.cell(row=row, column=1).border = TOT_BORDER
    uc.cell(row=row, column=6, value=note).font = BLACK
    U[key] = {i: f"{TC[i]}{row}" for i in range(TIERS)}
    row += 1

def blank(text=None):
    global row
    if text:
        section(uc, row, text, 6)
    row += 1

ucrow("units", "Units built", lambda i: f"={A[('units', i)]}", UNITS, GREEN)
blank("Factory cost (USD)")
ucrow("bom", "Components (BOM)", lambda i: f"={BOM_TOT[i]}", USD, GREEN, "BOM sheet total")
ucrow("pcb", "PCB", lambda i: f"={A[('pcb', i)]}", USD, GREEN)
ucrow("smt", "SMT assembly", lambda i: f"={A[('smt', i)]}", USD, GREEN)
ucrow("tht", "Through-hole and hand work", lambda i: f"={A[('tht', i)]}", USD, GREEN)
ucrow("test", "Flashing and test", lambda i: f"={A[('test', i)]}", USD, GREEN)
ucrow("batt", "Battery pack", lambda i: f"={A[('batt', i)]}", USD, GREEN)
ucrow("case", "Case (printed or moulded)", lambda i: f"=IF({A[('molded', i)]}=1,{A[('case_mold', i)]},{A[('case_print', i)]})", USD, GREEN, "Picks the moulded or printed price from the flag")
ucrow("hw", "Knob, screws, light pipe, feet", lambda i: f"={A[('hw', i)]}", USD, GREEN)
ucrow("pack", "Packaging and cable", lambda i: f"={A[('pack', i)]}", USD, GREEN)
ucrow("factory", "Factory cost per unit", lambda i: f"=SUM({TC[i]}{row - 9}:{TC[i]}{row - 1})", USD, bold=True, border=True)
blank("Landing it in France (USD)")
ucrow("yield", "Yield loss", lambda i: f"={U['factory'][i]}*{A['yield']}", USD, note="Factory cost × yield loss")
ucrow("freight", "Inbound freight", lambda i: f"={A['freight']}", USD, GREEN)
ucrow("duty", "Import duty", lambda i: f"=({U['factory'][i]}+{U['yield'][i]}+{U['freight'][i]})*{A['duty']}", USD, note="Duty on goods + freight (CIF value)")
ucrow("landed_usd", "Landed cost per unit (USD)", lambda i: f"={U['factory'][i]}+{U['yield'][i]}+{U['freight'][i]}+{U['duty'][i]}", USD, bold=True, border=True)
blank("Per unit sold (EUR)")
ucrow("landed", "Landed cost", lambda i: f"={U['landed_usd'][i]}*{A['fx']}", EUR, note="USD × exchange rate")
ucrow("fulfil", "Fulfilment", lambda i: f"={A['fulfil']}", EUR, GREEN)
ucrow("warr", "Warranty reserve", lambda i: f"={U['landed'][i]}*{A['warranty']}", EUR, note="Landed cost × share of units replaced")
ucrow("var", "Variable cost per unit", lambda i: f"={U['landed'][i]}+{U['fulfil'][i]}+{U['warr'][i]}", EUR, bold=True, border=True)
blank("One-off costs (EUR)")
ucrow("nre", "One-off costs for this run, with contingency",
      lambda i: f"=({A['nre_base']}+{A['tooling']}*{A[('molded', i)]})*(1+{A['cont']})", EUR0,
      note="Tooling only counted when the case is moulded")
ucrow("nre_u", "One-off costs per unit", lambda i: f"=IF({U['units'][i]}>0,{U['nre'][i]}/{U['units'][i]},0)", EUR)
blank()
ucrow("full", "Fully loaded cost per unit (EUR)", lambda i: f"={U['var'][i]}+{U['nre_u'][i]}", EUR, bold=True, border=True,
      note="Variable cost + one-off costs per unit")
for i in range(TIERS):
    uc[U["full"][i]].fill = KEY_FILL
uc.freeze_panes = "B5"

def UC(key, i):
    return f"'Unit cost'!{U[key][i]}"

# ---------------------------------------------------------------- Pricing
pr = wb.create_sheet("Pricing")
pr.column_dimensions["A"].width = 58
for col in TC:
    pr.column_dimensions[col].width = 14
pr.column_dimensions["F"].width = 58
pr["A1"] = "Pricing and break-even"; pr["A1"].font = TITLE
pr["A2"] = "Prices are what a backer pays, incl. VAT, before shipping."; pr["A2"].font = Font(name=F, italic=True)
hdr(pr, 4, ["", "Tier 1", "Tier 2", "Tier 3", "Tier 4", "How it's worked out"])
Pd = {}
row = 5

def prow(key, label, fn, fmt, font=BLACK, note="", bold=False, border=False, fill=None):
    global row
    pr.cell(row=row, column=1, value=label).font = BOLD if bold else BLACK
    for i in range(TIERS):
        c = pr.cell(row=row, column=2 + i, value=fn(i))
        c.font = Font(name=F, bold=bold, color=font.color) if bold else font
        c.number_format = fmt
        if border:
            c.border = TOT_BORDER
        if fill:
            c.fill = fill
    pr.cell(row=row, column=6, value=note).font = BLACK
    pr.cell(row=row, column=6).alignment = WRAP
    Pd[key] = {i: f"{TC[i]}{row}" for i in range(TIERS)}
    row += 1

def pblank(text=None):
    global row
    if text:
        section(pr, row, text, 6)
    row += 1

fees = f"({A['ks']}+{A['pay']}+{A['drop']})"
prow("units", "Units built", lambda i: f"={A[('units', i)]}", UNITS, GREEN)
prow("full", "Fully loaded cost per unit", lambda i: f"={UC('full', i)}", EUR, GREEN)
prow("var", "Variable cost per unit", lambda i: f"={UC('var', i)}", EUR, GREEN)
pblank("Price you'd need to charge")
prow("be_price", "Break-even price (0% margin)", lambda i: f"={Pd['full'][i]}/(1-{fees})*(1+{A['vat']})", EUR,
     note="Cost ÷ (1 − fees) × (1 + VAT)")
prow("req_price", "Price for the target margin", lambda i: f"={Pd['full'][i]}/(1-{A['margin']})/(1-{fees})*(1+{A['vat']})", EUR,
     bold=True, fill=KEY_FILL, note="Cost ÷ (1 − margin) ÷ (1 − fees) × (1 + VAT)")
prow("msrp", "Shop price if sold through shops later, same margin",
     lambda i: f"={Pd['full'][i]}/(1-{A['margin']})/(1-{A['shop']})*(1+{A['vat']})", EUR,
     note="Replaces campaign fees with the shop/distributor share")
pblank("At your test price")
prow("price", "Test price incl. VAT", lambda i: f"={A['price']}", EUR, GREEN)
prow("net", "Net revenue per unit, after VAT and fees", lambda i: f"={Pd['price'][i]}/(1+{A['vat']})*(1-{fees})", EUR,
     note="Price ÷ (1 + VAT) × (1 − fees)")
prow("profit", "Profit per unit", lambda i: f"={Pd['net'][i]}-{Pd['full'][i]}", EUR)
prow("margin", "Margin", lambda i: f"=IF({Pd['net'][i]}>0,{Pd['profit'][i]}/{Pd['net'][i]},0)", PCT)
prow("goal", "Funding goal: pledges needed for the run (incl. VAT)", lambda i: f"={Pd['price'][i]}*{Pd['units'][i]}", EUR0,
     note="What the campaign must raise to sell the whole run")
prow("total", "Profit on the run", lambda i: f"={Pd['profit'][i]}*{Pd['units'][i]}", EUR0, bold=True, border=True)
prow("be_units", "Units needed to cover this run's one-off costs",
     lambda i: f'=IF({Pd["net"][i]}-{Pd["var"][i]}>0,ROUNDUP({UC("nre", i)}/({Pd["net"][i]}-{Pd["var"][i]}),0),"never")',
     '#,##0', note="One-off costs ÷ (net revenue − variable cost). 'never' = the price doesn't cover the variable cost")

# chart: required price per tier vs test price
chart_row = row + 2
pr.cell(row=chart_row, column=1, value="Chart data").font = BOLD
pr.cell(row=chart_row + 1, column=1, value="Build volume")
pr.cell(row=chart_row + 2, column=1, value="Break-even price")
pr.cell(row=chart_row + 3, column=1, value="Price for target margin")
pr.cell(row=chart_row + 4, column=1, value="Test price")
for i in range(TIERS):
    c = pr.cell(row=chart_row + 1, column=2 + i, value=f'={Pd["units"][i]}')
    c.number_format = UNITS
    for k, src in ((2, "be_price"), (3, "req_price"), (4, "price")):
        c = pr.cell(row=chart_row + k, column=2 + i, value=f"={Pd[src][i]}")
        c.number_format = EUR0
ch = BarChart()
ch.type = "col"
ch.title = "Price per amp incl. VAT (EUR) by build volume"
ch.y_axis.title = "EUR"
data = Reference(pr, min_col=1, max_col=1 + TIERS, min_row=chart_row + 2, max_row=chart_row + 4)
ch.add_data(data, from_rows=True, titles_from_data=True)
ch.set_categories(Reference(pr, min_col=2, max_col=1 + TIERS, min_row=chart_row + 1))
ch.roundedCorners = False
ch.legend.overlay = False
ch.title.overlay = False
ch.y_axis.title.overlay = False
ch.x_axis.delete = False
ch.y_axis.delete = False
ch.height, ch.width = 8, 18
pr.add_chart(ch, f"A{chart_row + 6}")

# ---------------------------------------------------------------- Competitors
cp = wb.create_sheet("Competitors")
cp.column_dimensions["A"].width = 34
cp.column_dimensions["B"].width = 18
for col in "CDE":
    cp.column_dimensions[col].width = 14
cp.column_dimensions["F"].width = 56
cp["A1"] = "Competitors (approximate street prices, not checked today)"; cp["A1"].font = TITLE
hdr(cp, 3, ["Product", "Approx. price incl. VAT (EUR)", "Battery", "BT music", "App", "Notes"])
comps = [
    ("Fender Mustang Micro", 110, "yes", "yes", "no", "Plugs into the guitar. Micro Plus (~€150) adds an app."),
    ("Boss Katana:GO", 125, "yes", "yes", "yes", "Plugs into the guitar. Boss sound and brand."),
    ("NUX Mighty Plug Pro", 100, "yes", "yes", "yes", "Plugs into the guitar. IR loading."),
    ("Positive Grid Spark GO", 140, "yes", "yes", "yes", "A small speaker amp, also has a headphone out."),
    ("Mooer Prime P1", 130, "yes", "yes", "yes", "Plugs into the guitar, multi-effects."),
]
for j, (name, p, b, bt, app, note) in enumerate(comps):
    rr = 4 + j
    cp.cell(row=rr, column=1, value=name).font = BLACK
    c = cp.cell(row=rr, column=2, value=p); c.font, c.number_format = BLUE, EUR0
    for k, v in enumerate((b, bt, app)):
        cp.cell(row=rr, column=3 + k, value=v).font = BLACK
    cp.cell(row=rr, column=6, value=note).font = BLACK
lastc = 4 + len(comps) - 1
rr = lastc + 2
cp.cell(row=rr, column=1, value="Median competitor price").font = BOLD
c = cp.cell(row=rr, column=2, value=f"=MEDIAN(B4:B{lastc})"); c.font, c.number_format = BOLD, EUR0
med = f"Competitors!$B${rr}"
rr += 2
hdr(cp, rr, ["Your price for the target margin", "Price", "vs median", "", "", ""])
for i in range(TIERS):
    rr += 1
    c = cp.cell(row=rr, column=1, value=f'={A[("units", i)]}')
    c.font, c.number_format, c.alignment = GREEN, '"At "#,##0" units"', Alignment(horizontal="left")
    c = cp.cell(row=rr, column=2, value=f"=Pricing!{Pd['req_price'][i]}"); c.font, c.number_format = GREEN, EUR0
    c = cp.cell(row=rr, column=3, value=f"=IF({med}>0,B{rr}/{med}-1,0)"); c.font, c.number_format = BLACK, '+0%;-0%;0%'

for ws in wb.worksheets:
    for rowc in ws.iter_rows():
        for c in rowc:
            if c.font is not None and c.font.name != F:
                c.font = Font(name=F, bold=c.font.bold, italic=c.font.italic, color=c.font.color, size=c.font.size)

wb.save(OUT)
print("saved", OUT)
