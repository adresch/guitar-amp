"""Brain rev A (STM32H750 LQFP-176 + 32 MB SDRAM, the "homemade Daisy Seed"): board outline and component
placement. All parts on the top side; only the two 1x20 header rows (J1) are through-hole, plastic underneath.

Coordinates are Proto 1's own (mm, origin = carrier top-left corner, y down): J1 pin 1 sits at (84.0, 22.5).

Floor plan (top view), same as rev B with a bigger MCU and the SDRAM on top:
  top band                  U4 SDRAM (TSOP-II-54, long side horizontal), its 100 nF caps along the top edge
  above the top header row  U3 STM32H750 (LQFP-176) with its decoupling ring.
                            Left of it, in the order of the MCU's left-side pins: U8 PCM3060, QSPI flash U7,
                            Y1 crystal, VDDA caps, U2 analog LDO. Far-left column: codec supply filter.
                            Right of it: J3 SWD, SW1 RESET, SW2 BOOT; LED and SDCLK resistor right of the SDRAM.
  between the header rows   codec coupling caps and output resistors under audio pins 16-19, U1 3.3 V LDO,
                            D1, U6 ESD, J2 USB-C at the right end
Bench-only: the board overhangs Proto 1's top edge by ~37 mm.
"""
PROJECT = "seed_module"
LAYERS = 4
ORIGIN = (60.0, 70.0)            # where carrier (0, 0) sits on the KiCad sheet
HOLES = []                      # the header rows hold it

X0, X1 = 22.0, 87.63            # left edge (above the rows; stays above the carrier's guitar jack J2), right edge (= Daisy Seed's right end)
XL = 34.2                       # left edge next to the rows: keeps clear of the carrier's SW3/SW4 (ESP32 boot/reset)
Y0, Y1 = -38.8, 39.01           # top edge (overhangs the carrier by 38.8 mm), bottom edge (= Daisy's)
YN = 19.0                       # where the left edge steps in (J2 jack top starts at y 19.5)
W, H = X1 - X0, Y1 - Y0
GEOM_OFFSET = (X0, Y0)          # the router works board-relative: (X0, Y0) is its 0, 0
# router keep-outs, board-relative ([layer, x0, y0, x1, y1]): the cut-out corner next to the rows (+ 0.45 mm edge clearance)
KEEPOUTS = [["all", 0.0, YN - Y0 - 0.45, XL - X0 + 0.45, H]]


def outline():
    return [[X0, Y0], [X1, Y0], [X1, Y1], [XL, Y1], [XL, YN], [X0, YN]]


# ---- MCU (rot 0: pin 1 top-left, pins run counter-clockwise; 36 per side, 0.5 mm pitch)
MX, MY = 61.0, -1.2               # 3 mm routing channel between the bottom cap row and the header
PAD_C = 12.675                  # pad centre distance from the package centre
N = 44                          # pins per side


def mcu_pin(n):
    k = (n - 1) % N
    t = -10.75 + k * 0.5
    if n <= N:
        return MX - PAD_C, MY + t, "L"
    if n <= 2 * N:
        return MX + t, MY + PAD_C, "B"
    if n <= 3 * N:
        return MX + PAD_C, MY - t, "R"
    return MX - t, MY - PAD_C, "T"


# one 100 nF per +3V3 pin (C9-C22 VDD, C25-C27 VBAT / VDD33USB / PDR_ON: same value and net), 2.2 uF per VCAP
V_PINS = [6, 15, 23, 36, 49, 62, 72, 82, 91, 103, 114, 127, 136, 149, 159, 171, 172]
RING = [(f"C{i}", p) for i, p in zip(list(range(9, 23)) + [25, 26, 27], V_PINS)] + [("C32", 81), ("C33", 125)]
R_IN = 14.55                    # cap courtyard inner edge from the package centre (pad tips 13.43, escape ends 14.13)
CAP_L, CAP_W, PITCH = 3.05, 1.55, 2.15


def ring():
    out = {}
    by_side = {}
    for ref, p in RING:
        x, y, side = mcu_pin(p)
        by_side.setdefault(side, []).append([ref, x if side in "BT" else y])
    for side, caps in by_side.items():
        caps.sort(key=lambda c: c[1])
        for _ in range(50):     # spread neighbours to PITCH, keeping the group centred on its pins
            for a, b in zip(caps, caps[1:]):
                gap = b[1] - a[1]
                if gap < PITCH:
                    a[1] -= (PITCH - gap) / 2
                    b[1] += (PITCH - gap) / 2
        d = R_IN + CAP_L / 2
        for ref, t in caps:
            # pad 1 (supply) faces the package
            if side == "L":
                out[ref] = (MX - d, t, 180)
            elif side == "R":
                out[ref] = (MX + d, t, 0)
            elif side == "T":
                out[ref] = (t, MY - d, 90)
            else:
                out[ref] = (t, MY + d, 270)
    return out


PLACE = {
    "J1": (84.0, 22.5, 270),
    "U3": (MX, MY, 0),

    # ---- top band: SDRAM, bottom row (pins 1-27) facing the MCU's top side
    "U4": (MX, -28.60, 90),
    "C37": (52.0, -37.20, 0), "C38": (55.2, -37.20, 0), "C39": (58.4, -37.20, 0), "C40": (61.6, -37.20, 0),
    "C41": (64.8, -37.20, 0), "C42": (68.0, -37.20, 0), "C43": (71.2, -37.20, 0), "C44": (77.0, -32.00, 90),
    "R7": (77.0, -26.50, 90),                                  # SDCLK series resistor (MCU pin 112 -> SDRAM pin 38)
    "D2": (81.2, -23.00, 0), "R4": (85.2, -23.00, 0), "R5": (77.0, -21.50, 90),

    # ---- left of the MCU, in the order of its left-side pins: SAI1 (1-5), QSPI (24-28), crystal (29-30), VDDA (38-39)
    "U8": (30.00, -12.50, 180),
    "R12": (37.50, -15.50, 0), "R13": (37.50, -13.60, 0), "C47": (36.50, -11.00, 0),
    "C51": (24.0, -13.60, 90), "C49": (24.0, -10.40, 90),
    "Y1": (40.60, 2.05, 0), "C34": (36.30, 1.15, 0), "C35": (36.30, 2.95, 0), "C36": (41.80, 6.35, 90),
    "U7": (35.50, 7.05, 0), "R8": (29.00, 5.75, 90), "C45": (29.00, 9.05, 90),
    "C28": (42.00, 9.65, 0), "C29": (42.00, 11.55, 0), "C30": (38.60, 11.55, 0), "C31": (35.20, 11.55, 0),
    "C23": (33.40, 14.90, 90),
    "U2": (38.00, 15.60, 0), "C5": (42.00, 14.60, 0), "C6": (42.00, 16.50, 0),

    # ---- far-left column: codec supply filter and bulk
    "FB1": (24.2, -3.0, 0), "C8": (24.2, -0.7, 0), "C48": (24.2, 1.6, 0), "C50": (24.2, 3.9, 0), "C46": (24.2, 6.2, 0),
    "R9": (24.2, 8.5, 0), "R11": (24.2, 10.8, 0), "C24": (24.2, 13.1, 0),

    # ---- right of the MCU
    "J3": (83.3, -3.0, 0), "SW1": (83.3, 5.0, 0), "SW2": (83.3, 12.0, 0), "R3": (81.0, 19.6, 0),

    # ---- between the rows
    "C52": (45.9, 25.4, 270), "C53": (43.36, 25.4, 270), "C54": (40.82, 25.4, 90), "C55": (38.28, 25.4, 90),
    "R14": (40.82, 29.1, 90), "R15": (38.28, 29.1, 90),
    "R16": (43.6, 29.3, 0), "R17": (43.6, 31.2, 0),
    "R10": (47.6, 29.3, 0), "C7": (51.5, 29.6, 0), "R6": (55.5, 25.6, 0),
    "U1": (62.0, 29.0, 0), "C1": (59.3, 34.7, 0), "C2": (62.7, 34.7, 0),
    "C3": (69.0, 32.9, 0), "C4": (69.0, 35.2, 0),
    "D1": (73.2, 31.0, 90), "U6": (73.4, 25.4, 0), "R1": (73.2, 35.6, 0), "R2": (76.6, 35.6, 0),
    "J2": (83.5, 30.12, 90),
}
PLACE.update(ring())
