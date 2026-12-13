#!/usr/bin/env python3
"""Show the Daisy's USB log and the ESP32's UART log side by side, with one clock.

    python dual_log.py [--daisy COM6] [--esp COM3] [--seconds 120] [--out both.log]

Daisy: its micro-USB serial port (firmware built with PA_USB_LOG=1, the default).
ESP32: a 3.3 V USB-serial adapter on J4 (115200 baud). Leave either port out with "-".
Lines are prefixed with the PC time and DAISY / ESP32. ANSI colour codes from ESP-IDF are stripped.
"""
import argparse
import re
import sys
import threading
import time

import serial

ANSI = re.compile(rb"\x1b\[[0-9;]*m")
lock = threading.Lock()
t0 = time.time()


def reader(name, port, baud, stop, out):
    try:
        s = serial.Serial(port, baud, timeout=0.2)
        s.dtr = s.rts = False   # never pull the ESP32's EN/IO0 (J4 doesn't wire them, but be safe)
    except serial.SerialException as e:
        emit(out, name, f"[cannot open {port}: {e}]")
        return
    buf = b""
    while not stop.is_set():
        try:
            buf += s.read(1024)
        except serial.SerialException as e:
            emit(out, name, f"[{port} lost: {e}]")
            return
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            line = ANSI.sub(b"", line).rstrip(b"\r")
            if line:
                emit(out, name, line.decode("utf-8", "replace"))
    s.close()


def emit(out, name, text):
    with lock:
        msg = f"{time.time() - t0:8.3f}  {name:<5}  {text}"
        print(msg, flush=True)
        if out:
            out.write(msg + "\n")
            out.flush()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--daisy", default="COM6")
    ap.add_argument("--esp", default="COM3")
    ap.add_argument("--seconds", type=float, default=120)
    ap.add_argument("--out")
    a = ap.parse_args()
    out = open(a.out, "w", encoding="utf-8") if a.out else None
    stop = threading.Event()
    threads = []
    for name, port, baud in (("DAISY", a.daisy, 115200), ("ESP32", a.esp, 115200)):
        if port != "-":
            th = threading.Thread(target=reader, args=(name, port, baud, stop, out), daemon=True)
            th.start()
            threads.append(th)
    try:
        time.sleep(a.seconds)
    except KeyboardInterrupt:
        pass
    stop.set()
    for th in threads:
        th.join(1)
    if out:
        out.close()


if __name__ == "__main__":
    sys.exit(main())
