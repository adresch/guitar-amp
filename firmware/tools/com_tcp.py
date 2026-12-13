# Relays a serial port to one TCP client, for testing the app's USB framing against the real amp
# (app/test/usb_amp_test.dart):  python com_tcp.py COM8 5799
import serial, socket, sys, threading
port, tcp = sys.argv[1], int(sys.argv[2])
s = serial.Serial(port, 115200, timeout=0.05)
srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(('127.0.0.1', tcp)); srv.listen(1); print('listening', flush=True)
c, _ = srv.accept(); print('client', flush=True)
def up():
    while True:
        d = c.recv(4096)
        if not d: break
        s.write(d)
threading.Thread(target=up, daemon=True).start()
try:
    while True:
        d = s.read(4096)
        if d: c.sendall(d)
except Exception: pass
