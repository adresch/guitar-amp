// The .nam -> .namb converter against TONE3000's own nam2namb output (fixtures/README.md).
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:pocket_amp/protocol/namb.dart';

Uint8List fixture(String name) => File('test/fixtures/$name').readAsBytesSync();

void main() {
  test('an A2 capture converts to the layout nam2namb writes, with its own weights and metadata', () {
    final out = captureFromFile(fixture('a2_lite_only.nam')).namb;
    // TONE3000's a2lite.namb comes from another A2-Lite test model: same architecture, so the
    // header layout and the whole model block are byte-identical; weights and metadata are its own.
    final ref = fixture('a2lite.namb');
    expect(out.length, ref.length);
    expect(out.sublist(0, 24), ref.sublist(0, 24));
    final wOff = ByteData.sublistView(out).getUint32(12, Endian.little);
    expect(out.sublist(80, wOff), ref.sublist(80, wOff));
    final nam = jsonDecode(utf8.decode(fixture('a2_lite_only.nam'))) as Map<String, dynamic>;
    final ws = (nam['config']['submodels'][0]['model']['weights'] as List).cast<num>();
    final b = ByteData.sublistView(out);
    for (var i = 0; i < ws.length; i++) {
      expect(b.getFloat32(wOff + 4 * i, Endian.little), closeTo(ws[i].toDouble(), ws[i].abs() * 1e-7 + 1e-30));
    }
    expect(b.getFloat64(44, Endian.little), nam['metadata']['loudness']);
    expect(out[35] & 1, 1); // loudness present
    expect(nambInfo(out).loudnessDb, closeTo((nam['metadata']['loudness'] as num).toDouble(), 1e-9));
  });

  test('a .namb file is checked and passed through', () {
    final namb = fixture('a2lite.namb');
    final out = captureFromFile(namb);
    expect(identical(out.namb, namb), isTrue);
    final info = nambInfo(namb);
    expect(info.weightCount, a2LiteWeightCount);
    expect(info.channels, 3);
    expect(info.sampleRate, 48000);
  });

  test('a damaged .namb is refused', () {
    final bad = Uint8List.fromList(fixture('a2lite.namb'));
    bad[4000] ^= 0x40;
    expect(() => captureFromFile(bad), throwsA(isA<CaptureFormatError>()));
    expect(() => captureFromFile(Uint8List.sublistView(fixture('a2lite.namb'), 0, 2000)),
        throwsA(isA<CaptureFormatError>()));
  });

  test('a model the amp can\'t run is refused with a useful message', () {
    expect(() => captureFromFile(fixture('wavenet_small.nam')),
        throwsA(isA<CaptureFormatError>().having((e) => e.message, 'message', contains('A2'))));
    // An A1-sized WaveNet (more than 10,000 weights): told to get the A2 version.
    final nam = jsonDecode(utf8.decode(fixture('a2_lite_only.nam'))) as Map<String, dynamic>;
    final big = Map<String, dynamic>.from(nam['config']['submodels'][0]['model'] as Map);
    big['weights'] = List<double>.filled(13802, 0.01);
    big['metadata'] = nam['metadata'];
    expect(() => captureFromFile(Uint8List.fromList(utf8.encode(jsonEncode(big)))),
        throwsA(isA<CaptureFormatError>().having((e) => e.message, 'message', contains('A1'))));
    expect(() => captureFromFile(Uint8List.fromList(utf8.encode('{"hello": 1}'))), throwsA(isA<CaptureFormatError>()));
    expect(() => captureFromFile(Uint8List.fromList([1, 2, 3])), throwsA(isA<CaptureFormatError>()));
  });
}
