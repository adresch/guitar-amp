// The amp over its USB serial port (the Daisy's USB-C, CDC 0483:5740) in the native apps:
// Android through USB host mode (usb_serial), Windows through serial_port_win32, macOS through the
// POSIX serial calls (usb_serial_macos.dart). There's no system port picker: the app opens the
// first port that looks like the amp. iOS has no USB serial access for apps: Bluetooth only.
import 'dart:async';
import 'dart:io' show Platform;
import 'dart:typed_data';

import 'package:serial_port_win32/serial_port_win32.dart' as win;
import 'package:usb_serial/usb_serial.dart';
import 'package:win32/win32.dart' show SETDTR, SETRTS;

import '../protocol/cobs.dart';
import 'transport.dart';
import 'usb_serial_macos.dart';

const _daisyVendorId = 0x0483; // STMicroelectronics
const _daisyProductId = 0x5740; // the Daisy's USB CDC (virtual COM port)
const _baud = 115200; // ignored by a CDC device, but some stacks want it set

const usbNotFound = 'No amp found on USB. Plug the amp\'s USB-C into this device (a data cable, '
    'not a charge-only one) and make sure no other program is using it.';

abstract class UsbTransport implements AmpTransport {
  UsbTransport();

  static bool get supported => Platform.isAndroid || Platform.isMacOS || Platform.isWindows;

  /// Opens the amp's USB port. Null if not supported; throws [StateError] with a message the
  /// connect screen shows if no amp is plugged in (or, on Android, USB access was refused).
  static Future<AmpTransport?> pick() async {
    if (Platform.isAndroid) return _AndroidUsb.find();
    if (Platform.isWindows) return _WindowsUsb.find();
    if (Platform.isMacOS) return MacUsb.find();
    return null;
  }

  final _frames = StreamController<Uint8List>.broadcast();
  final _connected = StreamController<bool>.broadcast();
  final _parser = UsbStreamParser();
  bool open = false;

  @override
  String get name => 'Pocket amp (USB)';
  @override
  Stream<Uint8List> get frames => _frames.stream;
  @override
  Stream<bool> get connected => _connected.stream;

  void received(List<int> bytes) => _parser.add(bytes, _frames.add);

  /// For the platform classes: the port is open.
  void up() {
    open = true;
    _connected.add(true);
  }

  /// For the platform classes: the port went away (unplugged, or a read or write failed).
  void lost() {
    if (!open) return;
    open = false;
    _connected.add(false);
  }

  Uint8List wire(Uint8List frame) => Uint8List.fromList([0, ...cobsEncode(frame)]);
}

// ------------------------------------------------------------------------------------- Android
class _AndroidUsb extends UsbTransport {
  _AndroidUsb(this._device);
  final UsbDevice _device;
  UsbPort? _port;
  StreamSubscription<Uint8List>? _rx;
  StreamSubscription<UsbEvent>? _events;
  Future<void> _writeChain = Future.value();

  static Future<AmpTransport> find() async {
    final devices = await UsbSerial.listDevices();
    final amp = devices.where((d) => d.vid == _daisyVendorId && (d.pid == null || d.pid == _daisyProductId)).firstOrNull;
    if (amp == null) throw StateError(usbNotFound);
    return _AndroidUsb(amp);
  }

  @override
  Future<void> connect() async {
    // create() asks the user for USB access the first time; it returns null if refused.
    final port = await _device.create(UsbSerial.CDC);
    if (port == null || !await port.open()) {
      throw StateError('Could not open the amp\'s USB port. Allow USB access when Android asks, and try again.');
    }
    await port.setDTR(true);
    await port.setRTS(true);
    await port.setPortParameters(_baud, UsbPort.DATABITS_8, UsbPort.STOPBITS_1, UsbPort.PARITY_NONE);
    _port = port;
    open = true;
    _rx = port.inputStream?.listen(received, onDone: lost, onError: (Object _) => lost());
    _events = UsbSerial.usbEventStream?.listen((e) {
      if (e.event == UsbEvent.ACTION_USB_DETACHED && e.device?.deviceId == _device.deviceId) lost();
    });
    _connected.add(true);
  }

  @override
  Future<void> send(Uint8List frame) {
    final bytes = wire(frame);
    _writeChain = _writeChain.then((_) async {
      final p = _port;
      if (p == null || !open) return;
      await p.write(bytes);
    }).catchError((Object _) => lost());
    return _writeChain;
  }

  @override
  Future<void> disconnect() async {
    open = false;
    await _events?.cancel();
    await _rx?.cancel();
    try {
      await _writeChain;
      await _port?.close();
    } catch (_) {}
    _events = null;
    _rx = null;
    _port = null;
  }
}

// ------------------------------------------------------------------------------------- Windows
class _WindowsUsb extends UsbTransport {
  _WindowsUsb(this._com);
  final String _com; // "COM5"
  win.SerialPort? _port;
  Timer? _poll;
  bool _reading = false;
  Future<void> _writeChain = Future.value();

  static Future<AmpTransport> find() async {
    // Hardware IDs look like USB\VID_0483&PID_5740&REV_0200.
    for (final p in win.SerialPort.getPortsWithFullMessages()) {
      final id = p.hardwareID.toUpperCase();
      if (id.contains('VID_0483') && id.contains('PID_5740')) return _WindowsUsb(p.portName);
    }
    throw StateError(usbNotFound);
  }

  @override
  Future<void> connect() async {
    try {
      // Reads return at once with whatever has arrived (ReadIntervalTimeout = MAXDWORD).
      final p = win.SerialPort(_com, ReadIntervalTimeout: 0xFFFFFFFF, openNow: false);
      if (!p.isOpened) await p.open();
      p.setFlowControlSignal(SETDTR);
      p.setFlowControlSignal(SETRTS);
      _port = p;
    } catch (e) {
      throw StateError('Could not open $_com. Close any other program using it (serial monitor, amp_usb.py, '
          'the web app) and try again.');
    }
    open = true;
    _poll = Timer.periodic(const Duration(milliseconds: 5), (_) => _readSome());
    _connected.add(true);
  }

  Future<void> _readSome() async {
    final p = _port;
    if (p == null || !open || _reading) return;
    _reading = true;
    try {
      final b = await p.readBytes(4096, timeout: Duration.zero);
      if (b.isNotEmpty) received(b);
    } catch (_) {
      lost(); // unplugged
    } finally {
      _reading = false;
    }
  }

  @override
  Future<void> send(Uint8List frame) {
    final bytes = wire(frame);
    _writeChain = _writeChain.then((_) async {
      final p = _port;
      if (p == null || !open) return;
      if (!await p.writeBytesFromUint8List(bytes, timeout: 1000)) lost();
    }).catchError((Object _) => lost());
    return _writeChain;
  }

  @override
  Future<void> disconnect() async {
    open = false;
    _poll?.cancel();
    _poll = null;
    try {
      await _writeChain;
      _port?.close();
    } catch (_) {}
    _port = null;
  }
}
