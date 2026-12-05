import 'dart:typed_data';

/// A link to an amp that carries whole protocol frames (docs/protocol.md §1).
abstract class AmpTransport {
  String get name;

  /// Complete frames received from the amp (CRC not yet checked).
  Stream<Uint8List> get frames;

  /// Emits false when the link drops.
  Stream<bool> get connected;

  Future<void> connect();
  Future<void> send(Uint8List frame);
  Future<void> disconnect();
}

/// Something the connect screen can list: a real amp found by a scan, or the demo amp.
class AmpCandidate {
  final String name;
  final String id;
  final int? rssi;
  final AmpTransport Function() open;
  const AmpCandidate(this.name, this.id, this.rssi, this.open);
}
