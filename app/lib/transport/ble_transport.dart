// Real amp over Bluetooth Low Energy (iOS, Android, macOS, and Chrome/Edge on the web).
// flutter_blue_plus is free for personal/non-profit use; a commercial product needs its paid licence.
import 'dart:async';
import 'dart:typed_data';

import 'package:flutter_blue_plus/flutter_blue_plus.dart';

import '../protocol/protocol.dart';
import 'transport.dart';

class BleTransport implements AmpTransport {
  BleTransport(this.device, this.displayName);

  final BluetoothDevice device;
  final String displayName;

  @override
  String get name => displayName;

  /// Stable per phone and amp (a MAC address on Android, a UUID on Apple platforms).
  String get id => device.remoteId.str;

  final _frames = StreamController<Uint8List>.broadcast();
  final _connected = StreamController<bool>.broadcast();
  @override
  Stream<Uint8List> get frames => _frames.stream;
  @override
  Stream<bool> get connected => _connected.stream;

  BluetoothCharacteristic? _rx, _tx;
  final _frag = Fragmenter();
  final _reasm = Reassembler();
  final _subs = <StreamSubscription<dynamic>>[];
  Future<void> _writeChain = Future.value();

  @override
  Future<void> connect() async {
    await device.connect(license: License.nonprofit, timeout: const Duration(seconds: 15), mtu: 247);
    _subs.add(device.connectionState.listen((s) {
      if (s == BluetoothConnectionState.disconnected) _connected.add(false);
    }));
    final services = await device.discoverServices();
    final svc = services.firstWhere((s) => s.uuid == Guid(bleService),
        orElse: () => throw StateError('This device is not a Pocket amp'));
    _rx = svc.characteristics.firstWhere((c) => c.uuid == Guid(bleRx));
    _tx = svc.characteristics.firstWhere((c) => c.uuid == Guid(bleTx));
    _subs.add(_tx!.onValueReceived.listen((pkt) {
      final f = _reasm.add(pkt);
      if (f != null) _frames.add(f);
    }));
    device.cancelWhenDisconnected(_subs.last);
    await _tx!.setNotifyValue(true);   // triggers pairing the first time (pairing window must be open)
    _frag.reset();
    _reasm.reset();
    _connected.add(true);
  }

  @override
  Future<void> send(Uint8List frame) {
    // Writes are chained so fragments of different frames never interleave.
    _writeChain = _writeChain.then((_) async {
      final rx = _rx;
      if (rx == null) return;
      for (final pkt in _frag.split(frame, device.mtuNow)) {
        await rx.write(pkt, withoutResponse: true);
      }
    }).catchError((Object _) {});
    return _writeChain;
  }

  @override
  Future<void> disconnect() async {
    for (final s in _subs) {
      await s.cancel();
    }
    _subs.clear();
    await device.disconnect();
  }

  /// Scans for amps advertising the Pocket amp service.
  static Stream<List<AmpCandidate>> scan({Duration timeout = const Duration(seconds: 8)}) async* {
    if (!await FlutterBluePlus.isSupported) return;
    await FlutterBluePlus.startScan(
      withServices: [Guid(bleService)],
      webOptionalServices: [Guid(bleService)],
      timeout: timeout,
    );
    yield* FlutterBluePlus.scanResults.map((results) => [
          for (final r in results)
            AmpCandidate(
              r.advertisementData.advName.isNotEmpty ? r.advertisementData.advName : r.device.platformName,
              r.device.remoteId.str,
              r.rssi,
              () => BleTransport(r.device,
                  r.advertisementData.advName.isNotEmpty ? r.advertisementData.advName : 'Pocket amp'),
            ),
        ]);
  }

  static Future<void> stopScan() => FlutterBluePlus.stopScan();
}
