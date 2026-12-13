// Cab impulse responses: WAV -> the amp's IR file ("PAIR" v1, see firmware/daisy/core/ir.h).
// Same conversion as firmware/tools/amp_usb.py: first channel, resampled to 48 kHz with a
// windowed sinc, cut to 2048 samples (43 ms), trailing near-silence trimmed.
import 'dart:math' as math;
import 'dart:typed_data';

const irFrames = 2048;
const irRate = 48000;

class IrFormatException implements Exception {
  IrFormatException(this.message);
  final String message;
  @override
  String toString() => message;
}

/// Returns (sample rate, first channel). PCM 8/16/24/32-bit and float 32/64.
(int, List<double>) readWav(Uint8List data) {
  final d = ByteData.sublistView(data);
  String tag(int p) => String.fromCharCodes(data.sublist(p, p + 4));
  if (data.length < 12 || tag(0) != 'RIFF' || tag(8) != 'WAVE') throw IrFormatException('Not a WAV file');
  var pos = 12;
  int? fmtAt, dataAt, dataLen;
  while (pos + 8 <= data.length) {
    final size = d.getUint32(pos + 4, Endian.little);
    if (tag(pos) == 'fmt ') fmtAt = pos + 8;
    if (tag(pos) == 'data') {
      dataAt = pos + 8;
      dataLen = math.min(size, data.length - dataAt);
    }
    pos += 8 + size + (size & 1);
  }
  if (fmtAt == null || dataAt == null) throw IrFormatException('WAV file without audio data');
  var format = d.getUint16(fmtAt, Endian.little);
  final channels = d.getUint16(fmtAt + 2, Endian.little);
  final rate = d.getUint32(fmtAt + 4, Endian.little);
  final bits = d.getUint16(fmtAt + 14, Endian.little);
  if (format == 0xFFFE) format = d.getUint16(fmtAt + 24, Endian.little); // WAVE_FORMAT_EXTENSIBLE
  final width = bits ~/ 8, step = width * channels;
  if (step == 0) throw IrFormatException('Unsupported WAV format');
  final n = dataLen! ~/ step;
  final out = List<double>.filled(n, 0);
  for (var i = 0; i < n; i++) {
    final p = dataAt + i * step;
    double v;
    if (format == 3 && width == 4) {
      v = d.getFloat32(p, Endian.little);
    } else if (format == 3 && width == 8) {
      v = d.getFloat64(p, Endian.little);
    } else if (format == 1 && width == 2) {
      v = d.getInt16(p, Endian.little) / 32768;
    } else if (format == 1 && width == 3) {
      var x = data[p] | (data[p + 1] << 8) | (data[p + 2] << 16);
      if (x & 0x800000 != 0) x -= 0x1000000;
      v = x / 8388608;
    } else if (format == 1 && width == 4) {
      v = d.getInt32(p, Endian.little) / 2147483648;
    } else if (format == 1 && width == 1) {
      v = (data[p] - 128) / 128;
    } else {
      throw IrFormatException('Unsupported WAV format ($bits-bit, format $format)');
    }
    out[i] = v;
  }
  return (rate, out);
}

List<double> resample(List<double> x, int src, int dst, int nOut) {
  if (src == dst) return List.generate(nOut, (i) => i < x.length ? x[i] : 0.0);
  final ratio = dst / src, cutoff = math.min(1.0, ratio);
  const half = 32;
  final out = List<double>.filled(nOut, 0);
  for (var j = 0; j < nOut; j++) {
    final t = j / ratio;
    final lo = math.max(0, (t - half / cutoff).floor()), hi = math.min(x.length - 1, (t + half / cutoff).ceil());
    var acc = 0.0;
    for (var i = lo; i <= hi; i++) {
      final u = (t - i) * cutoff;
      if (u.abs() >= half) continue;
      final s = u == 0 ? 1.0 : math.sin(math.pi * u) / (math.pi * u);
      final w = 0.42 + 0.5 * math.cos(math.pi * u / half) + 0.08 * math.cos(2 * math.pi * u / half);
      acc += x[i] * s * w * cutoff;
    }
    out[j] = acc;
  }
  return out;
}

Uint8List makePair(List<double> samples) {
  var s = samples.length > irFrames ? samples.sublist(0, irFrames) : samples;
  final peak = s.fold<double>(0, (a, v) => math.max(a, v.abs()));
  if (peak <= 0) throw IrFormatException('The IR is silent');
  var end = s.length;
  while (end > 64 && s[end - 1].abs() < peak * 1e-4) {
    end--;
  }
  s = s.sublist(0, end);
  final b = ByteData(16 + 4 * s.length)
    ..setUint32(0, 0x52494150, Endian.little)
    ..setUint16(4, 1, Endian.little)
    ..setUint16(6, 1, Endian.little)
    ..setUint32(8, irRate, Endian.little)
    ..setUint32(12, s.length, Endian.little);
  for (var i = 0; i < s.length; i++) {
    b.setFloat32(16 + 4 * i, s[i], Endian.little);
  }
  return b.buffer.asUint8List();
}

/// A WAV file (or an already converted .pair file) -> PAIR bytes.
Uint8List irFromFile(Uint8List data) {
  if (data.length >= 16 && String.fromCharCodes(data.sublist(0, 4)) == 'PAIR') return data;
  final (rate, x) = readWav(data);
  if (x.isEmpty) throw IrFormatException('The WAV file is empty');
  return makePair(resample(x, rate, irRate, irFrames));
}

final _crcTable = List<int>.generate(256, (n) {
  var c = n;
  for (var k = 0; k < 8; k++) {
    c = (c & 1) != 0 ? 0xEDB88320 ^ (c >> 1) : c >> 1;
  }
  return c;
});

int crc32(List<int> data) {
  var c = 0xFFFFFFFF;
  for (final b in data) {
    c = _crcTable[(c ^ b) & 0xFF] ^ (c >> 8);
  }
  return c ^ 0xFFFFFFFF;
}

/// The amp's file ID: low 24 bits of the CRC32 (never 0).
int fileId(List<int> data) {
  final id = crc32(data) & 0xFFFFFF;
  return id == 0 ? 1 : id;
}
