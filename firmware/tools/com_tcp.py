# Relays a serial port to a TCP client, for testing the app's USB framing against the real amp
# (app/test/usb_amp_test.dart):  python com_tcp.py COM8 5799   (or "auto" for the Daisy's port)
# Serves one client at a time and keeps going: when the amp restarts (its USB port goes away, as
# after a firmware update) the client is dropped, and the next connection waits for the port to
# come back.
import os, socket, sys, threading, time
import serial
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from amp_usb import DAISY_VIDS, find_port

port_arg, tcp = sys.argv[1], int(sys.argv[2])
srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(('127.0.0.1', tcp)); srv.listen(1); print('listening', flush=True)


def open_port(timeout=30):
    end = time.time() + timeout
    while True:
        try:
            return serial.Serial(find_port(port_arg, DAISY_VIDS, 'Daisy') if port_arg == 'auto' else port_arg,
                                 115200, timeout=0.05)
        except (Exception, SystemExit):
            if time.time() > end:
                raise
            time.sleep(0.5)


while True:
    c, _ = srv.accept()
    try:
        s = open_port()
    except (Exception, SystemExit) as e:
        print('no serial port:', e, flush=True); c.close(); continue
    print('client', flush=True)

    def up(c=c, s=s):
        try:
            while True:
                d = c.recv(4096)
                if not d: break
                s.write(d)
        except Exception: pass
        s.close()   # the reader below then stops too

    threading.Thread(target=up, daemon=True).start()
    try:
        while True:
            d = s.read(4096)
            if d: c.sendall(d)
    except Exception: pass
    print('client gone', flush=True)
    try: s.close()
    except Exception: pass
    c.close()
