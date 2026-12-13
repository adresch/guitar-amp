// COBS framing for the amp's USB serial port (firmware/daisy/src/usb_log.h): each frame goes out
// as 0x00, its COBS encoding, 0x00. The amp's log text shares the port and never contains 0x00.
import 'dart:typed_data';

/// COBS-encodes [data] and appends the 0x00 delimiter.
Uint8List cobsEncode(List<int> data) {
  final out = <int>[0];
  var codeAt = 0, code = 1;
  for (final b in data) {
    if (b == 0) {
      out[codeAt] = code;
      codeAt = out.length;
      out.add(0);
      code = 1;
    } else {
      out.add(b);
      if (++code == 0xFF) {
        out[codeAt] = code;
        codeAt = out.length;
        out.add(0);
        code = 1;
      }
    }
  }
  out[codeAt] = code;
  out.add(0);
  return Uint8List.fromList(out);
}

/// Decodes one COBS block (without its delimiter). Null if malformed.
Uint8List? cobsDecode(List<int> b) {
  final out = <int>[];
  var i = 0;
  while (i < b.length) {
    final code = b[i];
    if (code == 0 || i + code > b.length) return null;
    out.addAll(b.sublist(i + 1, i + code));
    i += code;
    if (code < 0xFF && i < b.length) out.add(0);
  }
  return Uint8List.fromList(out);
}

/// Splits the USB byte stream into frames (between 0x00 pairs) and log text lines.
class UsbStreamParser {
  final _buf = <int>[];
  final _text = <int>[];
  bool _inFrame = false;

  /// Feeds received bytes; calls [onFrame] for each decoded frame and [onLine] for each log line.
  void add(List<int> bytes, void Function(Uint8List) onFrame, [void Function(String)? onLine]) {
    for (final c in bytes) {
      if (c == 0) {
        if (_inFrame && _buf.isNotEmpty) {
          final f = cobsDecode(_buf);
          if (f != null) onFrame(f);
        }
        _buf.clear();
        _inFrame = !_inFrame;
      } else if (_inFrame) {
        _buf.add(c);
      } else if (c == 10 || c == 13) {
        if (_text.isNotEmpty) onLine?.call(String.fromCharCodes(_text));
        _text.clear();
      } else if (_text.length < 512) {
        _text.add(c);
      }
    }
  }
}
