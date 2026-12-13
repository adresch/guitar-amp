#!/usr/bin/env python3
"""Stand in for the Daisy on the UART link and open the ESP32's pairing window.

Wiring (FT232/CH340/CP2102 set to 3.3 V, Daisy Seed removed, board powered from USB-C):
    adapter TX  -> Daisy socket pin 14 (D13, goes to ESP32 IO16 = RX)
    adapter RX  -> Daisy socket pin 15 (D14, comes from ESP32 IO17 = TX)
    adapter GND -> Daisy socket pin 40 (DGND)

Usage:  python fake_daisy_pairing.py COM3 [seconds_to_listen]
Sends BT_PAIRING(on=1) like the Daisy does when both preset buttons are held for 3 s, then prints
every frame the ESP32 sends back (the ACK, and BT_INFO at connect and every 10 s).
Frame format and COBS: docs/protocol.md, firmware/common/pa_protocol.h.
"""
import sys
import time

import serial

BAUD = 921600
NAMES = {0x7F: "ACK", 0xE1: "BT_INFO", 0xE8: "BT_PAIRING"}
ERRORS = ["OK", "BAD_FRAME", "UNKNOWN_TYPE", "BAD_ARG", "BUSY", "NOT_FOUND", "CPU_LIMIT",
          "STORAGE_FULL", "STORAGE_ERROR", "CRC_MISMATCH", "WRONG_STATE", "VERSION_MISMATCH"]


def crc16(data: bytes) -> int:   # CRC-16/CCITT-FALSE
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return crc


def frame(msg_type: int, seq: int, payload: bytes) -> bytes:
    body = bytes([msg_type, seq, len(payload) & 0xFF, len(payload) >> 8]) + payload
    c = crc16(body)
    return body + bytes([c & 0xFF, c >> 8])


def cobs_encode(data: bytes) -> bytes:
    out, block = bytearray(), bytearray()
    for b in data:
        if b == 0:
            out += bytes([len(block) + 1]) + block
            block = bytearray()
        else:
            block.append(b)
            if len(block) == 254:
                out += bytes([255]) + block
                block = bytearray()
    out += bytes([len(block) + 1]) + block
    return bytes(out) + b"\x00"


def cobs_decode(data: bytes) -> bytes:
    out, i = bytearray(), 0
    while i < len(data):
        code = data[i]
        if code == 0 or i + code > len(data) + 1:
            raise ValueError("bad COBS")
        out += data[i + 1:i + code]
        i += code
        if code < 255 and i < len(data):
            out.append(0)
    return bytes(out)


def describe(f: bytes) -> str:
    if len(f) < 6:
        return f"short frame {f.hex(' ')}"
    t, seq, n = f[0], f[1], f[2] | (f[3] << 8)
    p, crc = f[4:4 + n], f[4 + n] | (f[5 + n] << 8) if len(f) >= 6 + n else -1
    ok = "crc ok" if crc == crc16(f[:4 + n]) else "CRC BAD"
    name = NAMES.get(t, f"0x{t:02X}")
    extra = ""
    if t == 0x7F and len(p) >= 1:   # pa_ack_t: status u8, detail u16
        extra = f" status {ERRORS[p[0]] if p[0] < len(ERRORS) else p[0]}"
    return f"{name} seq={seq} len={n}{extra} [{ok}] {p.hex(' ')}"


def main() -> None:
    port = sys.argv[1] if len(sys.argv) > 1 else "COM3"
    listen = float(sys.argv[2]) if len(sys.argv) > 2 else 70
    s = serial.Serial(port, BAUD, timeout=0.1)
    s.dtr = s.rts = False
    s.reset_input_buffer()
    s.write(cobs_encode(frame(0xE8, 1, b"\x01")))
    print(f"sent BT_PAIRING on, listening {listen:.0f} s (window lasts 60 s: pair the phone now)", flush=True)
    buf, end = bytearray(), time.time() + listen
    while time.time() < end:
        buf += s.read(512)
        while b"\x00" in buf:
            block, _, rest = bytes(buf).partition(b"\x00")
            buf = bytearray(rest)
            if not block:
                continue
            try:
                print(f"{time.strftime('%H:%M:%S')} <- {describe(cobs_decode(block))}", flush=True)
            except ValueError:
                print(f"{time.strftime('%H:%M:%S')} <- undecodable {block.hex(' ')}", flush=True)
    s.close()


if __name__ == "__main__":
    main()
