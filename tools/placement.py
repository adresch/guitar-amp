"""Board outline and component placement (board-relative mm, origin = top-left corner, y down).
Rotation is KiCad's (degrees, counter-clockwise on screen).

Proto 1 floor plan (88 x 60 mm, top view):
  top edge     guitar buffer (left), TPA6138A2 headphone amp, J3 phones jack in an edge notch
  left edge    J2 guitar jack
  middle       A1 Daisy Seed on sockets (pin 1 top-right); LDO, LED/button resistors underneath it
  gap left of the Daisy   SW3/SW4 ESP32 boot/reset, test points
  bottom-left  RV1 volume, D3 status LED, SW1/SW2 preset buttons
  bottom       U4 ESP32 (antenna overhangs the bottom edge), J4 prog header
  bottom-right J1 USB-C on the right edge, Schottky, TVS
"""
W, H = 88.0, 60.0
ORIGIN = (60.0, 50.0)          # where the board's top-left corner sits on the KiCad sheet
HOLES = [(3.5, 3.5), (84.5, 3.5), (3.5, 56.5), (84.5, 56.5)]
KEEPOUTS = []                  # [layer or "all", x0, y0, x1, y1] extra router keep-outs

J3X = 72.0                     # 3.5 mm phones jack: needs a 4.4 x 1.4 mm notch in the top edge


def outline():
    return [[0, 0], [J3X - 2.2, 0], [J3X - 2.2, 1.4], [J3X + 2.2, 1.4], [J3X + 2.2, 0], [W, 0], [W, H], [0, H]]


PLACE = {
    # ---- Daisy Seed: pins 1-20 along the top row (pin 1 at the right), 21-40 along the bottom row
    "A1": (84.0, 22.5, 270),

    # ---- guitar input + buffer (top-left)
    "J2": (16.7, 37.73, 180),
    "R8": (9.5, 17.4, 0), "C8": (9.5, 15.7, 0), "C9": (13.6, 17.2, 0), "R9": (14.5, 14.9, 0),
    "D4": (18.3, 16.5, 180), "R10": (22.5, 16.5, 0),
    "U2": (29.0, 15.0, 0), "R11": (24.2, 13.7, 270), "R12": (22.3, 13.7, 270),
    "C11": (34.4, 13.1, 0), "R13": (34.4, 15.0, 0), "R14": (34.4, 16.9, 0), "C10": (38.6, 16.3, 0),
    "FB1": (38.4, 11.5, 180), "C12": (38.6, 13.6, 0),
    "C13": (28.5, 9.6, 0), "R16": (32.9, 9.6, 0), "R15": (32.9, 7.8, 0),
    "TP4": (40.8, 19.0, 0), "TP5": (25.2, 9.8, 0), "TP6": (37.6, 19.0, 0),

    # ---- headphone amp (top middle) + phones jack in the top edge
    "U3": (52.0, 10.0, 0),
    "C17": (43.3, 8.3, 0), "R20": (43.3, 6.6, 0), "R19": (43.3, 4.9, 0), "C16": (43.3, 2.9, 0),
    "C19": (43.3, 11.0, 180), "R21": (58.0, 19.0, 90),
    "C15": (60.7, 8.3, 0), "R18": (60.7, 6.6, 0), "R17": (60.7, 4.9, 180), "C14": (60.7, 2.9, 0),
    "C20": (60.7, 11.6, 0), "C21": (60.7, 13.8, 0), "FB2": (60.7, 16.0, 0),
    "C18": (52.0, 14.3, 0),
    "J3": (J3X, 4.5, 180), "R22": (66.0, 14.5, 0), "R23": (69.5, 14.5, 0), "R24": (73.0, 14.5, 0),

    # ---- under the Daisy: LDO, LED and button parts
    "U1": (78.5, 31.0, 0), "C3": (75.0, 31.0, 90), "C2": (82.5, 33.0, 90), "C4": (78.5, 34.5, 0),
    "R3": (43.4, 33.0, 90), "R4": (45.9, 33.0, 90), "R5": (48.4, 33.0, 90), "C5": (38.3, 33.0, 90),
    "R6": (66.2, 26.5, 90), "R7": (63.7, 26.5, 90), "C6": (66.2, 30.0, 90), "C7": (63.7, 30.0, 90),

    # ---- gap between the guitar jack and the Daisy: ESP32 boot / reset, test points
    "SW3": (29.2, 24.5, 0), "SW4": (29.2, 31.5, 0),
    "TP1": (26.5, 37.6, 0), "TP2": (29.5, 37.6, 0), "TP3": (32.5, 37.6, 0),

    # ---- controls (bottom-left)
    "RV1": (8.0, 45.0, 0), "D3": (22.85, 46.0, 0), "SW1": (30.9, 43.2, 0), "SW2": (30.9, 51.5, 0),

    # ---- ESP32 (bottom edge, antenna hangs over the edge)
    "U4": (49.0, H - 6.31, 180),
    "J4": (61.3, 41.8, 0),
    "R25": (61.3, 54.8, 0), "C22": (64.6, 54.8, 0), "R26": (67.9, 54.8, 0),
    "C25": (60.6, 57.7, 90), "C23": (63.3, 57.7, 90), "C24": (65.9, 57.7, 90),

    # ---- USB-C power in (right edge)
    "J1": (84.55, 46.45, 90), "R2": (77.5, 45.25, 0), "R1": (77.5, 48.25, 0), "C1": (77.5, 51.5, 0),
    "D2": (69.0, 44.5, 0), "D1": (69.0, 50.5, 0),
}

PREROUTES = []                 # hand-made track snippets (see revA_full for the USB data escape example)

# Nets routed before everything else (matched by name ending): escapes easily boxed in by wide power tracks.
ROUTE_FIRST = ["/HPVSS", "/CPP", "/CPN", "HP_INL_N", "HP_INR_N", "/CC1", "/CC2", "HP_EN", "ESP_IO0", "ESP_EN"]

# Silkscreen labels: (text, x, y, size mm, rotation)
LABELS = [
    ("POCKET GUITAR AMP  Proto 1", 24.0, 3.2, 1.3, 0),
    ("GUITAR IN", 10.5, 41.0, 1.0, 0),
    ("VOL", 15.0, 40.6, 0.9, 0),
]
LABELS_BACK = [
    ("POCKET GUITAR AMP  Proto 1", 30.0, 5.0, 1.5, 0),
    ("PHONES / LINE", 72.0, 9.5, 1.0, 0), ("USB-C 5V", 82.0, 47.0, 1.0, 90),
    ("GUITAR IN", 12.0, 30.0, 1.0, 0), ("VOL", 12.0, 49.0, 1.0, 0),
    ("ESP PROG: GND TX RX EN IO0", 58.5, 47.0, 0.8, 90),
]
