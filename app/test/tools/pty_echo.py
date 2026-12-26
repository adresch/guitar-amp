"""Opens a pseudo-terminal, prints its device path, and echoes everything written to it back,
after a log line (like the amp's), so test/usb_macos_test.dart can check the macOS serial code."""
import os, pty, select, sys

master, slave = pty.openpty()
print(os.ttyname(slave), flush=True)
os.write(master, b'boot: pocket amp log line\r\n')
while True:
    r, _, _ = select.select([master, sys.stdin], [], [], 30)
    if not r or sys.stdin in r:
        break
    data = os.read(master, 4096)
    if not data:
        break
    os.write(master, data)
