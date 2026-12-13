"""Brain rev B: board outline and component placement. All parts on the top side (single-sided SMT load);
only the two 1x20 header rows (J1) are through-hole, with their plastic under the board.

Coordinates are Proto 1's own (mm, origin = carrier top-left corner, y down), so this board lines up with the
carrier: J1 sits exactly on A1's socket holes (pin 1 at 84.0, 22.5).

Floor plan (top view):
  above the top header row  U3 STM32H723 (LQFP-144) with its decoupling ring.
                            Left of it: U4 PSRAM, U7 QSPI flash, Y1 crystal (all on the MCU's left side pins).
                            Right of it: J3 SWD, SW1 RESET, SW2 BOOT, D2 LED.
  between the header rows   left: U8 PCM3060 + analog parts, right under the audio header pins 16-19
                            middle: U1 3.3 V LDO, U2 3.3 V analog LDO, D1 USB Schottky
                            right end: J2 USB-C, facing right like the Daisy's micro-USB, U6 ESD
Bench-only: the LQFP-144 and its ring need ~26 mm above the top row, so the board overhangs Proto 1's top
edge by ~8 mm and the case lid does not fit with this module plugged in.
"""
PROJECT = "brain"
LAYERS = 4
ORIGIN = (60.0, 70.0)            # where carrier (0, 0) sits on the KiCad sheet
HOLES = []                      # the header rows hold it
KEEPOUTS = []

X0, X1 = 30.0, 87.63            # left edge (above the rows), right edge (= Daisy Seed's right end)
XL = 34.2                       # left edge next to the rows: keeps clear of the carrier's SW3/SW4 (ESP32 boot/reset)
Y0, Y1 = -8.4, 39.01            # top edge (overhangs the carrier by 8.4 mm), bottom edge (= Daisy's)
YN = 20.0                       # where the left edge steps in
W, H = X1 - X0, Y1 - Y0


def outline():
    return [[X0, Y0], [X1, Y0], [X1, Y1], [XL, Y1], [XL, YN], [X0, YN]]


# ---- MCU (rot 0: pin 1 top-left, pins run counter-clockwise; 36 per side, 0.5 mm pitch)
MX, MY = 58.8, 8.0
PAD_C = 10.68                   # pad centre distance from the package centre


def mcu_pin(n):
    if n <= 36:
        return MX - PAD_C, MY - 8.75 + (n - 1) * 0.5, "L"
    if n <= 72:
        return MX - 8.75 + (n - 37) * 0.5, MY + PAD_C, "B"
    if n <= 108:
        return MX + PAD_C, MY + 8.75 - (n - 73) * 0.5, "R"
    return MX + 8.75 - (n - 109) * 0.5, MY - PAD_C, "T"


# decoupling ring: (ref, MCU pin, size). Caps lie along the package edge, just outside its courtyard.
RING = [("C22", 6, "0603"), ("C9", 17, "0603"), ("C10", 30, "0603"),
        ("C11", 39, "0603"), ("C12", 52, "0603"), ("C13", 62, "0603"), ("C29", 71, "0603"), ("C14", 72, "0603"),
        ("C15", 84, "0603"), ("C23", 95, "0603"), ("C20", 100, "0805"), ("C30", 106, "0603"), ("C16", 108, "0603"),
        ("C17", 121, "0603"), ("C18", 131, "0603"), ("C24", 143, "0603"), ("C19", 144, "0603"), ("C21", 112, "0805")]
LEN = {"0603": 3.05, "0805": 3.49}
DEPTH = {"0603": 1.55, "0805": 2.05}
EDGE = 11.7 + 0.1               # LQFP-144 courtyard half-size + gap


def ring():
    out = {}
    by_side = {}
    for ref, p, size in RING:
        x, y, side = mcu_pin(p)
        by_side.setdefault(side, []).append([ref, x if side in "BT" else y, size])
    for side, caps in by_side.items():
        caps.sort(key=lambda c: c[1])
        # spread along the edge so neighbours don't overlap, keep the group centred on its pins
        for _ in range(50):
            for a, b in zip(caps, caps[1:]):
                need = (LEN[a[2]] + LEN[b[2]]) / 2 + 0.1
                gap = b[1] - a[1]
                if gap < need:
                    a[1] -= (need - gap) / 2
                    b[1] += (need - gap) / 2
        for ref, t, size in caps:
            d = EDGE + DEPTH[size] / 2
            if side == "L":
                out[ref] = (MX - d, t, 90)
            elif side == "R":
                out[ref] = (MX + d, t, 90)
            elif side == "T":
                out[ref] = (t, MY - d, 0)
            else:
                out[ref] = (t, MY + d, 0)
    return out


PLACE = {
    # ---- header: same holes as Proto 1's A1 (DaisySeed_Socket at 84.0, 22.5, 270)
    "J1": (84.0, 22.5, 270),
    "U3": (MX, MY, 0),

    # ---- left of the MCU: memories and clock (MCU left-side pins 10-14 PSRAM, 18-22 QSPI, 23-24 OSC)
    "U4": (39.5, -2.3, 0), "C34": (32.6, -3.4, 0), "C35": (32.6, -1.3, 0), "R7": (32.6, 0.7, 0),
    "R6": (43.8, 1.6, 0),
    "U7": (38.5, 5.5, 0), "R8": (31.9, 3.6, 90), "C36": (31.9, 7.0, 90),
    "Y1": (42.5, 10.8, 0), "C31": (37.4, 10.0, 0), "C32": (37.4, 11.8, 0),
    "C33": (42.5, 14.0, 0),
    "C25": (43.3, 16.4, 0), "C26": (43.3, 18.3, 0), "C27": (40.0, 16.4, 0), "C28": (40.0, 18.3, 0),   # VREF+ / VDDA (pins 32-33)
    "R12": (38.0, -6.9, 0), "R13": (41.3, -6.9, 0),          # SAI1 MCLK / SCK series resistors

    # ---- right of the MCU: debug, buttons, LED, board ID
    "J3": (80.0, 0.5, 0),
    "SW1": (80.0, 8.5, 0),
    "SW2": (80.0, 15.5, 0), "R3": (86.3, 15.5, 90),
    "R4": (86.3, 7.0, 90), "D2": (86.3, 3.0, 90),
    "R5": (73.5, -2.0, 90),

    # ---- between the rows, left: codec, right under audio header pins 16-19
    "U8": (41.5, 30.3, 90),
    "C43": (36.9, 25.3, 0), "C44": (40.5, 25.3, 0), "C45": (44.1, 25.3, 0), "C46": (47.7, 25.3, 0),
    "R9": (37.0, 35.0, 0), "R10": (40.2, 35.0, 0), "R11": (43.4, 35.0, 0), "R16": (46.6, 35.0, 0),
    "R14": (49.0, 27.6, 0), "R15": (49.0, 29.5, 0), "R17": (49.0, 31.4, 0), "C38": (49.0, 33.3, 0), "C40": (50.2, 35.2, 0),
    "C42": (52.2, 27.6, 0), "FB1": (52.2, 29.5, 0), "C8": (52.2, 31.4, 0),
    "C37": (55.6, 27.0, 0), "C39": (55.6, 29.2, 0), "C41": (55.6, 31.4, 0), "C7": (55.6, 33.6, 0),

    # ---- between the rows, middle: power
    "U1": (62.0, 29.0, 0), "C1": (59.3, 34.7, 0), "C2": (62.7, 34.7, 0), 
    "U2": (69.0, 25.8, 0), "C5": (69.0, 28.8, 0), "C6": (69.0, 30.6, 0), "C3": (69.0, 32.9, 0), "C4": (69.0, 35.2, 0),
    "D1": (73.2, 31.0, 90), "U6": (73.4, 25.4, 0), "R1": (73.2, 35.6, 0), "R2": (76.6, 35.6, 0),

    # ---- right end: USB-C facing right
    "J2": (83.5, 30.12, 90),
}
PLACE.update(ring())
