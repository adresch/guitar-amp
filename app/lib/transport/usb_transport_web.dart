// Web Serial (Chrome and Edge on desktop): https://developer.mozilla.org/docs/Web/API/Web_Serial_API
import 'dart:async';
import 'dart:js_interop';
import 'dart:js_interop_unsafe';
import 'dart:typed_data';

import '../protocol/cobs.dart';
import 'transport.dart';

const _daisyVendorId = 0x0483; // STMicroelectronics (the Daisy's USB CDC: 0483:5740)

@JS('navigator')
external JSObject get _navigator;

extension type _Serial._(JSObject _) implements JSObject {
  external JSPromise<_SerialPort> requestPort([JSAny? options]);
}

extension type _SerialPort._(JSObject _) implements JSObject {
  external JSPromise<JSAny?> open(JSAny options);
  external JSPromise<JSAny?> close();
  external _ReadableStream? get readable;
  external _WritableStream? get writable;
}

extension type _ReadableStream._(JSObject _) implements JSObject {
  external _Reader getReader();
}

extension type _Reader._(JSObject _) implements JSObject {
  external JSPromise<_ReadResult> read();
  external JSPromise<JSAny?> cancel();
  external void releaseLock();
}

extension type _ReadResult._(JSObject _) implements JSObject {
  external bool get done;
  external JSUint8Array? get value;
}

extension type _WritableStream._(JSObject _) implements JSObject {
  external _Writer getWriter();
}

extension type _Writer._(JSObject _) implements JSObject {
  external JSPromise<JSAny?> write(JSUint8Array chunk);
  external void releaseLock();
}

class UsbTransport implements AmpTransport {
  UsbTransport._(this._port);
  final _SerialPort _port;

  static bool get supported => _navigator.has('serial');

  /// Shows the browser's port picker (call it straight from a button tap: browsers only allow it
  /// during a user gesture). Null if the user cancels.
  static Future<AmpTransport?> pick() async {
    if (!supported) return null;
    final serial = _navigator.getProperty<_Serial>('serial'.toJS);
    try {
      final options = {
        'filters': [
          {'usbVendorId': _daisyVendorId},
        ],
      }.jsify();
      return UsbTransport._(await serial.requestPort(options).toDart);
    } catch (_) {
      return null; // cancelled, or no port chosen
    }
  }

  @override
  String get name => 'Pocket amp (USB)';

  final _frames = StreamController<Uint8List>.broadcast();
  final _connected = StreamController<bool>.broadcast();
  @override
  Stream<Uint8List> get frames => _frames.stream;
  @override
  Stream<bool> get connected => _connected.stream;

  _Reader? _reader;
  _Writer? _writer;
  bool _open = false;
  final _parser = UsbStreamParser();
  Future<void> _writeChain = Future.value();

  @override
  Future<void> connect() async {
    try {
      await _port.open({'baudRate': 115200, 'bufferSize': 16384}.jsify()!).toDart;
    } catch (e) {
      throw StateError('Could not open the USB port. Close any other program using it (serial monitor, amp_usb.py) and try again.');
    }
    _open = true;
    _writer = _port.writable!.getWriter();
    _reader = _port.readable!.getReader();
    unawaited(_readLoop());
    _connected.add(true);
  }

  Future<void> _readLoop() async {
    final r = _reader!;
    try {
      while (_open) {
        final res = await r.read().toDart;
        if (res.done) break;
        final v = res.value;
        if (v != null) _parser.add(v.toDart, _frames.add);
      }
    } catch (_) {
      // unplugged, or the port was closed
    }
    if (_open) {
      _open = false;
      _connected.add(false);
    }
  }

  @override
  Future<void> send(Uint8List frame) {
    final bytes = Uint8List.fromList([0, ...cobsEncode(frame)]);
    _writeChain = _writeChain.then((_) async {
      final w = _writer;
      if (w == null || !_open) return;
      await w.write(bytes.toJS).toDart;
    }).catchError((Object _) {});
    return _writeChain;
  }

  @override
  Future<void> disconnect() async {
    _open = false;
    try {
      await _reader?.cancel().toDart;
      _reader?.releaseLock();
      await _writeChain;
      _writer?.releaseLock();
      await _port.close().toDart;
    } catch (_) {}
    _reader = null;
    _writer = null;
  }
}
