// Sharing presets between people: a short text code (also shown as a QR code) and a .pamp file.
//
// Both carry the same key-based JSON as the song library (block and parameter keys, not positions),
// so a preset made on another firmware version still imports: unknown blocks are skipped and
// missing parameters take their defaults (see presetFromJson).
//
//   code:  pamp1:<base64url(zlib(json))>   copy-paste, QR code, any messenger
//   file:  {"format": "pocket-amp-preset", "version": 1, "preset": {...}}   readable JSON
import 'dart:convert';
import 'dart:typed_data';

import 'package:archive/archive.dart';

import '../client/amp_client.dart';
import '../cloud/preset_json.dart';
import '../protocol/protocol.dart';

const shareCodePrefix = 'pamp1:';
const presetFileFormat = 'pocket-amp-preset';
const presetFileExtension = 'pamp';

/// Largest preset JSON we accept after decompressing (a real one is about 1 KB).
const _maxJsonBytes = 64 * 1024;

class ShareExport {
  /// The preset as shared: key-based JSON, files left out.
  final Map<String, dynamic> preset;
  /// What the receiver won't get, in words for the sender.
  final List<String> notes;
  ShareExport(this.preset, this.notes);

  String get name => '${preset['name'] ?? 'Preset'}';
  String get code => encodeShareCode(preset);
  Uint8List get fileBytes => Uint8List.fromList(utf8.encode(presetFileContent(preset)));
  String get fileName => '${_safeFileName(name)}.$presetFileExtension';
}

/// A preset on the amp, ready to share. [song] and [artist] travel with it when given.
ShareExport exportPreset(Preset p, AmpClient c, {String song = '', String artist = ''}) =>
    exportJson(presetToJson(p, c), c, song: song, artist: artist);

/// A key-based preset (from the library or the amp), ready to share. Files that live on this amp
/// (a custom cab IR, a neural capture) can't go with it: the IR falls back to the built-in cab
/// model, and the Capture amp, which is nothing without its file, is left out.
ShareExport exportJson(Map<String, dynamic> json, AmpClient c, {String song = '', String artist = ''}) {
  final byKey = {for (final b in c.catalog) b.key: b};
  final notes = <String>[];
  final slots = <Map<String, dynamic>>[];
  for (final s in (json['slots'] as List? ?? const []).whereType<Map>()) {
    final d = byKey['${s['block']}'];
    final params = <String, dynamic>{...?(s['params'] as Map?)?.cast<String, dynamic>()};
    if (d != null) {
      final files = d.params.where((p) => p.unit == Units.file).toList();
      if (d.key == 'amp.capture') {
        notes.add('The Capture amp is left out: its capture file stays on your amp.');
        continue;
      }
      for (final p in files) {
        final v = params.remove(p.key);
        if (v is num && v != p.def) notes.add('${d.name}: your uploaded ${p.name.toLowerCase()} stays on your amp, the built-in one is used instead.');
      }
    }
    slots.add({
      'block': s['block'],
      if (s['enabled'] == false) 'enabled': false,
      'params': {for (final e in params.entries) e.key: _round(e.value)},
    });
  }
  final out = <String, dynamic>{
    'name': json['name'] ?? 'Preset',
    if (json['tempo_bpm'] is num) 'tempo_bpm': _round(json['tempo_bpm']),
    if (json['level_db'] is num && json['level_db'] != 0) 'level_db': _round(json['level_db']),
    'slots': slots,
  };
  final songText = song.isNotEmpty ? song : '${json['song'] ?? ''}';
  final artistText = artist.isNotEmpty ? artist : '${json['artist'] ?? ''}';
  if (songText.isNotEmpty) out['song'] = songText;
  if (artistText.isNotEmpty) out['artist'] = artistText;
  return ShareExport(out, notes);
}

String encodeShareCode(Map<String, dynamic> preset) {
  final z = const ZLibEncoder().encodeBytes(utf8.encode(jsonEncode(preset)), level: 9);
  return shareCodePrefix + base64Url.encode(z).replaceAll('=', '');
}

String presetFileContent(Map<String, dynamic> preset) =>
    '${const JsonEncoder.withIndent('  ').convert({'format': presetFileFormat, 'version': 1, 'preset': preset})}\n';

final _codePattern = RegExp(r'pamp1:([A-Za-z0-9_\-]+)');

/// Reads a shared preset from whatever the user has: a code on its own, a message with a code in it,
/// the text of a .pamp file, or a bare preset JSON. Throws [FormatException] with a readable message.
Map<String, dynamic> decodeShared(String text) {
  final t = text.trim();
  final m = _codePattern.firstMatch(t);
  Object? j;
  if (m != null) {
    final b64 = m.group(1)!;
    final List<int> z;
    try {
      z = base64Url.decode(b64.padRight((b64.length + 3) ~/ 4 * 4, '='));
    } on FormatException {
      throw const FormatException('This preset code is damaged. Copy the whole code and try again.');
    }
    final List<int> raw;
    try {
      raw = const ZLibDecoder().decodeBytes(z, verify: true, throwOnError: true);
    } catch (_) {
      throw const FormatException('This preset code is incomplete. Copy the whole code and try again.');
    }
    if (raw.length > _maxJsonBytes) throw const FormatException('This preset code is too large.');
    j = _json(utf8.decode(raw, allowMalformed: true));
  } else if (t.startsWith('{')) {
    if (t.length > _maxJsonBytes) throw const FormatException('This file is too large to be a preset.');
    j = _json(t);
    if (j is Map && j['format'] == presetFileFormat) {
      final v = j['version'];
      if (v is num && v > 1) throw const FormatException('This preset was made by a newer app. Update the app to open it.');
      j = j['preset'];
    }
  } else {
    throw const FormatException('No preset found. A preset code starts with "pamp1:".');
  }
  if (j is! Map || j['slots'] is! List || (j['slots'] as List).isEmpty) {
    throw const FormatException('This isn\'t a Pocket amp preset.');
  }
  return j.cast<String, dynamic>();
}

Object? _json(String s) {
  try {
    return jsonDecode(s);
  } on FormatException {
    throw const FormatException('This isn\'t a Pocket amp preset.');
  }
}

/// Short numbers keep codes and QR codes small; three decimals is finer than any knob step.
Object? _round(Object? v) {
  if (v is! num) return v;
  final r = (v * 1000).round() / 1000;
  return r == r.roundToDouble() ? r.toInt() : r;
}

String _safeFileName(String name) {
  final s = name.trim().replaceAll(RegExp(r'[\\/:*?"<>|\x00-\x1F]'), '').replaceAll(RegExp(r'\s+'), ' ');
  return s.isEmpty ? 'preset' : s;
}
