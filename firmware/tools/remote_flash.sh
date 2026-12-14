#!/usr/bin/env bash
# Flash the Daisy and/or the ESP32 without pressing any buttons. Works on macOS, Linux and Windows
# (Git Bash).
#
#   firmware/tools/remote_flash.sh daisy   [DAISY_PORT]             Daisy over its USB (DFU)
#   firmware/tools/remote_flash.sh esp-usb [DAISY_PORT]             ESP32 through the Daisy's USB:
#                                                                   no adapter on J4 (needs a running
#                                                                   ESP32 firmware)
#   firmware/tools/remote_flash.sh esp     [DAISY_PORT] [ESP_PORT]  ESP32 through an adapter on J4,
#                                                                   the Daisy resets it into download mode
#   firmware/tools/remote_flash.sh both    [DAISY_PORT] [ESP_PORT]  ESP32 (J4) first, then the Daisy
#
# Ports default to "auto": the Daisy and a USB-serial adapter (FTDI, CP210x, CH340) are found by their
# USB IDs. Give them by name otherwise (COM8, /dev/cu.usbmodem..., /dev/cu.usbserial-...).
# Needs a Daisy already running firmware with the USB serial commands (main.cpp: dfu / esp-boot /
# esp-run), the Arm toolchain, make and dfu-util (see docs/daisy-firmware.md), and the ESP-IDF build in
# firmware/esp32/build for the ESP32 modes.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
fw="$(cd "$here/.." && pwd)"

# Python with pyserial and esptool: ESP-IDF's own (Windows or macOS/Linux layout), else python3.
if [ -z "${PY:-}" ]; then
    for c in /c/Espressif/tools/python/v6.1.1/venv/Scripts/python.exe "$HOME"/.espressif/python_env/idf6.1_*_env/bin/python; do
        if [ -x "$c" ]; then PY="$c"; break; fi
    done
    PY="${PY:-python3}"
fi
# Arm toolchain: use the one in ~/toolchains if it isn't on PATH already (docs/daisy-firmware.md).
if ! command -v arm-none-eabi-gcc >/dev/null 2>&1; then
    for d in "$HOME"/toolchains/arm-gnu-toolchain-*/bin; do
        if [ -x "$d/arm-none-eabi-gcc" ]; then PATH="$d:$PATH"; break; fi
    done
fi

port() {   # port NAME|auto daisy|adapter -> device name
    [ "$1" != auto ] && { echo "$1"; return; }
    "$PY" -I - "$2" <<'EOF'
import sys
from serial.tools import list_ports
vids = {"daisy": (0x0483,), "adapter": (0x0403, 0x10C4, 0x1A86)}[sys.argv[1]]
found = [p.device for p in list_ports.comports() if p.vid in vids]
if not found:
    sys.exit("no %s found: plug it in or give its port name" % ("Daisy" if sys.argv[1] == "daisy" else "USB-serial adapter"))
print(found[0])
EOF
}

what="${1:?daisy|esp-usb|esp|both}"
daisy_port="$(port "${2:-auto}" daisy)"
esp_port=""
if [ "$what" = esp ] || [ "$what" = both ]; then esp_port="$(port "${3:-auto}" adapter)"; fi
echo "== Daisy on $daisy_port${esp_port:+, ESP32 adapter on $esp_port}"

send() {   # send one command line to the Daisy and echo what it answers for a moment
    "$PY" -I - "$daisy_port" "$1" <<'EOF'
import sys, time, serial
s = serial.Serial(sys.argv[1], 115200, timeout=0.2)
s.reset_input_buffer()
s.write((sys.argv[2] + "\n").encode())
end = time.time() + 1.0
while time.time() < end:
    for line in s.read(4096).decode(errors="replace").splitlines():
        if line.startswith("cmd:") or " cmd:" in line: print("  daisy:", line.strip())
try: s.close()
except Exception: pass
EOF
}

flash_esp() {
    echo "== ESP32: download mode via the Daisy"
    send esp-boot
    (cd "$fw/esp32/build" && "$PY" -m esptool --chip esp32 -p "$esp_port" -b 460800 \
        --before no-reset --after no-reset write-flash @flash_args)
    send esp-run
}

flash_esp_usb() {
    echo "== ESP32: update through the Daisy's USB"
    "$PY" -I "$here/amp_usb.py" esp-flash "$daisy_port" "$fw/esp32/build/pocket_amp_esp32.bin"
}

flash_daisy() {
    echo "== Daisy: reboot into its bootloader"
    send dfu || true          # the port vanishes as the Daisy reboots
    for _ in $(seq 40); do
        dfu-util -l 2>/dev/null | grep -q "0x90000000" && break
        sleep 0.5
    done
    # The bootloader sometimes lists itself before it accepts a download: retry a few times.
    for attempt in 1 2 3; do
        (cd "$fw/daisy" && make program-dfu) && return 0
        echo "== DFU download failed (attempt $attempt), retrying"
        sleep 2
    done
    return 1
}

case "$what" in
    daisy) flash_daisy ;;
    esp)   flash_esp ;;
    esp-usb) flash_esp_usb ;;
    both)  flash_esp; flash_daisy ;;
    *) echo "usage: $0 daisy|esp-usb|esp|both [DAISY_PORT] [ESP_PORT]"; exit 2 ;;
esac
echo "== done"
