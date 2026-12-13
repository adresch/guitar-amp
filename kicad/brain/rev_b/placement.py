"""Brain rev B: board outline and component placement. All parts on the top side (single-sided SMT load);
only the two 1x20 header rows (J1) are through-hole, with their plastic under the board.

Coordinates are Proto 1's own (mm, origin = carrier top-left corner, y down), so this board lines up with the
carrier: J1 sits exactly on A1's socket holes (pin 1 at 84.0, 22.5).

Floor plan (top view):
  above the top header row  U3 STM32H723 (LQFP-144) with its decoupling ring.
                            Left of it, in the order of the MCU's left-side pins: U8 PCM3060, U4 PSRAM, U7 QSPI flash,
                            Y1 crystal, VDDA caps, U2 analog LDO. Far-left column: codec supply filter.
                            Right of it: J3 SWD, SW1 RESET, SW2 BOOT, D2 LED.
  between the header rows   left: the codec's coupling caps and output resistors, under audio pins 16-19
                            middle: U1 3.3 V LDO, D1 USB Schottky
                            right end: J2 USB-C, facing right like the Daisy's micro-USB, U6 ESD
Bench-only: the LQFP-144 and its ring need ~26 mm above the top row, so the board overhangs Proto 1's top
edge by ~13 mm and the case lid does not fit with this module plugged in.
"""
PROJECT = "brain"
LAYERS = 4
ORIGIN = (60.0, 70.0)            # where carrier (0, 0) sits on the KiCad sheet
HOLES = []                      # the header rows hold it

X0, X1 = 22.0, 87.63            # left edge (above the rows; stays above the carrier's guitar jack J2), right edge (= Daisy Seed's right end)
XL = 34.2                       # left edge next to the rows: keeps clear of the carrier's SW3/SW4 (ESP32 boot/reset)
Y0, Y1 = -13.4, 39.01           # top edge (overhangs the carrier by 13.4 mm), bottom edge (= Daisy's)
YN = 19.0                       # where the left edge steps in (J2 jack top starts at y 19.5)
W, H = X1 - X0, Y1 - Y0
GEOM_OFFSET = (X0, Y0)          # the router works board-relative: (X0, Y0) is its 0, 0
# router keep-outs, board-relative ([layer, x0, y0, x1, y1]): the cut-out corner next to the rows (+ 0.45 mm edge clearance)
KEEPOUTS = [["all", 0.0, YN - Y0 - 0.45, XL - X0 + 0.45, H]]


def outline():
    return [[X0, Y0], [X1, Y0], [X1, Y1], [XL, Y1], [XL, YN], [X0, YN]]


# ---- MCU (rot 0: pin 1 top-left, pins run counter-clockwise; 36 per side, 0.5 mm pitch)
MX, MY = 61.05, 2.75             # 3 mm routing channel between the bottom cap row and the header
PAD_C = 10.68                   # pad centre distance from the package centre


def mcu_pin(n):
    if n <= 36:
        return MX - PAD_C, MY - 8.75 + (n - 1) * 0.5, "L"
    if n <= 72:
        return MX - 8.75 + (n - 37) * 0.5, MY + PAD_C, "B"
    if n <= 108:
        return MX + PAD_C, MY + 8.75 - (n - 73) * 0.5, "R"
    return MX + 8.75 - (n - 109) * 0.5, MY - PAD_C, "T"


# decoupling ring: (ref, MCU pin). 0603 caps stand radially, inner (supply) pad towards the pin, far enough out
# that every pin's escape track can pass, with a track-wide gap between neighbours.
RING = [("C22", 6), ("C9", 17), ("C10", 30),
        ("C11", 39), ("C12", 52), ("C13", 62), ("C29", 71), ("C14", 72),
        ("C15", 84), ("C23", 95), ("C30", 106), ("C16", 108),
        ("C17", 121), ("C18", 131), ("C24", 143), ("C19", 144)]
R_IN = 12.6                     # cap courtyard inner edge from the package centre (pad tips at 11.43, escape ends 12.13)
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
    # ---- header: same holes as Proto 1's A1 (DaisySeed_Socket at 84.0, 22.5, 270)
    "J1": (84.0, 22.5, 270),
    "U3": (MX, MY, 0),

    # ---- left of the MCU, top to bottom in the order of the MCU's left-side pins, so nothing crosses:
    #      SAI1 (pins 1-5) -> codec, PSRAM (10-14), QSPI flash (18-22), crystal (23-24), VDDA (32-33)
    "U8": (32.0, -6.5, 180),                                  # codec: digital pins face the MCU, analog pins face left
    "R12": (39.5, -9.5, 0), "R13": (39.5, -7.6, 0),          # SAI1 MCLK / SCK series resistors
    "C38": (38.5, -5.0, 0),                                   # codec VDD (pin 7) 100 nF
    "C42": (24.0, -7.6, 90), "C40": (24.0, -4.4, 90),         # VCOM (21) and VCC (24) 100 nF at the pins
    "U4": (40.6, 0.5, 0), "C34": (32.0, 0.0, 0), "C35": (32.0, 1.9, 0), "R7": (32.0, 3.8, 0), "R6": (32.0, 5.7, 0),
    "Y1": (42.6, 5.3, 0), "C31": (38.3, 4.4, 0), "C32": (38.3, 6.2, 0), "C33": (43.8, 9.6, 90),
    "U7": (37.5, 10.3, 0), "R8": (31.0, 9.0, 90), "C36": (31.0, 12.3, 90),
    "C25": (44.0, 13.9, 0), "C26": (44.0, 15.8, 0), "C27": (40.6, 15.8, 0), "C28": (37.2, 15.8, 0),   # VREF+ / VDDA
    "C20": (35.6, 18.6, 90),                                  # 4.7 uF bulk for the MCU
    "U2": (40.0, 19.0, 0), "C5": (44.0, 18.3, 0), "C6": (44.0, 20.2, 0),   # 3.3 V analog LDO next to VDDA

    # ---- far-left column: codec supply filter and bulk; x 26-29 stays free for the analog lines going down
    "FB1": (24.2, 1.0, 0), "C8": (24.2, 3.3, 0), "C39": (24.2, 5.6, 0), "C41": (24.2, 7.9, 0), "C37": (24.2, 10.2, 0),
    "R9": (24.2, 12.5, 0), "R11": (24.2, 14.8, 0), "C21": (24.2, 17.1, 0),

    # ---- right of the MCU: debug, buttons, LED, board ID
    "J3": (83.2, -3.0, 0),
    "SW1": (83.2, 5.0, 0),
    "SW2": (83.2, 12.0, 0), "R3": (81.0, 19.6, 0),
    "D2": (80.6, -9.5, 0), "R4": (84.6, -9.5, 0),
    "R5": (77.8, -10.0, 90),

    # ---- between the rows, left: each audio coupling cap straight under its header pin (16 IN_L, 17 IN_R, 18 OUT_L,
    #      19 OUT_R), header side up; output series resistors under the output caps
    "C43": (45.9, 25.4, 270), "C44": (43.36, 25.4, 270), "C45": (40.82, 25.4, 90), "C46": (38.28, 25.4, 90),
    "R14": (40.82, 29.1, 90), "R15": (38.28, 29.1, 90),
    "R16": (43.6, 29.3, 0), "R17": (43.6, 31.2, 0),
    "R10": (47.6, 29.3, 0),
    "C7": (51.5, 29.6, 0),

    # ---- between the rows, middle: power
    "U1": (62.0, 29.0, 0), "C1": (59.3, 34.7, 0), "C2": (62.7, 34.7, 0), 
    "C3": (69.0, 32.9, 0), "C4": (69.0, 35.2, 0),
    "D1": (73.2, 31.0, 90), "U6": (73.4, 25.4, 0), "R1": (73.2, 35.6, 0), "R2": (76.6, 35.6, 0),

    # ---- right end: USB-C facing right
    "J2": (83.5, 30.12, 90),
}
PLACE.update(ring())
