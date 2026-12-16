"""Full board rev B: board outline and component placement (board-relative mm, origin = top-left corner, y down).
Rotation is KiCad's (degrees, counter-clockwise on screen). All parts on the top side (single-sided load).

Rev A's floor plan, 18 mm taller (98 x 80 mm instead of 98 x 62), every connector on the same edge:
  top band (y 0-22)      rev A unchanged: guitar buffer, line out, microSD, phones amp + jack
  left edge              J5 guitar jack (unchanged)
  middle band (y 22-58)  replaces the Daisy: U9 STM32H723 in the middle with its decoupling ring.
                         Left of it, in the order of the MCU's left-side pins: U12 codec (SAI1, pins 1-5),
                         U10 PSRAM (10-14), U11 flash (18-22), Y1 crystal (23-24), VDDA caps + U13 analog LDO (32-33).
                         Right of it: U2 3.3 V buck-boost (top), U3 5 V boost (below), J9 SWD, RESET/BOOT, user LED.
  bottom band (y 58-80)  rev A's bottom band moved down 18 mm: controls, ESP32 (antenna over the edge), charger,
                         battery, power switch, USB-C on the right edge
"""
PROJECT = "guitar_amp"
LAYERS = 4
SHIFT = 18.0                   # rev A's bottom band moves down by this much
W, H = 98.0, 62.0 + SHIFT
ORIGIN = (60.0, 50.0)          # where the board's top-left corner sits on the KiCad sheet
HOLES = [(3.5, 3.5), (94.5, 3.5), (3.5, H - 3.5), (94.5, H - 3.5)]
KEEPOUTS = []

J7X, J6Y = 58.0, 13.5          # 3.5 mm jacks need a 4.4 x 1.4 mm notch in the board edge


def outline():
    return [[0, 0], [J7X - 2.2, 0], [J7X - 2.2, 1.4], [J7X + 2.2, 1.4], [J7X + 2.2, 0], [W, 0],
            [W, J6Y - 2.2], [W - 1.4, J6Y - 2.2], [W - 1.4, J6Y + 2.2], [W, J6Y + 2.2], [W, H], [0, H]]


# ---- rev A top band and left edge: same positions ------------------------------------------
TOP = {
    "J5": (3.91, 22.0, 0),
    "R28": (9.5, 18.4, 0), "C23": (9.5, 16.7, 0), "C24": (13.6, 18.2, 0), "R29": (14.5, 15.9, 0),
    "D4": (18.3, 17.5, 180), "R30": (22.5, 17.5, 0),
    "U6": (29.0, 16.0, 0), "R31": (24.2, 14.7, 270), "R32": (22.3, 14.7, 270),
    "C27": (34.4, 14.1, 0), "R33": (34.4, 16.0, 0), "R34": (34.4, 17.9, 0), "C26": (38.6, 17.3, 0),
    "C14": (34.8, 12.5, 0), "FB1": (38.4, 12.5, 180), "C13": (38.6, 14.6, 0),
    "C29": (28.5, 10.6, 0), "R36": (32.9, 10.6, 0), "R35": (32.9, 8.8, 0),
    "TP7": (42.5, 13.5, 0), "TP8": (25.2, 10.8, 0), "TP9": (42.5, 17.0, 0),
    "J7": (J7X, 4.5, 180),
    "C38": (49.5, 16.5, 0), "C37": (49.5, 19.2, 0), "R42": (53.5, 16.5, 0), "R41": (53.5, 19.2, 0),
    "R44": (56.8, 16.5, 0), "R43": (56.8, 19.2, 0),
    "U7": (70.0, 17.9, 0), "C30": (65.6, 16.9, 0), "C31": (65.6, 18.9, 0), "C35": (72.3, 14.3, 0),
    "C32": (74.4, 18.15, 270), "C34": (75.5, 15.8, 0), "C33": (72.9, 20.9, 0), "R37": (66.4, 21.0, 0),
    "J6": (93.5, J6Y, 90), "R38": (83.0, 9.5, 0), "R39": (83.0, 11.3, 0), "R40": (83.0, 13.1, 0),
    "J4": (73.5, 6.7, 180),
    "R15": (77.0, 19.5, 90), "R16": (78.7, 19.5, 90), "R17": (80.4, 19.5, 90), "R18": (82.1, 19.5, 90),
    "R19": (83.8, 19.5, 90), "C19": (83.3, 15.9, 0), "C20": (78.6, 16.0, 0),
}

# ---- rev A bottom band: same layout, moved down by SHIFT -------------------------------------
BOTTOM = {
    "RV1": (6.0, 46.0, 0), "C21": (21.5, 54.5, 0),
    "D3": (21.1, 45.5, 0), "R25": (20.6, 51.0, 90), "R26": (22.3, 51.0, 90), "R27": (24.0, 51.0, 90),
    "SW2": (29.5, 44.2, 0), "SW3": (29.5, 53.0, 0),
    "U8": (47.5, 55.69, 180),
    "J8": (59.6, 42.3, 0), "C40": (59.4, 55.4, 0), "C41": (59.4, 57.6, 0), "C42": (59.3, 59.6, 0),
    "SW4": (66.2, 43.5, 0), "SW5": (66.2, 49.7, 0),
    "R45": (73.2, 53.5, 0), "R46": (73.2, 55.2, 0), "C39": (76.6, 55.2, 0),
    "J3": (85.2, 53.7, 90),
    "U1": (77.1, 47.5, 0), "C4": (72.3, 48.0, 180), "R1": (72.5, 45.5, 180),
    "C1": (80.3, 42.4, 90), "R2": (75.2, 42.4, 90), "R4": (78.6, 42.4, 90), "R5": (76.9, 42.4, 90),
    "C2": (82.0, 47.5, 0), "C3": (82.0, 49.7, 0), "R3": (81.2, 45.4, 0),
    "Q1": (76.9, 52.3, 90), "R7": (72.4, 50.3, 0),
    "D1": (80.4, 51.6, 0), "R9": (80.4, 53.2, 0),
    "J1": (64.2, 55.2, 0), "Q2": (70.9, 59.5, 90), "SW1": (77.5, 59.8, 0),
    "TP2": (82.0, 55.5, 0),
    "J2": (95.0, 48.0, 90), "U4": (86.0, 48.0, 0),
    "U5": (87.2, 43.6, 180), "C17": (83.5, 43.0, 0), "C18": (90.7, 41.6, 0),
    "R13": (88.3, 56.6, 0), "R14": (85.0, 56.6, 0),
    "D2": (86.9, 60.0, 0), "C16": (85.4, 50.9, 0),
}

# ---- MCU (rot 0: pin 1 top-left, pins run counter-clockwise; 36 per side, 0.5 mm pitch) -----
MX, MY = 60.0, 40.0
PAD_C = 10.68                   # pad centre distance from the package centre


def mcu_pin(n):
    if n <= 36:
        return MX - PAD_C, MY - 8.75 + (n - 1) * 0.5, "L"
    if n <= 72:
        return MX - 8.75 + (n - 37) * 0.5, MY + PAD_C, "B"
    if n <= 108:
        return MX + PAD_C, MY + 8.75 - (n - 73) * 0.5, "R"
    return MX + 8.75 - (n - 109) * 0.5, MY - PAD_C, "T"


# decoupling ring (same scheme as the brain rev B): (ref, MCU pin); 0603 caps stand radially, supply pad inwards,
# far enough out that every pin's escape track passes.
RING = [("C60", 6), ("C47", 17), ("C48", 30),
        ("C49", 39), ("C50", 52), ("C51", 62), ("C67", 71), ("C52", 72),
        ("C53", 84), ("C61", 95), ("C68", 106), ("C54", 108),
        ("C55", 121), ("C56", 131), ("C62", 143), ("C57", 144)]
R_IN = 12.6
CAP_L, PITCH = 3.05, 2.15


def ring():
    out, by_side = {}, {}
    for ref, p in RING:
        x, y, side = mcu_pin(p)
        by_side.setdefault(side, []).append([ref, x if side in "BT" else y])
    for side, caps in by_side.items():
        caps.sort(key=lambda c: c[1])
        for _ in range(50):
            for a, b in zip(caps, caps[1:]):
                gap = b[1] - a[1]
                if gap < PITCH:
                    a[1] -= (PITCH - gap) / 2
                    b[1] += (PITCH - gap) / 2
        d = R_IN + CAP_L / 2
        for ref, t in caps:
            out[ref] = {"L": (MX - d, t, 180), "R": (MX + d, t, 0), "T": (t, MY - d, 90), "B": (t, MY + d, 270)}[side]
    return out


MIDDLE = {
    "U9": (MX, MY, 0),

    # ---- codec, left of the MCU's SAI1 pins (1-5). Rot 180: digital pins (1-14) face the MCU, analog pins
    #      (15-28) face left. Its passives sit next to the pin they serve, two columns on the analog side:
    #      column A (x 29.6) at the pins, column B (x 26.1) the 0805 parts.
    "U12": (35.5, 27.5, 180),
    "R55": (29.6, 22.0, 0),                                            # RST pull-up (pin 15)
    "R58": (29.6, 24.6, 0), "R59": (29.6, 26.4, 0),                    # output series R (pins 20 / 18)
    "C80": (29.6, 28.2, 0), "C78": (29.6, 30.0, 0),                    # VCOM 100n (21), VCC 100n (24)
    "C82": (29.6, 31.8, 0), "R53": (29.6, 33.6, 0),                    # unused right input (26), MODE pull-up (28)
    "C83": (26.1, 22.4, 0), "C84": (26.1, 24.4, 0),                    # output coupling 10u -> AUDIO_OUT, up to the jacks
    "R60": (26.1, 26.3, 0), "R61": (26.1, 28.0, 0),                    # AUDIO_OUT DC pull-downs
    "C79": (26.1, 29.9, 0), "C77": (26.1, 31.9, 0), "C81": (26.1, 33.9, 0),   # VCOM 10u, VCC 10u, input coupling (pin 25)
    # digital side, between the codec and the MCU: VDD caps (pin 7), SAI1 series R, DEMP pull-down (pin 2)
    "C76": (40.6, 25.0, 90), "C75": (42.6, 25.0, 90),
    "R56": (40.6, 28.6, 90), "R57": (42.6, 28.6, 90), "R54": (40.6, 32.2, 90),

    # ---- PSRAM (pins 10-14), flash (18-22), crystal (23-24), each in front of its pins
    "U10": (36.5, 38.2, 0), "R50": (42.6, 37.4, 90),
    "C72": (29.6, 36.6, 0), "C73": (29.6, 38.4, 0), "R51": (29.6, 40.2, 0),
    "U11": (36.0, 45.0, 0), "R52": (29.6, 43.4, 0), "C74": (29.6, 45.2, 0),
    "Y1": (42.6, 41.5, 90), "C69": (42.5, 47.0, 0), "C70": (42.5, 48.8, 0),
    # ---- NRST cap and VDDA / VREF+ caps (pins 25, 32-33), analog LDO under the flash
    "C71": (42.5, 50.6, 0),
    "C63": (42.5, 52.4, 0), "C64": (42.5, 54.2, 0), "C65": (42.5, 56.0, 0), "C66": (42.5, 57.8, 0),
    "U13": (35.8, 51.5, 0), "C45": (32.0, 51.5, 90), "C46": (39.2, 51.5, 90), "TP10": (32.5, 56.0, 0),
    # ---- battery sense divider at its ADC pin (PA3, pin 37, bottom-left corner)
    "R12": (46.0, 55.5, 0), "R11": (46.0, 57.3, 0), "C15": (49.6, 57.3, 0),
    # ---- pull-downs at their pins: BOOT0 (pin 138), BOARD_ID (pin 118); bulk caps at two ring corners
    "R47": (55.4, 23.9, 90), "R49": (65.5, 23.9, 90),
    "C58": (46.6, 25.4, 0), "C59": (73.4, 25.4, 0),

    # ---- button pull-ups + debounce and the VBAT test point, in the free corner under the guitar jack
    "R23": (5.6, 57.2, 0), "R24": (9.3, 57.2, 0), "C43": (13.0, 57.2, 0), "C44": (16.7, 57.2, 0), "TP3": (22.0, 44.0, 0),

    # ---- right of the MCU, top: SWD header at the SWDIO / SWCLK corner, user LED (PC7, pin 97), RESET / BOOT
    #      standing along the right edge
    "J9": (80.5, 26.5, 0),
    "D5": (78.0, 31.0, 0), "R48": (78.0, 32.8, 0),
    "SW6": (94.0, 24.5, 90), "SW7": (94.0, 33.2, 90),
    # ---- 3.3 V buck-boost (rev A's group) ...
    "U2": (84.5, 36.5, 0), "L1": (79.5, 36.5, 90), "C6": (84.1, 32.0, 0), "C7": (87.9, 32.0, 0),
    "C8": (88.4, 33.9, 0), "C5": (84.5, 40.5, 0), "R10": (88.8, 38.2, 0),
    "TP5": (78.2, 43.5, 0), "TP1": (77.8, 47.0, 0),
    # ... and the 5 V boost under it
    "U3": (88.0, 49.6, 0), "L2": (81.6, 51.0, 0), "C10": (87.3, 44.9, 90), "C11": (82.8, 44.5, 180),
    "C12": (90.6, 44.4, 0), "C9": (88.6, 53.5, 180), "TP6": (95.4, 40.4, 0),
    # I2C / USB_INT pull-ups next to the port controller
    "R20": (93.6, 45.0, 90), "R21": (95.3, 45.0, 90), "R22": (93.6, 49.6, 90), "TP4": (93.0, 53.6, 0),
    "R8": (72.5, 55.2, 0), "R6": (72.5, 57.0, 0),         # PGOOD_N pull-up, CHG_HI pull-down: between charger and MCU
}

PLACE = dict(TOP)
PLACE.update({r: (x, y + SHIFT, a) for r, (x, y, a) in BOTTOM.items()})
PLACE.update(MIDDLE)
PLACE.update(ring())

# Rev A's hand-made USB-C data escape, moved down with the connector (see kicad/full_board/tools/placement.py).
_PRE = [
    dict(net="USB_DP", pads=[("J2", "B6"), ("U4", "6"), ("U4", "1")], pts=[("F", 90.96, 47.25), ("F", 84.86, 47.25)]),
    dict(net="USB_DM", pads=[("J2", "B7"), ("U4", "4"), ("U4", "3")], pts=[("F", 90.96, 48.75), ("F", 84.86, 48.75)]),
    dict(net="USB_DM", pads=[("J2", "A7")], pts=[("F", 90.96, 47.75), ("F", 89.3, 47.8)], via=True),
    dict(net="USB_DP", pads=[("J2", "A6")], pts=[("F", 90.96, 48.25), ("F", 89.95, 48.25), ("F", 89.8, 48.4), ("F", 88.7, 48.4),
                                                ("F", 88.5, 48.2)], via=True),
    dict(net="VBUS", pads=[("U4", "5")], pts=[("F", 87.14, 48.0), ("F", 86.2, 48.0)], via=True),
    dict(net="GND", pads=[("U4", "2")], pts=[("F", 84.86, 48.0), ("F", 83.0, 48.0)]),
]
PREROUTES = [dict(d, pts=[(l, x, y + SHIFT) for l, x, y in d["pts"]]) for d in _PRE]
ROUTE_FIRST = ["/SBU1", "/SBU2", "/CC2", "/CC1", "VBUS", "/PWR_EN", "I2C_SCL", "I2C_SDA", "USB_INT_N", "CHG_HI",
               "PGOOD_N", "/EN1", "ESP_IO0", "ESP_EN", "OSC_IN", "OSC_OUT", "PSRAM", "OSPI2_CLK", "QSPI"]

LABELS = [
    ("POCKET GUITAR AMP  Rev B", 24.0, 3.2, 1.5, 0),
    ("GUITAR IN", 10.5, 42.3 + SHIFT, 1.0, 0),
    ("+", 64.2, 53.0 + SHIFT, 1.2, 0), ("-", 66.2, 53.0 + SHIFT, 1.2, 0),
]
LABELS_BACK = [
    ("POCKET GUITAR AMP  Rev B", 30.0, 5.0, 1.5, 0),
    ("BATT: + is the pin nearest the ESP32", 62.0, 58.0 + SHIFT, 1.0, 0),
    ("LINE OUT", 58.0, 9.5, 1.0, 0), ("microSD", 73.5, 6.0, 1.0, 0), ("PHONES", 90.0, 13.5, 1.0, 90),
    ("USB-C", 91.5, 48.0 + SHIFT, 1.0, 90), ("POWER", 77.5, 57.5 + SHIFT, 1.0, 0), ("GUITAR IN", 12.0, 30.0, 1.0, 0),
    ("VOL", 12.0, 49.0 + SHIFT, 1.0, 0), ("ESP PROG: GND TX RX EN IO0", 55.5, 47.5 + SHIFT, 0.8, 90),
]
