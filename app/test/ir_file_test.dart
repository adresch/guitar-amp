import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:pocket_amp/protocol/ir_file.dart';

void main() {
  test('crc32 matches zlib', () {
    expect(crc32('123456789'.codeUnits), 0xCBF43926);
  });

  test('a 16-bit 44.1 kHz WAV converts to a 48 kHz PAIR file', () {
    // 100 samples of a decaying impulse, 16-bit mono 44.1 kHz.
    final pcm = ByteData(200);
    for (var i = 0; i < 100; i++) {
      pcm.setInt16(2 * i, (20000 * (i == 0 ? 1.0 : 0.5 / i)).round(), Endian.little);
    }
    final fmt = ByteData(16)
      ..setUint16(0, 1, Endian.little)
      ..setUint16(2, 1, Endian.little)
      ..setUint32(4, 44100, Endian.little)
      ..setUint32(8, 88200, Endian.little)
      ..setUint16(12, 2, Endian.little)
      ..setUint16(14, 16, Endian.little);
    final b = BytesBuilder()
      ..add('RIFF'.codeUnits)
      ..add((ByteData(4)..setUint32(0, 36 + 200, Endian.little)).buffer.asUint8List())
      ..add('WAVEfmt '.codeUnits)
      ..add((ByteData(4)..setUint32(0, 16, Endian.little)).buffer.asUint8List())
      ..add(fmt.buffer.asUint8List())
      ..add('data'.codeUnits)
      ..add((ByteData(4)..setUint32(0, 200, Endian.little)).buffer.asUint8List())
      ..add(pcm.buffer.asUint8List());
    final pair = irFromFile(b.toBytes());
    final h = ByteData.sublistView(pair);
    expect(String.fromCharCodes(pair.sublist(0, 4)), 'PAIR');
    expect(h.getUint32(8, Endian.little), 48000);
    final frames = h.getUint32(12, Endian.little);
    expect(frames, inInclusiveRange(64, 2048));
    expect(pair.length, 16 + 4 * frames);
    expect(fileId(pair), isNot(0));
  });

  // Same conversion as firmware/tools/amp_usb.py: set IR_REF_WAV and IR_REF_PAIR to compare.
  final wav = Platform.environment['IR_REF_WAV'], ref = Platform.environment['IR_REF_PAIR'];
  test('matches amp_usb.py byte for byte', () {
    final out = irFromFile(File(wav!).readAsBytesSync());
    final want = File(ref!).readAsBytesSync();
    expect(out.length, want.length);
    var maxDiff = 0.0;
    final a = ByteData.sublistView(out), w = ByteData.sublistView(want);
    for (var i = 16; i < out.length; i += 4) {
      final d = (a.getFloat32(i, Endian.little) - w.getFloat32(i, Endian.little)).abs();
      if (d > maxDiff) maxDiff = d;
    }
    expect(maxDiff, lessThan(1e-6));
  }, skip: wav == null || ref == null ? 'set IR_REF_WAV and IR_REF_PAIR' : false);
}
