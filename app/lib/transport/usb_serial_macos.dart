// The amp's USB serial port on macOS, through the POSIX calls (open, termios, read, write), so the
// app needs no native library of its own. The Daisy shows up as /dev/cu.usbmodem<serial>. A
// background isolate does the blocking reads; the app's sandbox needs the
// com.apple.security.device.serial entitlement.
import 'dart:async';
import 'dart:ffi';
import 'dart:io';
import 'dart:isolate';
import 'dart:typed_data';

import 'package:ffi/ffi.dart';

import 'usb_transport_io.dart';

// <fcntl.h>, <termios.h>, <sys/ttycom.h> on macOS (arm64 and x86_64 alike)
const _oRdwr = 0x2, _oNoctty = 0x20000;
const _tcsanow = 0;
const _clocal = 0x8000, _cread = 0x800;
const _termiosSize = 72, _cflagOffset = 16, _ccOffset = 32, _vmin = 16, _vtime = 17;
const _tiocmbis = 0x8004746C, _tiocmDtr = 0x2, _tiocmRts = 0x4;

final _libc = DynamicLibrary.process();
final _open = _libc.lookupFunction<Int32 Function(Pointer<Utf8>, Int32), int Function(Pointer<Utf8>, int)>('open');
final _close = _libc.lookupFunction<Int32 Function(Int32), int Function(int)>('close');
final _read = _libc.lookupFunction<IntPtr Function(Int32, Pointer<Uint8>, IntPtr), int Function(int, Pointer<Uint8>, int)>('read');
final _write = _libc.lookupFunction<IntPtr Function(Int32, Pointer<Uint8>, IntPtr), int Function(int, Pointer<Uint8>, int)>('write');
final _tcgetattr = _libc.lookupFunction<Int32 Function(Int32, Pointer<Uint8>), int Function(int, Pointer<Uint8>)>('tcgetattr');
final _tcsetattr = _libc.lookupFunction<Int32 Function(Int32, Int32, Pointer<Uint8>), int Function(int, int, Pointer<Uint8>)>('tcsetattr');
final _cfmakeraw = _libc.lookupFunction<Void Function(Pointer<Uint8>), void Function(Pointer<Uint8>)>('cfmakeraw');
final _cfsetspeed = _libc.lookupFunction<Int32 Function(Pointer<Uint8>, UnsignedLong), int Function(Pointer<Uint8>, int)>('cfsetspeed');
final _ioctl = _libc.lookupFunction<Int32 Function(Int32, UnsignedLong, VarArgs<(Pointer<Int32>,)>),
    int Function(int, int, Pointer<Int32>)>('ioctl');

class MacUsb extends UsbTransport {
  MacUsb(this.path);

  /// e.g. /dev/cu.usbmodem3471386C33301
  final String path;
  int _fd = -1;
  Isolate? _reader;
  ReceivePort? _rx;
  Timer? _watch;

  static Future<UsbTransport> find() async {
    final names = <String>[];
    try {
      await for (final e in Directory('/dev').list()) {
        final n = e.path.split('/').last;
        if (n.startsWith('cu.usbmodem')) names.add(e.path);
      }
    } catch (_) {}
    if (names.isEmpty) throw StateError(usbNotFound);
    names.sort();
    return MacUsb(names.first);
  }

  @override
  Future<void> connect() async {
    final fd = using((a) => _open(path.toNativeUtf8(allocator: a), _oRdwr | _oNoctty));
    if (fd < 0) {
      throw StateError('Could not open the USB port. Close any other program using it (serial monitor, '
          'amp_usb.py, the web app) and try again.');
    }
    using((a) {
      final t = a<Uint8>(128);
      if (_tcgetattr(fd, t) == 0) {
        _cfmakeraw(t); // no echo, no line editing, no CR/LF or XON/XOFF handling: bytes as they are
        final cflag = (t + _cflagOffset).cast<Uint64>();
        cflag.value |= _clocal | _cread;
        t[_ccOffset + _vmin] = 0; // read returns what has arrived…
        t[_ccOffset + _vtime] = 1; // …or nothing after 0.1 s, so the reader can notice a close
        _cfsetspeed(t, 115200);
        _tcsetattr(fd, _tcsanow, t);
      }
      final bits = a<Int32>()..value = _tiocmDtr | _tiocmRts;
      _ioctl(fd, _tiocmbis, bits); // a pseudo-terminal in tests refuses this: harmless
    });
    assert(_termiosSize <= 128);
    _fd = fd;

    final rx = ReceivePort();
    _rx = rx;
    rx.listen((m) {
      if (m is TransferableTypedData) {
        received(m.materialize().asUint8List());
      } else {
        lost(); // the read failed: unplugged
      }
    });
    _reader = await Isolate.spawn(_readLoop, (fd, rx.sendPort));
    // Unplugging can look like "no data" to read(), so also watch for the device node going away.
    _watch = Timer.periodic(const Duration(milliseconds: 500), (_) {
      if (!File(path).existsSync()) lost();
    });
    up();
  }

  @override
  Future<void> send(Uint8List frame) async {
    final fd = _fd;
    if (fd < 0 || !open) return;
    final bytes = wire(frame);
    final failed = using((a) {
      final buf = a<Uint8>(bytes.length);
      buf.asTypedList(bytes.length).setAll(0, bytes);
      var done = 0;
      while (done < bytes.length) {
        final n = _write(fd, buf + done, bytes.length - done);
        if (n <= 0) return true;
        done += n;
      }
      return false;
    });
    if (failed) lost();
  }

  @override
  Future<void> disconnect() async {
    open = false;
    _watch?.cancel();
    _watch = null;
    _reader?.kill(priority: Isolate.immediate);
    _reader = null;
    _rx?.close();
    _rx = null;
    if (_fd >= 0) _close(_fd);
    _fd = -1;
  }
}

/// Runs in its own isolate: blocking reads, each batch sent back without copying.
void _readLoop((int, SendPort) args) {
  final (fd, out) = args;
  final buf = malloc<Uint8>(4096);
  try {
    while (true) {
      final n = _read(fd, buf, 4096);
      if (n < 0) {
        out.send(null); // the port is gone (or was closed)
        return;
      }
      if (n > 0) out.send(TransferableTypedData.fromList([Uint8List.fromList(buf.asTypedList(n))]));
    }
  } finally {
    malloc.free(buf);
  }
}
